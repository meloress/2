import asyncio
import logging
import re
import time
import unicodedata
from collections import defaultdict
from datetime import timedelta
from html import escape
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import CallbackQuery, ChatMemberUpdated, CopyTextButton, ErrorEvent, FSInputFile, LabeledPrice, PreCheckoutQuery, InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb, InlineQuery, InlineQueryResultArticle, InlineQueryResultPhoto, InputTextMessageContent, Message, WebAppInfo

from . import broadcast, config, crocodile, db, moderation, pro, runner, texts, vidjet
from .engine.game import CONFIRM, DAY, FINISHED, NIGHT, VOTING
from .engine.roles import MAFIA, NEUTRAL, ROLES, TOWN
from .engine.setup import CORE
from .runner import (EFFECT_WIN, JOIN_CODE, NEXT, OFFERS, PLAYING, RUNNERS, Runner, _call, spawn, back_btn, pro_btn, bot_link, edit, eph,
                     grid, group_free, bold_kb, invite_btn, profile_kb, send, send_eph, MENU_FROM, menu_back)

log = logging.getLogger(__name__)
router = Router()
GROUPS = F.chat.type.in_({"group", "supergroup"})
PRIVATE = F.chat.type == "private"


TAP_GAP = 1.5  # shu soniya ichida bir xil tugmani qayta bosish e'tiborsiz (ikki marta xarid, ovoz, PRO...)
_TAPS: dict[tuple[int, str], float] = {}


@router.callback_query.outer_middleware()
async def drop_double_taps(handler, cq: CallbackQuery, data):
    now = time.monotonic()
    key = (cq.from_user.id, cq.data or "")
    if now - _TAPS.get(key, -TAP_GAP) < TAP_GAP and not key[1].startswith("s:"):  # sozlamalar ➖/➕ - ketma-ket bosiladi
        return await cq.answer()
    _TAPS[key] = now
    if len(_TAPS) > 5000:  # eskilarini tozalash
        for k in [k for k, t in _TAPS.items() if now - t >= TAP_GAP]:
            del _TAPS[k]
    return await handler(cq, data)


CHANNEL_WARN_GAP = 30  # kanal xabariga ogohlantirish guruhda shu soniyada ko'pi bilan 1 marta (spam limitni yemasin)
_CHANNEL_WARN: dict[int, float] = {}


@router.message.outer_middleware()
async def drop_commands(handler, msg: Message, data):
    """Guruhda botga yozilgan /buyruq ishlangandan keyin o'chiriladi (chat toza tursin).
    Guruhda kanal nomidan yozib bo'lmaydi: xabar o'chiriladi, buyruq ishlamaydi (Telegram hamma
    kanallarni bitta soxta Channel_Bot foydalanuvchisi qilib beradi). Yashirin admin (guruh nomidan)
    va guruhga ulangan kanalning avtomatik postlari tegilmaydi."""
    sc = getattr(msg, "sender_chat", None)
    if (sc and sc.id != msg.chat.id and msg.chat.type in ("group", "supergroup")
            and not getattr(msg, "is_automatic_forward", None)):
        await _call(msg.delete)
        now = time.monotonic()
        if now - _CHANNEL_WARN.get(msg.chat.id, -CHANNEL_WARN_GAP) >= CHANNEL_WARN_GAP:
            _CHANNEL_WARN[msg.chat.id] = now
            await send(data["bot"], msg.chat.id, texts.AS_CHANNEL)
        return
    # 🐊 javob birinchi await'dan oldin tekshiriladi: xabarlar parallel ishlanadi, moderatsiya bazani/Telegramni kutib
    # qolsa, keyin yozgan odam oldinga o'tib g'olib bo'lardi. Moderatsiya baribir pastda ishlaydi.
    croc = getattr(msg.chat, "id", None) in crocodile.ROUNDS and await crocodile.on_text(msg, data["bot"])
    try:
        if await moderation.auto(msg, data["bot"]):  # 🛡 reklama/so'kinish o'chirildi - boshqa handlerlarga o'tmaydi
            return
    except Exception:
        log.exception("moderatsiya")
    if croc:  # to'g'ri javob / boshlovchi so'zni aytdi
        return
    r = RUNNERS.get(getattr(msg.chat, "id", None))
    if not (msg.text or "").startswith("/") and not (
            getattr(msg, "new_chat_members", None) or getattr(msg, "left_chat_member", None)
            or getattr(msg, "pinned_message", None)):
        if r and not r.game and r.lobby_msg:
            r.lobby_msgs += 1  # ro'yxat ochiq: 10 xabardan keyin pastga qayta chiqadi (Runner._lobby_loop)
        if (n := config.NUDGE.get(getattr(msg.chat, "id", None))) and n[1] < config.NUDGE_MSGS:
            n[1] += 1  # 🎮 eslatma: oradan yetarli yozishma o'tmasa keyingisi yuborilmaydi (nudge_idle)
    try:
        return await handler(msg, data)
    finally:
        text = msg.text or ""
        if msg.chat.type in ("group", "supergroup") and text.startswith("/") and getattr(msg, "message_id", None) != 0:
            cmd = text.split()[0]
            bot: Bot = data["bot"]
            if "@" not in cmd or cmd.split("@", 1)[1].lower() == ((await bot.me()).username or "").lower():
                await _call(msg.delete)


GROUP_TYPES = ("group", "supergroup")
RIGHTS_GAP = 10  # huquqlar ro'yxati guruhda shu soniyada ko'pi bilan 1 marta
_RIGHTS_OK: set[int] = set()  # botda hamma kerakli huquq bor guruhlar (o'zgarsa on_bot_member yangilaydi)
_RIGHTS_MSG: dict[int, tuple[int, float]] = {}  # guruh -> (☑️/✅ ro'yxat xabari, vaqti): huquq berilganda o'zi yangilanadi
ALWAYS_CMDS = {"stop", "leave", "cheklar"}  # huquqsiz ham: ketayotgan o'yinni to'xtatish/chiqish, egasining cheklar guruhi


async def show_rights(bot: Bot, chat: int, rights: dict[str, bool], hello: bool = False) -> None:
    """Huquqlar ro'yxati guruhga (avvalgisi o'chiriladi)."""
    mid, at = _RIGHTS_MSG.get(chat, (0, -RIGHTS_GAP))
    if not hello and time.monotonic() - at < RIGHTS_GAP:
        return
    _RIGHTS_MSG[chat] = (mid, time.monotonic())  # yuborilguncha ikkinchisi chiqmasin
    if mid:
        await _call(bot.delete_message, chat, mid)
    m = await send(bot, chat, texts.bot_added(rights, hello), ready_kb(rights))
    if all(rights.values()):
        _RIGHTS_MSG.pop(chat, None)
    else:
        _RIGHTS_MSG[chat] = (getattr(m, "message_id", 0), time.monotonic())


async def need_rights(handler, msg: Message, data):
    """Bot admin qilinmaguncha va texts.BOT_RIGHTS hammasi berilmaguncha guruhda hech bir buyruq ishlamaydi
    (egasining talabi 2026-12-20). Faqat botning o'z buyruqlari (Command filtri topgani) tekshiriladi."""
    cmd, chat = data.get("command"), msg.chat
    if not cmd or chat.type not in GROUP_TYPES or chat.id in _RIGHTS_OK or cmd.command.lower() in ALWAYS_CMDS:
        return await handler(msg, data)
    bot: Bot = data["bot"]
    m = await _call(bot.get_chat_member, chat.id, bot.id)
    rights = bot_rights(m)
    if m is None or all(rights.values()):  # None - Telegram javob bermadi: buyruqni to'smaymiz
        if m:
            _RIGHTS_OK.add(chat.id)
        return await handler(msg, data)
    await _call(msg.delete)
    if not (cmd.command == "start" and cmd.args):  # "/start true" - guruhga qo'shganda Telegram o'zi yozadi, salom baribir chiqadi
        await show_rights(bot, chat.id, rights)


router.message.middleware(need_rights)
moderation.router.message.middleware(need_rights)


async def alert(cq: CallbackQuery, text: str) -> None:
    """Ogohlantirish. Guruhdagi tugma bosilsa - guruhda faqat bosganga ko'rinadigan xabar (ephemeral: premium emoji
    va to'liq matn bilan); shaxsiy chatda yoki yuborib bo'lmasa - odatdagi alert."""
    chat = getattr(getattr(cq, "message", None), "chat", None)
    if getattr(chat, "type", None) in GROUP_TYPES and await send_eph(cq.bot, chat.id, cq.from_user.id, escape(text),
                                                             cq_id=cq.id):
        return await cq.answer()
    await cq.answer(text, show_alert=True)


async def answer_me(msg: Message, text: str, kb: Kb | None = None, reply: bool = False):
    """Guruh buyrug'iga javob faqat yozgan odamga (ephemeral); bo'lmasa - odatdagi javob."""
    if getattr(getattr(msg, "chat", None), "type", None) in GROUP_TYPES and msg.from_user and not getattr(msg, "sender_chat", None):
        if await send_eph(msg.bot, msg.chat.id, msg.from_user.id, text, kb):
            return
    await (msg.reply if reply else msg.answer)(text, **({"reply_markup": kb} if kb else {}))


async def cq_edit(cq: CallbackQuery, r, text: str | None = None, kb: Kb | None = None) -> bool:
    """Tugma bosilgan xabarni tahrirlash: shaxsiy chatdagisi yoki guruhdagi ephemeral (o'z usullari bilan).
    True - ephemeral edi."""
    m, uid = cq.message, cq.from_user.id
    eid = getattr(m, "ephemeral_message_id", None) if m else (r.eph.get(uid) if r else None)
    if eid:
        chat = m.chat.id if getattr(m, "chat", None) else r.chat_id
        if text is None:
            await _call(cq.bot.edit_ephemeral_message_reply_markup, chat_id=chat, receiver_user_id=uid,
                        ephemeral_message_id=eid, reply_markup=kb)
        else:
            await _call(cq.bot.edit_ephemeral_message_text, chat_id=chat, receiver_user_id=uid,
                        ephemeral_message_id=eid, text=text, reply_markup=kb)
        return True
    if m and getattr(m, "message_id", 0):
        await _call(m.edit_reply_markup, reply_markup=kb) if text is None else await _call(m.edit_text, text, reply_markup=kb)
    return False


async def is_admin(bot: Bot, chat_id: int, uid: int, msg: Message | None = None) -> bool:
    if uid in config.ADMIN_IDS:
        return True
    if (sc := getattr(msg, "sender_chat", None)) and sc.id == chat_id:  # yashirin admin guruh nomidan yozadi
        return True
    m = await bot.get_chat_member(chat_id, uid)
    return m.status in ("administrator", "creator")


def in_chat(m) -> bool:
    """get_chat_member javobi bo'yicha odam hozir guruhdami (javob kelmasa - yo'q)."""
    return bool(m) and m.status not in ("left", "kicked") and (m.status != "restricted" or getattr(m, "is_member", True))


# ============ GURUH ============
@router.message(Command("game", "couplegame", "groupgame"), GROUPS)
async def cmd_game(msg: Message, bot: Bot, command: CommandObject | None = None):
    """/game - oddiy o'yin; /couplegame - 💞 paralar o'yini (/couple juftlari + parasi yo'qlarga tasodifiy juft); /groupgame - ⚪⚫ Oq-Qora."""
    couple = getattr(command, "command", "") == "couplegame"
    teams = getattr(command, "command", "") == "groupgame"
    if r := RUNNERS.get(msg.chat.id):
        if not r.game and r.couple == couple and r.teams == teams:  # ro'yxat hali ochiq: pastga qayta chiqariladi
            return await r.repost_lobby()
        return await answer_me(msg, texts.GAME_EXISTS if r.game else texts.OTHER_LOBBY)
    settings = await db.group_settings(msg.chat.id, msg.chat.title or "", msg.chat.username or "")
    if msg.chat.id in RUNNERS:  # await paytida boshqasi ochgan bo'lishi mumkin
        return
    r = Runner(bot, msg.chat.id, settings, msg.chat.title or "", couple=couple, teams=teams)
    r.opener = msg.from_user.id if msg.from_user else None
    await r.open_lobby()


@router.message(Command("testgame"), GROUPS, F.from_user.id.in_(config.ADMIN_IDS))
async def cmd_testgame(msg: Message, bot: Bot, command: CommandObject):
    """Bot egasi uchun: siz + bot-o'yinchilar. /testgame 8"""
    if msg.chat.id in RUNNERS:
        return await answer_me(msg, texts.GAME_EXISTS)
    n = int(command.args) if (command.args or "").strip().isdigit() else 8
    n = max(4, min(30, n))
    settings = await db.group_settings(msg.chat.id, msg.chat.title or "")  # haqiqiy o'yindagi vaqtlar
    r = Runner(bot, msg.chat.id, settings, msg.chat.title or "")
    r.add_bots(n - 1)
    await db.log_action(msg.from_user.id, "testgame", msg.chat.id, f"{n - 1} ta bot bilan")
    await r.open_lobby()
    await msg.answer(f"🧪 Test o'yin: {n - 1} ta 🤖 bot qo'shildi. «Qo'shilish» ni bosing, keyin /start.")


@router.message(Command("next"), GROUPS)
async def cmd_next(msg: Message):
    await db.upsert_user(msg.from_user.id, msg.from_user.full_name, msg.from_user.username)
    NEXT[msg.chat.id].add(msg.from_user.id)
    await answer_me(msg, texts.NEXT_OK, reply=True)


EXTEND_MAX_MIN = 1440  # = ro'yxatning eng ko'p vaqti (24 soat)


@router.message(Command("extend"), GROUPS)
async def cmd_extend(msg: Message, bot: Bot, command: CommandObject):
    """/extend - 1 daqiqa, /extend 5 - 5 daqiqa (son - daqiqa, ko'pi bilan 24 soat). Faqat adminlar va /game bosgan.
    Jami cheklov yo'q; bitta buyruq ko'pi bilan EXTEND_MAX_MIN daqiqa (/extend 99999 adashib yozilsa)."""
    r = RUNNERS.get(msg.chat.id)
    if r and not r.game:
        if msg.from_user.id != r.opener and not await is_admin(bot, msg.chat.id, msg.from_user.id, msg):
            return await answer_me(msg, texts.ONLY_STARTER_EXTEND)
        arg = (command.args or "").strip()
        mins = min(EXTEND_MAX_MIN, max(1, int(arg))) if arg.isdigit() else 1
        r.extend(mins * 60)
        await msg.answer(f"⏳ Ro'yxatdan o'tish {mins} daqiqaga uzaytirildi.")
    else:  # o'yin ketyapti yoki ro'yxat yo'q - faqat yozganga
        await answer_me(msg, texts.GAME_EXISTS if r else texts.NO_LOBBY)


@router.message(Command("start", "begin"), GROUPS)  # /begin - eski nomi, menyuda yo'q; 💞 paralar o'yini ham shu
async def cmd_begin(msg: Message, bot: Bot):
    r = RUNNERS.get(msg.chat.id)
    if r and not r.game:
        uid = msg.from_user.id
        if uid != r.opener and not await is_admin(bot, msg.chat.id, uid, msg):
            return await answer_me(msg, texts.ONLY_STARTER)
        r.force_start()
    else:
        await answer_me(msg, texts.GAME_EXISTS if r else texts.NO_LOBBY_START)


@router.message(Command("stop"), GROUPS)
async def cmd_stop(msg: Message, bot: Bot):
    """/stop - har qanday o'yin yoki ro'yxat (💞 paralar o'yini ham)."""
    r = RUNNERS.get(msg.chat.id)
    if r:
        if not await is_admin(bot, msg.chat.id, msg.from_user.id, msg):
            return await answer_me(msg, texts.ONLY_ADMIN)
        await r.abort()
    else:
        await answer_me(msg, texts.NO_GAME_HERE)


def _in_game(r, uid: int) -> bool:
    """O'yin ketyapti va o'yinchi tirik: chiqish limiti/jarimasi faqat shunda."""
    p = r.game.get(uid) if r.game else None
    return bool(p and p.alive and r.game.phase != FINISHED)


@router.message(Command("leave"), GROUPS)
async def cmd_leave(msg: Message):
    """Ro'yxatdan (o'yin boshlanmasdan) - hamma chiqa oladi (egasining talabi 2026-12-14);
    o'yin paytida - faqat Pro (har qanday daraja): cheksiz va bepul."""
    r, u = RUNNERS.get(msg.chat.id), msg.from_user
    if not r or PLAYING.get(u.id) is not r:
        return await answer_me(msg, texts.NOT_IN_GAME)
    if r.game and not pro.is_pro(u.id):
        return await answer_me(msg, texts.leave_only_pro(u.id, u.full_name))
    await r.leave(u.id)
    await msg.answer(texts.left_game(u.id, u.full_name))


@router.message(Command("kick"), GROUPS)
async def cmd_kick(msg: Message, command: CommandObject):
    """Faqat bot egasi (ADMIN_IDS, guruh adminlari emas): o'yinchini o'yindan/ro'yxatdan jarimasiz chiqarish.
    O'yinchi xabariga reply qilib /kick yoki /kick <raqam> (o'yin boshidagi / ro'yxatdagi raqam)."""
    if msg.from_user.id not in config.ADMIN_IDS or not (r := RUNNERS.get(msg.chat.id)):
        return
    arg, uid = (command.args or "").strip(), None
    if msg.reply_to_message and msg.reply_to_message.from_user:
        uid = msg.reply_to_message.from_user.id
    elif arg.isdigit():
        people = [p.uid for p in r.game.players] if r.game else [u for u, _ in r.members]
        uid = people[int(arg) - 1] if 1 <= int(arg) <= len(people) else None
    if uid is None or PLAYING.get(uid) is not r:
        return await answer_me(msg, texts.KICK_HOW)
    # guruhda o'yinchi o'zi /leave qilgandagidek ko'rinadi (egasining talabi): "shaharni tashlab qochdi" + "o'yindan chiqdi"
    name = r.game.get(uid).name if r.game else dict(r.members).get(uid, "?")
    await r.leave(uid)
    await db.log_action(msg.from_user.id, "kick", uid, f"{r.title or msg.chat.id}: {name}")
    await msg.answer(texts.left_game(uid, name))


@router.message(Command("top"), GROUPS)
async def cmd_top_group(msg: Message):
    await answer_me(msg, texts.top(await db.top(msg.chat.id), "Guruh reytingi"))


# 🎭 Rollar (botda): jamoa sarlavhasi rangli tugma, ostida rollar 3 tadan; rol bosilsa - vazifasi + Orqaga
# (egasining talabi 2026-12-17). Guruhdagi /rules - avvalgidek matn (faqat chaqirganga)
ROLE_GROUPS = ((NEUTRAL, "primary"), (MAFIA, "danger"), (TOWN, "success"))


def role_menu_kb() -> Kb:
    rows = []
    for team, style in ROLE_GROUPS:
        rows.append([Btn(text=texts.ROLE_GROUP[team], callback_data="rl:-", style=style)])
        rows += grid([Btn(text=r.name, callback_data=f"rl:{c}") for c, r in ROLES.items() if r.team == team], 3)
    return Kb(inline_keyboard=rows + [[back_btn()]])


@router.message(Command("rules"))
async def cmd_rules(msg: Message):
    if msg.chat.type == "private":
        return await msg.answer(texts.ROLES_MENU, reply_markup=role_menu_kb())
    await answer_me(msg, texts.rules())


@router.callback_query(F.data.startswith("rl:"))
async def cb_role_info(cq: CallbackQuery):
    code = cq.data[3:]
    await cq.answer()
    if code in ROLES:
        await show(cq, texts.role_info(code), Kb(inline_keyboard=[[Btn(text=texts.BACK_BTN, callback_data="m:rules")]]))


# ---------- sozlamalar ----------
TIMERS = {"lobby": "👥 Ro'yxat", "night": "🌙 Tun", "day": "🌆 Kun", "vote": "🗳 Ovoz"}  # chegara/qadam: config.TIMER_RANGES


FLAGS = ("items", "afk", "confirm", "rank_tag", "role_emoji")


def settings_text(s: dict) -> str:
    lines = "\n".join(f"{label}: <b>{texts.dur(s[k])}</b>" for k, label in TIMERS.items())
    mode = "🤫 Sirli so'z" if s.get("game_mode") == "croc" else "Mafiya"
    return f"⚙️ <b>Guruh sozlamalari</b> (keyingi o'yindan kuchga kiradi)\n\n🎮 O'yin: <b>{mode}</b>\n{lines}"


def settings_kb(s: dict) -> Kb:
    # telefonda o'rtadagi tugma kichik: qiymat sig'maydi - u xabar matnida (settings_text), tugmada faqat nom
    mode = "🤫 Sirli so'z" if s.get("game_mode") == "croc" else "Mafiya"
    rows = [[Btn(text=f"🎮 O'yin: {mode}", callback_data="s:mode")]]  # 🐊 Krokodil <-> Mafiya (crocodile.switch)
    rows += [[Btn(text="➖", callback_data=f"s:{k}:-"), Btn(text=label, callback_data=f"s:{k}:i"),
              Btn(text="➕", callback_data=f"s:{k}:+")] for k, label in TIMERS.items()]
    rows.append([Btn(text=f"🎒 Buyumlar: {'✅' if s['items'] else '❌'}", callback_data="s:items")])
    rows.append([Btn(text=f"😴 AFK chiqarish: {'✅' if s['afk'] else '❌'}", callback_data="s:afk")])
    rows.append([Btn(text=f"🪢 Osishni tasdiqlash: {'✅' if s['confirm'] else '❌'}", callback_data="s:confirm")])
    rows.append([Btn(text=f"🏅 Unvon tegi: {'✅' if s['rank_tag'] else '❌'}", callback_data="s:rank_tag")])
    rows.append([Btn(text=f"🖼 Rol emojilari: {'✅' if s.get('role_emoji', True) else '❌'}", callback_data="s:role_emoji")])
    rows.append([Btn(text="🎭 Rollar", callback_data="s:roles")])
    rows.append([Btn(text=texts.MOD_SETTINGS_BTN, callback_data="s:mod")])
    rows.append([Btn(text="❌ Yopish", callback_data="s:close")])
    return Kb(inline_keyboard=rows)


MOD_FLAGS = ("mod_ads", "mod_swear", "mod_report", "mod_bots")
SWEAR_MINS = (5, 10, 15, 30, 60, 120, 180, 360, 720, 1440)  # so'kinish uchun mute muddati (daqiqa)
WARN_MAX = (2, 10)


def mod_kb(s: dict) -> Kb:
    on = lambda k: "✅" if s.get(k) else "❌"
    step = lambda k, label: [Btn(text="➖", callback_data=f"s:{k}:-"), Btn(text=label, callback_data=f"s:{k}:i"),
                             Btn(text="➕", callback_data=f"s:{k}:+")]
    return Kb(inline_keyboard=[
        [Btn(text=f"🔗 Reklama tozalash: {on('mod_ads')}", callback_data="s:mod_ads")],
        [Btn(text=f"🔗 Reklama uchun: {texts.MOD_ACTS[s['mod_ads_act']]}", callback_data="s:mod_ads_act")],
        [Btn(text=f"🤬 So'kinish tozalash: {on('mod_swear')}", callback_data="s:mod_swear")],
        [Btn(text=f"🤬 So'kinish uchun: {texts.MOD_ACTS[s['mod_swear_act']]}", callback_data="s:mod_swear_act")],
        step("mod_swear_min", "⏱ Mute"), step("mod_warn_max", "⚠️ Warn → ban"),
        [Btn(text=f"📣 /report: {on('mod_report')}", callback_data="s:mod_report")],
        [Btn(text=f"🤖 Bot qo'shish taqiqi: {on('mod_bots')}", callback_data="s:mod_bots")],
        [Btn(text="⬅️ Orqaga", callback_data="s:main")]])


async def _mod_rights(bot: Bot, chat: int) -> bool | None:
    """Botda o'chirish va cheklash huquqi bormi (None - bilib bo'lmadi)."""
    m = await _call(bot.get_chat_member, chat, bot.id)
    if m is None:
        return None
    return m.status == "administrator" and bool(getattr(m, "can_delete_messages", False)) and \
        bool(getattr(m, "can_restrict_members", False))


def roles_kb(s: dict) -> Kb:
    codes = [c for c in ROLES if c not in CORE]
    btns = [Btn(text=f"{'❌' if c in s['disabled'] else '✅'} {ROLES[c].name}", callback_data=f"s:r:{c}")
            for c in codes]
    rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]
    rows.append([Btn(text="⬅️ Orqaga", callback_data="s:main")])
    return Kb(inline_keyboard=rows)


@router.message(Command("settings"), GROUPS)
async def cmd_settings(msg: Message, bot: Bot):
    if not await is_admin(bot, msg.chat.id, msg.from_user.id, msg):
        return await answer_me(msg, texts.ONLY_ADMIN)
    s = await db.group_settings(msg.chat.id, msg.chat.title or "")
    text, kb = settings_text(s), settings_kb(s)
    if msg.from_user and not msg.sender_chat:  # faqat shu adminga ko'rinadi (yashirin admin - oddiy xabar)
        if m := await send_eph(bot, msg.chat.id, msg.from_user.id, text, kb):
            SET_EPH[msg.from_user.id] = (msg.chat.id, getattr(m, "ephemeral_message_id", None))
            return
    await msg.answer(text, reply_markup=kb)


SET_EPH: dict[int, tuple[int, int | None]] = {}  # admin -> (guruh, ephemeral sozlamalar xabari) - tahrir uchun


async def _settings_kb(cq: CallbackQuery, chat: int, kb: Kb, s: dict, text: str | None = None) -> None:
    """Sozlamalar xabarini yangilash (matn + tugmalar). Faqat adminga ko'rinadigani tahrirlanmasa (eskirgan) -
    o'chirib, yangisini yuboramiz: sozlash hech qachon "osilib" qolmasin."""
    m, uid, text = cq.message, cq.from_user.id, text or settings_text(s)
    saved = SET_EPH.get(uid)
    eid = getattr(m, "ephemeral_message_id", None) or (saved[1] if saved and saved[0] == chat else None)
    if not eid:
        if m and getattr(m, "message_id", 0):
            await _call(m.edit_text, text, reply_markup=kb)
        return
    if await _call(cq.bot.edit_ephemeral_message_text, chat_id=chat, receiver_user_id=uid, ephemeral_message_id=eid,
                   text=text, reply_markup=kb):
        return
    await _call(cq.bot.delete_ephemeral_message, chat_id=chat, receiver_user_id=uid, ephemeral_message_id=eid)
    if n := await send_eph(cq.bot, chat, uid, text, kb):
        SET_EPH[uid] = (chat, getattr(n, "ephemeral_message_id", None))


@router.callback_query(F.data.startswith("s:"))
async def cb_settings(cq: CallbackQuery, bot: Bot):
    m = cq.message
    chat = m.chat.id if getattr(m, "chat", None) else SET_EPH.get(cq.from_user.id, (None,))[0]
    if chat is None:
        return await cq.answer("Qaytadan /settings yozing")
    if not await is_admin(bot, chat, cq.from_user.id):
        return await alert(cq, texts.ONLY_ADMIN)
    parts = cq.data.split(":")
    key = parts[1]
    if key == "close":  # sozlamalar xabari o'chadi (ephemeral yoki oddiy)
        await _call(cq.answer)  # avval javob: o'chirish kutsa ham tugma "osilib" qolmasin
        saved = SET_EPH.pop(cq.from_user.id, None)
        eid = getattr(m, "ephemeral_message_id", None) or (saved[1] if saved and saved[0] == chat else None)
        if eid:  # o'chmasa (Telegram ephemeral o'chirishni kafolatlamaydi) - tugmasiz "yopildi"
            if not await _call(bot.delete_ephemeral_message, chat_id=chat, receiver_user_id=cq.from_user.id,
                               ephemeral_message_id=eid):
                await _call(bot.edit_ephemeral_message_text, chat_id=chat, receiver_user_id=cq.from_user.id,
                            ephemeral_message_id=eid, text=texts.SETTINGS_CLOSED, reply_markup=None)
        elif m and getattr(m, "message_id", 0):
            if not await _call(m.delete):
                await _call(m.edit_text, texts.SETTINGS_CLOSED, reply_markup=None)
        return
    s = await db.group_settings(chat)
    if key == "mode":  # 🎮 Mafiya <-> 🐊 Krokodil: ro'yxat/o'yin yoki raund ketayotganda - yo'q
        if err := await crocodile.switch(bot, chat, s):
            return await alert(cq, err)
        await _settings_kb(cq, chat, settings_kb(s), s)
        return await cq.answer()
    if key == "mod" or key in MOD_FLAGS or key in ("mod_swear_min", "mod_warn_max", "mod_ads_act", "mod_swear_act"):
        if key in MOD_FLAGS:  # 🛡 Moderatsiya
            s[key] = not s.get(key)
        elif key in ("mod_ads_act", "mod_swear_act"):  # jazo: ogohlantirish -> mute -> ban -> ogohlantirish
            acts = list(texts.MOD_ACTS)
            s[key] = acts[(acts.index(s[key]) + 1) % len(acts) if s[key] in acts else 0]
        elif key == "mod_swear_min":
            if parts[-1] == "i":
                return await cq.answer(f"So'kinish uchun mute: {texts.mod_dur(s[key] * 60)}")
            i = min(range(len(SWEAR_MINS)), key=lambda j: abs(SWEAR_MINS[j] - s[key]))
            s[key] = SWEAR_MINS[max(0, min(len(SWEAR_MINS) - 1, i + (1 if parts[-1] == "+" else -1)))]
        elif key == "mod_warn_max":
            if parts[-1] == "i":
                return await cq.answer(f"{s[key]} ta ogohlantirish → ban")
            s[key] = max(WARN_MAX[0], min(WARN_MAX[1], s[key] + (1 if parts[-1] == "+" else -1)))
        if key != "mod":
            await db.save_group_settings(chat, s)
            moderation.forget(chat)
        await _settings_kb(cq, chat, mod_kb(s), s, texts.mod_settings_text(s, await _mod_rights(bot, chat)))
        return await cq.answer()
    if key in TIMERS:  # ➖/➕: istalgan qiymat, qadam bilan, chegaradan chiqmaydi
        lo, hi, step = config.TIMER_RANGES[key]
        if parts[-1] == "i":  # o'rtadagi tugma - joriy qiymat
            return await cq.answer(f"{TIMERS[key]}: {texts.dur(s[key])}")
        v = s[key]  # qadam kattalashadi: 5 daqiqagacha - asl qadam, 1 soatgacha - 1 daqiqa, undan keyin - 10 daqiqa
        big = lambda x: step if x < 300 else 60 if x < 3600 else 600
        new = min(hi, max(lo, v - big(v - 1) if parts[-1] == "-" else v + big(v)))
        if new == s[key]:
            return await cq.answer(f"Chegara: {texts.dur(lo)} – {texts.dur(hi)}")
        s[key] = new
    elif key in FLAGS:
        s[key] = not s.get(key, True)  # yangi bayroq eski guruhda yo'q bo'lsa - standart yoqiq
    elif key == "r":
        code = parts[2]
        dis = set(s["disabled"])
        dis.symmetric_difference_update({code})
        s["disabled"] = sorted(dis)
    if key in TIMERS or key in FLAGS:
        await db.save_group_settings(chat, s)
        await _settings_kb(cq, chat, settings_kb(s), s)
    elif key == "r":
        await db.save_group_settings(chat, s)
        await _settings_kb(cq, chat, roles_kb(s), s)
    elif key == "roles":
        await _settings_kb(cq, chat, roles_kb(s), s)
    else:
        await _settings_kb(cq, chat, settings_kb(s), s)
    await cq.answer()


# ---------- ovoz berish ----------
def _stale(r, gid: str, day: str, phase: str) -> bool:
    """Tugma eski: o'yin tugagan/boshqa o'yin, boshqa kun yoki bu faza o'tib ketgan."""
    return not r or r.game_id != int(gid) or not r.game or r.game.day != int(day) or r.game.phase != phase


async def _late(cq: CallbackQuery, text: str) -> None:
    """Kechikib bosildi: tepada xabar, shaxsiy chatdagi eski so'rov o'chadi - chat toza qoladi."""
    await cq.answer(text)
    m = cq.message
    if m and (eid := getattr(m, "ephemeral_message_id", None)):  # guruhdagi faqat o'ziga ko'ringan so'rov
        await _call(cq.bot.delete_ephemeral_message, chat_id=m.chat.id, receiver_user_id=cq.from_user.id,
                    ephemeral_message_id=eid)
        return
    delete = getattr(m, "delete", None)  # 48 soatdan eski (InaccessibleMessage) - o'chirib bo'lmaydi
    if delete and m.chat.id > 0 and getattr(m, "message_id", None) != 0:  # faqat shaxsiy chat: guruh xabarlariga tegilmaydi
        await _call(delete)


@router.callback_query(F.data.startswith("c:"))
async def cb_confirm(cq: CallbackQuery):
    _, gid, day, yes = cq.data.split(":")
    r = RUNNERS.get(cq.message.chat.id) or PLAYING.get(cq.from_user.id)  # guruhdan yoki botning shaxsiy chatidan
    if _stale(r, gid, day, CONFIRM):
        return await _late(cq, texts.LATE_VOTE)
    ok = await r.on_confirm(cq.from_user.id, int(day), yes == "1")
    await cq.answer(("👍 Osishga rozi bo'ldingiz" if yes == "1" else "👎 Rahm so'radingiz") if ok
                    else "❌ Siz ovoz bera olmaysiz")


# ---------- pul o'tkazish va tarqatish ----------
MAX_AMOUNT = 10 ** 9
_refresh: dict[int, asyncio.Task] = {}  # giveaway_id -> kechiktirilgan tahrir
# Avto-bosuvchi botlarga qarshi: xabar chiqqan payt va juda tez bosganlar (xotirada; restartdan keyin kechikish yo'q).
# Muddat tugaganda expire_giveaway tozalaydi
_shown: dict[int, float] = {}  # giveaway_id -> time.monotonic()
_early: set[tuple[int, int]] = set()  # (giveaway_id, uid)


@router.message(Command("send", "give"), GROUPS)
async def cmd_send(msg: Message, bot: Bot, command: CommandObject):
    """/send 100 10 - 10 dan 10 kishiga; /send 100 - bitta kishiga hammasi; reply + /send 100 - o'tkazish.
    /give - xuddi shunday, faqat olmos. Buyruq har doim o'chiriladi (drop_commands)."""
    cur = "diamonds" if (getattr(command, "command", "") or "").lower() == "give" else "dollars"
    args = (command.args or "").split()
    nums = [int(a) for a in args] if args and all(a.isdigit() for a in args) else []
    me = await _user(msg) if nums and len(nums) <= 2 and all(0 < x <= MAX_AMOUNT for x in nums) else None
    if me:
        u, reply = msg.from_user, msg.reply_to_message
        if reply and getattr(reply, "forum_topic_created", None):  # mavzuli guruh: mavzu sarlavhasi - reply emas
            reply = None
        target = reply.from_user if reply and not getattr(reply, "sender_chat", None) else None  # kanal posti - odam emas
        if len(nums) == 1 and target and not target.is_bot and target.id != u.id:
            await db.upsert_user(target.id, target.full_name, target.username)
            if await db.transfer(u.id, target.id, nums[0], cur):
                await send(bot, msg.chat.id, texts.transfer_done(u.full_name, u.id, target.full_name, target.id,
                                                                 nums[0], cur))
            else:  # jim qolmasin: buyruq o'chadi, odam nima bo'lganini bilmay qoladi
                await answer_me(msg, texts.NO_DIAMONDS if cur == "diamonds" else texts.NO_MONEY)
        elif len(nums) == 1 and not reply or len(nums) == 2 and nums[1] <= nums[0]:
            per = nums[-1]
            parts = nums[0] // per
            gid = await db.create_giveaway(msg.chat.id, u.id, per, parts, cur)
            if not gid:
                await answer_me(msg, texts.NO_DIAMONDS if cur == "diamonds" else texts.NO_MONEY)
            else:
                kb = Kb(inline_keyboard=[[Btn(text=texts.GIVEAWAY_BTN, callback_data=f"g:{gid}")]])
                m = await send(bot, msg.chat.id, texts.giveaway(u.full_name, u.id, per, parts, (), cur), kb)
                if m:
                    _shown[gid] = time.monotonic()  # await dan oldin: birinchi bosish bundan keyin keladi
                    # tarqatma tepada qadalib turadi, tugagach pindan olinadi (_refresh_giveaway)
                    await _call(bot.pin_chat_message, msg.chat.id, m.message_id, disable_notification=True)
                    await db.set_giveaway_msg(gid, m.message_id)
                    spawn(expire_giveaway(bot, gid, texts.GIVEAWAY_TTL_MIN * 60))


@router.callback_query(F.data.startswith("g:"))
async def cb_giveaway(cq: CallbackQuery, bot: Bot):
    gid = int(cq.data[2:])
    me = await _user(cq)
    key = (gid, cq.from_user.id)
    tester = cq.from_user.id in config.ADMIN_IDS and cq.message.chat.id in config.TEST_CHATS  # 🧪 faqat sinov guruhida
    if not tester and (key in _early or time.monotonic() - _shown.get(gid, 0) < config.CLAIM_DELAY):
        _early.add(key)  # keyin qayta bosib ham ololmaydi
        return await alert(cq, texts.GIVEAWAY_EARLY)
    # ochiq guruhda a'zo bo'lmagan ham xabarni ko'radi: tarqatma faqat a'zolarga (xato bo'lsa ham bermaymiz)
    if not in_chat(await _call(bot.get_chat_member, cq.message.chat.id, cq.from_user.id)):
        return await alert(cq, texts.GIVEAWAY_MEMBERS)
    if me and (n := await db.week_games(gid, me.telegram_id)) < config.CLAIM_GAMES:
        return await cq.answer(texts.giveaway_games(n), show_alert=True)  # aynan popup (egasining talabi), alert() emas
    g = await db.claim(gid, cq.from_user.id) if me else None
    if not g:  # oyna bo'lib chiqadi: olgan bo'lsa - shuni, bo'lmasa - tugagan
        took = any(uid == cq.from_user.id for uid, _ in await db.giveaway_takers(gid))
        return await alert(cq, texts.GIVEAWAY_TAKEN if took else texts.GIVEAWAY_NO)
    await alert(cq, texts.GIVEAWAY_GOT.format(g.per, texts.CUR[g.currency or "dollars"]))
    if gid not in _refresh:  # ko'p bosilganda 3 s da bir marta tahrirlash (guruh limiti)
        _refresh[gid] = asyncio.create_task(_refresh_giveaway(bot, cq.message.chat.id, cq.message.message_id, gid))


async def _refresh_giveaway(bot: Bot, chat_id: int, msg_id: int, gid: int) -> None:
    try:
        await asyncio.sleep(3)
        g = await db.get_giveaway(gid)
        sender = await db.get_user(g.sender_id)
        kb = None if g.left <= 0 else Kb(inline_keyboard=[[Btn(text=f"{texts.GIVEAWAY_BTN} ({g.left})",
                                                               callback_data=f"g:{gid}")]])
        await edit(bot, chat_id, msg_id, texts.giveaway(sender.full_name if sender else "?", g.sender_id,
                                                        g.per, g.parts, await db.giveaway_takers(gid),
                                                        g.currency or "dollars"), kb)
        if g.left <= 0:
            await _call(bot.unpin_chat_message, chat_id, message_id=msg_id)
    finally:
        _refresh.pop(gid, None)


async def expire_giveaway(bot: Bot, gid: int, delay: float) -> None:
    """Muddat tugadi: olinmagan ulushlar yo'qoladi, xabar tugmasiz qoladi va pindan olinadi."""
    await asyncio.sleep(max(0.0, delay))
    _shown.pop(gid, None)  # muddat o'tdi: avto-bosish yozuvlari endi kerak emas
    _early.difference_update({k for k in _early if k[0] == gid})
    for _ in range(5):  # shu payt kimdir olayotgan bo'lsa, qayta urinish
        g, refund = await db.close_giveaway(gid)
        if refund >= 0:
            break
        await asyncio.sleep(1)
    if not g or refund <= 0:
        return
    if g.msg_id:
        sender = await db.get_user(g.sender_id)
        cur = g.currency or "dollars"
        text = texts.giveaway(sender.full_name if sender else "?", g.sender_id, g.per, g.parts,
                              await db.giveaway_takers(gid), cur)
        await edit(bot, g.chat_id, g.msg_id, texts.giveaway_closed(text, cur), None)
        await _call(bot.unpin_chat_message, g.chat_id, message_id=g.msg_id)


async def restore_giveaways(bot: Bot) -> None:
    """Qayta ishga tushishda ochiq tarqatmalarning muddat taymerlari tiklanadi."""
    ttl = texts.GIVEAWAY_TTL_MIN * 60
    for g in await db.open_giveaways():
        left = ttl - (db.now() - db._aware(g.created_at)).total_seconds()
        spawn(expire_giveaway(bot, g.id, left))


# ---------- para ----------
async def _couple_target(msg: Message, command: CommandObject):
    """Reply, @username yoki ismga bog'langan mention. (uid, ism) yoki None."""
    if msg.reply_to_message and msg.reply_to_message.from_user:
        t = msg.reply_to_message.from_user
        return None if t.is_bot or getattr(msg.reply_to_message, "sender_chat", None) else (t.id, t.full_name)
    for ent in msg.entities or []:
        if ent.type == "text_mention" and ent.user and not ent.user.is_bot:
            return ent.user.id, ent.user.full_name
    arg = (command.args or "").strip()
    if arg.startswith("@") and (u := await db.user_by_username(arg)):
        return u.telegram_id, u.full_name
    return None


async def _name(uid: int) -> str:
    u = await db.get_user(uid)
    return u.full_name if u else "?"


@router.message(Command("couple"))
async def cmd_couple(msg: Message, bot: Bot, command: CommandObject):
    me = await _user(msg)
    if not me:
        return
    target = await _couple_target(msg, command)
    if not target:
        return await msg.reply(texts.COUPLE_HOW if not command.args else texts.COUPLE_NOT_FOUND)
    uid, name = target
    if uid == me.telegram_id:
        return await msg.reply(texts.COUPLE_SELF)
    if await db.partner(me.telegram_id):
        return await msg.reply(texts.COUPLE_YOU_TAKEN)
    if await db.partner(uid):
        return await msg.reply(texts.COUPLE_THEY_TAKEN)
    kb = Kb(inline_keyboard=[[
        Btn(text="✅ Tasdiqlash", callback_data=f"cp:{me.telegram_id}:{uid}:1"),
        Btn(text="❌ Bekor qilish", callback_data=f"cp:{me.telegram_id}:{uid}:0")]])
    await send(bot, msg.chat.id, texts.couple_request(me.telegram_id, me.full_name, uid, name), kb)


@router.callback_query(F.data.startswith("cp:"))
async def cb_couple(cq: CallbackQuery, bot: Bot):
    _, a, b, yes = cq.data.split(":")
    a, b = int(a), int(b)
    if cq.from_user.id != b:
        return await alert(cq, texts.COUPLE_NOT_YOU)
    if not await _user(cq):
        return await cq.answer()
    if yes != "1":
        text = texts.couple_rejected(b, cq.from_user.full_name)
    elif await db.make_couple(a, b):
        text = texts.couple_made(a, await _name(a), b, cq.from_user.full_name)
    else:
        return await alert(cq, texts.COUPLE_FAILED)
    await cq.answer()
    await edit(bot, cq.message.chat.id, cq.message.message_id, text)


@router.callback_query(F.data.startswith("gd:"))
async def cb_gender(cq: CallbackQuery, bot: Bot):
    """💞 Paralar o'yini ro'yxati: guruhdagi (faqat o'ziga ko'rinadigan) jins tanlovi; xabar o'chadi."""
    _, chat, g = cq.data.split(":")
    chat, uid = int(chat), cq.from_user.id
    r = RUNNERS.get(chat)
    ok = bool(r and r.couple and not r.game and any(u == uid for u, _ in r.members) and g in texts.GENDER_BTN)
    if ok:
        r.genders[uid] = g
        await db.set_gender(uid, g)  # keyingi o'yinlarda qayta so'ralmaydi
    await cq.answer(texts.GENDER_SAVED if ok else None)
    if eid := getattr(cq.message, "ephemeral_message_id", None):
        await _call(bot.delete_ephemeral_message, chat_id=chat, receiver_user_id=uid, ephemeral_message_id=eid)
    elif getattr(cq.message, "message_id", 0):
        await _call(cq.message.delete)


@router.callback_query(F.data.startswith("po:"))
async def cb_pair_offer(cq: CallbackQuery, bot: Bot):
    """Paralar o'yinidan keyingi taklif: ikkalasi ✅ bossa - para, guruhga /couple dagidek xabar."""
    _, a, b, yes = cq.data.split(":")
    a, b, me = int(a), int(b), cq.from_user.id
    if me not in (a, b):
        return await cq.answer()
    mid = cq.message.message_id
    o = OFFERS.get((a, b))
    await cq.answer()
    if not o:
        return await edit(bot, me, mid, texts.PAIR_OFFER_GONE)
    if yes != "1":
        OFFERS.pop((a, b), None)
        return await edit(bot, me, mid, texts.PAIR_OFFER_NO)
    o["yes"].add(me)
    if o["yes"] != {a, b}:
        return await edit(bot, me, mid, texts.PAIR_OFFER_WAIT)
    OFFERS.pop((a, b), None)
    if not await db.make_couple(a, b):
        return await edit(bot, me, mid, texts.COUPLE_FAILED)
    text = texts.couple_made(a, await _name(a), b, await _name(b))
    await edit(bot, me, mid, text)
    await send(bot, b if me == a else a, text)
    await send(bot, o["chat"], text)


@router.message(Command("uncouple"))
async def cmd_uncouple(msg: Message):
    me = await _user(msg)
    if not me:
        return
    lock = await db.couple_lock()  # hazil qulfi: bazadagi qator o'chirilguncha bu juft uzolmaydi
    if lock and {me.telegram_id, await db.partner(me.telegram_id)} == lock:
        return await msg.reply(texts.COUPLE_LOCKED)
    p = await db.break_couple(me.telegram_id)
    if not p:
        return await msg.reply(texts.COUPLE_NONE)
    await msg.reply(texts.couple_broken(me.telegram_id, me.full_name, p, await _name(p)))


@router.message(Command("mepro"))
async def cmd_mepro(msg: Message):
    """Pro kartochkasi: guruhda hammaga (reply), botda - o'ziga. Pro bo'lmasa - "Pro olish" tugmasi."""
    u = await _user(msg)
    if not u:
        return
    kb = None
    if not pro.is_pro(u.telegram_id) and not pro.is_owner(u.telegram_id):
        btn = (Btn(text=texts.MEPRO_BTN, callback_data="m:pro", icon_custom_emoji_id=pro.BADGE_ID)
               if msg.chat.type == "private" else
               Btn(text=texts.MEPRO_BTN, url=bot_link("pro"), icon_custom_emoji_id=pro.BADGE_ID))
        kb = Kb(inline_keyboard=[[btn]])
    await msg.reply(texts.mepro(u.telegram_id, u.full_name, u.games, u.wins, u.diamonds), reply_markup=kb)


@router.message(Command("mycouple"))
async def cmd_mycouple(msg: Message):
    me = await _user(msg)
    if not me:
        return
    p = await db.partner(me.telegram_id)
    if not p:
        return await msg.reply(texts.COUPLE_NONE)
    await msg.reply(texts.couple_show(me.telegram_id, me.full_name, p, await _name(p)))  # para - hammaga ko'rinadi


@router.message(Command("profile", "shop", "role", "pro", "nickname", "paysupport"), GROUPS)
async def cmd_pm_only(msg: Message):
    """Faqat botning shaxsiy chatidagi buyruq guruhda yozilsa - yo'l-yo'riq faqat yozganga."""
    await answer_me(msg, texts.PM_ONLY, Kb(inline_keyboard=[[Btn(text="🤖 Botga o'tish", url=bot_link())]]))


@router.message(Command("players"), GROUPS)
async def cmd_players(msg: Message):
    r = RUNNERS.get(msg.chat.id)
    if r and r.game:
        await answer_me(msg, texts.players(r.game))
    elif r:
        await answer_me(msg, r._lobby_text())
    else:
        await answer_me(msg, "🎮 Hozir o'yin yo'q. /game bilan boshlang!")

@router.callback_query(F.data.startswith("v:"))
async def cb_vote(cq: CallbackQuery):
    """Ovoz berish botning shaxsiy chatida."""
    _, gid, day, target = cq.data.split(":")
    r = PLAYING.get(cq.from_user.id)
    if _stale(r, gid, day, VOTING):
        return await _late(cq, texts.LATE_VOTE)
    if not await r.on_vote(cq.from_user.id, int(day), int(target)):
        if r.game and r.game.day == int(day) and cq.from_user.id in r.game.votes:
            return await cq.answer("✅ Ovozingiz allaqachon qabul qilingan")
        return await cq.answer("❌ Ovoz bera olmaysiz")
    t = r.game.get(int(target)) if int(target) else None
    via = await cq_edit(cq, r, texts.vote_chosen(texts.mention(t.uid, t.name) if t else None))
    await r.drop_prompt(cq.from_user.id, via)
    await cq.answer()


# ============ SHAXSIY CHAT ============
async def _user(msg_or_cq) -> db.User | None:
    if getattr(msg_or_cq, "sender_chat", None):  # yashirin admin/kanal - soxta umumiy foydalanuvchi
        return None
    u = msg_or_cq.from_user
    user = await db.upsert_user(u.id, u.full_name, u.username)
    return None if user.banned else user


@router.message(CommandStart(), PRIVATE)
async def cmd_start(msg: Message, bot: Bot, command: CommandObject):
    arg = command.args or ""
    is_new = await db.get_user(msg.from_user.id) is None
    if not await _user(msg):
        return await msg.answer(texts.BANNED)
    if is_new and arg.startswith("ref") and arg[3:].isdigit() and int(arg[3:]) != msg.from_user.id:
        inviter = int(arg[3:])
        if await db.get_user(inviter):  # bonus darhol: do'st botga kirishi bilan (bir marta, pay_referrals)
            await db.set_referrer(msg.from_user.id, inviter)
            for who, name in await db.pay_referrals([msg.from_user.id]):
                await send(bot, who, texts.ref_bonus(name))
    if arg == "panel":
        return await send_panel_link(msg)
    if arg == "pro":  # guruhdagi /mepro "Pro olish" tugmasi
        return await cmd_pro(msg)
    if arg == "gift" and (await db.gift_status(msg.from_user.id))[0] == "ready":  # guruhga yuborilgan sovg'a plakati tugmasi
        return await send(bot, msg.chat.id, texts.GIFT_PM, gift_kb())
    if arg.startswith("join"):
        u = await db.get_user(msg.from_user.id)
        if u and u.dollars <= config.DEBT_LIMIT:
            return await msg.answer(texts.debt_block(u.dollars))
        rest, side = arg[4:], None
        for s, code in JOIN_CODE.items():  # ⚪⚫ joinoq<chat> / joinqr<chat>
            if rest.startswith(code):
                rest, side = rest[len(code):], s
        r = RUNNERS.get(int(rest)) if rest.lstrip("-").isdigit() else None
        p = await db.partner(msg.from_user.id) if r and r.couple and not r.game else None
        if p:
            r.partners[msg.from_user.id] = p  # 💞 /couple jufti bilan juft; parasi yo'qqa o'yinda tasodifiy juft
        res = r.join(msg.from_user.id, msg.from_user.full_name, side) if r else texts.NO_LOBBY
        await msg.answer(res)
        if res == texts.JOINED and r.couple and not p and u and u.gender:  # avval tanlagan - eslab qolingan
            r.genders[msg.from_user.id] = u.gender
        elif res == texts.JOINED and r.couple and not p and msg.from_user.id not in r.genders:  # parasizga bir marta
            await send_eph(bot, r.chat_id, msg.from_user.id, texts.GENDER_ASK, Kb(inline_keyboard=[[
                Btn(text=t, callback_data=f"gd:{r.chat_id}:{g}") for g, t in texts.GENDER_BTN.items()]]))
        return
    await msg.answer(texts.welcome(), reply_markup=start_kb(msg.from_user.id))


def start_kb(uid: int | None = None) -> Kb:
    if uid is not None:
        MENU_FROM[uid] = "home"
    rows = [[add_btn("🎮 O'yinni guruhingizga qo'shing")],
            [Btn(text="🏆 Reyting", callback_data="m:top")]]
    # guruh topolmaganlar uchun: qo'lda tanlangan guruhlar (config.FEATURED_GROUPS), bosilsa guruh ochiladi
    rows += [[Btn(text=name, url=url)] for name, url in config.FEATURED_GROUPS]
    if config.NEWS_URL:
        rows.append([Btn(text="📰 Yangiliklar", url=config.NEWS_URL)])
    rows += [[Btn(text="🎭 Rollar", callback_data="m:rules"), Btn(text="🛒 Do'kon", callback_data="m:shop")],
             [Btn(text="👤 Mening profilim", callback_data="m:profile")], [pro_btn()]]
    if uid is not None:
        rows.append([invite_btn(uid)])
    return Kb(inline_keyboard=rows)


def invite_result(uid: int, name: str):
    """Taklif kartasi: rasm (panel /static/invite.jpg) + matn + taklif havolali tugma; https manzil yo'q - rasmsiz."""
    kb = bold_kb(Kb(inline_keyboard=[[Btn(text=texts.INVITE_PLAY, url=bot_link(f"ref{uid}"))],
                                     [add_btn(texts.INVITE_ADD)]]))
    card = dict(id="invite", title=texts.INVITE_TITLE, description=texts.INVITE_ABOUT, reply_markup=kb)
    text = texts.invite_card(uid, name)
    if config.PANEL_URL.startswith("https://"):
        pic = f"{config.PANEL_URL}/static/invite.jpg"
        return InlineQueryResultPhoto(photo_url=pic, thumbnail_url=pic, photo_width=1280, photo_height=720,
                                      caption=text, parse_mode="HTML", **card)
    return InlineQueryResultArticle(input_message_content=InputTextMessageContent(
        message_text=text, parse_mode="HTML"), **card)


@router.inline_query()
async def on_inline(q: InlineQuery):
    """@bot ... istalgan chatda: yozilgan matndan qat'i nazar bitta natija - do'stni taklif qilish kartasi."""
    runner.INLINE = True  # so'rov keldi - demak rejim yoqilgan: tugma qayta ishga tushirmasdan ham yangisiga o'tadi
    await q.answer([invite_result(q.from_user.id, q.from_user.full_name)], cache_time=60, is_personal=True)


@router.callback_query(F.data.startswith("m:"))
async def cb_menu(cq: CallbackQuery):
    """Bosh menyu bo'limlari o'sha xabarning o'zida ochiladi, ⬅️ Orqaga bilan menyuga qaytiladi."""
    what = cq.data[2:]
    back = Kb(inline_keyboard=[[back_btn()]])
    ASK.pop(cq.from_user.id, None)  # boshqa bo'limga o'tdi - kutilayotgan javob bekor
    if what == "back":  # Do'kon/Pro dan: kelgan joyiga (bosh menyu yoki profil)
        what = MENU_FROM.get(cq.from_user.id, "home")
    if what == "home":
        await show(cq, texts.welcome(), start_kb(cq.from_user.id))
    elif what == "rules":
        await show(cq, texts.ROLES_MENU, role_menu_kb())
    elif what == "pro":
        await show(cq, texts.pro_info(cq.from_user.id), pro_kb())
    elif what in ("top", "topall"):  # oylik mavsum (standart) yoki umumiy
        await show(cq, *await top_view(cq.from_user.id, monthly=what == "top"))
    elif what == "topgroups":
        await show(cq, await top_groups_text(getattr(cq, "bot", None)), Kb(inline_keyboard=[
            [Btn(text=texts.TOP_MONTH_BTN, callback_data="m:top"), Btn(text=texts.TOP_ALL_BTN, callback_data="m:topall")],
            [Btn(text=texts.BACK_BTN, callback_data="m:top")]]))  # Reyting ichidan ochiladi - unga qaytadi
    elif what in ("buy", "gem") and config.DIAMONDS_OFF:
        return await alert(cq, texts.DIAMONDS_OFF)
    elif what == "buy":
        btns = [Btn(text=f"💵 {d} — {n}💎", callback_data=f"xd:{n}") for n, d in config.DOLLAR_PACKS.items()]
        await show(cq, texts.BUY_DOLLARS, Kb(inline_keyboard=grid(btns, 2) + [[prof_back()]]))
    elif what == "gem":
        await show(cq, texts.GEM_WHO, Kb(inline_keyboard=[[Btn(text=texts.SELF_BTN, callback_data="gm:me"),
                                                          Btn(text=texts.OTHER_BTN, callback_data="gm:to")],
                                                         [prof_back()]]))
    elif what == "groups":
        await show(cq, await top_groups_text(getattr(cq, "bot", None)), Kb(inline_keyboard=[[prof_back()]]))
    elif what in ("pay", "gift"):
        if not (u := await _user(cq)):
            return await alert(cq, texts.BANNED)
        kb = Kb(inline_keyboard=[[prof_back()]])
        ASK[u.telegram_id] = "dollars" if what == "pay" else "diamonds"
        await show(cq, texts.ask_send(ASK[u.telegram_id]), kb)
    elif what in ("profile", "shop"):
        if not (u := await _user(cq)):
            return await alert(cq, texts.BANNED)
        if what == "shop":
            await show(cq, texts.shop(u.dollars, u.telegram_id, u.diamonds), shop_kb(u.telegram_id))
        else:
            inv = await db.inventory(u.telegram_id)
            await show(cq, texts.profile(u, inv), profile_kb(inv, u.telegram_id))
    await cq.answer()


async def show(cq: CallbackQuery, text: str, kb: Kb) -> None:
    """Xabarni joyida almashtiradi; tahrirlab bo'lmasa (eski yoki media xabar) - yangisini yuboradi."""
    try:
        await cq.message.edit_text(text, reply_markup=kb, disable_web_page_preview=True)  # havola kartochkasi chiqmasin
    except TelegramBadRequest as e:
        if "not modified" not in str(e):
            await cq.message.answer(text, reply_markup=kb, disable_web_page_preview=True)
            if (getattr(cq.message, "model_extra", None) or {}).get("widget"):  # to'lov kartasidan "Orqaga"
                await _call(cq.message.delete)


# ---------- hamyon: Xarid, Olmos (Stars), yuborish ----------
ASK: dict[int, str] = {}  # uid -> keyingi xabarda kutilgan javob: "to" (sovg'a kimga) | "dollars" / "diamonds" (kimga, qancha)


def prof_back() -> Btn:
    return Btn(text=texts.BACK_BTN, callback_data="m:profile")


def card_btn(tier: int) -> Btn:
    """Pro karta orqali: olmosdagi kabi to'lov kartasi (cb_pro_card), narxi texts.card_note da."""
    return Btn(text=texts.CARD_BTN, callback_data=f"pc:{tier}")


def stars_kb(target: int = 0) -> Kb:
    """target: 0 - o'zim uchun, aks holda sovg'a oluvchi. Orqaga - karta paketlariga."""
    btns = [Btn(text=f"💎 {n} = {s} ⭐", callback_data=f"gs:{n}:{target}") for n, s in config.DIAMOND_STARS.items()]
    return Kb(inline_keyboard=grid(btns, 2) + [[Btn(text=texts.BACK_BTN, callback_data=f"gp:{target}")]])


def gem_shop_kb(target: int = 0) -> Kb:
    """💎 OLMOS DO'KONI: karta paketlari (so'm), Stars, orqaga."""
    btns = [Btn(text=f"💎 {n} - {texts.som(s)} so'm", callback_data=f"gc:{n}:{target}")
            for n, s in config.DIAMOND_SUM.items()]
    return Kb(inline_keyboard=grid(btns, 2) + [[Btn(text=texts.STARS_PAY_BTN, callback_data=f"gx:{target}")],
                                               [Btn(text=texts.BACK_BTN, callback_data="m:gem")]])


def order_kb(o, copy: bool = True) -> Kb:
    """copy=False - to'lov kartasi (vidjet) ostida: nusxa tugmalari kartaning o'zida."""
    cards = config.cards() if copy else {}
    copy = [[Btn(text=label, copy_text=CopyTextButton(text=cards[k]["n"]))]
            for k, label in (("uz", texts.COPY_CARD_BTN), ("xorij", texts.COPY_CARD_ABROAD_BTN)) if k in cards]
    return Kb(inline_keyboard=copy + [[Btn(text=texts.CANCEL_ORDER_BTN, callback_data=f"ox:{o.id}")],
                                      [Btn(text=texts.BACK_BTN, callback_data=_back_data(o))]])


def _back_data(o) -> str:
    """Buyurtmadan orqaga: Pro - o'sha daraja ekraniga, olmos - karta paketlariga (o'zim / do'stim)."""
    if getattr(o, "pro_tier", None):
        return f"pt:{o.pro_tier}"
    return f"gp:{0 if o.target == o.payer else o.target}"


async def _plain_name(target: int) -> str | None:
    """Sovg'a oluvchining ismi karta uchun (oddiy matn, textContent); o'zim uchun - None."""
    t = await db.get_user(target) if target else None
    return pro.name(t.telegram_id, t.full_name).replace(texts.USER_MARK, "") if t else None


async def _order_card(cq: CallbackQuery, o, target: int) -> bool:
    """To'lov kartasi (vidjet) yangi xabar bo'lib, menyu xabari o'chadi. False - vidjet chiqmadi (matnli ekran)."""
    mid = await vidjet.send(cq.bot, cq.message.chat.id, vidjet.holat(o, await _plain_name(target)),
                            texts.PRO_CARD_CAPTION if o.pro_tier else texts.CARD_CAPTION, order_kb(o, copy=False))
    if not mid:
        return False
    await db.set_order_msg(o.id, mid)
    await _call(cq.message.delete)
    return True


async def _card_state(bot, o, status: str, reason: str = "") -> None:
    """To'lovchidagi kartaning holati (chek keldi, tasdiq, rad, bekor). Karta yo'q bo'lsa - hech narsa."""
    if o.msg_id:
        o.status = status
        await vidjet.update(bot, o.payer, o.msg_id, vidjet.holat(
            o, await _plain_name(0 if o.target == o.payer else o.target), reason))


async def _gift_name(target: int) -> str | None | bool:
    """Sovg'a oluvchining ismi (mention); o'zim uchun - None; topilmasa - False."""
    if not target:
        return None
    t = await db.get_user(target)
    return texts.mention(t.telegram_id, t.full_name) if t else False


@router.callback_query(F.data.startswith(("gc:", "gx:", "gp:", "ox:")))
async def cb_card(cq: CallbackQuery):
    """Olmos: gp - karta paketlari, gx - Stars paketlari, gc:<olmos>:<target> - karta buyurtmasi (keyin bot
    chek kutadi: on_check), ox:<id> - bekor qilish."""
    if not await _user(cq):
        return await alert(cq, texts.BANNED)
    if config.DIAMONDS_OFF:
        return await alert(cq, texts.DIAMONDS_OFF)
    uid = cq.from_user.id
    kind, _, rest = cq.data.partition(":")
    if kind in ("gp", "gx", "gc"):
        n, _, target = rest.rpartition(":") if kind == "gc" else ("", "", rest)
        target = int(target) if target.isdigit() else 0
        if (name := await _gift_name(target)) is False:
            return await alert(cq, texts.WALLET_NO_USER)
        if kind == "gp":
            await show(cq, texts.gem_shop(name), gem_shop_kb(target))
        elif kind == "gx":
            await show(cq, texts.stars_menu(name), stars_kb(target))
        elif not config.cards():
            return await alert(cq, texts.card_off())
        elif n.isdigit() and (o := await db.create_card_order(uid, target or uid, int(n))):
            ASK[uid] = f"chek:{o.id}"  # endi shu yerga yuborilgan rasm - shu buyurtma cheki
            if not await _order_card(cq, o, target):
                await show(cq, texts.card_pay(o, config.cards(), name), order_kb(o))
        return await cq.answer()
    o = await db.get_card_order(int(rest)) if rest.isdigit() else None
    if not o or o.payer != uid:
        return await cq.answer()
    if not await db.move_card_order(o.id, "new", "cancelled"):
        return await alert(cq, texts.ORDER_DONE_ALREADY)
    if ASK.get(uid) == f"chek:{o.id}":
        del ASK[uid]
    if o.msg_id and getattr(cq.message, "message_id", None) == o.msg_id:  # to'lov kartasining o'zida
        await _card_state(cq.bot, o, "cancelled")
        await _call(cq.message.edit_reply_markup, reply_markup=_order_back(o))
        return await cq.answer(texts.ORDER_CANCELLED_SHORT)
    await show(cq, texts.ORDER_CANCELLED, _order_back(o))
    await cq.answer()


def _order_back(o) -> Kb:
    return Kb(inline_keyboard=[[Btn(text=texts.BACK_BTN, callback_data=_back_data(o))]])


def admin_order_kb(oid: int) -> Kb:
    why = [Btn(text=texts.REJECT_WHY[k], callback_data=f"oa:{oid}:{k}") for k in texts.REJECT_WHY]
    return Kb(inline_keyboard=[[Btn(text=texts.APPROVE_BTN, callback_data=f"oa:{oid}:1")], why[:2], why[2:]])


@router.message(PRIVATE, F.photo | F.document)
async def on_check(msg: Message):
    """Karta to'lovi cheki: buyurtma ekranidan keyin yuborilgan rasm/fayl adminlarga ma'lumot bilan boradi."""
    # Buyurtma bazadan olinadi: ASK xotirada, deploy/restartdan keyin yo'qoladi - chek baribir qabul qilinsin
    uid = msg.from_user.id
    asked = ASK.get(uid, "").startswith("chek:")
    if asked:
        del ASK[uid]
    o = await db.open_card_order(uid)
    if not o:  # chek kutilmayapti: oddiy rasm - e'tiborsiz
        return
    if (db.now() - db._aware(o.created_at)).total_seconds() >= config.CARD_ORDER_MIN * 60:  # vaqt o'tdi
        await db.move_card_order(o.id, "new", "expired")
        return await msg.answer(texts.order_expired(), reply_markup=_order_back(o)) if asked else None
    f = msg.photo[-1] if msg.photo else msg.document
    if not await db.move_card_order(o.id, "new", "paid", check_file=f.file_id, check_uid=f.file_unique_id):
        return
    await msg.answer(texts.order_wait(o), reply_markup=_order_back(o))
    await _card_state(msg.bot, o, "paid")
    name = await _gift_name(0 if o.target == uid else o.target)
    caption = texts.order_admin(o, texts.mention(uid, msg.from_user.full_name), msg.from_user.username, name or None,
                                await db.check_used(f.file_unique_id, o.id))
    caption = caption.replace(texts.USER_MARK, "")  # PremiumEmoji ham oladi; bu - zaxira (middleware'siz chaqiruvlar)
    send_file = msg.bot.send_photo if msg.photo else msg.bot.send_document
    delivered = 0
    if config.ORDERS_CHAT:  # cheklar guruhi (/cheklar): bot bilan shaxsiy chat chalkashmaydi
        delivered = bool(await _call(send_file, config.ORDERS_CHAT, f.file_id, caption=caption,
                                     reply_markup=admin_order_kb(o.id)))
    if not delivered:  # guruh yo'q yoki yetmadi (bot chiqarilgan) - har bir egaga shaxsiy
        for admin in config.ADMIN_IDS:
            delivered += bool(await _call(send_file, admin, f.file_id, caption=caption, reply_markup=admin_order_kb(o.id)))
    if not delivered:  # hech bir adminga yetmadi: foydalanuvchi kutib qolmasin
        log.error("karta cheki adminga yetmadi: order=%s", o.id)
        await msg.answer(texts.check_not_delivered(o))


@router.callback_query(F.data.startswith(("xd:", "gm:", "gs:")))
async def cb_wallet(cq: CallbackQuery):
    """xd:<olmos> - dollar paketi; gm:me / gm:to - kim uchun olmos; gs:<olmos>:<target> - Stars hisob-fakturasi."""
    if not await _user(cq):
        return await alert(cq, texts.BANNED)
    if config.DIAMONDS_OFF:
        return await alert(cq, texts.DIAMONDS_OFF)
    uid = cq.from_user.id
    kind, _, rest = cq.data.partition(":")
    if kind == "xd":
        n = int(rest) if rest.isdigit() else 0
        if not await db.buy_dollars(uid, n):
            return await alert(cq, texts.NO_DIAMONDS)
        return await alert(cq, texts.dollars_bought(n, config.DOLLAR_PACKS[n]))
    if kind == "gm":
        if rest == "to":
            ASK[uid] = "to"
            await show(cq, texts.ASK_TO, Kb(inline_keyboard=[[Btn(text=texts.BACK_BTN, callback_data="m:gem")]]))
        else:
            await show(cq, texts.gem_shop(), gem_shop_kb())
        return await cq.answer()
    n, _, target = rest.partition(":")
    if not (n.isdigit() and int(n) in config.DIAMOND_STARS and target.isdigit()):
        return await cq.answer()
    n, target = int(n), int(target)
    if target and not await db.get_user(target):
        return await alert(cq, texts.WALLET_NO_USER)
    await _call(cq.bot.send_invoice, chat_id=uid, title=f"{n} olmos" + (" (sovg'a)" if target else ""),
                description=f"Admiral Mafia: {n} 💎 olmos" + (" do'stingizga sovg'a." if target else " hisobingizga."),
                payload=f"dm:{n}:{target}", currency="XTR",
                prices=[LabeledPrice(label=f"{n} olmos", amount=config.DIAMOND_STARS[n])])
    await cq.answer()


async def _find_user(s: str) -> db.User | None:
    return await db.get_user(int(s)) if s.isdigit() else await db.user_by_username(s)


async def _answer_ask(msg: Message, ask: str) -> None:
    uid, parts = msg.from_user.id, msg.text.split()
    if ask.startswith("chek:"):  # chek o'rniga matn yozdi - hali ham chek kutiladi
        ASK[uid] = ask
        return await msg.answer(texts.CHECK_NEED_PHOTO)
    if ask == "to":
        t = await _find_user(parts[0]) if len(parts) == 1 else None
        if not t:
            return await msg.answer(texts.WALLET_NO_USER)
        target = 0 if t.telegram_id == uid else t.telegram_id
        return await msg.answer(texts.gem_shop(texts.mention(t.telegram_id, t.full_name) if target else None),
                                reply_markup=gem_shop_kb(target))
    if len(parts) != 2 or not parts[1].isdigit() or not 0 < int(parts[1]) <= MAX_AMOUNT:
        return await msg.answer(texts.WALLET_FORMAT)
    if not (t := await _find_user(parts[0])):
        return await msg.answer(texts.WALLET_NO_USER)
    if t.telegram_id == uid:
        return await msg.answer(texts.WALLET_SELF)
    if not (me := await _user(msg)):
        return await msg.answer(texts.BANNED)
    n = int(parts[1])
    if not await db.transfer(uid, t.telegram_id, n, ask):
        return await msg.answer(texts.NO_MONEY if ask == "dollars" else texts.NO_DIAMONDS)
    await msg.answer(texts.sent_ok(texts.mention(t.telegram_id, t.full_name), n, ask))
    await send(msg.bot, t.telegram_id, texts.got_money(texts.mention(uid, me.full_name), n, ask))


def shop_kb(uid: int | None = None) -> Kb:
    price = (lambda p: pro.price(uid, p)) if uid is not None else (lambda p: p)  # PRO: -25%
    rows = [[Btn(text=f"{texts.ITEMS[i]} ({price(p)}💵)", callback_data=f"b:{i}")]
            for i, p in config.SHOP.items() if i not in config.SHOP_OFF]
    rows += [[Btn(text=f"{texts.ITEMS[i]} ({p}💎)", callback_data=f"b:{i}")]
             for i, p in config.SHOP_GEMS.items()]
    rows.append([Btn(text=texts.ROLE_SHOP_BTN, callback_data="shoproles")])
    return Kb(inline_keyboard=rows + [[menu_back()]])


def roles_shop_kb() -> Kb:
    btns = [Btn(text=f"{ROLES[c].name} · {p}💎", callback_data=f"b:r_{c}") for c, p in config.ROLE_PICKS.items()]
    return Kb(inline_keyboard=grid(btns, 2) + [[Btn(text=texts.BACK_BTN, callback_data="shop")]])


def pro_kb() -> Kb:
    """Darajalar, toifa, orqaga."""
    tiers = [Btn(text=f"{texts.TIER_ICON[t]} {t}-daraja", callback_data=f"pt:{t}") for t in pro.PACKS]
    return Kb(inline_keyboard=[tiers, [Btn(text=texts.TITLE_BTN, callback_data="pt:title")], [menu_back()]])


def tier_kb(tier: int) -> Kb:
    """Bitta daraja: olmos va Stars tugmasi yonma-yon, karta, orqaga (darajalarga)."""
    dm, st = pro.PACKS[tier]
    return Kb(inline_keyboard=[[Btn(text=f"💎 {pro.DAYS} kun — {dm}", callback_data=f"pro:d:{tier}"),
                                Btn(text=f"⭐ {pro.DAYS} kun — {st}", callback_data=f"pro:s:{tier}")],
                               [card_btn(tier)], [Btn(text=texts.BACK_BTN, callback_data="m:pro")]])


def title_kb() -> Kb:
    return Kb(inline_keyboard=[[add_btn(texts.TITLE_ADD_BTN)],
                               [Btn(text=texts.TITLE_CHECK_BTN, callback_data="pt:check")],
                               [Btn(text=texts.BACK_BTN, callback_data="m:pro")]])


@router.callback_query(F.data.startswith("pt:"))
async def cb_pro_tier(cq: CallbackQuery):
    """pt:<1..3> - daraja ekrani; pt:title - guruh egasi toifasi; pt:check - toifani tekshirish."""
    what = cq.data[3:]
    if what.isdigit() and int(what) in pro.PACKS:
        await show(cq, texts.pro_tier(cq.from_user.id, int(what), cq.from_user.full_name), tier_kb(int(what)))
        return await cq.answer()
    if what == "title":
        await show(cq, texts.title_info(), title_kb())
        return await cq.answer()
    if what != "check" or not await _user(cq):
        return await cq.answer()
    if pro.title(cq.from_user.id):
        return await alert(cq, texts.TITLE_HAVE)
    title = await find_title(cq.bot, cq.from_user.id)
    if not title:
        return await alert(cq, texts.title_none())
    await db.grant_title(cq.from_user.id, title)
    await show(cq, texts.title_done(title), Kb(inline_keyboard=[[Btn(text=texts.BACK_BTN, callback_data="m:pro")]]))
    await cq.answer()


async def find_title(bot: Bot, uid: int) -> str | None:
    """Foydalanuvchi egasi (creator) bo'lgan faol katta guruh -> "<guruh nomi> Owner"."""
    for chat_id, name in await db.owner_groups():
        try:
            if ((await bot.get_chat_member(chat_id, uid)).status == "creator"
                    and await bot.get_chat_member_count(chat_id) >= config.TITLE_MEMBERS):
                return f"{pro.short(name)} Owner"  # USER belgilari: guruh nomidagi emoji premiumga aylanmaydi
        except Exception:
            continue  # bot guruhda emas yoki guruh yo'q
    return None


@router.message(Command("pro"), PRIVATE)
async def cmd_pro(msg: Message):
    if not await _user(msg):
        return await msg.answer(texts.BANNED)
    MENU_FROM[msg.from_user.id] = "home"  # /pro buyrug'i: Orqaga - bosh menyu
    await msg.answer(texts.pro_info(msg.from_user.id), reply_markup=pro_kb())


@router.callback_query(F.data.startswith("pc:"))
async def cb_pro_card(cq: CallbackQuery):
    """pc:<daraja> - Pro karta orqali: olmosdagi kabi buyurtma va to'lov kartasi (narxi pro.card_sum), chek -> admin
    tasdiqlaydi -> db.approve_card_order Pro beradi. O'zi uchun (sovg'a yo'q)."""
    tier = int(cq.data[3:]) if cq.data[3:].isdigit() else 0
    if tier not in pro.PACKS or not await _user(cq):
        return await cq.answer()
    uid = cq.from_user.id
    if pro.title(uid):
        return await alert(cq, texts.TITLE_HAVE)
    if not config.cards():
        return await alert(cq, texts.card_off())
    o = await db.create_card_order(uid, uid, 0, pro_tier=tier)
    if not o:
        return await cq.answer()
    ASK[uid] = f"chek:{o.id}"  # endi shu yerga yuborilgan rasm - shu buyurtma cheki (on_check)
    if not await _order_card(cq, o, 0):
        await show(cq, texts.card_pay(o, config.cards()), order_kb(o))
    await cq.answer()


@router.callback_query(F.data.startswith("pro:"))
async def cb_pro(cq: CallbackQuery):
    """pro:d:<daraja> - olmos bilan; pro:s:<daraja> - Telegram Stars hisob-fakturasi (pro.DAYS kun)."""
    _, how, tier = cq.data.split(":")
    tier = int(tier) if tier.isdigit() else 0
    if tier not in pro.PACKS or not await _user(cq):
        return await cq.answer()
    if pro.title(cq.from_user.id):
        return await alert(cq, texts.TITLE_HAVE)
    if how == "d" and config.DIAMONDS_OFF:
        return await alert(cq, texts.DIAMONDS_OFF)
    if how == "d":
        end = await db.buy_pro_diamonds(cq.from_user.id, tier)
        if not end:
            return await alert(cq, texts.PRO_NO_DIAMONDS)
        await show(cq, texts.pro_tier(cq.from_user.id, tier, cq.from_user.full_name), tier_kb(tier))
        return await alert(cq, f"🎉 Pro {tier} faollashdi! {pro.DAYS} kun qo'shildi.")
    stars = pro.PACKS[tier][1]
    await _call(cq.bot.send_invoice, chat_id=cq.from_user.id, title=f"Pro {tier} · {pro.DAYS} kun",
                description=f"Admiral Mafia Pro {tier}-daraja akkaunt — {pro.DAYS} kun.",
                payload=f"pro:{tier}:{pro.DAYS}", currency="XTR",
                prices=[LabeledPrice(label=f"Pro {tier} · {pro.DAYS} kun", amount=stars)])
    await cq.answer()


def _pro_payload(payload: str) -> int | None:
    """pro:<daraja>:<kun> -> daraja."""
    p = payload.split(":")
    ok = len(p) == 3 and p[0] == "pro" and p[1].isdigit() and int(p[1]) in pro.PACKS and p[2] == str(pro.DAYS)
    return int(p[1]) if ok else None


def _dm_payload(payload: str, strict: bool = True) -> tuple[int, int] | None:
    """dm:<olmos>:<target> -> (olmos, target); target 0 - to'lovchining o'zi.
    strict=False - on_paid uchun: summa pre_checkout'da tekshirilgan; shu orada paketlar o'zgargan bo'lsa ham
    (deploy) Stars yechilgan - olmos albatta tushsin."""
    p = payload.split(":")
    if (len(p) == 3 and p[0] == "dm" and p[1].isdigit() and p[2].isdigit()
            and (int(p[1]) in config.DIAMOND_STARS or not strict and 0 < int(p[1]) <= 10_000)):
        return int(p[1]), int(p[2])
    return None


@router.pre_checkout_query()
async def on_pre_checkout(q: PreCheckoutQuery):
    """Telegram to'lovdan oldin so'raydi: paket va narx mos bo'lsagina tasdiqlanadi."""
    tier, dm = _pro_payload(q.invoice_payload), _dm_payload(q.invoice_payload)
    if dm and config.DIAMONDS_OFF:
        return await q.answer(ok=False, error_message=texts.DIAMONDS_OFF)
    if q.currency == "XTR" and (
            tier and q.total_amount == pro.PACKS[tier][1]
            or dm and q.total_amount == config.DIAMOND_STARS[dm[0]] and (not dm[1] or await db.get_user(dm[1]))):
        return await q.answer(ok=True)
    await q.answer(ok=False, error_message="To'lov ma'lumoti noto'g'ri. /pro orqali qaytadan urinib ko'ring.")


@router.message(F.successful_payment)
async def on_paid(msg: Message):
    pay = msg.successful_payment
    tier, dm = _pro_payload(pay.invoice_payload), _dm_payload(pay.invoice_payload, strict=False)
    if not (tier or dm):
        return
    uid, charge = msg.from_user.id, pay.telegram_payment_charge_id
    try:
        await db.upsert_user(uid, msg.from_user.full_name, msg.from_user.username)
        if tier:
            end = await db.add_pro(uid, pro.DAYS, "stars", pay.total_amount, charge, tier)
        else:
            end = await db.add_paid_diamonds(uid, dm[1] or uid, dm[0], pay.total_amount, charge)
    except Exception:  # pul yechilgan, xarid yozilmadi: Telegram qayta yubormaydi - Stars qaytariladi
        log.exception("Stars to'lovi yozilmadi: uid=%s charge=%s payload=%s amount=%s", uid, charge,
                      pay.invoice_payload, pay.total_amount)
        try:
            await msg.bot.refund_star_payment(user_id=uid, telegram_payment_charge_id=charge)
            await msg.answer(texts.PAY_REFUNDED)
        except Exception:
            log.exception("Stars qaytarilmadi: uid=%s charge=%s", uid, charge)
            await msg.answer(texts.PAY_FAILED)
        return
    if not end:  # shu to'lov avval hisoblangan (takror xabar)
        return
    if tier:
        return await msg.answer(texts.pro_done(end, tier))
    n, target = dm
    if target and target != uid:
        t = await db.get_user(target)
        await msg.answer(texts.diamonds_paid(n, texts.mention(target, t.full_name if t else "?")))
        await send(msg.bot, target, texts.got_money(texts.mention(uid, msg.from_user.full_name), n, "diamonds"))
    else:
        await msg.answer(texts.diamonds_paid(n))


@router.message(Command("paysupport"), PRIVATE)
async def cmd_paysupport(msg: Message):
    """Telegram Stars qoidasi: raqamli mahsulot sotadigan bot to'lov yordamini ko'rsatishi shart."""
    await msg.answer(texts.pay_support())


@router.message(Command("nickname"), PRIVATE)
async def cmd_nickname(msg: Message, command: CommandObject):
    uid = msg.from_user.id
    if uid in pro.FORCED:
        return await msg.answer(texts.NICK_LOCKED)
    if pro.tier(uid) < 3:
        return await msg.answer(texts.NICK_ONLY_PRO)
    nick = " ".join((command.args or "").split())  # ortiqcha bo'shliqlar
    if not nick:
        await db.set_nickname(uid, None)
        return await msg.answer(texts.NICK_CLEARED + "\n\n" + texts.NICK_HOW)
    if err := pro.check_nick(nick):
        return await msg.answer(err)
    await db.set_nickname(uid, nick)
    await msg.answer(texts.nick_set(nick))


async def pro_reminder(bot: Bot) -> None:
    """Soatiga bir marta: 24 soat ichida tugaydigan PRO'larga eslatma (har biriga bir marta)."""
    while True:
        try:
            for uid in await db.pro_expiring(24):
                await send(bot, uid, texts.PRO_EXPIRING)
        except Exception:
            log.exception("pro eslatma")
        await asyncio.sleep(3600)


@router.message(Command("profile"), PRIVATE)
async def cmd_profile(msg: Message):
    if not (u := await _user(msg)):
        return await msg.answer(texts.BANNED)
    inv = await db.inventory(u.telegram_id)
    await msg.answer(texts.profile(u, inv), reply_markup=profile_kb(inv, u.telegram_id))


@router.message(Command("role"), PRIVATE)
async def cmd_role(msg: Message):
    r = PLAYING.get(msg.from_user.id)
    if not r or not r.game:
        return await msg.answer(texts.NO_GAME)
    for t in texts.role_msgs(r.game, msg.from_user.id):
        await msg.answer(t)


@router.message(Command("shop"), PRIVATE)
async def cmd_shop(msg: Message):
    if not (u := await _user(msg)):
        return await msg.answer(texts.BANNED)
    MENU_FROM[u.telegram_id] = "home"  # /shop buyrug'i: Orqaga - bosh menyu
    await msg.answer(texts.shop(u.dollars, u.telegram_id, u.diamonds), reply_markup=shop_kb(u.telegram_id))


async def top_view(uid: int, monthly: bool = True) -> tuple[str, Kb]:
    """Botdagi reyting: oylik mavsum yoki umumiy, pastda so'ragan odamning o'rni; Oylik/Umumiy tugmalari."""
    month = db.month_key() if monthly else None
    if monthly:
        end = db.month_range(month)[1]
        head = texts.season_head(month, max(1, -(-int((end - db.now()).total_seconds()) // 86400)))
        text = texts.top(await db.top(month=month), "Oylik reyting", await db.place(uid, month), True, head)
    else:
        text = texts.top(await db.top(), "Umumiy reyting", await db.place(uid), True)
    mark = lambda on, label: ("✅ " + label) if on else label
    kb = Kb(inline_keyboard=[[Btn(text=mark(monthly, texts.TOP_MONTH_BTN), callback_data="m:top"),
                              Btn(text=mark(not monthly, texts.TOP_ALL_BTN), callback_data="m:topall")],
                             [Btn(text=texts.TOP_GROUPS_BTN, callback_data="m:topgroups")],
                             [back_btn()]])
    return text, kb


LINK_TTL = 1800  # yopiq guruh havolasi shuncha soniyada bir Telegram'dan qayta tekshiriladi
_LINK_AT: dict[int, float] = {}


async def check_group(bot: Bot, r: dict) -> bool:
    """TOP guruhlar: bot shu guruhda adminmi (har LINK_TTL da Telegram'dan). Chiqarilgan yoki adminlikdan olingan -
    bazada bot_ok=False, ro'yxatda chiqmaydi (botni qayta admin qilishsa - on_bot_member qaytaradi, ballari saqlanadi).
    Yopiq guruh havolasi ham shu yerda yangilanadi: admin almashtirsa - asosiy havola (getChat) yangisi;
    bot "taklif qilish" huquqidan ayrilsa - u yaratgan havolalar ishlamaydi, shuning uchun "" (nom havolasiz)."""
    chat = r["chat_id"]
    if time.time() - _LINK_AT.get(chat, 0) < LINK_TTL:
        return True
    try:
        me = await bot.get_chat_member(chat, bot.id)
    except (TelegramForbiddenError, TelegramBadRequest):  # bot guruhda yo'q / guruh o'chirilgan
        me = None
    except Exception:  # tarmoq xatosi - borini qoldiramiz, keyingi safar yana tekshiriladi
        return True
    _LINK_AT[chat] = time.time()
    if getattr(me, "status", None) != "administrator":
        await db.set_bot_ok(chat, False)
        return False
    if not r["username"]:
        link = ""
        if getattr(me, "can_invite_users", False):
            info = await _call(bot.get_chat, chat)
            link = (info and info.invite_link) or r["invite"]
            if not link and (new := await _call(bot.create_chat_invite_link, chat, name="TOP guruhlar")):
                link = new.invite_link
        if link != r["invite"]:
            await db.set_invite(chat, link)
        r["invite"] = link
    return True


async def _link_groups(bot: Bot | None, rows: list[dict], limit: int = 10) -> list[dict]:
    """Bot admin bo'lgan birinchi `limit` guruh (check_group), o'rinlar qaytadan raqamlanadi."""
    out = []
    for r in rows:
        if len(out) == limit:
            break
        if not bot or await check_group(bot, r):
            out.append(r)
    for i, r in enumerate(out, 1):
        r["place"] = i
    return out


async def top_groups_text(bot: Bot | None) -> str:
    return texts.top_groups(await _link_groups(bot, await db.top_groups(None)))


@router.message(Command("topgroups"))
async def cmd_topgroups(msg: Message, bot: Bot):
    """TOP 10 guruh (kam bo'lsa - boricha): guruhda hammaga ko'rinadi (raqobat), botda - oddiy javob."""
    await send(bot, msg.chat.id, await top_groups_text(bot))  # guruh xabar limiti orqali


@router.message(Command("donate"), GROUPS)
async def cmd_donate(msg: Message, bot: Bot, command: CommandObject):
    """/donate 5 - 5 olmos shu guruh balliga (1 💎 = 2 ball). Hamma javob guruhda hammaga ko'rinadi."""
    me = await _user(msg)
    if not me:
        return
    arg = (command.args or "").strip()
    if not arg.isdigit() or not 0 < int(arg) <= MAX_AMOUNT:
        return await msg.reply(texts.DONATE_HOW)
    n = int(arg)
    await db.group_settings(msg.chat.id, msg.chat.title or "", msg.chat.username or "")  # guruh qatori va nomi
    if not await db.donate(me.telegram_id, msg.chat.id, n):
        return await msg.reply(texts.NO_DIAMONDS)
    await send(bot, msg.chat.id, texts.donated(me.telegram_id, me.full_name, n))


@router.message(Command("donate"), PRIVATE)
async def cmd_donate_pm(msg: Message):
    await msg.answer(texts.DONATE_PM)


def gift_kb(demo: str = "") -> Kb:
    """🎁 Qutini ochish: mini ilova (animatsiyali quti), panel https bo'lmasa - oddiy tugma (cb_gift)."""
    if config.PANEL_URL.startswith("https://"):
        url = f"{config.PANEL_URL}/gift" + (f"?demo={demo}" if demo else "")
        return Kb(inline_keyboard=[[Btn(text=texts.GIFT_BOX_BTN, web_app=WebAppInfo(url=url))]])
    return Kb(inline_keyboard=[[Btn(text=texts.GIFT_BOX_BTN, callback_data="gift")]])


@router.message(Command("giftdemo"), PRIVATE, F.from_user.id.in_(config.ADMIN_IDS))
async def cmd_giftdemo(msg: Message, bot: Bot):
    """Bot egasi uchun sinov qutisi: hammasi haqiqiydek (bir marta ochiladi), lekin hech narsa berilmaydi."""
    from . import panel
    await db.log_action(msg.from_user.id, "gift_demo", msg.from_user.id, "botdan")
    await send(bot, msg.chat.id, texts.GIFT_PM, gift_kb(panel.make_token("giftdemo", msg.from_user.id, panel.GIFT_DEMO_TTL)))


async def new_year_gift(bot: Bot) -> None:
    """🎁 GIFT_AT da: botda bo'lganlarga quti xabari (qayta ishga tushsa - qolganlarga), keyin baraban
    xabar yetib borganlar soniga qarab. GIFT_UNTIL dan keyin ishlamaydi."""
    while db.now() < config.GIFT_UNTIL:
        if db.now() < config.GIFT_AT:
            await asyncio.sleep(min(60, (config.GIFT_AT - db.now()).total_seconds() + 1))
            continue
        try:
            kb = gift_kb()
            for uid in (ids := await db.gift_prepare()):
                await db.gift_mark(uid, await send(bot, uid, texts.GIFT_PM, kb) is not None)
            n = await db.gift_tickets()
            log.info("yangi yil qutisi: %s chipta", n)
            for uid in config.ADMIN_IDS if ids else ():  # keyingi qayta ishga tushishlarda takrorlanmaydi
                await send(bot, uid, texts.GIFT_DONE.format(n))
            return
        except Exception:
            log.exception("yangi yil qutisi")
            await asyncio.sleep(60)


@router.callback_query(F.data == "gift")
async def cb_gift(cq: CallbackQuery):
    status, prize, swap = await db.open_gift(cq.from_user.id)
    if status != "ok":
        msg = {"taken": texts.GIFT_TAKEN, "none": texts.GIFT_NONE, "late": texts.GIFT_LATE, "wait": texts.GIFT_WAIT}
        return await cq.answer(msg[status], show_alert=True)
    await cq.answer("🎉")
    await gift_opened(cq.bot, cq.from_user.id, prize, swap)


# ---------- ochilgan sovg'a botda: guruhlariga yuborish yoki o'yinga qaytish ----------
POSTERS = Path(__file__).with_name("gift_posters")  # <sovg'a>.jpg; Toifa egasining olmosi - g<son>.jpg
_POSTER_ID: dict[str, str] = {}  # plakat -> Telegram file_id (bir marta yuklanadi)
SHARE_FREE = 12  # guruh limitida shuncha joy bo'sh bo'lsagina plakat boradi: o'yin xabarlari sovg'alarni kutib qolmaydi
_SHARE_LOCK: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)  # guruhga plakatlar navbat bilan
_SHARED: dict[tuple[int, int, int], str | None] = {}  # (odam, xabar, guruh) -> guruhdagi xabar havolasi; None - navbatda.
# ponytail: xotirada; restartdan keyin ham qayta yuborilmaydi: yuborilgan guruh tugmasi xabarning o'zida ✅ havola bo'lib qoladi
_RETURN: dict = {"at": -1e9, "groups": [], "lock": asyncio.Lock()}


async def gift_photo(bot: Bot, chat_id: int, prize: str, swap: int, caption: str, kb: Kb | None = None, **kw):
    """Sovg'a plakati + izoh; rasm yuborilmasa - oddiy matn."""
    name = f"g{swap}" if swap else prize
    await runner._group_slot(chat_id)
    for photo in filter(None, (_POSTER_ID.get(name), FSInputFile(POSTERS / f"{name}.jpg"))):
        if m := await _call(bot.send_photo, chat_id, photo, caption=caption, reply_markup=kb, **kw):
            _POSTER_ID[name] = m.photo[-1].file_id
            return m
    return await send(bot, chat_id, caption, kb)


async def return_groups(bot: Bot) -> list[tuple[str, str]]:
    """config.RETURN_GROUPS (nomi, havola). Havolasi yozilmagani TOP ro'yxatidan nomi bo'yicha topiladi (LINK_TTL da bir marta);
    bot havola ololmasa - chiqmaydi."""
    async with _RETURN["lock"]:  # yarim tunda hamma birdan ochadi: ro'yxat bir marta tuzilsin
        if time.monotonic() - _RETURN["at"] >= LINK_TTL:
            out, top = [], await db.top_groups(None)
            for name, url in config.RETURN_GROUPS:
                word = name.split()[0].lower()
                for r in () if url else top:
                    if (word in unicodedata.normalize("NFKC", r["title"]).lower() and await check_group(bot, r)
                            and (url := texts.group_url(r))):
                        name = r["title"]
                        break
                if url:
                    out.append((name, url))
            _RETURN.update(at=time.monotonic(), groups=out)
        return _RETURN["groups"]


async def gift_opened(bot: Bot, uid: int, prize: str, swap: int = 0, demo: bool = False) -> None:
    """🎁 Quti ochilgach botga (egasining talabi 2026-12-31): sovg'a plakati va uni o'ynayotgan guruhlariga yuborish tugmalari;
    birorta guruhda bo'lmagan odamga - o'yinga qaytish chaqirig'i va guruh havolalari. demo: bot egasiga ikkala ko'rinish ham."""
    chats = await db.played_chats(uid)
    here = await asyncio.gather(*(_call(bot.get_chat_member, chat, uid) for chat, _ in chats))
    chats = [c for c, m in zip(chats, here) if in_chat(m)]
    for group in (True, False) if demo and chats and uid in config.ADMIN_IDS else (bool(chats),):
        rows = ([[Btn(text=f"📨 {pro.short(title)}", callback_data=f"sg:{chat}" + (f":{prize}" if demo else ""))] for chat, title in chats]
                if group else [[Btn(text=f"🎮 {pro.short(name)}", url=url)] for name, url in await return_groups(bot)])
        await gift_photo(bot, uid, prize, swap, texts.gift_won(prize, swap, group, demo), Kb(inline_keyboard=rows),
                         message_effect_id=EFFECT_WIN)


@router.callback_query(F.data.startswith("sg:"))
async def cb_gift_share(cq: CallbackQuery, bot: Bot):
    """📨 Guruh tugmasi: sovg'a plakati shu guruhga boradi (bir marta), tugma ✅ bo'lib, guruhdagi xabarga olib boradi.
    Sovg'a bazadan olinadi, guruh odamnikimi - tekshiriladi. sg:<guruh>:<sovg'a> - sinov: guruhga emas, o'ziga ko'rsatiladi."""
    uid, msg_id, (_, chat, *demo) = cq.from_user.id, cq.message.message_id, cq.data.split(":")
    key = uid, msg_id, (chat := int(chat))
    if key in _SHARED:
        return await cq.answer(texts.GIFT_SHARING if _SHARED[key] is None else texts.GIFT_SHARED)
    _SHARED[key] = None  # await dan oldin: tez-tez bosilsa ham bitta xabar
    try:
        prize = demo[0] if demo else (await db.gift_status(uid))[1]
        if (not (prize in texts.GIFT_NAMES or prize in texts.ITEMS) or chat not in dict(await db.played_chats(uid, None))
                or not in_chat(await _call(bot.get_chat_member, chat, uid))):
            return await cq.answer(texts.GIFT_SHARE_NO, show_alert=True)
        await cq.answer(texts.GIFT_SHARING)
        tier = db.GIFT.get(prize, (0, 0, (), 0))[3]
        swap = pro.PACKS[tier][0] if tier and pro.title(uid) else 0  # db.open_gift dagidek
        text = texts.gift_post(uid, cq.from_user.full_name, prize, swap)
        kb = Kb(inline_keyboard=[[Btn(text=texts.GIFT_BOX_BTN, url=bot_link("gift"))]])
        if demo:
            m = await gift_photo(bot, uid, prize, swap, text + texts.GIFT_POST_DEMO, kb)
        else:
            async with _SHARE_LOCK[chat]:
                while group_free(chat) < SHARE_FREE:
                    await asyncio.sleep(3)
                m = await gift_photo(bot, chat, prize, swap, text, kb, disable_notification=True)
        if not m:
            return await send(bot, uid, texts.GIFT_SHARE_NO)
        _SHARED[key] = "" if demo else m.get_url() or ""  # oddiy (super bo'lmagan) guruhda havola yo'q
    finally:
        if _SHARED[key] is None:  # yuborilmadi - qayta bosish mumkin
            del _SHARED[key]
    mark, rows = texts.USER_MARK, []  # belgi: yozuv qayta qalinlashtirilmasin (runner.BoldButtons)
    kb = getattr(cq.message, "reply_markup", None)  # juda eski xabarda Telegram bermaydi
    for b in [b for row in kb.inline_keyboard for b in row] if kb else []:  # birga bosilgan boshqa guruhlar ham ✅ qoladi
        url = _SHARED.get((uid, msg_id, int(b.callback_data.split(":")[1]))) if b.callback_data else None
        label = b.text if url is None else "✅ " + b.text.lstrip("📨✅ ")
        rows.append([Btn(text=f"{mark}{label}{mark}", url=url or b.url, callback_data=None if url else b.callback_data)])
    if rows:
        await _call(bot.edit_message_reply_markup, chat_id=uid, message_id=msg_id, reply_markup=Kb(inline_keyboard=rows))


async def season_payouts(bot: Bot) -> None:
    """Soatiga bir marta: tugagan oy mukofotlanmagan bo'lsa - top-3 ga olmos va xabar (db.pay_season bir marta)."""
    while True:
        try:
            month = db.prev_month(db.month_key())
            for uid, place, prize in await db.pay_season(month):
                await send(bot, uid, texts.season_won(month, place, prize))
        except Exception:
            log.exception("mavsum mukofoti")
        await asyncio.sleep(3600)


_BUSY: dict[int, float] = {}  # guruhda ro'yxat yoki o'yin oxirgi marta ko'rilgan vaqt (boshlanmay qolgan ro'yxat bazada yo'q)


async def nudge_idle(bot: Bot) -> None:
    """O'yinsiz qolgan guruhlarga texts.NUDGE (qoidalar: config.NUDGE_*). Birinchisiga yozishma sharti yo'q."""
    t = db.now()
    ts = t.timestamp()
    _BUSY.update(dict.fromkeys(RUNNERS, ts))
    if (t + db.TASHKENT).hour < config.NUDGE_FROM:
        return
    for chat in await db.idle_groups(t - timedelta(seconds=config.NUDGE_GAP)):
        at, msgs = config.NUDGE.get(chat, (0, config.NUDGE_MSGS))
        if (chat in RUNNERS or chat in crocodile.CROC or ts - max(at, _BUSY.get(chat, 0)) < config.NUDGE_GAP or msgs < config.NUDGE_MSGS):
            continue
        config.NUDGE[chat] = [ts, 0]  # yuborilmasa ham: chiqarilgan/huquqsiz guruh har daqiqa so'ralmasin
        if chat not in _RIGHTS_OK:  # huquqsiz guruhda /game baribir ishlamaydi (need_rights)
            if not all(bot_rights(await _call(bot.get_chat_member, chat, bot.id)).values()):
                continue
            _RIGHTS_OK.add(chat)
        await send(bot, chat, texts.NUDGE)
        await asyncio.sleep(0.05)  # ko'p guruh birdan: Telegramning umumiy ~30/s limiti


async def nudge_loop(bot: Bot) -> None:
    saved = None
    while True:
        try:
            await nudge_idle(bot)
            if (state := {str(k): list(v) for k, v in config.NUDGE.items()}) != saved:  # redeploydan keyin qayta yuborilmasin
                await db.save_settings({"nudge": state})
                saved = state
        except Exception:
            log.exception("o'yin eslatmasi")
        await asyncio.sleep(60)


@router.message(Command("top"), PRIVATE)
async def cmd_top(msg: Message):
    text, kb = await top_view(msg.from_user.id)
    await msg.answer(text, reply_markup=kb)


@router.message(Command("help"))
async def cmd_help(msg: Message):
    await answer_me(msg, texts.start_pm())


@router.callback_query(F.data.startswith("t:"))
async def cb_profile(cq: CallbackQuery):
    await db.toggle_item(cq.from_user.id, cq.data[2:])
    if r := PLAYING.get(cq.from_user.id):
        await r.sync_item(cq.from_user.id, cq.data[2:])
    u = await db.get_user(cq.from_user.id)
    inv = await db.inventory(u.telegram_id)
    await cq.message.edit_text(texts.profile(u, inv), reply_markup=profile_kb(inv, u.telegram_id))
    await cq.answer()


@router.callback_query(F.data.startswith("b:") | F.data.in_({"shop", "shoproles"}))
async def cb_shop(cq: CallbackQuery):
    if not await _user(cq):
        return await alert(cq, texts.BANNED)
    item = cq.data[2:] if cq.data.startswith("b:") else None
    gems = db.gem_price(item) if item else None
    if config.DIAMONDS_OFF and gems:  # bo'limlar ochiladi, olmosga sotib olish yopiq
        return await alert(cq, texts.DIAMONDS_OFF)
    if item:
        if not gems and (item not in config.SHOP or item in config.SHOP_OFF):
            return await cq.answer()
        ok = await db.buy(cq.from_user.id, item)
        if ok and (r := PLAYING.get(cq.from_user.id)):
            await r.sync_item(cq.from_user.id, item)
        await cq.answer(texts.BOUGHT if ok else texts.NO_DIAMONDS if gems else texts.NO_MONEY, show_alert=not ok)
    u = await db.get_user(cq.from_user.id)
    if cq.data == "shoproles" or (item or "").startswith("r_"):
        await show(cq, texts.roles_shop(u.diamonds), roles_shop_kb())
    else:
        await show(cq, texts.shop(u.dollars, u.telegram_id, u.diamonds), shop_kb(u.telegram_id))


@router.callback_query(F.data.startswith("r:"))
async def cb_role(cq: CallbackQuery):
    """Guruhdagi "🎭 Sizning rolingiz": rol shaxsiy oynada ko'rinadi, faqat bosgan odamga."""
    r = PLAYING.get(cq.from_user.id)
    if not r or not r.game or str(r.game_id) != cq.data[2:] or not r.game.get(cq.from_user.id):
        return await cq.answer(texts.NOT_IN_GAME, show_alert=True)
    await cq.answer(texts.role_alert(r.game, cq.from_user.id), show_alert=True)


# ---------- tungi harakatlar ----------
@router.callback_query(F.data.startswith("k:"))
async def cb_kind(cq: CallbackQuery):
    _, gid, day, kind = cq.data.split(":")
    r = PLAYING.get(cq.from_user.id)
    if _stale(r, gid, day, NIGHT):
        return await _late(cq, texts.LATE_NIGHT)
    kb = r.night_kb(cq.from_user.id, None if kind == "menu" else kind)  # "menu" - ⬅️ Orqaga
    if kb:
        await cq_edit(cq, r, None, kb)
    await cq.answer()


@router.callback_query(F.data.startswith("a:"))
async def cb_action(cq: CallbackQuery):
    """a:<o'yin>:<kun>:<harakat>:<nishon>[:<miltiq 1|0>]: miltiqli Komissar otishda avval so'raladi."""
    _, gid, day, kind, target, *gun = cq.data.split(":")
    r = PLAYING.get(cq.from_user.id)
    if _stale(r, gid, day, NIGHT):
        return await _late(cq, texts.LATE_NIGHT)
    if kind == "shoot" and not gun and r.game.has_rifle(cq.from_user.id) and r.game.get(int(target)):
        pre = f"a:{gid}:{day}:shoot:{target}"
        await cq_edit(cq, r, texts.RIFLE_ASK, Kb(inline_keyboard=[
            [Btn(text=texts.RIFLE_YES, callback_data=f"{pre}:1"), Btn(text=texts.RIFLE_NO, callback_data=f"{pre}:0")]]))
        return await cq.answer()
    if not await r.on_action(cq.from_user.id, int(day), kind, int(target), gun == ["1"]):
        return await cq.answer("❌ Bu harakat mumkin emas")
    t = r.game.get(int(target)) if int(target) else None
    via = await cq_edit(cq, r, texts.SKIPPED_NIGHT if kind == "skip" else texts.CHOSEN.get(kind) or texts.chosen(texts.mention(t.uid, t.name) if t else None))
    await r.drop_prompt(cq.from_user.id, via)
    await cq.answer()


@router.callback_query(F.data.startswith("av:"))
async def cb_vendetta(cq: CallbackQuery):
    """Tunda o'ldirilgan Afsungar kunduzi: qotillaridan birini olib ketadi (rol tugmasi) yoki kechiradi."""
    _, gid, day, pick = cq.data.split(":")
    r = PLAYING.get(cq.from_user.id)
    if _stale(r, gid, day, DAY):
        await _call(cq.message.edit_reply_markup, reply_markup=None)
        return await alert(cq, texts.VENDETTA_LATE)
    ev = await r.on_vendetta(cq.from_user.id, int(day), None if pick == "f" else int(pick))
    if ev is None:
        return await alert(cq, texts.VENDETTA_NO)
    await _call(cq.message.edit_reply_markup, reply_markup=None)
    if pick == "f":
        await send(cq.bot, cq.from_user.id, texts.VENDETTA_FORGAVE)
    await cq.answer()


@router.callback_query(F.data.startswith("h:"))
async def cb_hunt(cq: CallbackQuery):
    """Ovchi kunduzi tongda roli ochilgan nishonni o'ldiradi (osish boshlanguncha). Xabar o'chirilmaydi:
    unda nishonning roli turibdi - faqat tugma olinadi."""
    _, gid, day = cq.data.split(":")
    r = PLAYING.get(cq.from_user.id)
    if _stale(r, gid, day, DAY):
        await _call(cq.message.edit_reply_markup, reply_markup=None)
        return await alert(cq, texts.HUNT_LATE)
    if not await r.on_hunt(cq.from_user.id, int(day)):
        return await alert(cq, texts.HUNT_NO)
    await _call(cq.message.edit_reply_markup, reply_markup=None)
    await cq.answer()


# ---------- bot egasi ----------
OWNER = F.from_user.id.in_(config.ADMIN_IDS)


@router.message(Command("cheklar"), OWNER)
async def cmd_orders_chat(msg: Message):
    """Bot egasi: guruhda /cheklar - karta cheklari shu guruhga keladi; botning shaxsiy chatida - yana shaxsiyga."""
    chat = msg.chat.id if msg.chat.type != "private" else None
    await db.save_settings({"orders_chat": chat})
    await db.log_action(msg.from_user.id, "orders_chat", chat or "", (msg.chat.title or "") if chat else "shaxsiy chat")
    await msg.answer(texts.ORDERS_HERE if chat else texts.ORDERS_PM)


@router.callback_query(F.data.startswith("oa:"), OWNER)
async def cb_order_admin(cq: CallbackQuery):
    """Karta to'lovi (chek rasmi ostida): oa:<id>:1 - tasdiqlash (olmos tushadi), oa:<id>:<n|s|c> - sabab bilan
    rad etish (texts.REJECT_WHY). Bir marta ishlaydi: ikkinchi bosish yoki boshqa admin - "allaqachon"."""
    _, oid, why = cq.data.split(":")
    o = await db.get_card_order(int(oid)) if oid.isdigit() else None
    if not o or (why != "1" and why not in texts.REJECT_WHY):
        return await cq.answer()
    if err := await decide_order(o, cq.from_user.id, why):
        return await alert(cq, err)
    admin = texts.mention(cq.from_user.id, cq.from_user.full_name).replace(texts.USER_MARK, "")
    await _call(cq.message.edit_caption, caption=texts.order_admin_done(cq.message.html_text, None if why == "1" else why,
                                                                        admin))
    await cq.answer()
    await order_told(cq.bot, o, why)


async def decide_order(o: db.CardOrder, admin: int, why: str) -> str | None:
    """Karta cheki bo'yicha qaror - botdagi tugma ham, panel ham shu yerdan o'tadi. why: "1" - tasdiq (olmos yoki Pro
    tushadi), n / s / c - rad (texts.REJECT_WHY). Xato matni yoki None (bo'ldi; to'lovchiga xabar - order_told)."""
    if why == "1":
        try:
            done = await db.approve_card_order(o.id, admin)
        except LookupError:  # qabul qiluvchi bazada yo'q: hech narsa o'zgarmadi, buyurtma hali "paid"
            log.exception("karta buyurtmasi tasdiqlanmadi: order=%s", o.id)
            return texts.WALLET_NO_USER
    else:
        done = await db.move_card_order(o.id, "paid", "rejected", admin_id=admin, reason=why)
    if not done:
        return texts.ORDER_DONE_ALREADY
    what = f"Pro {o.pro_tier}" if o.pro_tier else f"{o.diamonds} olmos"
    await db.log_action(admin, "payment", o.id, (f"tasdiqlandi: {what}, " if why == "1" else f"rad etildi ({texts.REJECT_TELL[why]}): {what}, ")
                        + f"{o.amount} so'm")
    return None


async def order_told(bot: Bot, o: db.CardOrder, why: str) -> None:
    """Qarordan keyin: to'lovchidagi karta holati va xabarlar (sovg'a bo'lsa - qabul qiluvchiga ham)."""
    await _card_state(bot, o, "approved" if why == "1" else "rejected", "" if why == "1" else texts.REJECT_TELL[why])
    if why != "1":
        return await send(bot, o.payer, texts.order_rejected(o, why))
    if o.pro_tier:  # Pro buyurtmasi: muddat db.approve_card_order da uzaytirildi
        return await send(bot, o.payer, texts.pro_done(pro.until(o.target), o.pro_tier))
    payer = await db.get_user(o.payer)
    if o.target != o.payer:  # sovg'a: to'lovchiga va qabul qiluvchiga
        t = await db.get_user(o.target)
        await send(bot, o.payer, texts.diamonds_paid(o.diamonds, texts.mention(o.target, t.full_name if t else "?")))
        await send(bot, o.target, texts.got_money(texts.mention(o.payer, payer.full_name if payer else "?"),
                                                  o.diamonds, "diamonds"))
    else:
        await send(bot, o.payer, texts.diamonds_paid(o.diamonds))


@router.message(Command("panel"), PRIVATE)
async def send_panel_link(msg: Message):
    """Web admin panelga bir martalik kirish havolasi (faqat adminlarga)."""
    from . import panel
    if not await db.panel_role(msg.from_user.id):
        return await msg.answer("⛔ Sizda admin panelga kirish huquqi yo'q.")
    if not config.PANEL_URL:
        return await msg.answer("⚙️ Panel manzili sozlanmagan: Railway'da servis → Settings → Networking → "
                                "<b>Generate Domain</b> bosing (yoki PANEL_URL o'zgaruvchisini qo'ying).")
    link = panel.login_link(msg.from_user.id)
    note = ("🔐 <b>Admin panelga kirish</b>\n\nHavola <b>5 daqiqa</b> amal qiladi va faqat <b>bir marta</b> ishlaydi. "
            "Uni hech kimga bermang.")
    if link.startswith("https://"):
        await msg.answer(note, reply_markup=Kb(inline_keyboard=[[Btn(text="🔐 Panelga kirish", url=link)]]))
    else:  # lokal sinov (http): Telegram tugmaga faqat https qabul qiladi
        await msg.answer(f"{note}\n\n<code>{link}</code>")


@router.message(Command("stats"), PRIVATE, OWNER)
async def cmd_stats(msg: Message):
    s = await db.stats()
    await msg.answer(f"📊 Foydalanuvchilar: {s['users']}\n👥 Guruhlar: {s['groups']}\n"
                     f"🎮 O'yinlar: {s['games']}\n▶️ Hozir ketayotgan: {s['running']}\n"
                     f"⏳ Lobbi/o'yin (xotirada): {len(RUNNERS)}")


@router.message(Command("broadcast"), PRIVATE, OWNER)
async def cmd_broadcast(msg: Message, bot: Bot, command: CommandObject):
    """Bot egasi: avval ko'rinishi faqat o'ziga va savol; hammaga «✅ Yuborish» bosilgandan keyin (cb_broadcast)."""
    src = msg.reply_to_message
    if not src and not command.args:
        return await msg.answer("Xabarga reply qilib /broadcast yozing yoki: /broadcast matn")
    if src:
        shown, mid = await _call(bot.copy_message, msg.chat.id, src.chat.id, src.message_id), src.message_id
    else:
        try:
            text, _ = broadcast.validate(command.args, False, [])
        except broadcast.Refused as e:
            return await msg.answer(f"❌ {escape(str(e))}")
        shown = await send(bot, msg.chat.id, text)
        mid = getattr(shown, "message_id", None)
    if not shown:
        return await msg.answer("❌ Telegram bu xabarni qabul qilmadi")
    n = len(await broadcast.audience_ids("users"))
    await send(bot, msg.chat.id, f"☝️ Xabar shunday ko'rinadi. <b>{n}</b> ta foydalanuvchiga yuborilsinmi?",
               Kb(inline_keyboard=[[Btn(text="✅ Yuborish", callback_data="bc:1"), Btn(text="❌ Bekor qilish", callback_data="bc:0")]]),
               reply_to=mid)


@router.callback_query(F.data.startswith("bc:"), OWNER)
async def cb_broadcast(cq: CallbackQuery):
    """/broadcast tasdig'i: yuboriladigan xabar - savol reply qilgan xabarning o'zi (xotirada hech narsa turmaydi)."""
    if cq.data == "bc:0":
        await _call(cq.message.edit_text, "❌ Bekor qilindi")
        return await cq.answer()
    src = getattr(cq.message, "reply_to_message", None)
    if not src:
        return await alert(cq, "Xabar topilmadi: /broadcast ni qayta yozing")
    try:
        b = await broadcast.launch(cq.bot, cq.from_user.id, "users", src.html_text, [], media=f"copy:{src.chat.id}:{src.message_id}")
    except broadcast.Refused as e:
        return await alert(cq, str(e))
    task = broadcast.RUNNING["task"]
    await _call(cq.message.edit_text, f"📣 {b.total} ta foydalanuvchiga yuborilmoqda...")
    await cq.answer()

    async def told():
        await asyncio.wait([task])
        b2 = await broadcast.get(b.id)
        await send(cq.bot, cq.from_user.id, f"✅ Yuborildi: {b2.sent}/{b2.total}")

    spawn(told())


@router.message(Command("backup"), PRIVATE, OWNER)
async def cmd_backup(msg: Message):
    """Bot egasi: baza zaxirasi hozir (har kecha o'zi ham keladi - backup.backup_loop)."""
    from . import backup
    await db.log_action(msg.from_user.id, "backup", "", "botdan")
    await msg.answer(texts.BACKUP_WAIT)

    async def run():
        try:
            ok = await backup.send_backup(msg.bot, [msg.from_user.id])
        except Exception:
            log.exception("zaxira")
            ok = False
        if not ok:
            await send(msg.bot, msg.chat.id, texts.BACKUP_FAIL)

    spawn(run())


@router.message(Command("ban", "unban"), PRIVATE, OWNER)
async def cmd_ban(msg: Message, command: CommandObject):
    if not (command.args or "").strip().isdigit():
        return await msg.answer(f"/{command.command} <telegram_id>")
    ok = await db.set_banned(int(command.args), command.command == "ban")
    if ok:
        await db.log_action(msg.from_user.id, command.command, int(command.args), "botdan")
    await msg.answer("✅" if ok else "Topilmadi")


@router.message(Command("give"), PRIVATE, OWNER)
async def cmd_give(msg: Message, command: CommandObject):
    try:
        uid, dollars, *rest = map(int, (command.args or "").split())
    except ValueError:
        return await msg.answer("/give <telegram_id> <dollar> [olmos]")
    gems = rest[0] if rest else 0
    if not await db.get_user(uid):
        return await msg.answer("Topilmadi")
    await db.add_balance(uid, dollars, gems)
    await db.log_action(msg.from_user.id, "balance", uid, f"{dollars:+d} dollars" + (f", {gems:+d} diamonds" if gems else "") + ", botdan")
    await msg.answer("✅")


def _reply_id(msg: Message) -> int | None:
    return msg.reply_to_message.message_id if msg.reply_to_message else None


@router.message(PRIVATE, F.sticker | F.animation | F.voice | F.video_note)
async def on_private_media(msg: Message):
    """O'lgan o'yinchining stikeri/GIF/ovozli xabari narigi dunyodagilarga boradi."""
    if r := PLAYING.get(msg.from_user.id):
        await r.on_private_media(msg.from_user.id, msg.message_id, _reply_id(msg))


@router.message(PRIVATE, F.text)
async def on_private_text(msg: Message):
    if (ask := ASK.pop(msg.from_user.id, None)) and not msg.text.startswith("/"):
        return await _answer_ask(msg, ask)
    r = PLAYING.get(msg.from_user.id)
    if r and not msg.text.startswith("/") and await r.on_private_text(msg.from_user.id, msg.text, msg.entities,
                                                                      msg.message_id, _reply_id(msg)):
        return
    if not r:
        await msg.answer(texts.start_pm())


def bot_rights(m) -> dict[str, bool]:
    """Botning guruhdagi kerakli huquqlari (texts.BOT_RIGHTS)."""
    adm = m is not None and getattr(m, "status", None) == "administrator"
    return {k: adm and bool(getattr(m, k, False)) for k in texts.BOT_RIGHTS}


def add_btn(text: str) -> Btn:
    """Botni guruhga qo'shish; admin=...: kerakli huquqlar darhol so'raladi (xabar o'chirish, cheklash, pin)."""
    return Btn(text=text, url=bot_link() + "?startgroup=true&admin=delete_messages+restrict_members+pin_messages")


def ready_kb(rights: dict[str, bool]) -> Kb | None:
    return None if all(rights.values()) else Kb(inline_keyboard=[[Btn(text=texts.READY_BTN, callback_data="ready")]])


@router.my_chat_member()
async def on_bot_member(upd: ChatMemberUpdated, bot: Bot):
    """Bot guruhdan chiqarildi: o'yin to'xtaydi. Guruhga yangi qo'shildi: salom + kerakli admin huquqlari."""
    new, old = upd.new_chat_member.status, upd.old_chat_member.status
    await db.set_bot_ok(upd.chat.id, new == "administrator")  # admin emas/chiqarildi - TOP guruhlarda chiqmaydi
    _LINK_AT.pop(upd.chat.id, None)
    chat, rights = upd.chat.id, bot_rights(upd.new_chat_member)
    (_RIGHTS_OK.add if all(rights.values()) else _RIGHTS_OK.discard)(chat)
    if new in ("left", "kicked"):
        _RIGHTS_MSG.pop(chat, None)
        if r := RUNNERS.get(chat):
            await r.abort()
        await crocodile.drop(chat)
        who = getattr(upd, "from_user", None)  # shaxsiy chatda botni bloklash ham shu yerga keladi - u guruh emas
        if upd.chat.type in GROUP_TYPES and old not in ("left", "kicked") and who and not who.is_bot:
            await send(bot, who.id, texts.bot_removed(upd.chat.title or ""), Kb(inline_keyboard=[[add_btn(texts.BOT_BACK_BTN)]]))
        return  # chiqargan odam botni ochmagan bo'lsa Telegram yozdirmaydi (send None qaytaradi)
    if upd.chat.type not in GROUP_TYPES:
        return
    if old in ("left", "kicked"):
        await show_rights(bot, chat, rights, hello=True)
    elif mid := _RIGHTS_MSG.get(chat, (0,))[0]:  # huquq berildi/olindi: ro'yxat tugma bosilmasdan ham yangilanadi
        if all(rights.values()):
            _RIGHTS_MSG.pop(chat, None)
        await edit(bot, chat, mid, texts.bot_added(rights), ready_kb(rights))


@router.callback_query(F.data == "ready")
async def cb_ready(cq: CallbackQuery, bot: Bot):
    """«Tayyor ✅»: huquqlar qayta tekshiriladi; hammasi bo'lsa - xabar "tayyor" bo'ladi, tugma yo'qoladi."""
    m = cq.message
    if not m:
        return await cq.answer()
    rights = bot_rights(await _call(bot.get_chat_member, m.chat.id, bot.id))
    await edit(bot, m.chat.id, m.message_id, texts.bot_added(rights), ready_kb(rights))
    if all(rights.values()):
        _RIGHTS_OK.add(m.chat.id)
        _RIGHTS_MSG.pop(m.chat.id, None)
        return await cq.answer("✅")
    await cq.answer(texts.READY_NOT_YET, show_alert=True)


@router.message(F.migrate_to_chat_id)
async def on_migrate(msg: Message):
    """Guruh supergroup'ga aylandi: guruhning ballari, sozlamalari va o'yini yangi chat ID ga ko'chadi."""
    await db.move_chat(msg.chat.id, msg.migrate_to_chat_id)
    if n := config.NUDGE.pop(msg.chat.id, None):
        config.NUDGE[msg.migrate_to_chat_id] = n
    if r := RUNNERS.get(msg.chat.id):
        await r.move(msg.migrate_to_chat_id)
    await crocodile.move(getattr(msg, "bot", None), msg.chat.id, msg.migrate_to_chat_id)


WELCOME_IMG = Path(__file__).resolve().parent / "welcome.jpg"
_welcome_id: list[str] = []  # Telegram file_id (rasm bir marta yuklanadi)


@router.message(GROUPS, F.new_chat_members)
async def on_join(msg: Message):
    """Guruhga yangi kelgan odamga salom: guruhda, faqat o'ziga ko'rinadi (ephemeral, Bot API 10.2+);
    yuborib bo'lmasa - shaxsiy chatga (botni ochgan bo'lsa).
    "... qo'shildi" xizmat xabari guruhdan o'chiriladi (botda o'chirish huquqi bo'lsa)."""
    await _call(msg.delete)
    await moderation.kick_bots(msg, msg.bot)  # 🤖 oddiy a'zo qo'shgan botlar chiqariladi
    for u in msg.new_chat_members:
        if u.is_bot:
            continue
        await db.member_joined(msg.chat.id, u.id)  # .info: "guruhga qo'shilgan"
        cap = texts.join_greet(u.id, u.full_name).replace(texts.USER_MARK, "")
        photo = _welcome_id[0] if _welcome_id else FSInputFile(WELCOME_IMG)
        # guruhning o'zida, faqat yangi kelganga ko'rinadi (botni ochmagan bo'lsa ham); bo'lmasa - shaxsiy chatga
        m = (await _call(msg.bot.send_photo, msg.chat.id, photo, caption=cap, ephemeral_message_parameters=eph(u.id))
             or await _call(msg.bot.send_photo, u.id, photo, caption=cap))
        if m and m.photo and not _welcome_id:
            _welcome_id.append(m.photo[-1].file_id)


@router.message(GROUPS, F.pinned_message)
async def on_pinned(msg: Message):
    """Bot o'zi qadagan xabar (ro'yxat, tarqatma) haqidagi "... qadadi" xizmat xabari o'chiriladi; odamlarniki qoladi."""
    if msg.from_user and msg.from_user.id == msg.bot.id:
        await _call(msg.delete)


# ---------- umumiy guruh xabarlari (eng oxirida bo'lishi shart) ----------
@router.message(GROUPS, F.left_chat_member)
async def on_left(msg: Message):
    r = RUNNERS.get(msg.chat.id)
    uid = msg.left_chat_member.id
    if r and PLAYING.get(uid) is r:
        if _in_game(r, uid):  # guruhdan chiqib ketish ham chiqish: limitdan keyin so'ramasdan jarima
            fine = 0 if pro.is_pro(uid) or await db.leaves_today(uid) < config.LEAVE_FREE else config.LEAVE_FINE
            await db.count_leave(uid, fine)
            if fine:
                await send(msg.bot, msg.chat.id, texts.left_fined(uid, msg.left_chat_member.full_name))
        await r.leave(uid)


NUMBER = re.compile(r"\s*\d+\s*")
TALK_PHASES = {DAY, VOTING, CONFIRM}
_admins: dict[int, tuple[float, set[int]]] = {}  # chat_id -> (vaqt, admin id'lari), 5 daqiqa kesh


async def group_admins(bot: Bot, chat_id: int) -> set[int]:
    t, ids = _admins.get(chat_id, (0.0, set()))
    if time.monotonic() - t > 300:
        try:
            ids = {m.user.id for m in await bot.get_chat_administrators(chat_id)}
        except Exception:
            pass  # olinmasa eski ro'yxat qoladi
        _admins[chat_id] = (time.monotonic(), ids)
    return ids


def may_write(game, uid: int | None, text: str, admin: bool) -> bool:
    """O'yin vaqtida: raqam - hammaga; '!...' - adminga; kunduzi - tirik o'yinchiga (Kezuvchi uxlatgani - yo'q)."""
    if text and NUMBER.fullmatch(text):
        return True
    if admin and text.startswith("!"):
        return True
    p = game.get(uid) if uid else None
    if p and p.alive and p.slept == game.day:  # uxlab yotibdi: Pro bo'lsa ham kunduzi yozmaydi
        return False
    if (p is None or not p.alive) and uid is not None and pro.is_pro(uid):  # Pro tomoshabin/o'lgan: faqat kunduzi
        return game.phase in TALK_PHASES
    return bool(p and p.alive and game.phase in TALK_PHASES)


@router.message(GROUPS)  # tahrirlar ataylab tekshirilmaydi: raqam -> matn fishkasi
async def on_group_message(msg: Message, bot: Bot):
    r = RUNNERS.get(msg.chat.id)
    if not r or not r.game or r.game.phase == FINISHED:
        return  # lobbi va o'yindan tashqari - erkin
    uid = msg.from_user.id if msg.from_user else None
    if uid in config.ADMIN_IDS and not msg.sender_chat:  # bot egasi: istagan payti, ! yoki raqamsiz yozadi
        return
    anon_admin = bool(msg.sender_chat and msg.sender_chat.id == msg.chat.id)  # yashirin admin
    admin = anon_admin or (uid is not None and (uid in config.ADMIN_IDS or uid in await group_admins(bot, msg.chat.id)))
    if anon_admin:
        uid = None  # o'yinchi sifatida tanilmaydi
    if not may_write(r.game, uid, msg.text or msg.caption or "", admin):
        await _call(msg.delete)


# ---------- umumiy xato ushlagich: foydalanuvchi xato ko'rmaydi, log yoziladi ----------
@router.errors()
async def on_error(event: ErrorEvent):
    log.error("handler xatosi: %r", event.exception, exc_info=event.exception)
    if cq := event.update.callback_query:
        try:
            await cq.answer()
        except Exception:
            pass
    return True
