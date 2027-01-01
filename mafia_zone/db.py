"""PostgreSQL (lokalda SQLite) modellari va so'rovlar. Balans o'zgarishlari atomar UPDATE bilan."""
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import (JSON, BigInteger, Boolean, DateTime, Index, Integer, String, Text, case, delete, func,
                        select, text, update)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from . import config, emoji, pro

Json = JSON().with_variant(JSONB(), "postgresql")
engine = create_async_engine(config.DATABASE_URL, pool_pre_ping=True,  # SQLite: qulf bo'lsa 30 s kutadi
                             connect_args={"timeout": 30} if config.DATABASE_URL.startswith("sqlite") else {})
Session = async_sessionmaker(engine, expire_on_commit=False)


def now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(t: datetime | None) -> datetime | None:
    """SQLite vaqt zonasisiz qaytaradi: UTC deb hisoblaymiz."""
    return t.replace(tzinfo=timezone.utc) if t is not None and t.tzinfo is None else t


SEEN_EVERY = timedelta(minutes=5)  # last_seen shundan tez-tez yozilmaydi


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    telegram_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    full_name: Mapped[str] = mapped_column(String(128), default="")
    username: Mapped[str | None] = mapped_column(String(64))
    dollars: Mapped[int] = mapped_column(Integer, default=0)
    diamonds: Mapped[int] = mapped_column(Integer, default=0)
    games: Mapped[int] = mapped_column(Integer, default=0)
    wins: Mapped[int] = mapped_column(Integer, default=0)
    last_bonus_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    banned: Mapped[bool] = mapped_column(Boolean, default=False)
    ban_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # vaqtinchalik ban shu vaqtda ochiladi; None - butunlay
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # migratsiya: _migrate()
    leave_date: Mapped[str | None] = mapped_column(String(10))  # o'yindan chiqishlar: kun (Toshkent)
    leave_count: Mapped[int] = mapped_column(Integer, default=0)  # ... va shu kundagi soni
    referred_by: Mapped[int | None] = mapped_column(BigInteger)  # kim taklif qilgan
    ref_paid: Mapped[bool] = mapped_column(Boolean, default=False)  # taklif bonusi to'langanmi
    pro_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # PRO tugash vaqti
    nickname: Mapped[str | None] = mapped_column(String(32))  # PRO laqabi
    pro_reminded: Mapped[bool] = mapped_column(Boolean, default=False)  # tugash eslatmasi yuborilganmi
    pro_tier: Mapped[int | None] = mapped_column(Integer)  # 1..3; None - eski (darajasiz) PRO
    title: Mapped[str | None] = mapped_column(String(64))  # guruh egasi toifasi: "Shahar Mafia Owner"
    gender: Mapped[str | None] = mapped_column(String(1))  # 💞 paralar o'yinida bir marta tanlangan: "m" / "f"


class Inventory(Base):
    __tablename__ = "inventory"
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    item: Mapped[str] = mapped_column(String(16), primary_key=True)
    qty: Mapped[int] = mapped_column(Integer, default=0)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class Group(Base):
    __tablename__ = "groups"
    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    title: Mapped[str] = mapped_column(String(256), default="")
    username: Mapped[str] = mapped_column(String(64), default="")  # ochiq guruh: t.me/<username> (bosh menyudagi top)
    invite: Mapped[str] = mapped_column(String(128), default="")  # yopiq guruh uchun bot yaratgan taklif havolasi
    bot_ok: Mapped[bool] = mapped_column(Boolean, default=True)  # bot shu guruhda adminmi (yo'q - TOP/reklamada chiqmaydi)
    settings: Mapped[dict] = mapped_column(Json, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class GameRow(Base):
    __tablename__ = "games"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, index=True)
    status: Mapped[str] = mapped_column(String(16), default="running")  # running / finished / aborted
    state: Mapped[dict] = mapped_column(Json)
    winner: Mapped[str | None] = mapped_column(String(16))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (Index("one_running_game", "chat_id", unique=True,
                            postgresql_where=text("status = 'running'"), sqlite_where=text("status = 'running'")),)


class GamePlayer(Base):
    __tablename__ = "game_players"
    game_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, index=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, index=True)
    role: Mapped[str] = mapped_column(String(16))
    team: Mapped[str] = mapped_column(String(16))
    alive: Mapped[bool] = mapped_column(Boolean)
    won: Mapped[bool] = mapped_column(Boolean)


class Giveaway(Base):
    __tablename__ = "giveaways"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    sender_id: Mapped[int] = mapped_column(BigInteger)
    per: Mapped[int] = mapped_column(Integer)  # bir kishiga
    parts: Mapped[int] = mapped_column(Integer)  # jami ulush
    left: Mapped[int] = mapped_column(Integer)  # qolgan ulush
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    msg_id: Mapped[int | None] = mapped_column(BigInteger)  # guruhdagi xabar (muddati tugaganda tahrir/pin)
    currency: Mapped[str] = mapped_column(String(16), default="dollars")  # dollars (/send) | diamonds (/give)


class Payment(Base):
    """PRO xaridlari: stars / diamonds / admin. charge_id - Telegram to'lov ID (takror hisoblanmasin)."""
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, index=True)
    method: Mapped[str] = mapped_column(String(16))
    days: Mapped[int] = mapped_column(Integer)
    amount: Mapped[int] = mapped_column(Integer, default=0)
    charge_id: Mapped[str | None] = mapped_column(String(128), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Gift(Base):
    """🎁 Yangi yil qutisi: har odamga bitta. new -> sent (xabar yetdi) / failed (bloklagan) -> opened."""
    __tablename__ = "gifts"
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    status: Mapped[str] = mapped_column(String(8), default="new")
    prize: Mapped[str | None] = mapped_column(String(16))
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GiftTicket(Base):
    """Baraban: xabar yetib borganlar soniga qarab config.GIFT_PRIZES foizida. user_id - kim oldi."""
    __tablename__ = "gift_tickets"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    prize: Mapped[str] = mapped_column(String(16))
    user_id: Mapped[int | None] = mapped_column(BigInteger, index=True)


class CrocWord(Base):
    """🐊 Krokodil so'zlari. Bot ishga tushganda croc_words.txt dagi yangilari qo'shiladi; panelda o'chirilgani
    active=False bo'lib qoladi (fayldan qayta tiklanmaydi)."""
    __tablename__ = "croc_words"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    text: Mapped[str] = mapped_column(String(48), unique=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CrocRound(Base):
    """🐊 Krokodil raundi: active -> guessed (topildi) / expired (vaqt tugadi) / cancelled (boshlovchi so'zni aytdi) /
    stopped (/stop). Reytinglar shu jadvaldan sanaladi."""
    __tablename__ = "croc_rounds"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, index=True)
    host_id: Mapped[int] = mapped_column(BigInteger, index=True)
    winner_id: Mapped[int | None] = mapped_column(BigInteger, index=True)
    word: Mapped[str] = mapped_column(String(48))
    status: Mapped[str] = mapped_column(String(10), default="active", index=True)
    changes: Mapped[int] = mapped_column(Integer, default=0)  # «Yangi so'z» necha marta bosildi
    msg_id: Mapped[int | None] = mapped_column(BigInteger)  # raund xabari (tugmalari bilan)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


class LobbyRow(Base):
    """Ochiq ro'yxatlar: bot qayta ishga tushsa, qadalgan eski ro'yxat xabarini tozalash uchun."""
    __tablename__ = "lobbies"
    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    msg_id: Mapped[int] = mapped_column(BigInteger)


class Claim(Base):
    __tablename__ = "giveaway_takes"  # yangi nom: eski jadvalda n ustuni yo'q
    giveaway_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    n: Mapped[int] = mapped_column(Integer, default=0)  # olish tartibi


async def transfer(src: int, dst: int, amount: int, currency: str = "dollars") -> bool:
    """src -> dst (currency: dollars | diamonds). Balans yetmasa hech narsa o'zgarmaydi."""
    if src == dst or amount <= 0 or currency not in ("dollars", "diamonds"):
        return False
    col = getattr(User, currency)
    try:
        async with Session.begin() as s:
            r = await s.execute(update(User).where(User.telegram_id == src, col >= amount,
                                                   User.banned.is_(False)).values({col: col - amount}))
            if r.rowcount != 1:
                return False
            r = await s.execute(update(User).where(User.telegram_id == dst).values({col: col + amount}))
            if r.rowcount != 1:
                raise _Rollback  # qabul qiluvchi yo'q: yechilgan pul qaytadi
            s.add(Transfer(src=src, dst=dst, amount=amount, currency=currency))  # jurnal: shu tranzaksiyada
    except _Rollback:
        return False
    return True


class ModWarn(Base):
    """🛡 Ogohlantirishlar (.warn va avtomatik reklama): WARN_DAYS kundan eskisi hisoblanmaydi."""
    __tablename__ = "mod_warns"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, index=True)
    user_id: Mapped[int] = mapped_column(BigInteger, index=True)
    reason: Mapped[str] = mapped_column(String(128), default="")
    admin_id: Mapped[int | None] = mapped_column(BigInteger)  # None - avtomatik
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class GroupMember(Base):
    """Guruhga qo'shilgan vaqt (.info): Telegram buni bermaydi - bot yangi a'zo kirganda o'zi yozadi."""
    __tablename__ = "group_members"
    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Donation(Base):
    """/donate: guruhga berilgan olmoslar jurnali - TOP guruhlar balli va homiylar ro'yxati shundan."""
    __tablename__ = "donations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, index=True)
    user_id: Mapped[int] = mapped_column(BigInteger, index=True)
    gems: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Transfer(Base):
    """To'g'ridan-to'g'ri o'tkazmalar jurnali (reply /send, /give, profildan yuborish) - panelda ko'rish uchun."""
    __tablename__ = "transfers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    src: Mapped[int] = mapped_column(BigInteger, index=True)
    dst: Mapped[int] = mapped_column(BigInteger, index=True)
    amount: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


async def user_transfers(uid: int, limit: int = 30, offset: int = 0) -> list[dict]:
    """Kim kimga qachon qancha: o'tkazmalar (kind "send") va tarqatmadan olishlar ("giveaway"), yangisi birinchi."""
    limit += offset  # ikki manbadan shu sahifagacha olinadi, birlashtirilgach kesiladi
    async with Session() as s:
        sent = (await s.execute(select(Transfer.src, Transfer.dst, Transfer.amount, Transfer.currency, Transfer.created_at)
                                .where((Transfer.src == uid) | (Transfer.dst == uid))
                                .order_by(Transfer.id.desc()).limit(limit))).all()
        took = (await s.execute(select(Giveaway.sender_id, Claim.user_id, Giveaway.per, Giveaway.currency,
                                       Giveaway.created_at)
                                .join(Giveaway, Giveaway.id == Claim.giveaway_id)
                                .where((Giveaway.sender_id == uid) | (Claim.user_id == uid))
                                .order_by(Giveaway.id.desc(), Claim.n.desc()).limit(limit))).all()
        rows = [(r, "send") for r in sent] + [(r, "giveaway") for r in took]
        ids = {x for (a, b, *_), _ in rows for x in (a, b)}
        names = dict((await s.execute(select(User.telegram_id, User.full_name).where(User.telegram_id.in_(ids)))).all()) if ids else {}
    rows.sort(key=lambda x: _aware(x[0][4]), reverse=True)  # sort barqaror: bir xil vaqtda - avvalgi tartib
    who = lambda u: {"id": u, "name": names.get(u) or str(u)}
    return [{"at": _aware(at).isoformat(), "kind": kind, "src": who(a), "dst": who(b), "amount": n, "currency": cur or "dollars"}
            for (a, b, n, cur, at), kind in rows[offset:limit]]


async def count_transfers(uid: int) -> int:
    async with Session() as s:
        sent = await s.scalar(select(func.count()).select_from(Transfer).where((Transfer.src == uid) | (Transfer.dst == uid)))
        took = await s.scalar(select(func.count()).select_from(Claim).join(Giveaway, Giveaway.id == Claim.giveaway_id)
                              .where((Giveaway.sender_id == uid) | (Claim.user_id == uid)))
    return int(sent or 0) + int(took or 0)


class _Rollback(Exception):
    pass


async def create_giveaway(chat_id: int, sender: int, per: int, parts: int,
                          currency: str = "dollars") -> int | None:
    col = getattr(User, currency)
    async with Session.begin() as s:
        r = await s.execute(update(User).where(User.telegram_id == sender, col >= per * parts,
                                               User.banned.is_(False))
                            .values({col: col - per * parts}))
        if r.rowcount != 1:
            return None
        g = Giveaway(chat_id=chat_id, sender_id=sender, per=per, parts=parts, left=parts, currency=currency)
        s.add(g)
        await s.flush()
        return g.id


async def get_giveaway(gid: int) -> Giveaway | None:
    async with Session() as s:
        return await s.get(Giveaway, gid)


class Couple(Base):
    """Har juftlik ikki qator (a->b, b->a). PK: bir odamning faqat bitta parasi bo'ladi."""
    __tablename__ = "couples"
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    partner_id: Mapped[int] = mapped_column(BigInteger, index=True)


async def partner(uid: int) -> int | None:
    async with Session() as s:
        c = await s.get(Couple, uid)
        return c.partner_id if c else None


async def make_couple(a: int, b: int) -> bool:
    """Ikkalasi ham bo'sh bo'lsa juftlaydi. Bir vaqtda bosilsa ham PK ikkinchi parani yo'l qo'ymaydi."""
    from sqlalchemy.exc import IntegrityError
    if a == b:
        return False
    try:
        async with Session.begin() as s:
            s.add_all([Couple(user_id=a, partner_id=b), Couple(user_id=b, partner_id=a)])
    except IntegrityError:
        return False
    return True


async def set_couple_lock(pair: list[int] | None) -> None:
    """Hazil qulfini qo'yish (panel, bosh admin) yoki None - olib tashlash (qator o'chadi).
    Qo'yilganda ikkalasi shu zahoti majburan para qilinadi (eski paralari uziladi) - bitta tranzaksiyada."""
    async with Session.begin() as s:
        if pair:
            a, b = pair
            await s.execute(delete(Couple).where(Couple.user_id.in_([a, b]) | Couple.partner_id.in_([a, b])))
            s.add_all([Couple(user_id=a, partner_id=b), Couple(user_id=b, partner_id=a)])
        row = await s.get(Setting, "couple_lock")
        if pair is None:
            if row:
                await s.delete(row)
        elif row:
            row.value = {"v": list(pair)}
        else:
            s.add(Setting(key="couple_lock", value={"v": list(pair)}))


async def couple_lock() -> set[int]:
    """Hazil qulfi (settings "couple_lock" = {"v": [uid1, uid2]}, ikkalasi rozi): bu juft /uncouple qila olmaydi.
    Id'lar faqat bazada (repoda emas); qatorni o'chirsa - qulf yo'q."""
    async with Session() as s:
        row = await s.get(Setting, "couple_lock")
    try:
        return {int(x) for x in row.value["v"]} if row else set()
    except (KeyError, TypeError, ValueError):
        return set()


async def break_couple(uid: int) -> int | None:
    """Parani bekor qiladi, sobiq parani qaytaradi."""
    async with Session.begin() as s:
        c = await s.get(Couple, uid)
        if not c:
            return None
        await s.execute(delete(Couple).where(Couple.user_id.in_([uid, c.partner_id])))
        return c.partner_id


async def user_by_username(username: str) -> User | None:
    async with Session() as s:
        return (await s.scalars(select(User).where(func.lower(User.username) == username.lower().lstrip("@"))
                                .limit(1))).first()


async def set_giveaway_msg(gid: int, msg_id: int) -> None:
    async with Session.begin() as s:
        await s.execute(update(Giveaway).where(Giveaway.id == gid).values(msg_id=msg_id))


async def open_giveaways() -> list[Giveaway]:
    async with Session() as s:
        return list((await s.scalars(select(Giveaway).where(Giveaway.left > 0))).all())


async def close_giveaway(gid: int) -> tuple[Giveaway | None, int]:
    """Muddati tugagan tarqatmani yopadi: olinmagan ulushlar yo'qoladi (egasiga qaytmaydi, egasining talabi
    2026-12-10). (giveaway, yo'qolgan summa).
    Atomar: shu payt kimdir olsa ham ulush ikki marta hisoblanmaydi."""
    async with Session.begin() as s:
        g = await s.get(Giveaway, gid)
        if not g or g.left <= 0:
            return g, 0
        left = g.left
        r = await s.execute(update(Giveaway).where(Giveaway.id == gid, Giveaway.left == left).values(left=0))
        if r.rowcount != 1:  # shu orada kimdir oldi - keyingi chaqiruvda qayta urinamiz
            return g, -1
        g.left = 0
        return g, left * g.per


# ---------- PRO ----------
async def _extend(s, uid: int, days: int, tier: int) -> datetime | None:
    """Pro muddatini uzaytiradi (tugagan bo'lsa - hozirdan). Boshqa darajaga o'tsa, qolgan kunlar narx bo'yicha
    qayta hisoblanadi (Pro 1 ning 7 kuni = Pro 3 ning ~2 kuni). Toifa (cheksiz) tegilmaydi. Keshni yangilaydi."""
    u = await s.get(User, uid, with_for_update=True)
    if not u:
        return None
    t = now()
    left = max(timedelta(0), (_aware(u.pro_until) or t) - t)
    if u.title and left:  # guruh egasi: allaqachon cheksiz Pro 3
        return _aware(u.pro_until)
    old = u.pro_tier or 3  # eski PRO - Pro 3 narxida
    if left and old != tier:
        left = left * pro.PACKS[old][0] / pro.PACKS[tier][0]
    u.pro_until = t + left + timedelta(days=days)
    u.pro_tier, u.title, u.pro_reminded = tier, None, False
    pro.set_user(uid, u.pro_until, u.nickname, tier)
    return u.pro_until


async def add_pro(uid: int, days: int, method: str, amount: int, charge_id: str | None = None,
                  tier: int = 3) -> datetime | None:
    """To'lov yozib, Pro beradi. Shu charge_id avval hisoblangan bo'lsa (takror xabar) - None."""
    from sqlalchemy.exc import IntegrityError
    try:
        async with Session.begin() as s:
            s.add(Payment(user_id=uid, method=method, days=days, amount=amount, charge_id=charge_id))
            await s.flush()
            return await _extend(s, uid, days, tier)
    except IntegrityError:
        return None


async def buy_pro_diamonds(uid: int, tier: int) -> datetime | None:
    """Olmos bilan Pro (pro.DAYS kun): atomar yechish. Yetmasa yoki daraja yo'q bo'lsa - None, hech narsa o'zgarmaydi."""
    if tier not in pro.PACKS:
        return None
    cost = pro.PACKS[tier][0]
    async with Session.begin() as s:
        r = await s.execute(update(User).where(User.telegram_id == uid, User.diamonds >= cost)
                            .values(diamonds=User.diamonds - cost))
        if r.rowcount != 1:
            return None
        s.add(Payment(user_id=uid, method="diamonds", days=pro.DAYS, amount=cost))
        return await _extend(s, uid, pro.DAYS, tier)


async def set_pro(uid: int, days: int, tier: int = 3) -> datetime | None:
    """Panel: days > 0 - Pro berish (uzaytirish), days <= 0 - olib tashlash (toifa ham)."""
    if days > 0:
        return await add_pro(uid, days, "admin", 0, tier=tier)
    async with Session.begin() as s:
        await s.execute(update(User).where(User.telegram_id == uid).values(pro_until=None, title=None))
    pro.set_user(uid, None, None)
    return None


async def grant_title(uid: int, title: str) -> datetime:
    """Guruh egasi toifasi: cheksiz Pro 3 va "Shahar Mafia Owner" yozuvi."""
    async with Session.begin() as s:
        await s.execute(update(User).where(User.telegram_id == uid)
                        .values(pro_until=pro.FOREVER, pro_tier=3, title=title, pro_reminded=False))
        nick = await s.scalar(select(User.nickname).where(User.telegram_id == uid))
    pro.set_user(uid, pro.FOREVER, nick, 3, title)
    return pro.FOREVER


async def owner_groups() -> list[tuple[int, str]]:
    """Toifa uchun faol guruhlar: kamida TITLE_GAMES ta tugagan o'yin, oxirgisi TITLE_DAYS kun ichida."""
    n, last = func.count(GameRow.id), func.max(GameRow.finished_at)
    async with Session() as s:
        rows = (await s.execute(select(Group.chat_id, Group.title).join(GameRow, GameRow.chat_id == Group.chat_id)
                                .where(GameRow.status == "finished").group_by(Group.chat_id, Group.title)
                                .having(n >= config.TITLE_GAMES)
                                .having(last >= now() - timedelta(days=config.TITLE_DAYS)))).all()
    return [(c, t or "?") for c, t in rows]


async def set_nickname(uid: int, nick: str | None) -> None:
    async with Session.begin() as s:
        await s.execute(update(User).where(User.telegram_id == uid).values(nickname=nick))
    if uid in pro.CACHE:
        until_, _, lv, title = pro.CACHE[uid]
        pro.set_user(uid, until_, nick, lv, title)


async def load_pro() -> None:
    async with Session() as s:
        rows = (await s.execute(select(User.telegram_id, User.pro_until, User.nickname, User.pro_tier, User.title)
                                .where(User.pro_until > now()))).all()
    pro.load([(uid, _aware(t), nick, lv, title) for uid, t, nick, lv, title in rows])


async def pro_expiring(hours: int = 24) -> list[int]:
    """Shuncha soat ichida tugaydigan va hali eslatilmagan PRO'lar; ularni eslatilgan deb belgilaydi."""
    t = now()
    async with Session.begin() as s:
        ids = list((await s.scalars(select(User.telegram_id).where(
            User.pro_until > t, User.pro_until <= t + timedelta(hours=hours), User.pro_reminded.is_(False)))).all())
        if ids:
            await s.execute(update(User).where(User.telegram_id.in_(ids)).values(pro_reminded=True))
    return ids


async def save_lobby(chat_id: int, msg_id: int) -> None:
    async with Session.begin() as s:
        await s.merge(LobbyRow(chat_id=chat_id, msg_id=msg_id))


async def drop_lobby(chat_id: int) -> None:
    async with Session.begin() as s:
        await s.execute(delete(LobbyRow).where(LobbyRow.chat_id == chat_id))


async def lobbies() -> list[LobbyRow]:
    async with Session() as s:
        return list((await s.scalars(select(LobbyRow))).all())


async def move_chat(old: int, new: int) -> None:
    """Guruh supergroup'ga aylandi (Telegram yangi chat ID beradi): guruhning hamma narsasi - sozlamalari, o'yinlari
    (TOP ball), donatlari, ogohlantirishlari, a'zolik sanalari, konkurslari - yangi ID ga o'tadi. Yangi ID uchun
    oraliqda yaratilgan bo'sh yozuvlar o'chiriladi (eskisi asosiy)."""
    async with Session.begin() as s:
        if await s.get(Group, old):
            await s.execute(delete(Group).where(Group.chat_id == new))
            await s.execute(update(Group).where(Group.chat_id == old).values(chat_id=new))
        await s.execute(delete(GroupMember).where(GroupMember.chat_id == new))
        for t in (GameRow, GamePlayer, Giveaway, ModWarn, GroupMember, Donation, CrocRound):
            await s.execute(update(t).where(t.chat_id == old).values(chat_id=new))
        await s.execute(delete(LobbyRow).where(LobbyRow.chat_id == old))


async def giveaway_takers(gid: int) -> list[tuple[int, str]]:
    """[(uid, ism)] olish tartibida."""
    async with Session() as s:
        rows = await s.execute(select(Claim.user_id, User.full_name)
                               .join(User, User.telegram_id == Claim.user_id)
                               .where(Claim.giveaway_id == gid).order_by(Claim.n))
        return [(uid, name or "?") for uid, name in rows]


def _afk_kicked(game: dict, uid: int) -> bool:
    """Saqlangan o'yin holatidan: uid AFK uchun chiqarilganmi. "afk" belgisi 2027-01-01 dan yoziladi, undan oldin
    tugagan o'yinda - ketma-ket o'tkazib yuborgan tunlaridan bilinadi."""
    p = next((p for p in game.get("players", ()) if p["uid"] == uid), {})
    return p.get("afk", not p.get("alive", True) and 0 < game.get("afk_limit", 0) <= p.get("idle", 0))


async def week_games(gid: int, uid: int) -> int:
    """gid tarqatmasi tashlangan guruhda uid ning oxirgi CLAIM_DAYS kunda tugagan o'yinlari soni; AFK uchun
    chiqarilgani sanalmaydi.
    ponytail: AFK belgisi games.state dan o'qiladi (haftasiga bir necha o'n o'yin); og'irlashsa - game_players ga ustun."""
    chat = select(Giveaway.chat_id).where(Giveaway.id == gid).scalar_subquery()
    async with Session() as s:
        states = (await s.scalars(select(GameRow.state).join(GamePlayer, GamePlayer.game_id == GameRow.id).where(
            GamePlayer.user_id == uid, GamePlayer.chat_id == chat, GameRow.status == "finished",
            GameRow.finished_at >= now() - timedelta(days=config.CLAIM_DAYS)))).all()
    return sum(not _afk_kicked(st.get("game", {}), uid) for st in states)


async def claim(gid: int, uid: int) -> Giveaway | None:
    """Ulush olish. Muvaffaqiyatli bo'lsa yangilangan Giveaway, aks holda None (tugagan/olgan/o'ziniki)."""
    from sqlalchemy.exc import IntegrityError
    try:
        async with Session.begin() as s:
            g = await s.get(Giveaway, gid)
            if not g or g.sender_id == uid:
                return None
            s.add(Claim(giveaway_id=gid, user_id=uid))
            await s.flush()  # PK: bir odam ikki marta ololmaydi
            # atomar: bir vaqtda bosilsa ham ulushdan ortiq berilmaydi
            r = await s.execute(update(Giveaway).where(Giveaway.id == gid, Giveaway.left > 0)
                                .values(left=Giveaway.left - 1))
            if r.rowcount != 1:
                raise _Rollback
            col = getattr(User, g.currency or "dollars")
            await s.execute(update(User).where(User.telegram_id == uid).values({col: col + g.per}))
            await s.refresh(g)
            await s.execute(update(Claim).where(Claim.giveaway_id == gid, Claim.user_id == uid)
                            .values(n=g.parts - g.left))
            return g
    except (IntegrityError, _Rollback):
        return None


# Mavjud jadvalga qo'shilgan ustunlar: create_all ularni qo'sha olmaydi.
# ponytail: qo'lda ADD COLUMN; murakkab o'zgarishlar boshlanganda Alembic'ga o'tiladi
COLUMNS = [("users", "last_seen", "TIMESTAMP WITH TIME ZONE"), ("users", "leave_date", "VARCHAR(10)"),
           ("users", "leave_count", "INTEGER NOT NULL DEFAULT 0"), ("users", "referred_by", "BIGINT"),
           ("users", "ref_paid", "BOOLEAN NOT NULL DEFAULT FALSE"), ("giveaways", "msg_id", "BIGINT"),
           ("users", "pro_until", "TIMESTAMP WITH TIME ZONE"), ("users", "nickname", "VARCHAR(32)"),
           ("users", "pro_reminded", "BOOLEAN NOT NULL DEFAULT FALSE"),
           ("giveaways", "currency", "VARCHAR(16) NOT NULL DEFAULT 'dollars'"),
           ("groups", "username", "VARCHAR(64) NOT NULL DEFAULT ''"),
           ("users", "pro_tier", "INTEGER"), ("users", "title", "VARCHAR(64)"),
           ("card_orders", "msg_id", "BIGINT"), ("card_orders", "pro_tier", "INTEGER"), ("users", "gender", "VARCHAR(1)"), ("groups", "invite", "VARCHAR(128) NOT NULL DEFAULT ''"),
           ("groups", "bot_ok", "BOOLEAN NOT NULL DEFAULT TRUE"),
           ("panel_admins", "perms", "JSONB"), ("users", "ban_until", "TIMESTAMP WITH TIME ZONE"),
           ("broadcasts", "media", "VARCHAR(256)"), ("broadcasts", "send_at", "TIMESTAMP WITH TIME ZONE"),
           ("broadcasts", "recalled", "INTEGER NOT NULL DEFAULT 0")]


def _migrate(conn) -> None:
    from sqlalchemy import inspect
    insp = inspect(conn)
    for table, col, ddl in COLUMNS:
        if col not in {c["name"] for c in insp.get_columns(table)}:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}"))


async def init() -> None:
    async with engine.begin() as c:
        await c.run_sync(Base.metadata.create_all)
        await c.run_sync(_migrate)
    await load_settings()
    await load_pro()
    await load_role_emoji()


# ---------- foydalanuvchilar ----------
async def upsert_user(uid: int, full_name: str, username: str | None) -> User:
    from sqlalchemy.exc import IntegrityError
    full_name = (full_name or "")[:128]
    for _ in range(2):  # bir vaqtda ikki so'rov: ikkinchisi IntegrityError -> qayta urinish
        try:
            async with Session.begin() as s:
                u = await s.get(User, uid)
                if not u:
                    u = User(telegram_id=uid, full_name=full_name, username=username, dollars=0, diamonds=0,
                             games=0, wins=0, banned=False)
                    s.add(u)
                elif (u.full_name, u.username) != (full_name, username):
                    u.full_name, u.username = full_name, username
                t = now()
                if u.last_seen is None or _aware(u.last_seen) < t - SEEN_EVERY:  # har xabarda yozmaslik uchun
                    u.last_seen = t
                return u
        except IntegrityError:
            continue
    return await get_user(uid)


async def get_user(uid: int) -> User | None:
    async with Session() as s:
        return await s.get(User, uid)


async def set_gender(uid: int, g: str) -> None:
    async with Session.begin() as s:
        await s.execute(update(User).where(User.telegram_id == uid).values(gender=g))


async def add_balance(uid: int, dollars: int = 0, diamonds: int = 0) -> None:
    async with Session.begin() as s:
        await s.execute(update(User).where(User.telegram_id == uid)
                        .values(dollars=User.dollars + dollars, diamonds=User.diamonds + diamonds))


def _today() -> str:
    return (now() + timedelta(hours=5)).date().isoformat()  # Toshkent kuni


async def leaves_today(uid: int) -> int:
    async with Session() as s:
        row = (await s.execute(select(User.leave_date, User.leave_count).where(User.telegram_id == uid))).first()
    return row.leave_count if row and row.leave_date == _today() else 0


async def count_leave(uid: int, fine: int = 0) -> None:
    """O'yindan chiqishni sanaydi (yangi kunda 1 dan) va jarimani yechadi. Jarima balansni minusga tushiradi."""
    t = _today()
    async with Session.begin() as s:
        await s.execute(update(User).where(User.telegram_id == uid).values(
            leave_count=case((User.leave_date == t, User.leave_count + 1), else_=1),
            leave_date=t, dollars=User.dollars - fine))


async def set_referrer(uid: int, inviter: int) -> None:
    async with Session.begin() as s:
        await s.execute(update(User).where(User.telegram_id == uid, User.referred_by.is_(None))
                        .values(referred_by=inviter))


async def pay_referrals(uids: list[int]) -> list[tuple[int, str]]:
    """Taklif qilinganlar uchun taklif qilganga bonus (bir marta, atomar; o'yin talabi yo'q - /start da darhol).
    [(inviter, taklif qilingan ism)]"""
    out = []
    async with Session.begin() as s:
        rows = (await s.execute(select(User.telegram_id, User.full_name, User.referred_by).where(
            User.telegram_id.in_(uids), User.referred_by.is_not(None), User.ref_paid.is_(False)))).all()
        for uid, name, inviter in rows:
            r = await s.execute(update(User).where(User.telegram_id == uid, User.ref_paid.is_(False))
                                .values(ref_paid=True))
            if r.rowcount == 1:
                await s.execute(update(User).where(User.telegram_id == inviter)
                                .values(dollars=User.dollars + config.REF_BONUS))
                out.append((inviter, name))
    return out


async def hunt_fine(hunter: int, victim: int, amount: int) -> None:
    """Ovchi tinch aholini o'ldirdi: jarima Ovchidan o'ldirilganga, bitta tranzaksiyada.
    Jarima kabi balans minusga tushishi mumkin; bot-o'yinchilar (/testgame) bazada yo'q - ularga hech narsa."""
    async with Session.begin() as s:
        await s.execute(update(User).where(User.telegram_id == hunter).values(dollars=User.dollars - amount))
        await s.execute(update(User).where(User.telegram_id == victim).values(dollars=User.dollars + amount))


async def buy_dollars(uid: int, diamonds: int) -> bool:
    """Xarid paketi: olmos -> dollar, atomar."""
    dollars = config.DOLLAR_PACKS.get(diamonds)
    if not dollars:
        return False
    async with Session.begin() as s:
        r = await s.execute(update(User).where(User.telegram_id == uid, User.diamonds >= diamonds)
                            .values(diamonds=User.diamonds - diamonds, dollars=User.dollars + dollars))
        return r.rowcount == 1


async def add_paid_diamonds(payer: int, target: int, n: int, stars: int, charge_id: str) -> bool:
    """Stars bilan olmos (target - o'zi yoki do'sti). Payment.days = olmos soni. Takror charge_id - False.
    Qabul qiluvchi topilmasa - xato (to'lov qaytariladi)."""
    from sqlalchemy.exc import IntegrityError
    try:
        async with Session.begin() as s:
            s.add(Payment(user_id=payer, method="diamonds_stars", days=n, amount=stars, charge_id=charge_id))
            await s.flush()
            r = await s.execute(update(User).where(User.telegram_id == target).values(diamonds=User.diamonds + n))
            if r.rowcount != 1:
                raise LookupError(f"qabul qiluvchi yo'q: {target}")
    except IntegrityError:
        return False
    return True


class CardOrder(Base):
    """Karta orqali olmos buyurtmasi. Holat: new -> paid (chek yuborildi) -> approved / rejected (admin);
    new -> cancelled (foydalanuvchi) / expired. Ko'rinadigan ID: TOP-<id>."""
    __tablename__ = "card_orders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    payer: Mapped[int] = mapped_column(BigInteger, index=True)
    target: Mapped[int] = mapped_column(BigInteger)  # olmos kimga tushadi (o'zi yoki do'sti)
    diamonds: Mapped[int] = mapped_column(Integer)
    amount: Mapped[int] = mapped_column(Integer)  # so'm
    status: Mapped[str] = mapped_column(String(16), default="new")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    admin_id: Mapped[int | None] = mapped_column(BigInteger)
    check_file: Mapped[str | None] = mapped_column(String(256))  # chek (rasm/fayl) Telegram file_id
    check_uid: Mapped[str | None] = mapped_column(String(64), index=True)  # file_unique_id: bir chek ikki marta
    reason: Mapped[str | None] = mapped_column(String(16))  # rad etish sababi: n / s / c (texts.REJECT_WHY)
    msg_id: Mapped[int | None] = mapped_column(BigInteger)  # to'lov kartasi (vidjet): holati shu xabarda yangilanadi
    pro_tier: Mapped[int | None] = mapped_column(Integer)  # bor bo'lsa - olmos emas, shu darajadagi Pro (pro.DAYS kun)


async def create_card_order(payer: int, target: int, diamonds: int, pro_tier: int | None = None) -> CardOrder | None:
    """pro_tier - Pro buyurtmasi: diamonds = shu darajaning olmos narxi, summa pro.card_sum."""
    if pro_tier:
        if pro_tier not in pro.PACKS:
            return None
        diamonds, amount = pro.PACKS[pro_tier][0], pro.card_sum(pro_tier)
    else:
        amount = config.DIAMOND_SUM.get(diamonds)
    if not amount:
        return None
    async with Session.begin() as s:
        o = CardOrder(payer=payer, target=target, diamonds=diamonds, amount=amount, pro_tier=pro_tier)
        s.add(o)
        await s.flush()
        return o


async def get_card_order(oid: int) -> CardOrder | None:
    async with Session() as s:
        return await s.get(CardOrder, oid)


async def open_card_order(payer: int) -> CardOrder | None:
    """To'lovchining eng oxirgi chek kutayotgan (new) buyurtmasi - bazadan (restartdan keyin ham topiladi)."""
    async with Session() as s:
        return await s.scalar(select(CardOrder).where(CardOrder.payer == payer, CardOrder.status == "new")
                              .order_by(CardOrder.id.desc()).limit(1))


async def check_used(check_uid: str, oid: int) -> int | None:
    """Shu chek (file_unique_id) boshqa buyurtmada yuborilganmi - o'sha buyurtma id."""
    async with Session() as s:
        return await s.scalar(select(CardOrder.id).where(CardOrder.check_uid == check_uid, CardOrder.id != oid).limit(1))


async def move_card_order(oid: int, frm: str, to: str, **values) -> bool:
    """Holatni atomar o'zgartiradi (faqat frm holatidan): ikki admin bir vaqtda bossa ham bittasi o'tadi.
    values - qo'shimcha ustunlar (admin_id, check_file, reason)."""
    async with Session.begin() as s:
        r = await s.execute(update(CardOrder).where(CardOrder.id == oid, CardOrder.status == frm)
                            .values(status=to, **values))
        return r.rowcount == 1


async def set_order_msg(oid: int, msg_id: int) -> None:
    """To'lov kartasi (vidjet) xabari: chek/tasdiq/rad bo'lganda holati shu xabarda yangilanadi."""
    async with Session.begin() as s:
        await s.execute(update(CardOrder).where(CardOrder.id == oid).values(msg_id=msg_id))


async def approve_card_order(oid: int, admin: int) -> CardOrder | None:
    """paid -> approved va olmos qabul qiluvchiga - bitta tranzaksiyada. Allaqachon hal qilingan bo'lsa None."""
    async with Session.begin() as s:
        r = await s.execute(update(CardOrder).where(CardOrder.id == oid, CardOrder.status == "paid")
                            .values(status="approved", admin_id=admin))
        if r.rowcount != 1:
            return None
        o = await s.get(CardOrder, oid)
        if o.pro_tier:  # Pro buyurtmasi: olmos emas, Pro muddati
            s.add(Payment(user_id=o.payer, method="pro_card", days=pro.DAYS, amount=o.amount, charge_id=f"card:{oid}"))
            await s.flush()
            if not await _extend(s, o.target, pro.DAYS, o.pro_tier):
                raise LookupError(f"qabul qiluvchi yo'q: {o.target}")
            return o
        s.add(Payment(user_id=o.payer, method="diamonds_card", days=o.diamonds, amount=o.amount, charge_id=f"card:{oid}"))
        r = await s.execute(update(User).where(User.telegram_id == o.target).values(diamonds=User.diamonds + o.diamonds))
        if r.rowcount != 1:  # qabul qiluvchi yo'q: hammasi qaytariladi, buyurtma "paid" bo'lib qoladi
            raise LookupError(f"qabul qiluvchi yo'q: {o.target}")
        return o


async def rob_dollars(victim: int, thief: int) -> int:
    async with Session.begin() as s:
        u = await s.get(User, victim)
        amount = max(0, min(50, (u.dollars if u else 0) * 20 // 100))  # minus balansdan o'g'irlanmaydi
        if amount:
            r = await s.execute(update(User).where(User.telegram_id == victim, User.dollars >= amount)
                                .values(dollars=User.dollars - amount))
            if r.rowcount != 1:
                return 0
            await s.execute(update(User).where(User.telegram_id == thief).values(dollars=User.dollars + amount))
        return amount


async def set_banned(uid: int, banned: bool, until: datetime | None = None) -> bool:
    """until - vaqtinchalik ban tugashi (None - butunlay)."""
    async with Session.begin() as s:
        r = await s.execute(update(User).where(User.telegram_id == uid)
                            .values(banned=banned, ban_until=until if banned else None))
        return r.rowcount == 1


async def unban_expired() -> list[int]:
    """Muddati tugagan vaqtinchalik banlar ochiladi (panel.tick, har daqiqa). Kimlar ochilgani qaytadi."""
    async with Session.begin() as s:
        return list((await s.scalars(update(User).where(User.banned.is_(True), User.ban_until <= now())
                                     .values(banned=False, ban_until=None).returning(User.telegram_id))).all())


async def all_user_ids() -> list[int]:
    async with Session() as s:
        return list((await s.scalars(select(User.telegram_id).where(User.banned.is_(False)))).all())


TASHKENT = timedelta(hours=5)


# ---------- 🎁 Yangi yil qutisi ----------
# kod -> (dollar, olmos, buyumlar, Pro darajasi); "role" - tasodifiy r_<rol>
GIFT = {"d300": (300, 0, (), 0), "d600": (600, 0, (), 0), "d2027": (2027, 0, (), 0),
        "g1": (0, 1, (), 0), "g3": (0, 3, (), 0), "g5": (0, 5, (), 0),
        "prot": (0, 0, ("shield", "verbena", "doc"), 0), "maskv": (0, 0, ("mask", "votesave"), 0),
        "role": (0, 0, (), 0), "pro1": (0, 0, (), 1), "pro2": (0, 0, (), 2), "pro3": (0, 0, (), 3)}


def gift_counts(n: int, base: dict | None = None) -> dict[str, int]:
    """n ta chipta, base foizida (eng katta qoldiq usuli: jami aniq n)."""
    base = base or config.GIFT_PRIZES
    total = sum(base.values())
    raw = {k: v * n / total for k, v in base.items()}
    out = {k: int(x) for k, x in raw.items()}
    for k in sorted(raw, key=lambda k: raw[k] - out[k], reverse=True)[:n - sum(out.values())]:
        out[k] += 1
    return out


async def gift_prepare() -> list[int]:
    """GIFT_AT dan oldin kelgan (ban emas) har kimga qator; hali yuborilmaganlar ro'yxati (qayta ishga tushsa ham)."""
    async with Session.begin() as s:
        have = set((await s.scalars(select(Gift.user_id))).all())
        if not await s.scalar(select(func.count()).select_from(GiftTicket)):
            ids = (await s.scalars(select(User.telegram_id).where(
                User.banned.is_(False), User.created_at < config.GIFT_AT))).all()
            s.add_all(Gift(user_id=u, status="new") for u in ids if u not in have)
        await s.flush()
        return list((await s.scalars(select(Gift.user_id).where(Gift.status == "new"))).all())


async def gift_mark(uid: int, ok: bool) -> None:
    async with Session.begin() as s:
        await s.execute(update(Gift).where(Gift.user_id == uid, Gift.status == "new")
                        .values(status="sent" if ok else "failed"))


async def gift_tickets() -> int:
    """Hammaga yuborilgach baraban: xabar yetganlar soniga qarab (bir marta). Chiptalar soni."""
    async with Session.begin() as s:
        if n := await s.scalar(select(func.count()).select_from(GiftTicket)):
            return n
        sent = await s.scalar(select(func.count()).select_from(Gift).where(Gift.status.in_(("sent", "opened"))))
        s.add_all(GiftTicket(prize=k) for k, c in gift_counts(sent).items() for _ in range(c))
        return sent


async def gift_status(uid: int) -> tuple[str, str | None]:
    """Mini app ochilganda, qutiga tegmasdan: "ready" / "taken" (sovg'a bilan) / "none" / "wait" / "late"."""
    if now() >= config.GIFT_UNTIL:
        return "late", None
    async with Session() as s:
        g = await s.get(Gift, uid)
        if not g or g.status in ("new", "failed"):
            return "none", None
        if g.status == "opened":
            return "taken", g.prize
        return ("ready" if await s.scalar(select(func.count()).select_from(GiftTicket)) else "wait"), None


async def played_chats(uid: int, limit: int | None = 8) -> list[tuple[int, str]]:
    """Odam o'ynagan guruhlar (chat_id, nomi), oxirgi o'ynagani birinchi; bot admin bo'lmaganlari chiqmaydi."""
    async with Session() as s:
        return [tuple(r) for r in await s.execute(
            select(Group.chat_id, Group.title).join(GamePlayer, GamePlayer.chat_id == Group.chat_id)
            .where(GamePlayer.user_id == uid, Group.bot_ok.is_(True)).group_by(Group.chat_id, Group.title)
            .order_by(func.max(GamePlayer.game_id).desc()).limit(limit))]


YEAR = 2026  # "2026-yil siz bilan": sovg'a qutisidan oldingi hikoya (panel /api/gift)
YEAR_TTL = 600  # s: bir odamning hikoyasi va hammaning g'alabalari xotirada shuncha turadi
MONTHS = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentyabr", "oktyabr", "noyabr", "dekabr"]
_YEAR: dict[int, tuple[float, dict]] = {}
_YEAR_WINS: list = [0.0, []]  # (vaqt, saralangan g'alabalar soni - shu yil o'ynaganlar)


def _year_range() -> tuple[datetime, datetime]:
    return (datetime(YEAR, 1, 1, tzinfo=timezone.utc) - TASHKENT, datetime(YEAR + 1, 1, 1, tzinfo=timezone.utc) - TASHKENT)


def _year_games():
    """Shu yil (Toshkent) tugagan o'yinlar; /testgame o'yinlari (bot-o'yinchili) sanalmaydi."""
    from .runner import FAKE_BASE
    a, b = _year_range()
    fake = select(GamePlayer.game_id).where(GamePlayer.user_id >= FAKE_BASE)
    return select(GameRow.id).where(GameRow.status == "finished", GameRow.finished_at >= a, GameRow.finished_at < b,
                                    GameRow.id.not_in(fake))


def _plain_name(uid: int, full: str) -> str:
    return pro.name(uid, full).replace(emoji.USER, "")


async def year_stats(uid: int) -> dict:
    """Odamning shu yildagi raqamlari (hikoya slaydlari). O'ynamagan bo'lsa {"games": 0, ...}. Faqat o'qiydi."""
    import bisect, time
    from collections import Counter
    from .runner import FAKE_BASE
    hit = _YEAR.get(uid)
    if hit and time.monotonic() - hit[0] < YEAR_TTL:
        return hit[1]
    yg = _year_games()
    async with Session() as s:
        u = await s.get(User, uid)
        joined = ""
        if u and u.created_at:
            d = _aware(u.created_at) + TASHKENT
            joined = f"{d.day}-{MONTHS[d.month - 1]}" if d.year == YEAR else ""
        rows = (await s.execute(
            select(GamePlayer.game_id, GamePlayer.chat_id, GamePlayer.role, GamePlayer.team, GamePlayer.alive,
                   GamePlayer.won, GameRow.started_at, GameRow.finished_at, GameRow.state)
            .join(GameRow, GameRow.id == GamePlayer.game_id)
            .where(GamePlayer.user_id == uid, GamePlayer.game_id.in_(yg)))).all()
        out = {"games": len(rows), "joined": joined}
        if not rows:
            _YEAR[uid] = (time.monotonic(), out)
            return out
        ids = [r.game_id for r in rows]
        roles = Counter(r.role for r in rows)
        teams = Counter(r.team for r in rows)
        groups = Counter(r.chat_id for r in rows)
        role, role_n = min(roles.items(), key=lambda kv: (-kv[1], kv[0]))
        chat, group_n = min(groups.items(), key=lambda kv: (-kv[1], kv[0]))
        g = await s.get(Group, chat)
        days = sum(next((p.get("days", 0) for p in (r.state or {}).get("players", []) if p.get("uid") == uid), 0)
                   for r in rows)
        minutes = sum(max(0, (_aware(r.finished_at) - _aware(r.started_at)).total_seconds()) for r in rows) // 60
        mate = (await s.execute(
            select(GamePlayer.user_id, func.count(), User.full_name).join(User, User.telegram_id == GamePlayer.user_id)
            .where(GamePlayer.game_id.in_(ids), GamePlayer.user_id != uid, GamePlayer.user_id < FAKE_BASE)
            .group_by(GamePlayer.user_id, User.full_name).order_by(func.count().desc(), GamePlayer.user_id).limit(1))).first()
        c = await s.get(Couple, uid)
        pu = await s.get(User, c.partner_id) if c else None
        a, b = _year_range()
        sent = Counter()
        for cur, n in (await s.execute(select(Transfer.currency, func.sum(Transfer.amount)).where(
                Transfer.src == uid, Transfer.created_at >= a, Transfer.created_at < b).group_by(Transfer.currency))).all():
            sent[cur] += n or 0
        for cur, n in (await s.execute(select(Giveaway.currency, func.sum(Giveaway.per * (Giveaway.parts - Giveaway.left))).where(
                Giveaway.sender_id == uid, Giveaway.created_at >= a, Giveaway.created_at < b).group_by(Giveaway.currency))).all():
            sent[cur] += n or 0
        if time.monotonic() - _YEAR_WINS[0] >= YEAR_TTL:
            _YEAR_WINS[1] = sorted(w or 0 for (w,) in (await s.execute(
                select(func.sum(case((GamePlayer.won, 1), else_=0))).where(
                    GamePlayer.game_id.in_(yg), GamePlayer.user_id < FAKE_BASE).group_by(GamePlayer.user_id))).all())
            _YEAR_WINS[0] = time.monotonic()
    wins = sum(1 for r in rows if r.won)
    allw = _YEAR_WINS[1]
    pos = await place(uid)
    out.update({
        "wins": wins, "pct": round(100 * wins / len(rows)),
        "better": round(100 * bisect.bisect_left(allw, wins) / len(allw)) if allw else 0,
        "minutes": int(minutes), "role": role, "role_n": role_n, "roles": len(roles),
        "teams": {k: teams.get(k, 0) for k in ("mafia", "town", "neutral")},
        "alive": sum(1 for r in rows if r.alive), "days": days,
        "group": pro.short(g.title).replace(emoji.USER, "") if g and g.title else "", "group_n": group_n,
        "mate": _plain_name(mate[0], mate[2]) if mate else "", "mate_n": mate[1] if mate else 0,
        "partner": _plain_name(pu.telegram_id, pu.full_name) if pu else "",
        "place": pos[0] if pos else 0, "all_wins": u.wins if u else 0,
        "sent_d": sent["dollars"], "sent_g": sent["diamonds"],
    })
    _YEAR[uid] = (time.monotonic(), out)
    return out


async def open_gift(uid: int) -> tuple[str, str | None, int]:
    """("ok", sovg'a, Toifa egasiga Pro o'rniga olmos) yoki ("taken"/"none"/"wait"/"late", sovg'a, 0).
    Holat o'zgarishi, chipta va sovg'a - bitta tranzaksiyada (ikki bosish bitta sovg'a)."""
    if now() >= config.GIFT_UNTIL:
        return "late", None, 0
    async with Session.begin() as s:
        g = await s.get(Gift, uid)
        if not g or g.status in ("new", "failed"):
            return "none", None, 0
        if g.status == "opened":
            return "taken", g.prize, 0
        if not await s.scalar(select(func.count()).select_from(GiftTicket)):
            return "wait", None, 0  # hali hammaga yuborilmoqda
        r = await s.execute(update(Gift).where(Gift.user_id == uid, Gift.status == "sent")
                            .values(status="opened", opened_at=now()))
        if r.rowcount != 1:
            return "taken", None, 0
        prize = None
        for _ in range(50):  # bir vaqtda ochganlar bitta chiptani tanlasa - qaytadan
            tid = await s.scalar(select(GiftTicket.id).where(GiftTicket.user_id.is_(None)).order_by(func.random()).limit(1))
            if tid is None:
                break
            if (await s.execute(update(GiftTicket).where(GiftTicket.id == tid, GiftTicket.user_id.is_(None))
                                .values(user_id=uid))).rowcount == 1:
                prize = await s.scalar(select(GiftTicket.prize).where(GiftTicket.id == tid))
                break
        prize = prize or "d300"  # baraban tugagan bo'lsa (bo'lmasligi kerak) - eng oddiy sovg'a
        if prize == "role":
            prize = f"r_{random.choice(sorted(config.ROLE_PICKS))}"
        dollars, gems, items, tier = GIFT.get(prize, (0, 0, (prize,), 0))
        swap = 0
        if tier:
            u = await s.get(User, uid)
            if u and u.title and _aware(u.pro_until) and _aware(u.pro_until) > now():  # cheksiz Pro bor - o'rniga olmos
                swap = gems = pro.PACKS[tier][0]
            else:
                s.add(Payment(user_id=uid, method="gift", days=pro.DAYS, amount=0))
                await _extend(s, uid, pro.DAYS, tier)
        if dollars or gems:
            await s.execute(update(User).where(User.telegram_id == uid)
                            .values(dollars=User.dollars + dollars, diamonds=User.diamonds + gems))
        for it in items:
            await _add_item(s, uid, it, 1)
            await s.execute(update(Inventory).where(Inventory.user_id == uid, Inventory.item == it).values(enabled=True))
        await s.execute(update(Gift).where(Gift.user_id == uid).values(prize=prize))
        return "ok", prize, swap


def month_key(t: datetime | None = None) -> str:
    """Toshkent vaqtidagi oy: "2026-10" (oylik mavsum)."""
    return f"{(t or now()) + TASHKENT:%Y-%m}"


def prev_month(key: str) -> str:
    y, m = map(int, key.split("-"))
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


def month_range(key: str) -> tuple[datetime, datetime]:
    """Mavsum chegaralari UTC da: [Toshkent oyi boshi, keyingi oy boshi)."""
    y, m = map(int, key.split("-"))
    nxt = (y + 1, 1) if m == 12 else (y, m + 1)
    start = datetime(y, m, 1, tzinfo=timezone.utc) - TASHKENT
    return start, datetime(*nxt, 1, tzinfo=timezone.utc) - TASHKENT


def _board(chat_id: int | None, month: str | None, ranked: bool = False):
    """(uid, ism, g'alabalar, o'yinlar) so'rovi, reyting tartibida. Ban qilinganlar va 0 o'yinlilar kirmaydi.
    Teng bo'lsa: kam o'yinda yutgan yuqorida, keyin uid (tartib har doim bir xil).
    ranked: tartiblash o'rniga "pos" ustuni (o'rin, SQL window) - place() uchun."""
    if chat_id is None and month is None:
        wins, games = User.wins, User.games
        q = select(User.telegram_id, User.full_name, wins.label("w"), games.label("g")).where(User.games > 0)
    else:
        wins, games = func.sum(func.cast(GamePlayer.won, Integer)), func.count()
        q = (select(User.telegram_id, User.full_name, wins.label("w"), games.label("g"))
             .join(User, User.telegram_id == GamePlayer.user_id).group_by(User.telegram_id, User.full_name))
        if chat_id is not None:
            q = q.where(GamePlayer.chat_id == chat_id)
        if month is not None:
            start, end = month_range(month)
            q = q.join(GameRow, GameRow.id == GamePlayer.game_id).where(
                GameRow.status == "finished", GameRow.finished_at >= start, GameRow.finished_at < end)
    order = (wins.desc(), games, User.telegram_id)
    q = q.where(User.banned.is_(False))
    return q.add_columns(func.row_number().over(order_by=order).label("pos")) if ranked else q.order_by(*order)


async def top(chat_id: int | None = None, limit: int = 10, month: str | None = None, offset: int = 0) -> list[tuple[int, str, int, int]]:
    """[(telegram_id, ism, g'alabalar, o'yinlar)]: umumiy, guruh (chat_id) yoki oylik mavsum (month="2026-10")."""
    async with Session() as s:
        return [tuple(r) for r in (await s.execute(_board(chat_id, month).offset(offset).limit(limit))).all()]


async def top_count(chat_id: int) -> int:
    async with Session() as s:
        return int(await s.scalar(select(func.count()).select_from(_board(chat_id, None).order_by(None).subquery())) or 0)


async def place(uid: int, month: str | None = None) -> tuple[int, int, int] | None:
    """(o'rin, g'alabalar, o'yinlar) umumiy yoki oylik reytingda; reytingda yo'q bo'lsa None.
    O'rinni baza hisoblaydi (row_number): Pythonga faqat bitta qator keladi."""
    sub = _board(None, month, ranked=True).subquery()
    async with Session() as s:
        row = (await s.execute(select(sub.c.pos, sub.c.w, sub.c.g).where(sub.c.telegram_id == uid))).first()
    return tuple(row) if row else None


class SeasonPayout(Base):
    """Oylik mavsum mukofoti to'langan oylar: PK - bir oy ikki marta to'lanmaydi (ko'p marta ishga tushsa ham)."""
    __tablename__ = "season_payouts"
    month: Mapped[str] = mapped_column(String(7), primary_key=True)
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


async def pay_season(month: str) -> list[tuple[int, int, int]]:
    """Tugagan oy top-3 iga config.SEASON_PRIZES olmos. [(uid, o'rin, olmos)]; allaqachon to'langan bo'lsa []."""
    from sqlalchemy.exc import IntegrityError
    if month >= month_key():  # mavsum hali tugamagan
        return []
    try:
        async with Session.begin() as s:
            s.add(SeasonPayout(month=month))
            await s.flush()  # PK: ikkinchi chaqiruv shu yerda IntegrityError
            rows = (await s.execute(_board(None, month).limit(len(config.SEASON_PRIZES)))).all()
            out = []
            for i, ((uid, _, wins, _), prize) in enumerate(zip(rows, config.SEASON_PRIZES), 1):
                if wins and prize:
                    await s.execute(update(User).where(User.telegram_id == uid).values(diamonds=User.diamonds + prize))
                    out.append((uid, i, prize))
            return out
    except IntegrityError:
        return []


async def stats() -> dict:
    async with Session() as s:
        one = lambda q: s.scalar(q)
        return {
            "users": await one(select(func.count()).select_from(User)),
            "groups": await one(select(func.count()).select_from(Group)),
            "games": await one(select(func.count()).select_from(GameRow)),
            "running": await one(select(func.count()).select_from(GameRow).where(GameRow.status == "running")),
        }


# ---------- buyumlar ----------
async def inventory(uid: int) -> list[Inventory]:
    async with Session() as s:
        # 0 tasi ham (profil: 0 ta himoyani ham yoqib/o'chirib qo'yish mumkin); o'yinga faqat qty > 0 olinadi
        return list((await s.scalars(select(Inventory).where(Inventory.user_id == uid, Inventory.qty >= 0))).all())


async def _add_item(s, uid: int, item: str, n: int) -> None:
    """Atomar: qty = qty + n (manfiyga tushmaydi)."""
    r = await s.execute(update(Inventory).where(Inventory.user_id == uid, Inventory.item == item,
                                                Inventory.qty + n >= 0).values(qty=Inventory.qty + n))
    if r.rowcount == 0 and n > 0 and not await s.get(Inventory, (uid, item)):
        s.add(Inventory(user_id=uid, item=item, qty=n, enabled=True))
        await s.flush()


def gem_price(item: str) -> int | None:
    """Olmosli buyum narxi: Maska, Ovoz himoyasi, "r_<rol>"."""
    if item.startswith("r_"):
        return config.ROLE_PICKS.get(item[2:])
    return config.SHOP_GEMS.get(item)


async def buy(uid: int, item: str) -> bool:
    if gems := gem_price(item):
        if config.DIAMONDS_OFF:
            return False
        col, price = User.diamonds, gems
    elif item in config.SHOP and item not in config.SHOP_OFF:
        col, price = User.dollars, pro.price(uid, config.SHOP[item])  # PRO: -25%
    else:
        return False
    async with Session.begin() as s:
        r = await s.execute(update(User).where(User.telegram_id == uid, col >= price).values({col: col - price}))
        if r.rowcount != 1:
            return False
        await _add_item(s, uid, item, 1)
        # sotib oldi - demak ishlatmoqchi: oldin OFF qilingan bo'lsa ham ON (aks holda "buyum ishlamayapti")
        await s.execute(update(Inventory).where(Inventory.user_id == uid, Inventory.item == item).values(enabled=True))
        return True


async def change_item(uid: int, item: str, n: int) -> None:
    async with Session.begin() as s:
        await _add_item(s, uid, item, n)


async def toggle_item(uid: int, item: str) -> None:
    """Yoqish/o'chirish. Hali yo'q buyum ham (0 ta): qator qty=0 bilan yaratiladi - sotib olinganda db.buy yana yoqadi."""
    from sqlalchemy.exc import IntegrityError
    try:
        async with Session.begin() as s:
            inv = await s.get(Inventory, (uid, item))
            if inv:
                inv.enabled = not inv.enabled
            else:
                s.add(Inventory(user_id=uid, item=item, qty=0, enabled=False))
    except IntegrityError:  # bir vaqtda ikki bosish
        pass


async def game_items(uids: list[int]) -> dict[int, dict[str, int]]:
    async with Session() as s:
        rows = await s.scalars(select(Inventory).where(Inventory.user_id.in_(uids), Inventory.qty > 0,
                                                       Inventory.enabled.is_(True)))
        out: dict[int, dict[str, int]] = {}
        for r in rows:
            out.setdefault(r.user_id, {})[r.item] = r.qty
        return out


async def recent_roles(uids: list[int], k: int = 3) -> dict[int, list[str]]:
    """Har o'yinchining oxirgi k ta tugagan o'yindagi roli (yangisi oldin) - rol aylanishi uchun (setup.assign)."""
    if not uids:
        return {}
    rn = func.row_number().over(partition_by=GamePlayer.user_id, order_by=GamePlayer.game_id.desc()).label("rn")
    sub = (select(GamePlayer.user_id, GamePlayer.role, GamePlayer.game_id, rn)
           .join(GameRow, GameRow.id == GamePlayer.game_id)
           .where(GamePlayer.user_id.in_(uids), GameRow.status == "finished").subquery())
    async with Session() as s:
        rows = (await s.execute(select(sub.c.user_id, sub.c.role).where(sub.c.rn <= k)
                                .order_by(sub.c.user_id, sub.c.game_id.desc()))).all()
    out: dict[int, list[str]] = {}
    for uid, role in rows:
        out.setdefault(uid, []).append(role)
    return out


# ---------- guruhlar ----------
async def group_settings(chat_id: int, title: str = "", username: str | None = None) -> dict:
    from sqlalchemy.exc import IntegrityError
    for _ in range(2):
        try:
            async with Session.begin() as s:
                g = await s.get(Group, chat_id)
                if not g:
                    g = Group(chat_id=chat_id, title=title[:256], username=(username or "")[:64], settings={})
                    s.add(g)
                else:
                    if title and g.title != title:
                        g.title = title[:256]
                    if username is not None and g.username != username[:64]:  # yopilsa "" bo'ladi
                        g.username = username[:64]
                return {**config.DEFAULT_SETTINGS, **(g.settings or {})}
        except IntegrityError:
            continue
    return dict(config.DEFAULT_SETTINGS)


GAMES_PER_POINT, GEM_POINTS = 4, 2  # TOP guruhlar: 4 ta tugagan o'yin = 1 ball, 1 💎 = 2 ball


# ---------- 🛡 moderatsiya ----------
WARN_DAYS = 30


def _warn_live(chat_id: int, uid: int):
    return (ModWarn.chat_id == chat_id, ModWarn.user_id == uid, ModWarn.created_at >= now() - timedelta(days=WARN_DAYS))


async def add_warn(chat_id: int, uid: int, reason: str, admin_id: int | None) -> int:
    """Ogohlantirish qo'shadi; hozirgi (amaldagi) soni qaytadi."""
    async with Session.begin() as s:
        s.add(ModWarn(chat_id=chat_id, user_id=uid, reason=reason[:128], admin_id=admin_id))
    return len(await warns(chat_id, uid))


async def warns(chat_id: int, uid: int) -> list[ModWarn]:
    """Amaldagi ogohlantirishlar, eskisi oldin."""
    async with Session() as s:
        return list(await s.scalars(select(ModWarn).where(*_warn_live(chat_id, uid)).order_by(ModWarn.id)))


async def pop_warn(chat_id: int, uid: int) -> int | None:
    """Oxirgi amaldagi ogohlantirishni olib tashlaydi -> qolgan soni; yo'q edi - None."""
    async with Session.begin() as s:
        last = await s.scalar(select(ModWarn).where(*_warn_live(chat_id, uid)).order_by(ModWarn.id.desc()).limit(1))
        if not last:
            return None
        await s.delete(last)
    return len(await warns(chat_id, uid))


async def clear_warns(chat_id: int, uid: int) -> None:
    async with Session.begin() as s:
        await s.execute(delete(ModWarn).where(ModWarn.chat_id == chat_id, ModWarn.user_id == uid))


async def member_joined(chat_id: int, uid: int) -> None:
    """Yangi a'zo (qayta kirsa - yangi sana)."""
    from sqlalchemy.exc import IntegrityError
    try:
        async with Session.begin() as s:
            r = await s.execute(update(GroupMember).where(GroupMember.chat_id == chat_id, GroupMember.user_id == uid)
                                .values(joined_at=now()))
            if r.rowcount == 0:
                s.add(GroupMember(chat_id=chat_id, user_id=uid))
    except IntegrityError:
        pass  # bir vaqtda ikki marta - birinchisi yozildi


async def member_info(chat_id: int, uid: int) -> dict:
    """.info uchun: qo'shilgan sana (bot yozgan) yoki birinchi ko'rilgani (shu guruhdagi birinchi o'yini), o'yin/g'alaba."""
    async with Session() as s:
        joined = await s.scalar(select(GroupMember.joined_at).where(GroupMember.chat_id == chat_id,
                                                                    GroupMember.user_id == uid))
        first, games, wins = (await s.execute(
            select(func.min(GameRow.started_at), func.count(GamePlayer.game_id),
                   func.sum(case((GamePlayer.won.is_(True), 1), else_=0)))
            .join(GameRow, GameRow.id == GamePlayer.game_id)
            .where(GamePlayer.chat_id == chat_id, GamePlayer.user_id == uid, GameRow.status == "finished"))).one()
    return {"joined": _aware(joined), "first": _aware(first), "games": int(games or 0), "wins": int(wins or 0)}


async def donate(uid: int, chat_id: int, n: int) -> bool:
    """Olmosni guruhga (TOP guruhlar balli, donations jurnali): yetmasa hech narsa o'zgarmaydi."""
    if n <= 0:
        return False
    async with Session.begin() as s:
        r = await s.execute(update(User).where(User.telegram_id == uid, User.diamonds >= n,
                                               User.banned.is_(False)).values(diamonds=User.diamonds - n))
        if r.rowcount != 1:
            return False
        s.add(Donation(chat_id=chat_id, user_id=uid, gems=n))  # shu tranzaksiyada
    return True


async def top_groups(limit: int | None = 10) -> list[dict]:
    """Guruhlar reytingi (umumiy): ball = tugagan o'yinlar // 4 + 2 * olmos. /testgame o'yinlari sanalmaydi."""
    from .runner import FAKE_BASE
    fake = select(GamePlayer.game_id).where(GamePlayer.user_id >= FAKE_BASE)
    async with Session() as s:
        games = dict((await s.execute(select(GameRow.chat_id, func.count(GameRow.id))
                                      .where(GameRow.status == "finished", GameRow.id.not_in(fake))
                                      .group_by(GameRow.chat_id))).all())
        groups = (await s.scalars(select(Group).where(Group.bot_ok.is_(True)))).all()  # botni chiqargan/adminlikdan olgan - yo'q
        gems = dict((await s.execute(select(Donation.chat_id, func.sum(Donation.gems))
                                     .group_by(Donation.chat_id))).all())
    rows = [{"chat_id": g.chat_id, "title": g.title or "?", "username": g.username, "invite": g.invite,
             "games": games.get(g.chat_id, 0), "gems": int(gems.get(g.chat_id) or 0)} for g in groups]
    for r in rows:
        r["points"] = r["games"] // GAMES_PER_POINT + GEM_POINTS * r["gems"]
    rows = [r for r in rows if r["points"] > 0]
    rows.sort(key=lambda r: (-r["points"], -r["games"], r["chat_id"]))
    for i, r in enumerate(rows, 1):
        r["place"] = i
    return rows if limit is None else rows[:limit]  # ponytail: hamma guruh xotirada saralanadi; minglab guruh bo'lsa SQL'da


async def group_invite(chat_id: int) -> str:
    """Guruhning saqlangan taklif havolasi ("" - yo'q) - reklamada o'z havolasi mustasno."""
    async with Session() as s:
        return (await s.scalar(select(Group.invite).where(Group.chat_id == chat_id))) or ""


async def set_bot_ok(chat_id: int, ok: bool) -> None:
    """Bot guruhda admin (True) yoki chiqarilgan/adminlikdan olingan (False): False - TOP guruhlarda chiqmaydi."""
    async with Session.begin() as s:
        await s.execute(update(Group).where(Group.chat_id == chat_id).values(bot_ok=ok))


async def set_invite(chat_id: int, link: str) -> None:
    async with Session.begin() as s:
        await s.execute(update(Group).where(Group.chat_id == chat_id).values(invite=link[:128]))


async def save_group_settings(chat_id: int, settings: dict) -> None:
    async with Session.begin() as s:
        g = await s.get(Group, chat_id)
        g.settings = dict(settings)
    (emoji.ROLES_OFF.discard if settings.get("role_emoji", True) else emoji.ROLES_OFF.add)(chat_id)


async def load_role_emoji() -> None:
    """Rol emojisi o'chirilgan guruhlar xotiraga (emoji.ROLES_OFF; ponytail: hamma guruh o'qiladi - bir necha yuz)."""
    async with Session() as s:
        rows = (await s.execute(select(Group.chat_id, Group.settings))).all()
    emoji.ROLES_OFF.clear()
    emoji.ROLES_OFF.update(c for c, st in rows if (st or {}).get("role_emoji") is False)


# ---------- o'yinlar ----------
async def create_game(chat_id: int, state: dict) -> int | None:
    from sqlalchemy.exc import IntegrityError
    try:
        async with Session.begin() as s:
            row = GameRow(chat_id=chat_id, state=state, status="running")
            s.add(row)
            await s.flush()
            return row.id
    except IntegrityError:
        return None


async def save_game(game_id: int, state: dict) -> None:
    async with Session.begin() as s:
        await s.execute(update(GameRow).where(GameRow.id == game_id).values(state=state))


async def running_games() -> list[GameRow]:
    async with Session() as s:
        return list((await s.scalars(select(GameRow).where(GameRow.status == "running"))).all())


async def finish_game(game_id: int, chat_id: int, status: str, winner: str | None,
                      players: list[tuple[int, str, str, bool, bool]], double: set[int] = frozenset()) -> None:
    """players: (uid, role, team, alive, won). Mukofot faqat status == 'finished' bo'lsa.
    double: 💞 ikkalasi tirik yutgan juftlar - g'alaba puli x2."""
    async with Session.begin() as s:
        await s.execute(update(GameRow).where(GameRow.id == game_id)
                        .values(status=status, winner=winner, finished_at=now()))
        if status != "finished":
            return
        for uid, role, team, alive, won in players:
            s.add(GamePlayer(game_id=game_id, user_id=uid, chat_id=chat_id, role=role, team=team,
                             alive=alive, won=won))
            await s.execute(update(User).where(User.telegram_id == uid).values(
                games=User.games + 1, wins=User.wins + int(won),
                dollars=User.dollars + config.REWARD_PLAY + (pro.win_reward(uid) * (2 if uid in double else 1) if won else 0)))


# ============ ADMIN PANEL ============
class PanelAdmin(Base):
    """Paneldagi qo'shimcha adminlar. Bosh adminlar (ADMIN_IDS) bu yerda saqlanmaydi."""
    __tablename__ = "panel_admins"
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    role: Mapped[str] = mapped_column(String(16))  # ROLES_PANEL
    perms: Mapped[list | None] = mapped_column(Json)  # faqat shu admin uchun ruxsatlar (panel.PERMS); None - roldagi standart
    added_by: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AdminLog(Base):
    __tablename__ = "admin_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    admin_id: Mapped[int] = mapped_column(BigInteger, index=True)
    action: Mapped[str] = mapped_column(String(32))
    target: Mapped[str] = mapped_column(String(64), default="")
    details: Mapped[str] = mapped_column(String(512), default="")


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[dict] = mapped_column(Json)


class Broadcast(Base):
    __tablename__ = "broadcasts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    admin_id: Mapped[int] = mapped_column(BigInteger)
    audience: Mapped[str] = mapped_column(String(16))
    text: Mapped[str] = mapped_column(Text)
    buttons: Mapped[list] = mapped_column(Json, default=list)
    photo: Mapped[bool] = mapped_column(Boolean, default=False)
    total: Mapped[int] = mapped_column(Integer, default=0)
    sent: Mapped[int] = mapped_column(Integer, default=0)
    blocked: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="running")  # broadcast.py: scheduled/running/done/cancelled/...
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    media: Mapped[str | None] = mapped_column(String(256))  # "photo:<file_id>" yoki "copy:<chat>:<xabar>" (botdagi /broadcast)
    send_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # belgilangan vaqt; None - darhol yuborilgan
    recalled: Mapped[int] = mapped_column(Integer, default=0)  # qaytarib olingan (o'chirilgan) xabarlar soni


class BroadcastMsg(Base):
    """Kimga urinib ko'rilgan: davom ettirishda ikki marta bormasin, 48 soat ichida qaytarib olish uchun.
    msg_id: > 0 - yetdi, 0 - botni bloklagan, -1 - xato. 3 kundan keyin tozalanadi (broadcast.tick)."""
    __tablename__ = "broadcast_msgs"
    bid: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    msg_id: Mapped[int] = mapped_column(BigInteger)


# ---------- sozlamalar (paneldan o'zgaradi, config'ga qo'llanadi) ----------
ECONOMY = {"reward_win": "REWARD_WIN", "reward_play": "REWARD_PLAY",
           "ref_bonus": "REF_BONUS", "diamond_rate": "DIAMOND_RATE"}


def economy() -> dict:
    return {**{k: getattr(config, attr) for k, attr in ECONOMY.items()},
            "shop": dict(config.SHOP), "shop_off": sorted(config.SHOP_OFF),
            "shop_gems": dict(config.SHOP_GEMS), "role_picks": dict(config.ROLE_PICKS)}


def _apply(key: str, value) -> None:
    if key in ECONOMY:
        setattr(config, ECONOMY[key], int(value))
    elif key == "shop":
        config.SHOP.update({k: int(v) for k, v in value.items() if k in config.SHOP})  # joyida: importlar ko'radi
    elif key in ("shop_gems", "role_picks"):  # olmosli buyumlar va rol tanlash narxlari (joyida yangilanadi)
        d = config.SHOP_GEMS if key == "shop_gems" else config.ROLE_PICKS
        d.update({k: int(v) for k, v in value.items() if k in d})
    elif key == "shop_off":
        config.SHOP_OFF.clear()
        config.SHOP_OFF.update(k for k in value if k in config.SHOP)
    elif key == "cards":  # to'lov kartalari (panel): joyida - config.CARDS ni olganlar ham ko'radi
        config.CARDS.clear()
        config.CARDS.update({k: dict(v) for k, v in value.items() if k in ("uz", "xorij") and isinstance(v, dict)})
    elif key == "bad_words":  # panelda qo'shilgan so'kinish so'zlari (repo ochiq - faqat bazada)
        config.BAD_WORDS[:] = [str(w).strip().lower() for w in value if str(w).strip()][:500]
    elif key == "test_chats":  # 🧪 sinov guruhlari: faqat bot egasi uchun tarqatmada CLAIM_DELAY yo'q (id'lar faqat bazada)
        config.TEST_CHATS.clear()
        config.TEST_CHATS.update(int(c) for c in value)
    elif key == "orders_chat":  # karta cheklari guruhi (/cheklar); None - bot egalarining shaxsiy chati
        config.ORDERS_CHAT = int(value) if value else None
    elif key == "gif_ids":  # Kun/Tun GIF'lari Telegramga bir marta yuklanadi (runner.send_gif)
        config.GIF_IDS.update({str(k): str(v) for k, v in value.items()})
    elif key == "backup_day":
        config.BACKUP_DAY = str(value)
    elif key == "nudge":  # eslatma holati; setdefault: saqlash paytida kelgan xabar sanog'i eski qiymat bilan bosilmasin
        for k, v in value.items():
            config.NUDGE.setdefault(int(k), [float(v[0]), int(v[1])])
    elif key == "name_lock":  # hazil: {"uid": "ism"} - qo'lda yoziladi, id'lar faqat bazada (repo ochiq)
        pro.FORCED.clear()
        pro.FORCED.update({int(k): str(v) for k, v in value.items()})


async def load_settings() -> None:
    async with Session() as s:
        for row in await s.scalars(select(Setting)):
            try:
                _apply(row.key, row.value["v"])
            except (KeyError, TypeError, ValueError, AttributeError):
                pass  # buzilgan qiymat: standart qoladi


async def save_settings(values: dict) -> None:
    async with Session.begin() as s:
        for key, v in values.items():
            row = await s.get(Setting, key)
            if row:
                row.value = {"v": v}
            else:
                s.add(Setting(key=key, value={"v": v}))
    for key, v in values.items():
        _apply(key, v)


# ---------- adminlar va jurnal ----------
ROLES_PANEL = ("manager", "moderator", "cashier", "viewer")


async def panel_access(uid: int) -> tuple[str, list | None] | None:
    """(rol, shaxsiy ruxsatlar yoki None - roldagi standart); admin bo'lmasa None."""
    if uid in config.ADMIN_IDS:
        return "owner", None
    async with Session() as s:
        a = await s.get(PanelAdmin, uid)
        return (a.role, a.perms) if a and a.role in ROLES_PANEL else None


async def panel_role(uid: int) -> str | None:
    a = await panel_access(uid)
    return a[0] if a else None


async def list_admins() -> list[dict]:
    async with Session() as s:
        rows = (await s.execute(select(PanelAdmin, User.full_name, User.username)
                                .outerjoin(User, User.telegram_id == PanelAdmin.user_id)
                                .order_by(PanelAdmin.created_at))).all()
        owners = {u.telegram_id: u for u in await s.scalars(
            select(User).where(User.telegram_id.in_(list(config.ADMIN_IDS))))}
    out = [{"id": uid, "name": owners[uid].full_name if uid in owners else "",
            "username": owners[uid].username if uid in owners else None, "role": "owner", "perms": None}
           for uid in sorted(config.ADMIN_IDS)]
    out += [{"id": a.user_id, "name": name or "", "username": un, "role": a.role, "perms": a.perms}
            for a, name, un in rows if a.user_id not in config.ADMIN_IDS]
    return out


async def set_admin(uid: int, role: str, by: int, perms: list | None = None) -> None:
    async with Session.begin() as s:
        a = await s.get(PanelAdmin, uid)
        if a:
            a.role, a.perms = role, perms
        else:
            s.add(PanelAdmin(user_id=uid, role=role, perms=perms, added_by=by))


async def remove_admin(uid: int) -> bool:
    async with Session.begin() as s:
        return (await s.execute(delete(PanelAdmin).where(PanelAdmin.user_id == uid))).rowcount == 1


async def log_action(admin_id: int, action: str, target="", details: str = "") -> None:
    async with Session.begin() as s:
        s.add(AdminLog(admin_id=admin_id, action=action[:32], target=str(target)[:64], details=str(details)[:512]))


async def get_log(page: int, size: int = 20, admin: int | None = None, action: str = "", target="",
                  since: datetime | None = None, until: datetime | None = None) -> tuple[list[dict], int]:
    """Yangisi birinchi. admin_id 0 - botning o'zi (masalan, ban muddati tugadi). target_name - odam yoki guruh nomi
    (e'lon va to'lov raqamlarida yo'q)."""
    w = []
    if admin is not None:
        w.append(AdminLog.admin_id == admin)
    if action:
        w.append(AdminLog.action == action)
    if target:
        w.append(AdminLog.target == str(target))
    if since:
        w.append(AdminLog.at >= since)
    if until:
        w.append(AdminLog.at < until)
    async with Session() as s:
        total = await s.scalar(select(func.count()).select_from(AdminLog).where(*w))
        rows = (await s.execute(select(AdminLog, User.full_name)
                                .outerjoin(User, User.telegram_id == AdminLog.admin_id).where(*w)
                                .order_by(AdminLog.id.desc()).offset(page * size).limit(size))).all()
        on = {r.id: int(r.target) for r, _ in rows if not r.action.startswith(("broadcast", "payment"))
              and r.target.removeprefix("-").isdigit() and len(r.target) < 19}
        names = dict((await s.execute(select(User.telegram_id, User.full_name).where(User.telegram_id.in_(on.values())))).all())
        names |= dict((await s.execute(select(Group.chat_id, Group.title).where(Group.chat_id.in_(on.values())))).all())
    return [{"id": r.id, "at": _aware(r.at).isoformat(), "admin_id": r.admin_id,
             "admin": "Bot" if not r.admin_id else name or str(r.admin_id), "action": r.action, "target": r.target,
             "target_name": names.get(on.get(r.id)) or None, "details": r.details} for r, name in rows], total


async def log_filters() -> dict:
    """Jurnal filtrlari uchun: kimlar yozgan va qanday amallar bor."""
    async with Session() as s:
        admins = (await s.execute(select(AdminLog.admin_id, User.full_name).outerjoin(User, User.telegram_id == AdminLog.admin_id)
                                  .distinct().order_by(AdminLog.admin_id))).all()
        actions = (await s.scalars(select(AdminLog.action).distinct().order_by(AdminLog.action))).all()
    return {"admins": [{"id": a, "name": n or ("Bot" if not a else str(a))} for a, n in admins], "actions": list(actions)}


# ---------- statistika ----------
async def dashboard(since: datetime | None, chart_from: datetime) -> dict:
    """since: davr boshi (None = hammasi). chart_from: grafik boshi."""
    async with Session() as s:
        async def cnt(model, *w):
            return int(await s.scalar(select(func.count()).select_from(model).where(*w)) or 0)

        users, groups = await cnt(User), await cnt(Group)
        fin = [GameRow.status == "finished"] + ([GameRow.started_at >= since] if since else [])
        res = {
            "users": users,
            "users_new": await cnt(User, User.created_at >= since) if since else users,
            "active": await cnt(User, User.last_seen >= (since or now() - timedelta(days=30))),
            "groups": groups,
            "groups_new": await cnt(Group, Group.created_at >= since) if since else groups,
            "games": await cnt(GameRow, *fin),
            "money": int(await s.scalar(select(func.coalesce(func.sum(User.dollars), 0))) or 0),
            "diamonds": int(await s.scalar(select(func.coalesce(func.sum(User.diamonds), 0))) or 0),
            "banned": await cnt(User, User.banned.is_(True)),
        }
        res["winners"] = {k or "": int(v) for k, v in (await s.execute(
            select(GameRow.winner, func.count()).where(*fin).group_by(GameRow.winner))).all()}
        dur_from = max(since or chart_from, now() - timedelta(days=30))
        dur = (await s.execute(select(GameRow.started_at, GameRow.finished_at).where(
            GameRow.status == "finished", GameRow.finished_at.is_not(None), GameRow.started_at >= dur_from)
            .limit(5000))).all()
        secs = [(_aware(b) - _aware(a)).total_seconds() for a, b in dur]
        res["avg_minutes"] = round(sum(secs) / len(secs) / 60) if secs else 0
        res["chart_games"] = [_aware(t) for t in await s.scalars(
            select(GameRow.started_at).where(GameRow.status == "finished", GameRow.started_at >= chart_from))]
        res["chart_users"] = [_aware(t) for t in await s.scalars(
            select(User.created_at).where(User.created_at >= chart_from))]
    return res


# ---------- foydalanuvchilar ----------
def _search(q: str, cols, id_col, signed: bool = False):
    """Matn qidiruvi (LIKE belgilari ekranlanadi) yoki aniq ID."""
    q = q.strip()
    esc = q.lstrip("@").lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    cond = None
    for c in cols:
        part = func.lower(func.coalesce(c, "")).like(f"%{esc}%", escape="\\")
        cond = part if cond is None else cond | part
    digits = q.lstrip("-") if signed else q
    if digits.isdigit() and len(digits) < 19:
        cond = (id_col == int(q)) | cond
    return cond


async def users_page(q: str, filt: str, page: int, size: int = 20) -> tuple[list[User], int]:
    w = [_search(q, (User.full_name, User.username), User.telegram_id)] if q.strip() else []
    if filt == "active":
        w.append(User.last_seen >= now() - timedelta(days=7))
    elif filt == "banned":
        w.append(User.banned.is_(True))
    order = {"rich": User.dollars.desc(), "games": User.games.desc()}.get(filt, User.created_at.desc())
    async with Session() as s:
        total = int(await s.scalar(select(func.count()).select_from(User).where(*w)) or 0)
        rows = list((await s.scalars(select(User).where(*w).order_by(order, User.telegram_id)
                                     .offset(page * size).limit(size))).all())
    return rows, total


async def user_games(uid: int, page: int, size: int = 20) -> tuple[list[dict], int]:
    async with Session() as s:
        total = int(await s.scalar(select(func.count()).select_from(GamePlayer).where(GamePlayer.user_id == uid)) or 0)
        rows = (await s.execute(select(GamePlayer, GameRow.finished_at, Group.title)
                                .join(GameRow, GameRow.id == GamePlayer.game_id)
                                .outerjoin(Group, Group.chat_id == GamePlayer.chat_id)
                                .where(GamePlayer.user_id == uid).order_by(GamePlayer.game_id.desc())
                                .offset(page * size).limit(size))).all()
    return [{"game_id": p.game_id, "chat_id": p.chat_id, "group": title or str(p.chat_id), "role": p.role,
             "won": p.won, "alive": p.alive, "at": _aware(at).isoformat() if at else None} for p, at, title in rows], total


async def change_balance(uid: int, currency: str, delta: int) -> int | None:
    """Atomar. Balans manfiyga tushadigan ayirish rad etiladi; qo'shish qarzdorga ham ishlaydi. Yangi qiymat yoki None."""
    col = {"dollars": User.dollars, "diamonds": User.diamonds}[currency]
    enough = [col + delta >= 0] if delta < 0 else []
    async with Session.begin() as s:
        r = await s.execute(update(User).where(User.telegram_id == uid, *enough).values({currency: col + delta}))
        if r.rowcount != 1:
            return None
        return int(await s.scalar(select(col).where(User.telegram_id == uid)))


async def item_qty(uid: int, item: str, delta: int) -> int:
    async with Session.begin() as s:
        await _add_item(s, uid, item, delta)
        return int(await s.scalar(select(Inventory.qty).where(Inventory.user_id == uid, Inventory.item == item))
                   or 0)


# ---------- guruhlar ----------
async def groups_page(q: str, sort: str, page: int, size: int = 20) -> tuple[list[dict], int]:
    week = now() - timedelta(days=7)
    wk = func.sum(case((GameRow.started_at >= week, 1), else_=0))
    stats_q = (select(GameRow.chat_id, func.count().label("total"), wk.label("week"))
               .where(GameRow.status == "finished").group_by(GameRow.chat_id).subquery())
    w = [_search(q, (Group.title,), Group.chat_id, signed=True)] if q.strip() else []
    total_c, week_c = func.coalesce(stats_q.c.total, 0), func.coalesce(stats_q.c.week, 0)
    order = {"total": total_c.desc(), "new": Group.created_at.desc()}.get(sort, week_c.desc())
    async with Session() as s:
        total = int(await s.scalar(select(func.count()).select_from(Group).where(*w)) or 0)
        rows = (await s.execute(select(Group, total_c, week_c).outerjoin(stats_q, stats_q.c.chat_id == Group.chat_id)
                                .where(*w).order_by(order, Group.chat_id).offset(page * size).limit(size))).all()
    return [{"chat_id": g.chat_id, "title": g.title, "total": int(t or 0), "week": int(wv or 0),
             "created_at": _aware(g.created_at).isoformat(),
             "settings": {**config.DEFAULT_SETTINGS, **(g.settings or {})}} for g, t, wv in rows], total


async def group_page(chat_id: int) -> dict | None:
    """Paneldagi bitta guruh sahifasi: o'yinlar soni, g'alabalar ulushi, donatlar (o'yinchilar: top, o'yinlar: group_games)."""
    from .runner import FAKE_BASE
    async with Session() as s:
        g = await s.get(Group, chat_id)
        if not g:
            return None
        fin = (GameRow.chat_id == chat_id, GameRow.status == "finished")
        rows = (await s.execute(select(GameRow.id, GameRow.winner, GameRow.started_at, GameRow.finished_at)
                                .where(*fin).order_by(GameRow.id.desc()))).all()
        players = await s.scalar(select(func.count(func.distinct(GamePlayer.user_id)))
                                 .where(GamePlayer.chat_id == chat_id, GamePlayer.user_id < FAKE_BASE))
        gems = await s.scalar(select(func.sum(Donation.gems)).where(Donation.chat_id == chat_id))
        donors = (await s.execute(select(Donation.user_id, User.full_name, func.sum(Donation.gems).label("g"),
                                         func.max(Donation.created_at))
                                  .outerjoin(User, User.telegram_id == Donation.user_id)
                                  .where(Donation.chat_id == chat_id).group_by(Donation.user_id, User.full_name)
                                  .order_by(func.sum(Donation.gems).desc(), Donation.user_id).limit(10))).all()
    winners: dict[str, int] = {}
    for r in rows:
        winners[r.winner or ""] = winners.get(r.winner or "", 0) + 1
    long = [m for r in rows if (m := _minutes(r)) is not None]
    week, month = now() - timedelta(days=7), now() - timedelta(days=30)
    return {"chat_id": chat_id, "title": g.title, "username": g.username, "invite": g.invite,
            "created_at": _aware(g.created_at).isoformat(),
            "settings": {**config.DEFAULT_SETTINGS, **(g.settings or {})},
            "total": len(rows), "week": sum(_aware(r.started_at) >= week for r in rows),
            "month": sum(_aware(r.started_at) >= month for r in rows), "winners": winners, "players": int(players or 0),
            "avg_minutes": round(sum(long) / len(long)) if long else 0, "gems": int(gems or 0),
            "donors": [{"id": u, "name": n or str(u), "gems": int(x), "at": _aware(at).isoformat()} for u, n, x, at in donors]}


def _minutes(r) -> int | None:
    return round((_aware(r.finished_at) - _aware(r.started_at)).total_seconds() / 60) if r.finished_at else None


async def group_games(chat_id: int, page: int, size: int = 20) -> tuple[list[dict], int]:
    w = (GameRow.chat_id == chat_id, GameRow.status == "finished")
    async with Session() as s:
        total = int(await s.scalar(select(func.count()).select_from(GameRow).where(*w)) or 0)
        rows = (await s.execute(select(GameRow.id, GameRow.winner, GameRow.started_at, GameRow.finished_at).where(*w)
                                .order_by(GameRow.id.desc()).offset(page * size).limit(size))).all()
        sizes = dict((await s.execute(select(GamePlayer.game_id, func.count()).where(GamePlayer.game_id.in_([r.id for r in rows]))
                                      .group_by(GamePlayer.game_id))).all())
    return [{"id": r.id, "winner": r.winner, "at": _aware(r.started_at).isoformat(), "minutes": _minutes(r),
             "players": sizes.get(r.id, 0)} for r in rows], total


async def group_ids() -> list[int]:
    async with Session() as s:
        return list((await s.scalars(select(Group.chat_id))).all())


async def idle_groups(since: datetime) -> list[int]:
    """since dan beri o'yin ketmagan (boshlanmagan, tugamagan, hozir ham yo'q) va bot admin bo'lgan guruhlar."""
    busy = select(GameRow.chat_id).where((GameRow.status == "running") | (GameRow.started_at >= since)
                                         | (GameRow.finished_at >= since))
    async with Session() as s:
        return list((await s.scalars(select(Group.chat_id).where(Group.bot_ok.is_(True),
                                                                 Group.chat_id.not_in(busy)))).all())


async def active_user_ids(days: int = 7) -> list[int]:
    async with Session() as s:
        return list((await s.scalars(select(User.telegram_id).where(
            User.banned.is_(False), User.last_seen >= now() - timedelta(days=days)))).all())


async def count_active(days: int = 7) -> int:
    async with Session() as s:
        return int(await s.scalar(select(func.count()).select_from(User).where(
            User.banned.is_(False), User.last_seen >= now() - timedelta(days=days))) or 0)


async def count_users() -> int:
    async with Session() as s:
        return int(await s.scalar(select(func.count()).select_from(User).where(User.banned.is_(False))) or 0)


async def group_exists(chat_id: int) -> bool:
    async with Session() as s:
        return await s.get(Group, chat_id) is not None


# ---------- e'lonlar ----------
async def create_broadcast(admin_id: int, audience: str, text_: str, buttons: list, photo: bool, total: int) -> int:
    async with Session.begin() as s:
        b = Broadcast(admin_id=admin_id, audience=audience, text=text_, buttons=buttons, photo=photo, total=total)
        s.add(b)
        await s.flush()
        return b.id


async def update_broadcast(bid: int, **values) -> None:
    async with Session.begin() as s:
        await s.execute(update(Broadcast).where(Broadcast.id == bid).values(**values))


async def broadcasts(limit: int = 20) -> list[Broadcast]:
    async with Session() as s:
        return list((await s.scalars(select(Broadcast).order_by(Broadcast.id.desc()).limit(limit))).all())


async def interrupt_broadcasts() -> None:
    """Bot qayta ishga tushganda yarim qolgan e'lonlar."""
    async with Session.begin() as s:
        await s.execute(update(Broadcast).where(Broadcast.status == "running")
                        .values(status="interrupted", finished_at=now()))


# ---------- 🐊 Krokodil ----------
def croc_since(period: str, t: datetime | None = None) -> datetime | None:
    """Davr boshi (Toshkent vaqti): d - bugun, w - shu hafta (dushanbadan), m - shu oy; boshqasi - None (hamma vaqt)."""
    if period not in ("d", "w", "m"):
        return None
    day = ((t or now()) + TASHKENT).replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "w":
        day -= timedelta(days=day.weekday())
    elif period == "m":
        day = day.replace(day=1)
    return day - TASHKENT


async def croc_seed(words: list[str]) -> int:
    """Fayldagi so'zlardan bazada yo'qlari qo'shiladi (panelda o'chirilgani - active=False - qayta yoqilmaydi)."""
    async with Session.begin() as s:
        have = set((await s.scalars(select(CrocWord.text))).all())
        new = [w for w in dict.fromkeys(words) if w not in have]
        s.add_all(CrocWord(text=w) for w in new)
        return len(new)


async def croc_words() -> list[str]:
    async with Session() as s:
        return sorted((await s.scalars(select(CrocWord.text).where(CrocWord.active.is_(True)))).all())


async def croc_set_words(words: list[str]) -> tuple[int, int]:
    """Panel: faol ro'yxat butunlay almashadi. (qo'shilgan yoki qayta yoqilgan, o'chirilgan) soni."""
    want, on, off = set(words), 0, 0
    async with Session.begin() as s:
        rows = {w.text: w for w in (await s.scalars(select(CrocWord))).all()}
        for t, w in rows.items():
            if w.active and t not in want:
                w.active, off = False, off + 1
            elif not w.active and t in want:
                w.active, on = True, on + 1
        for t in sorted(want - rows.keys()):
            s.add(CrocWord(text=t))
            on += 1
    return on, off


async def croc_start(chat: int, host: int, word: str) -> int:
    async with Session.begin() as s:
        r = CrocRound(chat_id=chat, host_id=host, word=word)
        s.add(r)
        await s.flush()
        return r.id


async def croc_set(rid: int, **values) -> None:
    async with Session.begin() as s:
        await s.execute(update(CrocRound).where(CrocRound.id == rid).values(**values))


async def croc_finish(rid: int, status: str, winner: int | None = None) -> bool:
    """Raund tugadi (faqat active bo'lsa - atomar: ikki marta tugamaydi). True - shu chaqiruv tugatdi."""
    async with Session.begin() as s:
        r = await s.execute(update(CrocRound).where(CrocRound.id == rid, CrocRound.status == "active")
                            .values(status=status, winner_id=winner, ended_at=now()))
        return r.rowcount == 1


async def croc_active() -> list[CrocRound]:
    async with Session() as s:
        return list((await s.scalars(select(CrocRound).where(CrocRound.status == "active"))).all())


async def croc_recent(chat: int, n: int) -> list[str]:
    """Guruhning oxirgi n ta raund so'zi (eskisidan yangisiga)."""
    async with Session() as s:
        rows = (await s.scalars(select(CrocRound.word).where(CrocRound.chat_id == chat)
                                .order_by(CrocRound.id.desc()).limit(n))).all()
    return list(reversed(rows))


async def croc_board(kind: str, chat: int | None = None, since: datetime | None = None,
                     limit: int = 25) -> list[tuple[int, str, int]]:
    """[(uid, ism, soni)]: kind "g" - topganlar, "h" - so'zi topilgan boshlovchilar. Ban qilinganlar chiqmaydi."""
    col = CrocRound.winner_id if kind == "g" else CrocRound.host_id
    q = (select(col, User.full_name, func.count()).join(User, User.telegram_id == col)
         .where(CrocRound.status == "guessed", User.banned.is_(False)))
    if chat is not None:
        q = q.where(CrocRound.chat_id == chat)
    if since is not None:
        q = q.where(CrocRound.ended_at >= since)
    q = q.group_by(col, User.full_name).order_by(func.count().desc(), col).limit(limit)
    async with Session() as s:
        return [(u, n or "", c) for u, n, c in (await s.execute(q)).all()]


async def croc_chat_board(since: datetime | None = None, limit: int = 25) -> list[tuple[int, str, str, int]]:
    """[(chat, nomi, username, raundlar)]: tugagan raundlar soni bo'yicha; bot admin bo'lmagan guruh chiqmaydi."""
    q = (select(CrocRound.chat_id, Group.title, Group.username, func.count())
         .join(Group, Group.chat_id == CrocRound.chat_id)
         .where(CrocRound.status.notin_(("active", "idle")), Group.bot_ok.is_(True)))
    if since is not None:
        q = q.where(CrocRound.ended_at >= since)
    q = q.group_by(CrocRound.chat_id, Group.title, Group.username).order_by(func.count().desc(), CrocRound.chat_id)
    async with Session() as s:
        return [(c, t or "", u or "", n) for c, t, u, n in (await s.execute(q.limit(limit))).all()]


async def croc_stats(uid: int, chat: int) -> dict:
    """/mystats: {"chat": (boshlovchi bo'lgan, tushuntirgan, topgan), "all": (...), "place": guruhdagi o'rni yoki 0}."""
    ended = CrocRound.status != "active"
    cols = (func.sum(case((CrocRound.host_id == uid, 1), else_=0)),
            func.sum(case(((CrocRound.host_id == uid) & (CrocRound.status == "guessed"), 1), else_=0)),
            func.sum(case((CrocRound.winner_id == uid, 1), else_=0)))
    mine = ended & ((CrocRound.host_id == uid) | (CrocRound.winner_id == uid))
    async with Session() as s:
        here = (await s.execute(select(*cols).where(mine, CrocRound.chat_id == chat))).one()
        every = (await s.execute(select(*cols).where(mine))).one()
        here = tuple(int(x or 0) for x in here)
        place = 0
        if here[2]:
            sub = (select(CrocRound.winner_id, func.count().label("n"))
                   .where(CrocRound.chat_id == chat, CrocRound.status == "guessed")
                   .group_by(CrocRound.winner_id).subquery())
            place = 1 + (await s.scalar(select(func.count()).select_from(sub).where(sub.c.n > here[2])) or 0)
    return {"chat": here, "all": tuple(int(x or 0) for x in every), "place": place}


async def croc_mode_chats() -> set[int]:
    """Krokodil tanlangan guruhlar (settings game_mode = "croc"; ponytail: hamma guruh o'qiladi - bir necha yuz)."""
    async with Session() as s:
        rows = (await s.execute(select(Group.chat_id, Group.settings))).all()
    return {c for c, st in rows if (st or {}).get("game_mode") == "croc"}
