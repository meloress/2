"""E'lonlar: matnni tekshirish, yuborish, vaqtini belgilash, uzilganini davom ettirish, hammadan qaytarib olish.
Panel (panel.py) va botdagi /broadcast (handlers.cmd_broadcast) shu yerdan foydalanadi.

Har bir urinish broadcast_msgs da qator bo'lib qoladi (yuborishdan oldin yoziladi): bot qayta ishga tushsa ham hech kimga
ikki marta bormaydi."""
import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone
from html import unescape
from html.parser import HTMLParser

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramMigrateToChat, TelegramNotFound, TelegramRetryAfter
from aiogram.types import BufferedInputFile, InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb
from sqlalchemy import delete, func, select, update

from . import db, runner
from .db import Broadcast, BroadcastMsg, Group, Session, User

log = logging.getLogger(__name__)
AUDIENCES = {"users": "hamma foydalanuvchilar", "active": "7 kunda faol bo'lganlar", "groups": "hamma guruhlar"}
FRESH = timedelta(hours=48)  # Telegram: bundan eski xabar o'chmaydi; uzilgan e'lon ham shu muddatda davom ettiriladi
LATE = timedelta(hours=1)  # bot o'chiq turib shundan ko'p kechiksa - yuborilmaydi (yangilik eskirgan bo'lishi mumkin)
AHEAD = timedelta(days=30)
KEEP = timedelta(days=3)  # broadcast_msgs qatorlari shuncha turadi
RUNNING: dict = {"id": None, "cancel": False, "job": "", "task": None}  # bir vaqtda bitta ish: "send" yoki "recall"


class Refused(Exception):
    """Foydalanuvchiga ko'rsatiladigan sabab."""


# ---------- matn ----------
ALLOWED_TAGS = {"b", "strong", "i", "em", "u", "ins", "s", "strike", "del", "a", "code", "pre", "blockquote",
                "tg-spoiler"}
URL_RE = re.compile(r"^(https?://|tg://)[^\s<>\"']{1,500}$", re.I)


class _Check(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.length, self.error = [], 0, ""

    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED_TAGS:
            self.error = self.error or f"<{tag}> tegi ruxsat etilmagan"
        a = dict(attrs)
        if tag == "a" and not URL_RE.match(a.get("href") or ""):
            self.error = self.error or "Havola http://, https:// yoki tg:// bilan boshlansin"
        self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.error = self.error or f"<{tag}/> ruxsat etilmagan"

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            self.error = self.error or f"</{tag}> yopilishi noto'g'ri"

    def handle_data(self, data):
        self.length += len(data)


_TAG = "|".join(sorted(ALLOWED_TAGS, key=len, reverse=True))


def normalize_html(text: str) -> str:
    """Teg yoki HTML-entity bo'lmagan & va < ni ekranlaydi (Telegram ularni rad etadi)."""
    text = re.sub(r"&(?!(#\d+|#x[0-9a-fA-F]+|[a-zA-Z]+);)", "&amp;", text)
    return re.sub(rf"<(?!/?({_TAG})(\s[^<>]*)?>)", "&lt;", text)


def check_html(text: str) -> tuple[str, int]:
    """(xato, ko'rinadigan matn uzunligi). Telegram HTML qoidalari."""
    p = _Check()
    try:
        p.feed(text)
        p.close()
    except Exception:
        return "Matnni tekshirib bo'lmadi", 0
    if not p.error and p.stack:
        p.error = f"<{p.stack[-1]}> yopilmagan"
    return p.error, p.length


def plain(text: str) -> str:
    return " ".join(unescape(re.sub(r"</?[a-z][^<>]*>", "", text or "")).split())


def validate(text: str, photo: bool, buttons) -> tuple[str, list[dict]]:
    """Yuborishga tayyor (matn, tugmalar) yoki Refused."""
    text = (text or "").strip()
    if len(text) > 12000:
        raise Refused("Matn juda uzun")
    if not text and not photo:
        raise Refused("Matn yozing yoki rasm qo'shing")
    text = normalize_html(text)
    err, length = check_html(text)
    if err:
        raise Refused(err)
    limit = 1024 if photo else 4096
    if length > limit:
        raise Refused(f"Matn {limit} belgidan oshmasin" + (" (rasm izohi)" if photo else ""))
    if not isinstance(buttons, list) or not all(isinstance(b, dict) for b in buttons):
        raise Refused("Tugmalar noto'g'ri")
    if len(buttons) > 6:
        raise Refused("Ko'pi bilan 6 ta tugma")
    out = []
    for b in buttons:
        t, u = (str(b.get(k) or "").strip() for k in ("text", "url"))
        if not 1 <= len(t) <= 64:
            raise Refused("Tugma matni: 1 dan 64 belgigacha")
        if not URL_RE.match(u):
            raise Refused(f"«{t}» havolasi https:// yoki tg:// bilan boshlansin")
        out.append({"text": t, "url": u})
    return text, out


def when(value: str) -> datetime | None:
    """Belgilangan vaqt: "2027-01-31T18:00", Toshkent bo'yicha. Bo'sh - darhol."""
    if not value:
        return None
    try:
        t = datetime.strptime(value, "%Y-%m-%dT%H:%M").replace(tzinfo=db.TZ)
    except ValueError:
        raise Refused("Vaqt noto'g'ri")
    if t <= db.now():
        raise Refused("Bu vaqt o'tib ketgan")
    if t > db.now() + AHEAD:
        raise Refused(f"Vaqt ko'pi bilan {AHEAD.days} kun oldinga belgilanadi")
    return t.astimezone(timezone.utc)  # SQLite vaqt mintaqasini saqlamaydi: bazaga doim UTC


# ---------- baza ----------
async def get(bid: int) -> Broadcast | None:
    async with Session() as s:
        return await s.get(Broadcast, bid)


async def _move(bid: int, frm: tuple, to: str, **values) -> bool:
    """Holatni atomar o'zgartiradi: bir vaqtda ikki marta bosilsa ham bittasi o'tadi."""
    async with Session.begin() as s:
        return (await s.execute(update(Broadcast).where(Broadcast.id == bid, Broadcast.status.in_(frm))
                                .values(status=to, **values))).rowcount == 1


async def _sync(bid: int, **values) -> None:
    """Hisob doim qatorlardan: davom ettirilganda ham to'g'ri chiqadi."""
    n = lambda cond: select(func.count()).where(BroadcastMsg.bid == bid, cond).scalar_subquery()
    async with Session.begin() as s:
        await s.execute(update(Broadcast).where(Broadcast.id == bid).values(
            sent=n(BroadcastMsg.msg_id > 0), blocked=n(BroadcastMsg.msg_id == 0), failed=n(BroadcastMsg.msg_id < 0), **values))


async def history(page: int, size: int = 20) -> tuple[list[Broadcast], int]:
    async with Session() as s:
        return (list(await s.scalars(select(Broadcast).order_by(Broadcast.id.desc()).offset(page * size).limit(size))),
                int(await s.scalar(select(func.count()).select_from(Broadcast)) or 0))


async def view(items: list[Broadcast]) -> list[dict]:
    """Panel uchun qatorlar: admin va bitta oluvchi ismi bilan."""
    one = {b.id: int(b.audience) for b in items if b.audience not in AUDIENCES}
    async with Session() as s:
        names = dict((await s.execute(select(User.telegram_id, User.full_name).where(
            User.telegram_id.in_({b.admin_id for b in items} | set(one.values()))))).all())
        names |= dict((await s.execute(select(Group.chat_id, Group.title).where(Group.chat_id.in_(set(one.values()))))).all())
    who = lambda i: {"id": i, "name": names.get(i) or str(i)}
    iso = lambda t: db._aware(t).isoformat() if t else None
    return [{"id": b.id, "audience": b.audience, "to": who(one[b.id]) if b.id in one else None, "admin": who(b.admin_id), "text": b.text,
             "photo": b.photo, "buttons": b.buttons or [], "total": b.total, "sent": b.sent, "blocked": b.blocked, "failed": b.failed,
             "recalled": b.recalled or 0, "status": b.status, "created_at": iso(b.created_at), "finished_at": iso(b.finished_at),
             "send_at": iso(b.send_at), "can_resume": can_resume(b), "can_recall": can_recall(b)} for b in items]


async def audience_ids(audience: str) -> list[int]:
    if audience not in AUDIENCES:
        return [int(audience)]
    ids = await (db.group_ids() if audience == "groups" else db.active_user_ids(7) if audience == "active" else db.all_user_ids())
    return [i for i in ids if i < runner.FAKE_BASE]


# ---------- yuborish ----------
def _kb(buttons: list | None) -> Kb | None:
    return Kb(inline_keyboard=[[Btn(text=b["text"], url=b["url"])] for b in buttons]) if buttons else None


async def _try(fn, *a, **kw):
    """Telegram javobi yoki nega bo'lmagani: 0 - bloklagan, -1 - rad etdi, None - javob kelmadi (internet, Telegram band)."""
    for _ in range(3):
        await runner.pace()
        try:
            return await fn(*a, **kw)
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
        except TelegramForbiddenError:
            return 0
        except (TelegramBadRequest, TelegramNotFound, TelegramMigrateToChat) as e:
            log.info("e'lon %s: %s", a[0], e)
            return -1
        except Exception:
            log.exception("e'lon %s", a[0])
            return None
    return None


async def _deliver(bot: Bot, chat: int, text: str, buttons: list, media: str | None) -> int:
    """Yuborilgan xabar raqami yoki 0 / -1 (_try)."""
    kb, (kind, _, ref) = _kb(buttons), (media or "").partition(":")
    if kind == "photo":
        m = await _try(bot.send_photo, chat, ref, caption=text or None, reply_markup=kb)
    elif kind == "copy":
        src, _, mid = ref.partition(":")
        m = await _try(bot.copy_message, chat, int(src), int(mid), reply_markup=kb)
    else:
        m = await _try(bot.send_message, chat, text, reply_markup=kb, disable_web_page_preview=True)
    return -1 if m is None else m if isinstance(m, int) else m.message_id  # javobsizi qayta yuborilmaydi: yetgan bo'lishi mumkin


NO_CHAT = "Bot sizga yoza olmadi: botni ochib /start bosing yoki matnni tekshiring"


async def _upload(bot: Bot, admin: int, photo: bytes, text: str, buttons: list, keep: bool) -> str:
    """Rasm bir marta adminning o'z chatiga yuklanadi, hammaga shu file_id ketadi (bot qayta ishga tushsa ham bor).
    keep - nusxasi adminda qoladi (sinov, belgilangan vaqt), aks holda o'chiriladi."""
    m = await _try(bot.send_photo, admin, BufferedInputFile(photo, "photo.jpg"), caption=text or None, reply_markup=_kb(buttons))
    if m is None or isinstance(m, int):
        raise Refused(NO_CHAT)
    if not keep:
        await _try(bot.delete_message, admin, m.message_id)
    return f"photo:{m.photo[-1].file_id}"


async def test(bot: Bot, admin: int, text: str, buttons: list, photo: bytes | None) -> None:
    """Faqat adminning o'ziga: haqiqiy ko'rinishi."""
    if photo is not None:
        await _upload(bot, admin, photo, text, buttons, keep=True)
    elif await _deliver(bot, admin, text, buttons, None) <= 0:
        raise Refused(NO_CHAT)


def _take(job: str) -> None:
    """Navbat bitta: tekshirish va band qilish orasida await yo'q (ikki admin bir vaqtda bossa ham)."""
    if RUNNING["id"] is not None:
        raise Refused("Boshqa e'lon hali yuborilmoqda")
    RUNNING.update(id=0, cancel=False, job=job, task=None)


def _free() -> None:
    RUNNING.update(id=None, cancel=False, job="", task=None)


def _start(bid: int, coro) -> None:
    RUNNING["id"] = bid
    RUNNING["task"] = runner.spawn(coro)


async def launch(bot: Bot, admin: int, audience: str, text: str, buttons: list, photo: bytes | None = None,
                 media: str | None = None, send_at: datetime | None = None) -> Broadcast:
    """audience: AUDIENCES kaliti yoki bitta chat id. Matn validate() dan o'tgan bo'lsin. Darhol (fonda), bitta odamga -
    shu yerning o'zida, send_at bo'lsa - vaqti kelganda (tick)."""
    one = int(audience) if re.fullmatch(r"-?\d{1,15}", audience) else 0
    if one and not (await db.get_user(one) if one > 0 else await db.group_exists(one)):
        raise Refused("Botda bunday foydalanuvchi yoki guruh yo'q")
    if not one and audience not in AUDIENCES:
        raise Refused("Kimga yuborishni tanlang")
    queue = not one and not send_at
    if queue:
        _take("send")
    try:
        if not (ids := await audience_ids(audience)):
            raise Refused("Bu auditoriyada hech kim yo'q")
        if photo is not None:
            media = await _upload(bot, admin, photo, text, buttons, keep=bool(send_at))
        b = Broadcast(admin_id=admin, audience=audience, text=text, buttons=buttons, photo=photo is not None, media=media,
                      total=len(ids), send_at=send_at, status="scheduled" if send_at else "running")
        async with Session.begin() as s:
            s.add(b)
        said = plain(text)[:120] or "(rasm)"
        at = f", {send_at.astimezone(db.TZ):%d.%m.%Y %H:%M} ga" if send_at else ""
        await (db.log_action(admin, "message", one, said + at) if one
               else db.log_action(admin, "broadcast", b.id, f"{AUDIENCES[audience]}, {len(ids)} ta{at}: {said}"))
    except BaseException:
        if queue:
            _free()
        raise
    if queue:
        _start(b.id, _run(bot, b))
    elif one and not send_at:
        got = await _single(bot, b)
        if got <= 0:
            why = "Telegram qabul qilmadi" if got else "foydalanuvchi botni bloklagan" if one > 0 else "bot guruhdan chiqarilgan"
            raise Refused(f"Xabar yetib bormadi: {why}")
    return b


async def _attempt(bot: Bot, b: Broadcast, chat: int) -> int:
    """Qator yuborishdan oldin yoziladi (-1), natijasi keyin: javob kelmay jarayon o'chsa ham shu odamga ikkinchi marta bormaydi."""
    async with Session.begin() as s:
        s.add(BroadcastMsg(bid=b.id, chat_id=chat, msg_id=-1))
    got = await _deliver(bot, chat, b.text, b.buttons, b.media)
    async with Session.begin() as s:
        await s.execute(update(BroadcastMsg).where(BroadcastMsg.bid == b.id, BroadcastMsg.chat_id == chat).values(msg_id=got))
    return got


async def _single(bot: Bot, b: Broadcast) -> int:
    chat = int(b.audience)
    await runner._group_slot(chat)  # guruhda o'yin ketayotgan bo'lsa - uning limitini buzmaydi
    got = await _attempt(bot, b, chat)
    await _sync(b.id, status="done", finished_at=db.now())
    return got


async def _run(bot: Bot, b: Broadcast) -> None:
    status = "interrupted"  # jarayon o'chirilsa (deploy) ham "done" bo'lib qolmasin
    try:
        async with Session() as s:
            tried = set(await s.scalars(select(BroadcastMsg.chat_id).where(BroadcastMsg.bid == b.id)))
        todo = [c for c in await audience_ids(b.audience) if c not in tried]
        await _sync(b.id, total=len(tried) + len(todo))
        for i, chat in enumerate(todo, 1):
            if RUNNING["cancel"]:
                status = "cancelled"
                break
            await _attempt(bot, b, chat)
            if i % 20 == 0:
                await _sync(b.id)
        else:
            status = "done"
    except Exception:
        log.exception("e'lon %s", b.id)
    finally:
        try:
            await _sync(b.id, status=status, finished_at=db.now())
        finally:
            _free()


# ---------- davom ettirish, to'xtatish, qaytarib olish ----------
def can_resume(b: Broadcast) -> bool:
    return b.status == "interrupted" and b.recalled is not None and bool(b.finished_at) and db._aware(b.finished_at) > db.now() - FRESH


def can_recall(b: Broadcast) -> bool:
    return (b.status in ("done", "cancelled", "interrupted") and b.recalled is not None and b.sent > 0
            and db._aware(b.send_at or b.created_at) > db.now() - FRESH)


async def resume(bot: Bot, bid: int) -> None:
    """Uzilgan joyidan: urinib ko'rilganlarga (bloklaganlarga ham) qayta bormaydi."""
    b = await get(bid)
    if not b or not can_resume(b):
        raise Refused("Bu e'lonni davom ettirib bo'lmaydi: tugagan yoki 48 soatdan oshgan")
    _take("send")
    try:
        if not await _move(bid, ("interrupted",), "running", finished_at=None):
            raise Refused("Bu e'lon allaqachon davom ettirilgan")
    except BaseException:
        _free()
        raise
    _start(bid, _run(bot, b))


async def cancel(bid: int) -> None:
    """Ketayotganini to'xtatadi, belgilangan vaqtni bekor qiladi yoki uzilib qolganini yopadi."""
    if RUNNING["id"] == bid and RUNNING["job"] == "send":
        RUNNING["cancel"] = True
    elif not await _move(bid, ("scheduled", "interrupted"), "cancelled", finished_at=db.now()):
        raise Refused("Bu e'lon yuborilmayapti")


async def cancel_of(admin: int) -> int:
    """Adminlikdan yoki «Xabarlar» huquqidan ayrilgan odamning kutayotgan e'lonlari ketmaydi. Nechtasi bekor bo'lgani qaytadi."""
    async with Session.begin() as s:
        return (await s.execute(update(Broadcast).where(Broadcast.admin_id == admin, Broadcast.status == "scheduled")
                                .values(status="cancelled", finished_at=db.now()))).rowcount


async def recall(bot: Bot, bid: int) -> None:
    """Yetib borgan xabarlarni hammadan o'chiradi (48 soat ichida)."""
    b = await get(bid)
    if not b or not can_recall(b):
        raise Refused("Qaytarib bo'lmaydi: 48 soatdan oshgan (Telegram eski xabarni o'chirtirmaydi) yoki hali tugamagan")
    _take("recall")
    try:
        await _move(bid, ("interrupted",), "cancelled")  # endi davom ettirilmaydi: xabari o'chirilganlarga yana borardi
    except BaseException:
        _free()
        raise
    _start(bid, _recall(bot, b))


async def _recall(bot: Bot, b: Broadcast) -> None:
    """Har bir o'chirilgani darhol belgilanadi: yarmida uzilsa, qolganini yana bosib tugatish mumkin."""
    async def left():
        async with Session() as s:
            return (await s.execute(select(BroadcastMsg.chat_id, BroadcastMsg.msg_id).where(BroadcastMsg.bid == b.id, BroadcastMsg.msg_id > 0))).all()
    try:
        for _ in range(3):  # internet uzilib o'chmay qolganlari uchun yana aylanadi
            for chat, mid in await left():
                if (got := await _try(bot.delete_message, chat, mid)) is None:
                    continue
                async with Session.begin() as s:
                    await s.execute(delete(BroadcastMsg).where(BroadcastMsg.bid == b.id, BroadcastMsg.chat_id == chat))
                    await s.execute(update(Broadcast).where(Broadcast.id == b.id).values(recalled=Broadcast.recalled + int(got is True)))
        if not await left():
            await _move(b.id, ("done", "cancelled"), "recalled")
    except Exception:
        log.exception("e'lonni qaytarish %s", b.id)
    finally:
        _free()


async def restore() -> None:
    """Bot qayta ishga tushganda: yarim qolgan e'lonlar «uzildi» (panelda davom ettiriladi)."""
    async with Session() as s:
        cut = list(await s.scalars(select(Broadcast).where(Broadcast.status == "running")))
    for b in cut:
        if b.recalled is None:  # eski versiyaniki: qatorlari yo'q, hisobi o'zida
            await _move(b.id, ("running",), "interrupted", finished_at=db.now())
        else:
            await _sync(b.id, status="interrupted", finished_at=db.now())


async def tick(bot: Bot) -> None:
    """Har daqiqa: vaqti kelgan e'lonlar ketadi (bittadan), eski qatorlar tozalanadi."""
    t = db.now()
    async with Session.begin() as s:
        due = list(await s.scalars(select(Broadcast).where(Broadcast.status == "scheduled", Broadcast.send_at <= t).order_by(Broadcast.send_at, Broadcast.id)))
        await s.execute(delete(BroadcastMsg).where(BroadcastMsg.bid.in_(
            select(Broadcast.id).where(Broadcast.status.notin_(("running", "scheduled")),
                                       func.coalesce(Broadcast.finished_at, Broadcast.created_at) < t - KEEP))))
    for b in due:
        if t - db._aware(b.send_at) > LATE:
            await _move(b.id, ("scheduled",), "interrupted", finished_at=t)
        elif b.audience not in AUDIENCES:
            if await _move(b.id, ("scheduled",), "running"):
                await _single(bot, b)
        elif RUNNING["id"] is None:
            _take("send")
            try:
                mine = await _move(b.id, ("scheduled",), "running")
            except BaseException:
                _free()
                raise
            if mine:
                _start(b.id, _run(bot, b))
            else:
                _free()
