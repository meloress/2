"""Panel uchun faqat o'qiydigan so'rovlar: umumiy qidiruv, shubhali o'tkazmalar.
Pul va holatni o'zgartiradigan hamma narsa db.py da qoladi."""
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, case, func, literal, select, union, union_all

from . import broadcast, config, db
from .db import Broadcast, CardOrder, CrocRound, GamePlayer, GameRow, Group, Payment, Session, Transfer, User
from .runner import FAKE_BASE

TZ = db.TZ


def today() -> datetime:
    """Toshkent bo'yicha bugungi kun boshi."""
    return datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0)


async def people(s, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return dict((await s.execute(select(User.telegram_id, User.full_name).where(User.telegram_id.in_(ids)))).all())


def who(uid: int | None, names: dict[int, str]) -> dict | None:
    return {"id": uid, "name": names.get(uid) or str(uid)} if uid else None


# ---------- bosh sahifa ----------
def _utc(at: datetime) -> datetime:
    return at.astimezone(timezone.utc)  # SQLite (sinov) mintaqani tashlab yuboradi


def _since(col, since: datetime | None) -> tuple:
    return (col >= _utc(since),) if since else ()


def _games(since: datetime | None = None) -> tuple:
    return (GameRow.status == "finished", *_since(GameRow.started_at, since))


async def numbers(since: datetime | None) -> dict:
    """since - davr boshi (None - hammasi). Bugungi va 7 kunlik o'yinlar davrdan qat'i nazar."""
    croc = (CrocRound.status != "active", *_since(CrocRound.started_at, since))
    async with Session() as s:
        cnt = lambda *w: s.scalar(select(func.count()).select_from(GameRow).where(*w))
        groups = union(select(GameRow.chat_id).where(*_games(since)), select(CrocRound.chat_id).where(*croc)).subquery()
        rounds, guessed = (await s.execute(select(func.count(), func.count(CrocRound.winner_id)).where(*croc))).one()
        return {"games_today": await cnt(*_games(today())), "games_week": await cnt(*_games(db.now() - timedelta(days=7))),
                "playing_groups": await s.scalar(select(func.count()).select_from(groups)), "croc": {"rounds": rounds, "guessed": guessed}}


async def demoted() -> list[dict]:
    """Oxirgi 30 kunda o'ynagan, lekin bot admin bo'lmay qolgan (yoki chiqarilgan) guruhlar."""
    played = select(GameRow.chat_id).where(*_games(db.now() - timedelta(days=30)))
    async with Session() as s:
        rows = (await s.execute(select(Group.chat_id, Group.title).where(Group.bot_ok.is_(False), Group.chat_id.in_(played)).order_by(Group.title))).all()
    return [{"id": c, "title": n or str(c)} for c, n in rows]


async def attention(perms, lost: list[dict]) -> list[dict]:
    """«E'tibor kerak»: faqat shu admin qila oladigan ishlar (guruhlar - hammaga; lost - panel.lost_groups)."""
    out = []
    async with Session() as s:
        if "payments" in perms and (n := await s.scalar(select(func.count()).select_from(CardOrder).where(CardOrder.status == "paid"))):
            out.append({"kind": "receipts", "n": n})
        cut = await s.scalars(select(Broadcast).where(Broadcast.status == "interrupted").order_by(Broadcast.id.desc()).limit(5))
        if "messages" in perms and (b := next(filter(broadcast.can_resume, cut), None)):
            out.append({"kind": "broadcast", "id": b.id, "text": broadcast.plain(b.text)[:80]})
    if lost:
        out.append({"kind": "groups", "n": len(lost), "items": lost[:5]})
    now = datetime.now(TZ)
    if "owner" in perms and now.hour >= config.BACKUP_HOUR + 1 and config.BACKUP_DAY != f"{now:%Y-%m-%d}":
        out.append({"kind": "backup", "day": config.BACKUP_DAY})
    return out


async def insights(since: datetime | None) -> dict:
    """Rollarning g'alaba foizi (💞 va ⚪⚫ o'yinlarida tomonlar boshqa - kirmaydi), o'yin boshlangan soatlar, 30 kunlik
    har kungi o'yinchilar. Toshkent vaqti; /testgame o'yinlari sanalmaydi."""
    real = GameRow.id.not_in(select(GamePlayer.game_id).where(GamePlayer.user_id >= FAKE_BASE))
    days = [today() - timedelta(days=i) for i in range(29, -1, -1)]
    async with Session() as s:
        roles = (await s.execute(select(GamePlayer.role, func.count(), func.sum(case((GamePlayer.won.is_(True), 1), else_=0)))
                                 .join(GameRow, GameRow.id == GamePlayer.game_id)
                                 .where(real, *_games(since), GameRow.winner.not_in(("couple", "oq", "qora"))).group_by(GamePlayer.role))).all()
        starts = list(await s.scalars(select(GameRow.started_at).where(real, *_games(since))))
        # har kuni nechta odam: bazaning o'zi sanaydi (o'n minglab qatorni Python o'qisa, bot shu payt to'xtab turadi)
        one = lambda d: func.count(func.distinct(case((and_(*_since(GameRow.started_at, d), GameRow.started_at < _utc(d + timedelta(days=1))), GamePlayer.user_id))))
        played = (await s.execute(select(*map(one, days)).join(GameRow, GameRow.id == GamePlayer.game_id).where(real, *_games(days[0])))).one()
    hours = [0] * 24
    for at in starts:
        hours[db._aware(at).astimezone(TZ).hour] += 1
    return {"roles": [{"code": r, "games": n, "wins": int(w), "pct": round(100 * int(w) / n)} for r, n, w in roles],
            "hours": hours, "games": len(starts), "active": [{"date": f"{d:%d.%m}", "n": n} for d, n in zip(days, played)]}


# ---------- to'lovlar: karta buyurtmalari (so'm) va Telegram Stars ----------
CARD, STARS = ("pro_card", "diamonds_card"), ("stars", "diamonds_stars")  # Payment.method: haqiqiy pul (qolganlari - olmosga Pro, sovg'a)
STATUSES = {"wait": ("paid",), "approved": ("approved",), "rejected": ("rejected",), "unpaid": ("new", "cancelled", "expired"),
            "all": ("paid", "approved", "rejected")}


async def order_rows(s, orders: list[CardOrder]) -> list[dict]:
    """dup - shu chek (rasm) yuborilgan boshqa buyurtma."""
    names = await people(s, {x for o in orders for x in (o.payer, o.target, o.admin_id)})
    same: dict[str, list[int]] = {}
    for oid, uid in (await s.execute(select(CardOrder.id, CardOrder.check_uid).where(
            CardOrder.check_uid.in_({o.check_uid for o in orders if o.check_uid})).order_by(CardOrder.id))).all():
        same.setdefault(uid, []).append(oid)
    return [{"id": o.id, "kind": "card", "at": db._aware(o.created_at).isoformat(), "payer": who(o.payer, names), "target": who(o.target, names),
             "diamonds": o.diamonds, "pro_tier": o.pro_tier, "amount": o.amount, "status": o.status, "reason": o.reason,
             "admin": who(o.admin_id, names), "has_check": bool(o.check_file),
             "dup": next((i for i in same.get(o.check_uid, ()) if i != o.id), None)} for o in orders]


async def payments(kind: str, user: int | None, page: int, size: int = 20) -> tuple[list[dict], int]:
    """kind: STATUSES kaliti yoki "stars". Kutayotganlar - eng ko'p kutgani birinchi, qolganlari - yangisi birinchi."""
    parts = []
    if kind != "stars":
        q = select(literal("card").label("kind"), CardOrder.id.label("id"), CardOrder.created_at.label("at")).where(CardOrder.status.in_(STATUSES[kind]))
        parts.append(q.where((CardOrder.payer == user) | (CardOrder.target == user)) if user else q)
    if kind in ("all", "stars"):
        q = select(literal("stars").label("kind"), Payment.id.label("id"), Payment.created_at.label("at")).where(Payment.method.in_(STARS))
        parts.append(q.where(Payment.user_id == user) if user else q)
    u = union_all(*parts).subquery()
    async with Session() as s:
        total = await s.scalar(select(func.count()).select_from(u))
        keys = (await s.execute(select(u.c.kind, u.c.id).order_by(*((u.c.at, u.c.id) if kind == "wait" else (u.c.at.desc(), u.c.id.desc())))
                                .offset(page * size).limit(size))).all()
        cards = await order_rows(s, list(await s.scalars(select(CardOrder).where(CardOrder.id.in_([i for k, i in keys if k == "card"])))))
        stars = list(await s.scalars(select(Payment).where(Payment.id.in_([i for k, i in keys if k == "stars"]))))
        names = await people(s, {p.user_id for p in stars})
    rows = {("card", r["id"]): r for r in cards}
    for p in stars:  # diamonds_stars: days = olmos soni
        gems = p.method == "diamonds_stars"
        rows["stars", p.id] = {"id": p.id, "kind": "stars", "at": db._aware(p.created_at).isoformat(), "payer": who(p.user_id, names),
                               "diamonds": p.days if gems else None, "pro_days": None if gems else p.days, "amount": p.amount}
    return [rows[k, i] for k, i in keys], int(total or 0)


async def payment(oid: int) -> dict | None:
    """Bitta karta buyurtmasi: to'lovchi avval necha marta to'lagan va navbatdagi kutayotgan chek."""
    async with Session() as s:
        o = await s.get(CardOrder, oid)
        if not o:
            return None
        before = await s.scalar(select(func.count()).select_from(Payment).where(Payment.user_id == o.payer, Payment.method.in_(CARD + STARS),
                                                                                func.coalesce(Payment.charge_id, "") != f"card:{oid}"))
        nxt = await s.scalar(select(CardOrder.id).where(CardOrder.status == "paid", CardOrder.id != oid).order_by(CardOrder.created_at, CardOrder.id).limit(1))
        return {"item": {**(await order_rows(s, [o]))[0], "paid_before": int(before or 0)}, "next": nxt}


async def income() -> dict:
    """Haqiqiy tushum: karta - so'm, Stars - alohida (qo'shilmaydi). Kun va oylar Toshkent bo'yicha."""
    t = today()
    month = t.replace(day=1)
    since = {"today": t, "week": t - timedelta(days=6), "month": month, "total": None}
    zero = lambda: {"som": 0, "stars": 0}
    out = {cur: dict.fromkeys((*since, "last_month"), 0) for cur in zero()}
    days = {(t - timedelta(days=i)).strftime("%d.%m"): zero() for i in range(29, -1, -1)}
    first, last, months = t - timedelta(days=29), (month - timedelta(days=1)).strftime("%Y-%m"), {}
    async with Session() as s:  # ponytail: hamma to'lov xotirada sanaladi; yuz minglab bo'lsa - GROUP BY kerak
        rows = (await s.execute(select(Payment.method, Payment.amount, Payment.created_at).where(Payment.method.in_(CARD + STARS)))).all()
    for method, amount, at in rows:
        cur, at = "som" if method in CARD else "stars", db._aware(at).astimezone(TZ)
        for k, frm in since.items():
            if not frm or at >= frm:
                out[cur][k] += amount
        key = at.strftime("%Y-%m")
        out[cur]["last_month"] += amount if key == last else 0
        months.setdefault(key, zero())[cur] += amount
        if at >= first:
            days[at.strftime("%d.%m")][cur] += amount
    months.setdefault(t.strftime("%Y-%m"), zero())
    return {**out, "days": [{"date": d, **v} for d, v in days.items()], "months": [{"month": m, **months[m]} for m in sorted(months)[-12:]]}


# ---------- bitta qidiruv: odam, guruh, to'lov raqami (TOP-123) ----------
async def search(q: str, payments: bool) -> dict:
    """payments - qidirayotgan adminda cheklarga ruxsat bormi."""
    q = q.strip()[:64]
    out: dict = {"users": [], "groups": [], "payments": []}
    if not q:
        return out
    async with Session() as s:
        out["users"] = list(await s.scalars(
            select(User).where(db._search(q, (User.full_name, User.username), User.telegram_id))
            .order_by(User.games.desc(), User.telegram_id).limit(5)))
        out["groups"] = [{"chat_id": g.chat_id, "title": g.title} for g in await s.scalars(
            select(Group).where(db._search(q, (Group.title, Group.username), Group.chat_id, signed=True))
            .order_by(Group.bot_ok.desc(), Group.created_at).limit(5))]
        m = re.fullmatch(r"(?:top-?|#)?(\d{1,9})", q, re.I)
        if payments and m and (o := await s.get(CardOrder, int(m[1]))):
            out["payments"] = await order_rows(s, [o])
    return out


# ---------- shubhali o'tkazmalar: bitta odamga ko'p hisobdan kelgan pul ----------
WEAK_GAMES, MIN_SENDERS, SHOW_SENDERS = 3, 3, 12


async def suspicious(days: int, page: int, size: int = 20) -> tuple[list[dict], int]:
    """Kamida MIN_SENDERS xil odamdan pul/olmos olganlar; ko'p «deyarli o'ynamagan» (WEAK_GAMES dan kam) yuborganlari birinchi.
    invited - yuborganlardan nechtasini oluvchining o'zi taklif qilgan (ikkinchi hisob belgisi)."""
    t = Transfer
    got = lambda cur: func.sum(case((t.currency == cur, t.amount), else_=0))
    per = (select(t.dst.label("dst"), t.src.label("src"), got("dollars").label("usd"), got("diamonds").label("gem"))
           .where(t.created_at >= db.now() - timedelta(days=days)).group_by(t.dst, t.src)).subquery()
    weak = func.sum(case((func.coalesce(User.games, 0) < WEAK_GAMES, 1), else_=0))
    async with Session() as s:
        rows = (await s.execute(
            select(per.c.dst, func.count().label("n"), weak.label("weak"), func.sum(case((User.referred_by == per.c.dst, 1), else_=0)).label("invited"),
                   func.sum(per.c.usd).label("usd"), func.sum(per.c.gem).label("gem"))
            .outerjoin(User, User.telegram_id == per.c.src).group_by(per.c.dst).having(func.count() >= MIN_SENDERS)
            .order_by(weak.desc(), func.count().desc(), per.c.dst))).all()
        total, rows = len(rows), rows[page * size:(page + 1) * size]
        names, src = await people(s, [r.dst for r in rows]), {}
        for r in (await s.execute(select(per, User.full_name, User.games).outerjoin(User, User.telegram_id == per.c.src)
                                  .where(per.c.dst.in_([r.dst for r in rows])).order_by(per.c.usd.desc(), per.c.gem.desc(), per.c.src))).all():
            src.setdefault(r.dst, []).append({"id": r.src, "name": r.full_name or str(r.src), "games": r.games or 0,
                                              "dollars": int(r.usd), "diamonds": int(r.gem)})
    return [{**who(r.dst, names), "senders": r.n, "weak": int(r.weak), "invited": int(r.invited), "dollars": int(r.usd),
             "diamonds": int(r.gem), "from": src[r.dst][:SHOW_SENDERS]} for r in rows], total
