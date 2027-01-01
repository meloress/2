"""Panel uchun faqat o'qiydigan so'rovlar: umumiy qidiruv, shubhali o'tkazmalar.
Pul va holatni o'zgartiradigan hamma narsa db.py da qoladi."""
import re
from datetime import timedelta

from sqlalchemy import case, func, select

from . import db
from .db import CardOrder, Group, Session, Transfer, User


async def people(s, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return dict((await s.execute(select(User.telegram_id, User.full_name).where(User.telegram_id.in_(ids)))).all())


def who(uid: int | None, names: dict[int, str]) -> dict | None:
    return {"id": uid, "name": names.get(uid) or str(uid)} if uid else None


# ---------- to'lovlar ----------
def order_row(o: CardOrder, names: dict[int, str]) -> dict:
    return {"id": o.id, "kind": "card", "at": db._aware(o.created_at).isoformat(), "payer": who(o.payer, names), "target": who(o.target, names),
            "diamonds": o.diamonds, "pro_tier": o.pro_tier, "amount": o.amount, "status": o.status, "reason": o.reason}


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
            out["payments"] = [order_row(o, await people(s, (o.payer, o.target)))]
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
