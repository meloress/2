"""Har guruh uchun bitta Runner: lobby, faza sikli, taymerlar, saqlash va tiklash."""
import asyncio
import logging
import random
from random import choice
import time
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import quote

from aiogram import Bot
from aiogram.exceptions import (TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError,
                                TelegramRetryAfter, TelegramServerError)
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.methods import EditMessageReplyMarkup, EditMessageText, SendAnimation, SendMessage
from aiogram.types import (EphemeralMessageParameters, FSInputFile, InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb,
                           ReplyParameters, SwitchInlineQueryChosenChat)

from . import config, db, emoji, pro, texts
from .engine.game import AFK_LIMIT, CONFIRM, DAY, FINISHED, NIGHT, SKIP, VOTING, Game, couple_pairs, random_pairs
from .engine.roles import ACTION_LABELS, MAFIA, NO_TARGET, ROLES
from .engine.setup import MAX_PLAYERS, MIN_PLAYERS

log = logging.getLogger(__name__)
RUNNERS: dict[int, "Runner"] = {}  # chat_id -> Runner
PLAYING: dict[int, "Runner"] = {}  # uid -> Runner (lobby yoki o'yin)
# o'yinchining shaxsiy chati uning guruhi sozlamasiga bo'ysunadi (rol emojisi o'chiq guruh - rol kartasi ham oddiy)
emoji.GROUP_OF = lambda chat_id: PLAYING[chat_id].chat_id if chat_id in PLAYING else chat_id
NEXT: dict[int, set[int]] = defaultdict(set)  # chat_id -> /next obunachilari (ponytail: xotirada)
BOT_USERNAME = ""
INLINE = False  # @BotFather /setinline yoqilganmi (__main__ ishga tushganda so'raydi)

# ---------- yuborish (Telegram cheklovlari) ----------
_send_lock = asyncio.Lock()
_last_send = 0.0
GLOBAL_INTERVAL = 1 / 25  # ponytail: bitta global navbat, ~25 xabar/s; ko'p nusxada ishlasa Redis-limiter kerak
GROUP_PER_MIN = 19  # Telegram: guruhga ~20 xabar/daqiqa
EFFECT_WIN = "5046509860389126442"  # 🎉 (faqat shaxsiy chatda)
_group_sent: dict[int, deque] = defaultdict(deque)


async def _group_slot(chat_id: int) -> None:
    if chat_id > 0:
        return
    q = _group_sent[chat_id]
    while True:
        t = time.monotonic()
        while q and t - q[0] > 60:
            q.popleft()
        if len(q) < GROUP_PER_MIN:
            q.append(t)
            return
        await asyncio.sleep(60.1 - (t - q[0]))


LOBBY_BUMP = 10  # ro'yxatdan keyin odamlar 10 xabar yozsa - ro'yxat pastga qayta chiqadi; vaqtga qaralmaydi
# (egasining talabi 2026-12-14/15), faqat guruh limiti tugab qolganda keyinroq
LOW_RESERVE = 5  # guruh limitining oxirgi joylari muhim xabarlarga (o'yin boshi, GIF, natijalar)


def group_free(chat_id: int) -> int:
    """Guruhda shu daqiqada yana nechta xabar yuborish mumkin (_group_slot oynasi)."""
    q, t = _group_sent[chat_id], time.monotonic()
    while q and t - q[0] > 60:
        q.popleft()
    return GROUP_PER_MIN - len(q)


async def pace() -> None:
    """Global navbatda o'z vaqtini kutadi (o'yin xabarlari va e'lonlar bitta limitda)."""
    global _last_send
    async with _send_lock:
        wait = _last_send + GLOBAL_INTERVAL - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        _last_send = time.monotonic()


async def _call(fn, *a, **kw):
    """Telegram so'rovi. Xato o'yinni yiqitmaydi: tarmoq/server xatosida qayta urinadi, oxirida None."""
    chat = kw.get("chat_id", a[0] if a else None)
    group = isinstance(chat, int) and chat < 0  # guruh: o'z limiti bor, 20 ta rol kartasi ortida kutmaydi
    for attempt in range(3):
        try:
            if not group:
                await pace()
            return await fn(*a, **kw)
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 0.5)
        except (TelegramForbiddenError, TelegramBadRequest) as e:
            log.info("telegram: %s", e)
            return None
        except (TelegramNetworkError, TelegramServerError) as e:  # vaqtinchalik uzilish / 5xx
            log.warning("telegram tarmoq xatosi (%d-urinish): %s", attempt + 1, e)
            await asyncio.sleep(1 + attempt * 2)
    return None


_BG: set[asyncio.Task] = set()


async def set_rank_tags(bot: Bot, chat_id: int, uids: list[int]) -> None:
    """O'yin tugagach: a'zolarning guruhdagi tegi = unvon + g'alabalar ("Gangster 14").
    Botda "Teglarni boshqarish" huquqi bo'lmasa - hech narsa qilinmaydi; admin/egada teg yo'q (_call None qaytaradi)."""
    me = await _call(bot.get_chat_member, chat_id, bot.id)
    if not getattr(me, "can_manage_tags", False):
        return
    for uid in uids:
        if u := await db.get_user(uid):
            await _call(bot.set_chat_member_tag, chat_id=chat_id, user_id=uid, tag=texts.rank_tag(u.wins))


def spawn(coro) -> asyncio.Task:
    """Fon vazifasi. Havola saqlanadi: aks holda Python uni tugamasdan yig'ishtirib yuborishi mumkin."""
    t = asyncio.create_task(coro)
    _BG.add(t)
    t.add_done_callback(_BG.discard)
    return t


# 💞 paralar o'yinidan keyingi taklif: (a, b) a < b -> {chat, yes}. ponytail: xotirada, restartda yo'qoladi
OFFERS: dict[tuple[int, int], dict] = {}
FAKE_BASE = 9_000_000_000_000  # /testgame bot-o'yinchilari: ularga xabar yuborilmaydi
LAST_WORDS_SECS = texts.LAST_WORDS_SECS


MAX_TEXT = 3800  # Telegram limiti 4096; teglar uchun zaxira


def split_text(text: str, limit: int = MAX_TEXT) -> list[str]:
    """Qatorlar bo'yicha bo'ladi (teglar bitta qatordan oshmaydi)."""
    parts, cur = [], ""
    for line in text.split("\n"):
        while len(line) > limit:  # juda uzun bitta qator
            parts.append(line[:limit])
            line = line[limit:]
        if cur and len(cur) + 1 + len(line) > limit:
            parts.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    return parts + [cur]


async def send(bot: Bot, chat_id: int, text: str, kb: Kb | None = None, effect: str | None = None,
               reply_to: int | None = None):
    if chat_id >= FAKE_BASE:
        return None
    if len(text) > MAX_TEXT:
        *head, text = split_text(text)
        for part in head:
            await send(bot, chat_id, part)
    await _group_slot(chat_id)
    kw = {"message_effect_id": effect} if effect and chat_id > 0 else {}
    if reply_to:  # o'chirilgan bo'lsa ham yuboriladi
        kw["reply_parameters"] = ReplyParameters(message_id=reply_to, allow_sending_without_reply=True)
    return await _call(bot.send_message, chat_id, text, reply_markup=kb, disable_web_page_preview=True, **kw)


async def send_many(bot: Bot, items: list[tuple]) -> dict[int, list]:
    """Shaxsiy xabarlar parallel: (uid, text, kb[, effect]). Global navbat (~25/s) saqlanadi, faqat javob kutishlar
    ustma-ust tushadi - 20 kishiga ~1 s (ketma-ket 3-5 s edi va guruhdagi keyingi xabar shuni kutardi).
    Bir odamga bir nechta xabar - o'z tartibida. Natija: uid -> [Message | None, ...]."""
    by: dict[int, list] = {}
    for uid, *rest in items:
        by.setdefault(uid, []).append(rest)

    async def one(uid: int, msgs: list) -> list:
        return [await send(bot, uid, text, kb, *more) for text, kb, *more in msgs]
    return dict(zip(by, await asyncio.gather(*(one(u, m) for u, m in by.items()))))


def eph(uid: int, cq_id: str | None = None) -> EphemeralMessageParameters:
    """Guruhda faqat uid ga ko'rinadigan xabar parametrlari (Bot API 10.2+, "ephemeral")."""
    return EphemeralMessageParameters(receiver_user_id=uid, callback_query_id=cq_id)


async def send_eph(bot: Bot, chat_id: int, uid: int, text: str, kb: Kb | None = None, cq_id: str | None = None):
    """Guruhga faqat bitta odamga ko'rinadigan xabar. Guruh limiti navbatiga (_group_slot) kirmaydi - boshqalar
    ko'rmaydi; global navbat va RetryAfter odatdagidek. Yetib borishi kafolatlanmagan (oflayn odam) - shuning uchun
    o'yin tugmalari shaxsiy chatda ham turadi. Muvaffaqiyatsiz - None."""
    if uid >= FAKE_BASE or chat_id >= FAKE_BASE:
        return None
    *head, text = split_text(text) if len(text) > MAX_TEXT else [text]
    for part in head:
        await _call(bot.send_message, chat_id, part, disable_web_page_preview=True, ephemeral_message_parameters=eph(uid))
    return await _call(bot.send_message, chat_id, text, reply_markup=kb, disable_web_page_preview=True,
                       ephemeral_message_parameters=eph(uid, cq_id))


LAST_MSG: dict[int, int] = {}  # guruh -> botning oxirgi xabari ("Guruhga qaytish" shu yerga olib boradi)


def back_url(chat_id: int) -> str | None:
    """Superguruh a'zolari uchun havola (ochiq va yopiq guruhda ham ishlaydi); oddiy guruhda - yo'q."""
    s = str(chat_id)
    return f"https://t.me/c/{s[4:]}/{LAST_MSG[chat_id]}" if s.startswith("-100") and chat_id in LAST_MSG else None


class BackToGroup(BaseRequestMiddleware):
    """O'yin (va ro'yxat) paytida o'yinchiga botdagi xabar oxirida "Guruhga qaytish" tugmasi.
    Tanlov tugmali xabarlarda (ovoz, tungi harakat, 👍/👎 - callback tugmalar) chiqmaydi: tanlov chalkashmasin.
    Tanlov qilingach (xabar tugmasiz "tanladingiz" bo'lib tahrirlanadi) - chiqadi."""

    async def __call__(self, make_request, bot, method):
        chat = getattr(method, "chat_id", None)
        if not isinstance(chat, int):
            return await make_request(bot, method)
        if chat < 0 and isinstance(method, (SendMessage, SendAnimation)):
            res = await make_request(bot, method)
            if isinstance(getattr(res, "message_id", None), int) and res.message_id:  # ephemeral: message_id = 0
                LAST_MSG[chat] = res.message_id
            return res
        kb = getattr(method, "reply_markup", None)
        if isinstance(kb, Kb) and any(b.callback_data for row in kb.inline_keyboard for b in row):
            return await make_request(bot, method)  # tanlov tugmalari: guruhga qaytish yo'q
        if (isinstance(method, (SendMessage, EditMessageText, EditMessageReplyMarkup)) and (r := PLAYING.get(chat))
                and (url := back_url(r.chat_id)) and (kb is None or isinstance(kb, Kb))):
            rows = [row for row in (kb.inline_keyboard if kb else []) if not any(b.text == texts.BACK_TO_GROUP for b in row)]
            method = method.model_copy(update={"reply_markup": Kb(inline_keyboard=rows + [[
                Btn(text=texts.BACK_TO_GROUP, url=url)]])})
        return await make_request(bot, method)


def bold_kb(kb):
    """Tugma yozuvlari matematik qalin (𝐎𝐫𝐪𝐚𝐠𝐚); USER belgisi ichidagi ismlar (pro.short) - o'zgarmaydi."""
    if not isinstance(kb, Kb):
        return kb
    lab = lambda t: texts.USER_MARK.join(x if i % 2 else texts.bold(x) for i, x in enumerate(t.split(texts.USER_MARK)))
    rows = [[b.model_copy(update={"text": t}) if (t := lab(b.text)) != b.text else b for b in row]
            for row in kb.inline_keyboard]
    return Kb(inline_keyboard=rows)


class BoldButtons(BaseRequestMiddleware):
    """Botning shaxsiy chatidagi barcha tugmalar qalin (egasining talabi). Guruhdagilar - o'zgarmaydi.
    BackToGroup dan keyin, PremiumEmoji dan oldin ro'yxatdan o'tadi (ismlardagi USER belgisi hali turibdi)."""

    async def __call__(self, make_request, bot, method):
        chat = getattr(method, "chat_id", None)
        kb = getattr(method, "reply_markup", None)
        if isinstance(chat, int) and chat > 0 and isinstance(kb, Kb):
            method = method.model_copy(update={"reply_markup": bold_kb(kb)})
        return await make_request(bot, method)


async def edit(bot: Bot, chat_id: int, msg_id: int, text: str, kb: Kb | None = None):
    await _group_slot(chat_id)
    return await _call(bot.edit_message_text, text=text, chat_id=chat_id, message_id=msg_id, reply_markup=kb,
                       disable_web_page_preview=True)


# Tugmalar rangsiz (oq). Faqat profildagi buyum ON/OFF tugmasi yashil/qizil (profile_kb)

MEDIA = Path(__file__).resolve().parent.parent  # kun.mp4, tun.mp4
GIF_IDS = config.GIF_IDS  # fayl -> Telegram file_id (bir marta yuklanadi, bazada saqlanadi)


async def send_gif(bot: Bot, chat_id: int, name: str, caption: str, kb: Kb | None = None):
    """GIF + izoh. Fayl yo'q yoki yuborilmasa - oddiy matn."""
    path = MEDIA / name
    if chat_id >= FAKE_BASE or not (name in GIF_IDS or path.exists()):
        return await send(bot, chat_id, caption, kb)
    await _group_slot(chat_id)
    fid = GIF_IDS.get(name)
    m = await _call(bot.send_animation, chat_id, animation=fid or FSInputFile(path), caption=caption, reply_markup=kb)
    if m is None and fid and path.exists():  # saqlangan file_id ishlamadi - fayl qayta yuklanadi
        GIF_IDS.pop(name, None)
        return await send_gif(bot, chat_id, name, caption, kb)
    if m is None:
        return await send(bot, chat_id, caption, kb)
    if (media := (m.animation or m.video or m.document)) and GIF_IDS.get(name) != media.file_id:
        GIF_IDS[name] = media.file_id
        spawn(db.save_settings({"gif_ids": dict(GIF_IDS)}))  # keyingi redeploydan keyin ham yuklanmaydi
    return m


def invite_url(uid: int) -> str:
    """Telegramning "ulashish" oynasi: do'st tanlanadi, taklif matni va havola tayyor holda boradi."""
    return f"https://t.me/share/url?url={quote(bot_link(f'ref{uid}'), safe='')}&text={quote(texts.INVITE_TEXT)}"


def invite_btn(uid: int) -> Btn:
    """Do'stni taklif qilish: inline rejimda - do'st/guruh tanlanadi va rasmli, tugmali karta boradi
    (handlers.on_inline); rejim o'chiq bo'lsa Telegram bunday tugmani rad etadi - eski "ulashish" oynasi."""
    if not INLINE:
        return Btn(text=texts.INVITE_BTN, url=invite_url(uid))
    return Btn(text=texts.INVITE_BTN, switch_inline_query_chosen_chat=SwitchInlineQueryChosenChat(
        query="", allow_user_chats=True, allow_group_chats=True))


def profile_kb(inv, uid: int | None = None) -> Kb:
    """Profil tugmalari: har buyum ON/OFF (3 tadan qatorda), PRO, hamyon, do'kon, do'st taklif qilish."""
    if uid is not None:
        MENU_FROM[uid] = "profile"  # bu yerdan ochilgan Do'kon/Pro "Orqaga" - profilga qaytadi
    have = {i.item: i for i in inv}
    on = lambda c: have[c].enabled if c in have else True  # hali sotib olinmagan - yoqilgan (db.buy ham yoqadi)
    toggles = [Btn(text=f"{texts.ITEMS[c].split(' ', 1)[0]} - {'🟢 ON' if on(c) else '🔴 OFF'}", callback_data=f"t:{c}",
                   style="success" if on(c) else "danger")
               for c in texts.ITEMS if c in texts.ALWAYS_SHOWN or c in have and have[c].qty > 0]
    rows = grid(toggles, 3) if toggles else []
    rows += [[pro_btn()],
             [Btn(text=texts.BUY_BTN, callback_data="m:buy"), Btn(text=texts.GEM_BTN, callback_data="m:gem")],
             [Btn(text=texts.PAY_BTN, callback_data="m:pay"), Btn(text=texts.GIFT_BTN, callback_data="m:gift")],
             [Btn(text=texts.GROUPS_BTN, callback_data="m:groups"),
              Btn(text=texts.SHOP_BTN, callback_data="shop")]]
    if config.NEWS_URL:
        rows.append([Btn(text=texts.NEWS_BTN, url=config.NEWS_URL)])
    if uid is not None:
        rows.append([invite_btn(uid)])
    rows.append([back_btn()])
    return Kb(inline_keyboard=rows)  # yozuvlar qalin - BoldButtons (shaxsiy chatdagi hamma tugma)


def pro_btn() -> Btn:
    return Btn(text=texts.PRO_BTN, callback_data="m:pro", icon_custom_emoji_id=pro.BADGE_ID)


def back_btn() -> Btn:
    """Bosh menyuga qaytish (handlers.cb_menu, m:home)."""
    return Btn(text=texts.BACK_BTN, callback_data="m:home")


# Do'kon va Pro ham bosh menyudan, ham profildan ochiladi: "Orqaga" (m:back) qaysi biridan kelgan bo'lsa, o'shanga.
# profile_kb / handlers.start_kb yozib qo'yadi. ponytail: xotirada - restartdan keyin bosh menyuga qaytaradi.
MENU_FROM: dict[int, str] = {}


def menu_back() -> Btn:
    return Btn(text=texts.BACK_BTN, callback_data="m:back")


def grid(btns: list[Btn], cols: int | None = None) -> list[list[Btn]]:
    """Ko'p o'yinchida tugmalar 2-3 ustunda."""
    cols = cols or (1 if len(btns) <= 8 else 2 if len(btns) <= 30 else 3)
    return [btns[i:i + cols] for i in range(0, len(btns), cols)]


JOIN_CODE = {"oq": "oq", "qora": "qr"}  # deep link: join<kod><chat>


def bot_link(payload: str = "") -> str:
    return f"https://t.me/{BOT_USERNAME}" + (f"?start={payload}" if payload else "")


class Runner:
    def __init__(self, bot: Bot, chat_id: int, settings: dict, title: str = "", couple: bool = False,
                 teams: bool = False):
        self.bot, self.chat_id, self.s, self.title = bot, chat_id, settings, title
        self.couple = couple  # 💞 paralar o'yini (/couplegame)
        self.teams = teams  # ⚪⚫ Oq-Qora o'yini (/groupgame)
        self.sides: dict[int, str] = {}  # ro'yxatda: uid -> "oq"/"qora" (almashtirsa - yangilanadi)
        # javob berilmagan tugmali shaxsiy so'rovlar (tun/ovoz/👍👎): uid -> msg_id; faza tugagach o'chiriladi.
        # Xotirada: restartdan keyin qolganlari bosilganda o'chadi (handlers._late)
        self.prompts: dict[int, int] = {}
        self.picked: dict[int, int] = {}  # uid -> tanlov qilingan shaxsiy so'rov ("tanladingiz"; faza oxirida o'chmaydi)
        self.eph: dict[int, int] = {}  # uid -> guruhdagi ephemeral so'rov (tungi harakat/ovoz), faza oxirida o'chadi
        self.feed_lock = asyncio.Lock()  # jonli lenta qatorlari tartib bilan, birma-bir (_flush_live)
        self.genders: dict[int, str] = {}  # 💞 parasizlar: uid -> "m"/"f" (ro'yxat paytida, faqat xotirada)
        self.partners: dict[int, int] = {}  # qo'shilganda: uid -> /couple jufti (ro'yxatda juftlab ko'rsatish)
        self.members: list[tuple[int, str]] = []
        self.opener: int | None = None  # /game bosgan: adminlardan tashqari u ham /begin qila oladi
        self.lobby_msg: int | None = None
        self.lobby_deadline = 0.0
        self.lobby_dirty = False
        self.lobby_msgs = 0  # ro'yxat xabaridan keyin odamlar yozgan xabarlar (handlers.drop_commands sanaydi)
        self.game: Game | None = None
        self.game_id: int | None = None
        self.meta: dict = {}  # deadline, confirm_msg
        self.live_lines: list[str] = []  # tungi harakatlar va ovozlar: har biri alohida xabar
        self.cards: asyncio.Task | None = None  # o'yin boshidagi rol kartalari (fonda; tungi so'rovdan oldin kutiladi)
        self.confirm_dirty = False
        self.lock = asyncio.Lock()
        self.post_lock = asyncio.Lock()  # ro'yxat xabarini chiqarish: /game ikki marta bosilsa ikkita ro'yxat bo'lmasin
        self.confirm_shown: tuple[int, int] | None = None  # guruh xabaridagi 👍/👎 sonlari (keraksiz tahrir bo'lmasin)
        self.task: asyncio.Task | None = None
        self.last_words: dict[int, float] = {}
        # o'yinchilar chatlari (👻 / mafiya / Komissar-Serjant / 💞), har xabar: uid -> uning shaxsiy chatidagi nusxa
        # id'lari (reply uchun; xotirada, restartda yo'qoladi)
        self.relayed: list[dict[int, list[int]]] = []
        RUNNERS[chat_id] = self

    # ---------- lobby ----------
    async def open_lobby(self) -> None:
        self.lobby_deadline = time.time() + self.s["lobby"]
        async with self.post_lock:
            m = await send(self.bot, self.chat_id, self._lobby_text(), self._lobby_kb())
            self.lobby_msg = m.message_id if m else None
            self.lobby_msgs = 0
            self.task = asyncio.create_task(self._lobby_loop())
            if self.lobby_msg:
                await _call(self.bot.pin_chat_message, self.chat_id, self.lobby_msg, disable_notification=True)
                await db.save_lobby(self.chat_id, self.lobby_msg)
        for uid in NEXT.pop(self.chat_id, set()):
            await send(self.bot, uid, texts.next_game(self.title), self._lobby_kb())

    async def repost_lobby(self) -> None:
        """Ro'yxat yozishmalar orasida tepada qolib ketganda: o'sha ro'yxat bilan pastda qayta chiqadi."""
        if self.post_lock.locked():  # ro'yxat hozir chiqarilmoqda (bir vaqtda bosilgan /game) - u baribir pastda bo'ladi
            return
        async with self.post_lock:
            await self._repost_lobby()

    async def _repost_lobby(self) -> None:
        old = self.lobby_msg
        m = await send(self.bot, self.chat_id, self._lobby_text(), self._lobby_kb())
        if not m:
            return
        if self.game or self.chat_id not in RUNNERS:  # yuborish paytida o'yin boshlangan/bekor bo'lgan bo'lishi mumkin
            await _call(self.bot.delete_message, self.chat_id, m.message_id)
            return
        self.lobby_msg = m.message_id
        self.lobby_msgs = 0
        await db.save_lobby(self.chat_id, self.lobby_msg)
        if old:
            await _call(self.bot.delete_message, self.chat_id, old)
        await _call(self.bot.pin_chat_message, self.chat_id, self.lobby_msg, disable_notification=True)

    async def _drop_lobby_msg(self) -> None:
        """O'yin bekor bo'lganda: ro'yxat xabari pindan olinadi va o'chiriladi."""
        if self.lobby_msg:
            msg, self.lobby_msg = self.lobby_msg, None
            await _call(self.bot.unpin_chat_message, self.chat_id, message_id=msg)
            await _call(self.bot.delete_message, self.chat_id, msg)

    def _lobby_text(self) -> str:
        left = max(0, int(self.lobby_deadline - time.time()))
        if self.teams:
            return texts.teams_lobby(self.members, self.sides, left)
        return texts.couple_lobby(self.members, self.partners, left) if self.couple else texts.lobby(self.members, left)

    def _lobby_kb(self) -> Kb:
        if self.teams:  # ikki tugma: qaysi jamoaga (shaxsiy chatda /start joinoq<chat> / joinqr<chat>)
            return Kb(inline_keyboard=[[Btn(text=texts.TEAM_BTN[s], url=bot_link(f"join{JOIN_CODE[s]}{self.chat_id}"))
                                        for s in ("oq", "qora")]])
        if self.couple:  # 💞 qizil tugma (egasi talabi, 2026-12-09)
            return Kb(inline_keyboard=[[Btn(text=texts.COUPLE_JOIN_BTN, url=bot_link(f"join{self.chat_id}"),
                                            style="danger")]])
        return Kb(inline_keyboard=[[Btn(text=texts.JOIN_BTN, url=bot_link(f"join{self.chat_id}"))]])

    async def _lobby_loop(self) -> None:
        last_edit = time.time()
        while time.time() < self.lobby_deadline and len(self.members) < MAX_PLAYERS:
            await asyncio.sleep(1)
            # oxirgi daqiqada soniya sanaladi: har 10 s yangilanadi (guruh xabar limitini yemasin)
            every = 10 if self.lobby_deadline - time.time() < 70 else 30
            if (self.lobby_msg and self.lobby_msgs >= LOBBY_BUMP
                    and group_free(self.chat_id) > LOW_RESERVE):  # yozishmalar orasida tepada qoldi - pastga
                await self.repost_lobby()
                last_edit = time.time()  # yangi xabar o'zi yangi - darhol tahrir kerak emas
                continue
            if (self.lobby_msg and group_free(self.chat_id) > LOW_RESERVE  # o'yin boshi xabarlariga joy qolsin
                    and (self.lobby_dirty and time.time() - last_edit > 5 or time.time() - last_edit > every)):
                self.lobby_dirty, last_edit = False, time.time()
                await self._refresh_lobby()
        await self._start_game()

    async def _refresh_lobby(self) -> None:
        """Ro'yxatni yangilaydi; tahrirlab bo'lmasa (admin o'chirgan) - qayta yuboriladi, qo'shilish tugmasi yo'qolmaydi."""
        if not await edit(self.bot, self.chat_id, self.lobby_msg, self._lobby_text(), self._lobby_kb()):
            await self.repost_lobby()

    def join(self, uid: int, name: str, side: str | None = None) -> str:
        if self.game:
            return texts.ALREADY_JOINED if self.game.get(uid) else texts.NO_LOBBY
        if self.teams and side not in ("oq", "qora"):
            return texts.TEAM_PICK
        if PLAYING.get(uid) not in (None, self):
            return texts.ALREADY_IN_GAME
        if any(u == uid for u, _ in self.members) and (not self.teams or self.sides.get(uid) == side):
            return texts.ALREADY_JOINED  # qayta bosdi (Oq-Qora: jamoa almashtirish - qo'shilish emas)
        if len(self.members) >= MAX_PLAYERS:
            NEXT[self.chat_id].add(uid)
            return texts.LOBBY_FULL
        if all(u != uid for u, _ in self.members):
            self.members.append((uid, name))  # nickname ko'rsatishda qo'yiladi (PRO tugasa - darhol yo'qoladi)
            PLAYING[uid] = self
            self.lobby_dirty = True
        if self.teams:  # yangi qo'shildi yoki jamoasini almashtirdi
            self.lobby_dirty |= self.sides.get(uid) != side
            self.sides[uid] = side
            return texts.team_joined(side)
        return texts.JOINED

    def extend(self, secs: int = 60) -> None:
        self.lobby_deadline += secs
        self.lobby_dirty = True

    def force_start(self) -> None:
        self.lobby_deadline = 0

    async def _start_game(self) -> None:
        await db.drop_lobby(self.chat_id)  # ro'yxat bosqichi tugadi (boshlandi yoki bekor)
        if self.couple:  # /couple juftlari birga; qolganlar (parasi yo'q / jufti kelmagan) - shu o'yin uchun tasodifiy
            partners = {u: p for u, _ in self.members if (p := await db.partner(u))}
            pairs = couple_pairs([u for u, _ in self.members], partners)
            rest = [u for u, _ in self.members if u not in pairs]  # o'g'il-qiz iloji boricha; toq - bittasi chiqariladi
            pairs |= random_pairs(rest, self.genders, random.SystemRandom())
            dropped = [(u, n) for u, n in self.members if u not in pairs]
            self.members = [(u, n) for u, n in self.members if u in pairs]
            for u, _ in dropped:
                PLAYING.pop(u, None)
                await send(self.bot, u, texts.COUPLE_DROPPED)
            if dropped:
                await send(self.bot, self.chat_id, texts.couple_dropped(dropped))
        sides = {u: self.sides[u] for u, _ in self.members if u in self.sides}
        oq, qora = (sum(1 for s in sides.values() if s == x) for x in ("oq", "qora"))
        if self.teams and (oq != qora or oq < 2):  # ⚪⚫ jamoalar teng bo'lmasa - bekor
            await self._drop_lobby_msg()
            await send(self.bot, self.chat_id, texts.teams_unequal(oq, qora))
            self.close()
            return
        if len(self.members) < MIN_PLAYERS:  # ro'yxat xabari o'chadi, bekor qilingani alohida yoziladi
            await self._drop_lobby_msg()
            await send(self.bot, self.chat_id, texts.NEED_COUPLES if self.couple else texts.NEED_PLAYERS)
            self.close()
            return
        if self.lobby_msg:
            await _call(self.bot.unpin_chat_message, self.chat_id, message_id=self.lobby_msg)
        uids = [u for u, _ in self.members]
        items = await db.game_items(uids) if self.s["items"] else {}
        order = self.members[:]  # o'yindagi raqamlar tasodifiy: kim birinchi bosgani 1-raqam bo'lmaydi
        random.SystemRandom().shuffle(order)
        self.game = Game.create(self.chat_id, order, random.SystemRandom().randrange(2 ** 31),
                                frozenset(self.s["disabled"]), items, AFK_LIMIT if self.s.get("afk", True) else 0,
                                self.s.get("confirm", True), history=await db.recent_roles(uids))
        if self.couple:
            self.game.pairs, self.game.couple_mode = pairs, True
        if self.teams:
            self.game.sides = sides
        spent = self.game.use_role_picks() + [(u, "ticket") for u in self.game.use_tickets()]
        self.game.bros_to_pair()  # 💞 Aka va Uka - bitta juft
        self.meta["started"] = time.time()
        self.game_id = await db.create_game(self.chat_id, self.state())
        if self.game_id is None:  # o'yin yaratilmadi - buyumlar yechilmaydi
            await send(self.bot, self.chat_id, texts.GAME_EXISTS)
            self.close()
            return
        for uid, item in spent:
            await db.change_item(uid, item, -1)
        role_kb = Kb(inline_keyboard=[[Btn(text=texts.ROLE_BTN, callback_data=f"r:{self.game_id}")]])
        # ro'yxat xabari o'chadi -> "O'YIN BOSHLANDI" -> Tun GIF -> tiriklar va tarkib (paralar o'yinida ham:
        # juftlar tiriklar ro'yxatida bir qatorda - egasining talabi 2026-12-15)
        await self._drop_lobby_msg()
        await send(self.bot, self.chat_id, texts.GAME_STARTED, role_kb)  # botga o'tmasdan rolni ko'rish

        # rol, keyin sheriklar alohida; fonda - Tun GIF'i kartalar tugashini kutmaydi
        self.cards = spawn(send_many(self.bot, [(p.uid, t, None) for p in self.game.players
                                                for t in texts.role_msgs(self.game, p.uid)]))
        await self._loop()

    # ---------- faza sikli ----------
    def state(self) -> dict:
        return {"game": self.game.to_dict(), "meta": self.meta}

    async def save(self) -> None:
        await db.save_game(self.game_id, self.state())

    async def sync_item(self, uid: int, item: str) -> None:
        """O'yin paytida yoqilgan/o'chirilgan/sotib olingan himoya shu zahoti ishlaydi (egasi talabi, 2026-11-22).
        Bir o'yinda bir marta qoidasi saqlanadi (`Player.used`)."""
        if item.startswith("r_") or item == "ticket" or not self.s.get("items", True):  # rol tanlash/chipta - faqat boshida; guruhda buyumlar o'chiq
            return
        async with self.lock:
            g = self.game
            p = g and g.phase != FINISHED and g.get(uid)
            if not p or not p.alive:
                return
            inv = next((i for i in await db.inventory(uid) if i.item == item), None)
            if inv and inv.enabled and inv.qty > 0:
                p.items[item] = inv.qty
            else:
                p.items.pop(item, None)
            await self.save()

    async def _loop(self) -> None:
        try:
            while self.game.phase != FINISHED:
                await self._step()
            await self._finish()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("game %s crashed", self.game_id)
            await self.abort("⚠️ Texnik xato tufayli o'yin to'xtatildi. Uzr!")

    async def _step(self) -> None:
        g, ph = self.game, self.game.phase
        if "deadline" not in self.meta:
            secs = self.s[{NIGHT: "night", DAY: "day", VOTING: "vote", CONFIRM: "vote"}[ph]]
            await self._intro(ph, secs)
            # vaqt tugmalar chiqqandan keyin boshlanadi: guruh limiti navbatida kutish (ko'p ovoz lentasidan keyin
            # 60 s gacha) ovoz vaqtini yeb qo'ymasin - aks holda 👍/👎 chiqishi bilan natija e'lon qilinardi
            self.meta["deadline"] = time.time() + secs
            await self.save()
        done = {NIGHT: g.all_acted, VOTING: self._all_voted, CONFIRM: self._all_confirmed}.get(ph, lambda: False)
        last_edit = 0.0
        while time.time() < self.meta["deadline"] and not done() and g.phase == ph:
            await asyncio.sleep(1)
            if self.live_lines:
                spawn(self._flush_live())  # fonda: limit kutilsa ham faza vaqti o'z vaqtida tugaydi
            if (self.confirm_dirty and time.time() - last_edit >= 3  # 👍/👎 sonlari, 3 s da bir
                    and group_free(self.chat_id) > LOW_RESERVE):  # limit zaxirasi natija va Tun GIF'iga qoladi
                self.confirm_dirty, last_edit = False, time.time()
                await self._edit_confirm(final=False)
        if g.phase != ph:  # /leave o'yinni tugatgan bo'lishi mumkin
            return await self._flush_live()
        async with self.lock:
            self.meta.pop("deadline", None)
            if ph == NIGHT:
                ev = g.resolve_night()
            elif ph == DAY:
                ev = g.start_voting() or None  # Afsungar tanlamagan bo'lsa - qotillaridan biri baribir ketadi
            elif ph == VOTING:
                ev = g.resolve_vote()
            else:
                await self._edit_confirm(final=True)
                ev = g.resolve_confirm()
            if ev:
                await self._economy(ev)
            await self.save()
        old, self.prompts = self.prompts, {}
        olde, self.eph = self.eph, {}
        self.picked = {}
        spawn(self._clear_prompts(old, olde))  # fonda: e'lon kechikmasin
        await self._flush_live()  # tungi/ovoz qatorlari (fondagilar ham) e'londan oldin chiqib bo'lsin
        if ev is not None:
            await self._announce(ph, ev)

    async def _intro(self, ph: str, secs: int) -> None:
        g = self.game
        if ph == NIGHT:
            await send_gif(self.bot, self.chat_id, "tun.mp4", texts.NIGHT_CAPTION,
                           Kb(inline_keyboard=[[Btn(text="🌙 Botga o'tish", url=bot_link())]]))
            # har tun: Tun -> tirik o'yinchilar va tarkib (kunduzigidek)
            await send(self.bot, self.chat_id, f"{texts.alive_list(g)}\n\n{texts.alive_composition(g)}")
            items = []
            for p in g.night_actors():
                if kb := self.night_kb(p.uid):
                    items.append((p.uid, texts.night_prompt(g, p.uid), kb))  # faqat botda (guruhdagi ephemeral nusxa o'yinga xalal berardi)
                elif p.role == "donishmand":  # tungi tugmasi yo'q: eshitish ishlayotganini bilsin
                    items.append((p.uid, f"🌙 <b>{g.day}-tun</b>\n\n{texts.DONISHMAND_NIGHT}", None))
            if self.cards:  # 1-tun: avval rol kartasi, keyin tungi so'rov
                cards, self.cards = self.cards, None
                await cards
            sent = await send_many(self.bot, items)
            for uid, _, kb in items:
                if kb:
                    self._prompt(uid, sent[uid][0])
        elif ph == DAY:
            await send_gif(self.bot, self.chat_id, "kun.mp4", texts.DAY_CAPTION)
            await send(self.bot, self.chat_id, texts.day_start(g, secs))
        elif ph == VOTING:
            await send(self.bot, self.chat_id, texts.vote_prompt(g, secs),
                       Kb(inline_keyboard=[[Btn(text="🗳 Ovoz berish", url=bot_link())]]))
            sent = await send_many(self.bot, [(p.uid, texts.vote_pm(g), self.vote_kb(p.uid))
                                              for p in g.alive() if g.can_vote(p.uid)])
            for uid, ms in sent.items():
                self._prompt(uid, ms[0])
        else:
            m = await send(self.bot, self.chat_id, texts.confirm_prompt(g, secs), self._confirm_kb())
            self.meta["confirm_msg"] = m.message_id if m else None
            self.confirm_shown = g.confirm_tally()
            # tugmalar botda ham: admin guruhdagi xabarni o'chirsa ham hamma ovoz bera oladi
            pm_kb = self._confirm_kb(pm=True)
            sent = await send_many(self.bot, [(p.uid, texts.confirm_pm(g), pm_kb) for p in g.alive() if g.can_confirm(p.uid)])
            for uid, ms in sent.items():
                self._prompt(uid, ms[0])
        await self._bots_act(ph)

    def _prompt(self, uid: int, m) -> None:
        if m:
            self.prompts[uid] = m.message_id

    def _eph(self, uid: int, m) -> None:
        if m and getattr(m, "ephemeral_message_id", None):
            self.eph[uid] = m.ephemeral_message_id

    async def _del_eph(self, uid: int, eid: int) -> None:
        await _call(self.bot.delete_ephemeral_message, chat_id=self.chat_id, receiver_user_id=uid, ephemeral_message_id=eid)

    async def drop_prompt(self, uid: int, via_eph: bool) -> None:
        """Tanlov qilindi: bosilgan nusxa "tanladingiz" bo'lib qoladi, ikkinchisi (shaxsiy chat yoki guruhdagi
        ephemeral) o'chadi - qayta tanlab bo'lmasin. Guruhdagisi baribir faza oxirida o'chadi."""
        mid = self.picked.pop(uid, None)
        if via_eph:
            if mid:
                await _call(self.bot.delete_message, uid, mid)
        elif (eid := self.eph.pop(uid, None)) is not None:
            await self._del_eph(uid, eid)

    async def _clear_prompts(self, prompts: dict[int, int], ephs: dict[int, int] | None = None) -> None:
        """Faza tugadi: javob berilmagan so'rovlar o'chiriladi - shaxsiy chat toza qoladi; guruhdagi ephemeral
        so'rovlar (tanlangani ham) o'chadi."""
        for uid, mid in prompts.items():
            await _call(self.bot.delete_message, uid, mid)
        for uid, eid in (ephs or {}).items():
            await self._del_eph(uid, eid)

    def add_bots(self, n: int) -> None:
        """/testgame: n ta bot-o'yinchi qo'shish."""
        start = FAKE_BASE + len(self.members)
        for i in range(n):
            if len(self.members) < MAX_PLAYERS:
                self.members.append((start + i, f"🤖 Bot {len(self.members) + 1}"))
        self.lobby_dirty = True

    async def _bots_act(self, ph: str) -> None:
        g = self.game
        for p in [p for p in (g.night_actors() if ph == NIGHT else g.alive()) if p.uid >= FAKE_BASE]:
            if ph == NIGHT and (acts := g.available_actions(p.uid)):
                k = random.choice(acts)
                ts = g.targets(p.uid, k)
                if ts or k in NO_TARGET:
                    await self.on_action(p.uid, g.day, k, random.choice(ts) if ts else 0)
            elif ph == VOTING and g.can_vote(p.uid):
                others = [x.uid for x in g.alive() if x.uid != p.uid]
                await self.on_vote(p.uid, g.day, random.choice(others + [0]))
            elif ph == CONFIRM and g.can_confirm(p.uid):
                await self.on_confirm(p.uid, g.day, random.random() < 0.6)

    def _all_voted(self) -> bool:
        g = self.game
        return all(p.uid in g.votes for p in g.alive() if g.can_vote(p.uid))

    def _all_confirmed(self) -> bool:
        g = self.game
        return all(p.uid in g.confirms for p in g.alive() if g.can_confirm(p.uid))

    def _confirm_kb(self, pm: bool = False) -> Kb:
        pre = f"c:{self.game_id}:{self.game.day}"
        yes, no = ("Osilsin", "Rahm qilinsin") if pm else self.game.confirm_tally()
        return Kb(inline_keyboard=[[Btn(text=f"👍 {yes}", callback_data=f"{pre}:1"),
                                    Btn(text=f"👎 {no}", callback_data=f"{pre}:0")]])

    async def _edit_confirm(self, final: bool) -> None:
        g = self.game
        if g.phase != CONFIRM or g.candidate is None:  # kech kelgan bosish: tasdiq allaqachon tugagan
            self.confirm_dirty = False
            return
        mid = self.meta.get("confirm_msg")
        if final:  # tahrirlab bo'lmasa (xabar o'chirilgan) - natija yangi xabar bo'lib chiqadi
            self.confirm_dirty = False
            self.meta.pop("confirm_msg", None)
            if not (mid and await edit(self.bot, self.chat_id, mid, texts.confirm_result(g))):
                await send(self.bot, self.chat_id, texts.confirm_result(g))
            return
        if g.confirm_tally() == self.confirm_shown:
            return
        self.confirm_shown = g.confirm_tally()
        text, kb = texts.confirm_prompt(g, self.s["vote"]), self._confirm_kb()
        if not (mid and await edit(self.bot, self.chat_id, mid, text, kb)):  # admin o'chirdi - qayta yuboriladi
            m = await send(self.bot, self.chat_id, text, kb)
            self.meta["confirm_msg"] = m.message_id if m else None

    async def on_confirm(self, uid: int, day: int, yes: bool) -> bool:
        async with self.lock:
            g = self.game
            if not g or g.day != day or not g.cast_confirm(uid, yes):
                return False
            await self.save()
            self.confirm_dirty = True
        return True

    def _labeler(self, uid: int):
        """Tugma: (matn, icon). "5. Ism": o'yin boshidagi raqam; sheriklar oldida rol emojisi; PRO - belgi ikonkasi."""
        g = self.game
        mates = {m.uid: ROLES[m.role].name.split(" ", 1)[0] for m in g.teammates(uid)}

        def label(t: int) -> tuple[str, str | None]:
            text, icon = pro.label(t, g.get(t).name)
            mark = texts.side_mark(g, t)  # ⚪/⚫ Oq-Qora o'yinida
            return f"{g.num(t)}. {mark}" + (f"{mates[t]} {text}" if t in mates else text), icon  # raqam - ro'yxatdagi
        return label

    def _btn(self, lab: tuple[str, str | None], data: str) -> Btn:
        return Btn(text=lab[0], callback_data=data, icon_custom_emoji_id=lab[1])

    def vote_kb(self, uid: int) -> Kb:
        g = self.game
        label = self._labeler(uid)
        rows = [[self._btn(label(p.uid), f"v:{self.game_id}:{g.day}:{p.uid}")]
                for p in g.alive() if p.uid != uid]  # bir ustunda
        rows.append([Btn(text=texts.SKIP_BTN, callback_data=f"v:{self.game_id}:{g.day}:0")])
        return Kb(inline_keyboard=rows)

    async def _flush_live(self) -> None:
        """Har tungi harakat/ovoz - doim alohida xabar (birlashtirilmaydi). Guruh limiti (~20/daqiqa) to'lsa,
        send() navbat kutadi; faza sikli buni fonda chaqiradi (spawn) - tun vaqti cho'zilmaydi.
        feed_lock (FIFO) qatorlar tartibini saqlaydi; e'londan oldin await qilinadi - natija hamma qatorlardan keyin."""
        lines, self.live_lines = self.live_lines, []
        async with self.feed_lock:
            for line in lines:
                await send(self.bot, self.chat_id, line)

    async def _economy(self, ev) -> None:
        for e in ev:
            if e.kind == "robbed" and e.data["what"] == "dollars":
                e.data["amount"] = await db.rob_dollars(e.target, e.uid)
            elif e.kind == "robbed" and e.data["what"] == "item":
                await db.change_item(e.target, e.data["item"], -1)
                await db.change_item(e.uid, e.data["item"], 1)
            elif e.kind == "item_used":
                await db.change_item(e.uid, e.data["item"], -1)
            elif e.kind == "dug":
                await db.add_balance(e.uid, e.data["dollars"], e.data["diamonds"])

    async def _announce(self, ph: str, ev) -> None:
        g = self.game
        pub, priv = texts.morning(g, ev)
        if ph == NIGHT:  # tungi voqealar - bitta xabarda
            pub = ["\n\n".join(pub) if pub else choice(texts.QUIET)]
        for text in pub:
            await send(self.bot, self.chat_id, text)
        await send_many(self.bot, [(uid, t, None) for uid, t in priv])
        if g.phase == DAY:  # Ovchi: tanlagan odamining roli + kunduzi o'ldirish tugmasi
            kb = Kb(inline_keyboard=[[Btn(text=texts.HUNT_BTN, callback_data=f"h:{self.game_id}:{g.day}")]])
            for e in ev:
                if e.kind == "checked" and [e.uid, e.target] in g.hunt:
                    await send(self.bot, e.uid, texts.hunt_pm(g, e.target, e.data["result"]), kb)
            if g.vendetta and any(e.kind == "killed" and e.target == g.vendetta[0] for e in ev):
                await send(self.bot, g.vendetta[0], texts.VENDETTA_PM, self.vendetta_kb())
        if g.phase != FINISHED:  # har qanday o'limdan keyin so'nggi so'z
            hanged = {e.target for e in ev if e.kind == "hanged"}
            hunted = {e.target for e in ev if e.kind == "hunted"}
            collapsed = {e.target for e in ev if e.kind == "collapsed"}
            dead = texts.victims(ev)
            until = time.time() + LAST_WORDS_SECS
            for uid in dead:
                self.last_words[uid] = until
            await send_many(self.bot, [(uid, texts.death_pm(uid in hanged, uid in hunted, uid in collapsed), None)
                                       for uid in dead])
            # o'lim xabarlari ketayotganda so'nggi so'z yozilgan bo'lishi mumkin (last_words dan chiqqan): self.last_words[uid]
            # KeyError o'yinni to'xtatardi (prod 2026-12-16) - muddat oldindan olinadi
            for uid in dead:
                spawn(self._last_words_timeout(uid, until))

    def vendetta_kb(self) -> Kb:
        """Tunda o'ldirilgan Afsungarga: qotillarning faqat rollari (kimligi emas) + Kechirish."""
        g = self.game
        pre = f"av:{self.game_id}:{g.day}"
        rows = [[Btn(text=f"💀 {texts.role(g.get(u).role)}", callback_data=f"{pre}:{i}")] for i, u in enumerate(g.vendetta[1])]
        return Kb(inline_keyboard=rows + [[Btn(text=texts.VENDETTA_FORGIVE_BTN, callback_data=f"{pre}:f")]])

    async def on_vendetta(self, uid: int, day: int, idx: int | None) -> list | None:
        """Afsungar kunduzi qotilini olib ketdi yoki kechirdi. O'yin tugasa - faza sikli ko'radi."""
        async with self.lock:
            g = self.game
            ev = g.afsungar_take(uid, idx) if g and g.day == day else None
            if ev is None:
                return None
            await self.save()
        if idx is not None:
            await self._announce(DAY, ev)
        return ev

    async def on_hunt(self, uid: int, day: int) -> bool:
        """Ovchi kunduzi "💀 O'ldirish" bosdi: o'ldirish, jarima (pul o'ldirilganga), e'lon, so'nggi so'z.
        O'yin tugasa - faza sikli buni ko'radi va _finish qiladi."""
        async with self.lock:
            g = self.game
            ev = g.hunter_kill(uid) if g and g.day == day else None
            if not ev:
                return False
            await self.save()
            if fine := ev[0].data["fine"]:
                await db.hunt_fine(uid, ev[0].target, fine)
        await self._announce(DAY, ev)
        return True

    async def _finish(self) -> None:
        g = self.game
        double = {p.uid for p in g.players if p.won and p.alive and (q := g.partner(p.uid)) and q.won and q.alive}
        await db.finish_game(self.game_id, self.chat_id, "finished", g.winner,
                             [(p.uid, p.role, p.team, p.alive, p.won) for p in g.players], double)
        for inviter, name in await db.pay_referrals([p.uid for p in g.players if p.uid < FAKE_BASE]):
            await send(self.bot, inviter, texts.ref_bonus(name))
        self.close()
        minutes = max(1, round((time.time() - self.meta["started"]) / 60)) if "started" in self.meta else None
        await send(self.bot, self.chat_id, texts.game_over(g, minutes))
        items = []
        for p in g.players:
            reward = config.REWARD_PLAY + (pro.win_reward(p.uid) * (2 if p.uid in double else 1) if p.won else 0)
            if p.uid >= FAKE_BASE:
                continue
            u = await db.get_user(p.uid)
            inv = await db.inventory(p.uid) if u else []
            items.append((p.uid, texts.result_pm(p.won, reward, u, inv), profile_kb(inv, p.uid) if u else None,
                          EFFECT_WIN if p.won else None))
        await send_many(self.bot, items)
        if g.couple_mode:  # bot tasodifan juft qilganlarga: haqiqiy para bo'lasizmi? (egasining talabi 2026-12-15)
            await self.offer_pairs(g)  # o'yin allaqachon yopilgan - kutish hech narsani ushlamaydi
        if self.s.get("rank_tag", True):
            spawn(set_rank_tags(self.bot, self.chat_id, [p.uid for p in g.players if p.uid < FAKE_BASE]))

    async def offer_pairs(self, g: Game) -> None:
        """Haqiqiy para bo'lmagan juftlarga (ikkalasi ham hozir parasiz) - har biriga "para bo'lasizmi?" Ha/Yo'q."""
        for p in g.players:
            q = g.partner(p.uid)
            if not q or p.uid > q.uid or q.uid >= FAKE_BASE:
                continue
            if await db.partner(p.uid) or await db.partner(q.uid):  # /couple jufti yoki boshqasi bilan band
                continue
            key = (p.uid, q.uid)
            OFFERS[key] = {"chat": self.chat_id, "yes": set()}
            kb = Kb(inline_keyboard=[[Btn(text=texts.PAIR_YES_BTN, callback_data=f"po:{key[0]}:{key[1]}:1"),
                                      Btn(text=texts.PAIR_NO_BTN, callback_data=f"po:{key[0]}:{key[1]}:0")]])
            await send_many(self.bot, [(p.uid, texts.pair_offer(q.uid, q.name), kb),
                                       (q.uid, texts.pair_offer(p.uid, p.name), kb)])

    async def abort(self, text: str = texts.STOPPED) -> None:
        if self.game_id:
            await db.finish_game(self.game_id, self.chat_id, "aborted", None, [])
        else:  # ro'yxat bosqichida /stop
            await self._drop_lobby_msg()
            await db.drop_lobby(self.chat_id)
        await send(self.bot, self.chat_id, text)
        self.close()
        if self.task and self.task is not asyncio.current_task():
            self.task.cancel()

    def close(self) -> None:
        if RUNNERS.get(self.chat_id) is self:
            del RUNNERS[self.chat_id]
        for uid in [u for u, r in PLAYING.items() if r is self]:
            del PLAYING[uid]

    # ---------- tungi harakatlar ----------
    def night_kb(self, uid: int, kind: str | None = None) -> Kb | None:
        g = self.game
        acts = g.available_actions(uid)
        if not acts:
            return None
        pre = f"{self.game_id}:{g.day}"
        skip = [Btn(text=texts.SKIP_NIGHT_BTN, callback_data=f"a:{pre}:{SKIP}:0")]  # har menyuda pastda
        if kind is None and len(acts) > 1:
            # harakatlar bitta qatorda yonma-yon (🔍 Tekshirish | 🔫 Otish)
            return Kb(inline_keyboard=[[Btn(text=ACTION_LABELS[k], callback_data=f"k:{pre}:{k}") for k in acts], skip])
        kind = kind or acts[0]
        # bir nechta harakatli rol (Komissar: tekshirish/otish): adashib bossa - harakat tanlashga qaytadi
        back = [[Btn(text=texts.BACK_BTN, callback_data=f"k:{pre}:menu")]] if len(acts) > 1 else []
        if kind in NO_TARGET:
            return Kb(inline_keyboard=[[Btn(text=ACTION_LABELS[kind], callback_data=f"a:{pre}:{kind}:0")], skip] + back)
        label = self._labeler(uid)
        rows = grid([self._btn(label(t), f"a:{pre}:{kind}:{t}") for t in g.targets(uid, kind)])
        return Kb(inline_keyboard=rows + [skip] + back)

    async def on_action(self, uid: int, day: int, kind: str, target: int, rifle: bool = False) -> bool:
        if kind == "blast":  # osilgan Afsungar: tanlagani shu zahoti o'ladi
            return await self._blast(uid, day, target)
        async with self.lock:
            g = self.game
            again = g is not None and (uid in g.actions or uid in g.mafia_votes)  # tanlovni almashtirdi
            prev = g.mafia_votes.get(uid, "-") if g else "-"
            was_rifle = g is not None and uid in g.rifle
            if not g or g.phase != NIGHT or g.day != day or not g.submit(uid, kind, target or None, rifle):
                return False
            await self.save()
            if (mid := self.prompts.pop(uid, None)) is not None:
                self.picked[uid] = mid  # "tanladingiz" bo'lib qoladi - faza oxirida o'chirilmaydi
            if uid in g.rifle and not was_rifle:  # 🔫 Ha bosildi - guruhga (qayta tanlovda ham)
                self.live_lines.append(texts.RIFLE_FEED)
            elif not again and g.get(uid).alive:  # qayta tanlov va o'lgan Afsungar guruhga yozilmaydi (maska sir qolsin)
                line = texts.skip_feed(g.get(uid).role) if kind == SKIP else texts.act_feed(g.get(uid).role, kind)
                if line:
                    self.live_lines.append(line)
        if again and prev == (target or None):  # xuddi o'sha tanlov - sheriklarga qayta yozilmaydi
            return True
        if kind == SKIP and g.get(uid).role == "don":
            for m in g.teammates(uid):
                if m.alive:
                    await send(self.bot, m.uid, texts.DON_SKIPPED)
        if kind == "mafia_kill":
            me = g.get(uid)
            for m in g.teammates(uid):
                if m.alive:
                    await send(self.bot, m.uid, texts.mafia_voted(texts.pm(g, me.uid), texts.pm(g, target)))
        if kind == "pair":  # Aka/Uka bir nishonni tanlashi kerak - tanlov akasi/ukasiga ko'rinadi
            me = g.get(uid)
            for m in g.players:
                if m.alive and m.uid != uid and m.role in ("aka", "uka"):
                    await send(self.bot, m.uid, texts.pair_picked(me.role, texts.pm(g, me.uid), texts.pm(g, target)))
        return True

    async def _blast(self, uid: int, day: int, target: int) -> bool:
        async with self.lock:
            g = self.game
            ev = g.blast_now(uid, target) if g and g.day == day else None
            if not ev:
                return False
            await self.save()
            self.prompts.pop(uid, None)
        await self._announce(NIGHT, ev)
        if g.phase == NIGHT:  # yangi Don / Komissar tunning o'rtasida - harakat tugmasi kerak
            for e in ev:
                if e.kind == "promoted" and (kb := self.night_kb(e.uid)):
                    self._prompt(e.uid, await send(self.bot, e.uid, texts.night_prompt(g, e.uid), kb))
        return True

    async def on_vote(self, uid: int, day: int, target: int) -> bool:
        async with self.lock:
            g = self.game
            if not g or g.day != day or uid in g.votes or not g.cast_vote(uid, target or None):
                return False  # ovoz bir marta: tez ikki bosishda lenta takrorlanmasin
            await self.save()
            if (mid := self.prompts.pop(uid, None)) is not None:
                self.picked[uid] = mid
            self.live_lines.append(texts.vote_feed(g, uid, target or None))
        return True

    async def _last_words_timeout(self, uid: int, deadline: float) -> None:
        """So'nggi so'z yozilmay vaqt tugasa - o'ziga xabar."""
        await asyncio.sleep(max(0.0, deadline - time.time()))
        if self.last_words.get(uid) == deadline:
            del self.last_words[uid]
            await send(self.bot, uid, texts.LAST_WORDS_TIMEOUT)

    def _relay_post(self, uid: int, msg_id: int | None, reply_to: int | None):
        """Yangi xabar yozuvi (post) va reply qilingan eski xabar yozuvi (src): har kimda o'z nusxasiga reply bo'ladi."""
        src = next((m for m in reversed(self.relayed) if reply_to in m.get(uid, ())), {}) if reply_to else {}
        post = {uid: [msg_id]} if msg_id else {}
        self.relayed.append(post)
        return post, src

    async def _relay_send(self, d: int, text: str, post: dict, src: dict) -> None:
        m = await send(self.bot, d, text, reply_to=src[d][-1] if src.get(d) else None)
        if m:
            post.setdefault(d, []).append(m.message_id)

    async def on_private_media(self, uid: int, msg_id: int, reply_to: int | None = None) -> bool:
        """👻 O'liklar chatiga stiker/GIF/ovozli/dumaloq video: har o'likka sarlavha + nusxa (egasining talabi 2026-12-15)."""
        g = self.game
        p = g.get(uid) if g else None
        if not p or p.alive or uid in self.last_words:
            return False
        if not pro.is_pro(uid):  # faqat Pro (egasining talabi 2026-12-15); matn hammaga
            await send(self.bot, uid, texts.GHOST_MEDIA_PRO, Kb(inline_keyboard=[[pro_btn()]]))
            return True
        post, src = self._relay_post(uid, msg_id, reply_to)
        for d in g.players:
            if not d.alive and d.uid != uid and d.uid < FAKE_BASE:
                await self._relay_send(d.uid, texts.ghost(texts.pm(g, p.uid), ""), post, src)
                if m := await _call(self.bot.copy_message, d.uid, uid, msg_id):
                    post.setdefault(d.uid, []).append(m.message_id)  # oxirgisi - reply shu nusxaga
        return True

    async def on_private_text(self, uid: int, text: str, entities=None, msg_id: int | None = None,
                              reply_to: int | None = None) -> bool:
        """text - oddiy matn (mantiq uchun); ko'rsatishda texts.said: premium emoji saqlanadi."""
        g = self.game
        if not g:
            return False
        if (deadline := self.last_words.pop(uid, None)) is not None:
            if deadline > time.time():
                await send(self.bot, self.chat_id, texts.last_words(g, uid, texts.said(text, entities)))
                await send(self.bot, uid, texts.LAST_WORDS_SENT)
            else:  # kechikdi: hech qayerga yuborilmaydi
                await send(self.bot, uid, texts.LAST_WORDS_LATE)
            return True
        p = g.get(uid)
        if g.pairs and p and p.alive and (text.startswith("+") or g.partner(uid)):  # 💞 juftga: + shart emas (egasining
            q = g.partner(uid)  # talabi 2026-12-14) - paralar o'yinida faqat jufti bilan gaplashadi (mafiya chati ham yo'q)
            body = text.lstrip("+").lstrip()
            if q and q.alive and body:
                await self._relay_send(q.uid, texts.partner_msg(texts.pm(g, p.uid), texts.said(text, entities, len(text) - len(body))),
                                       *self._relay_post(uid, msg_id, reply_to))
                await send(self.bot, uid, texts.PARTNER_SENT)
            else:
                await send(self.bot, uid, texts.NO_PARTNER)
            return True
        if p and not p.alive:  # 👻 o'liklar chati
            post, src = self._relay_post(uid, msg_id, reply_to)
            for d in g.players:
                if not d.alive and d.uid != uid:
                    await self._relay_send(d.uid, texts.ghost(texts.pm(g, p.uid), texts.said(text, entities)), post, src)
            return True
        if g.phase != NIGHT or not p or not (p.team == MAFIA or p.role in ("komissar", "serjant")):
            return False
        post, src = self._relay_post(uid, msg_id, reply_to)
        for m in g.teammates(uid):
            if m.alive:
                await self._relay_send(m.uid, texts.relay(texts.pm(g, p.uid), texts.said(text, entities)), post, src)
        dn = g.by_role("donishmand")
        if dn and dn.uid != uid:
            await self._relay_send(dn.uid, texts.overheard(texts.said(text, entities)), post, src)
        return True

    async def move(self, new_id: int) -> None:
        """Guruh supergroup'ga aylandi: Telegram yangi chat ID beradi, eski xabar ID'lari yaroqsiz."""
        RUNNERS.pop(self.chat_id, None)
        old, self.chat_id = self.chat_id, new_id
        RUNNERS[new_id] = self
        self.lobby_msg = None
        if self.game:  # bazadagi yozuvlarni handlers.on_migrate ko'chiradi (db.move_chat)
            self.game.chat_id = new_id
            await self.save()

    async def leave(self, uid: int) -> None:
        if not self.game:
            self.members = [(u, n) for u, n in self.members if u != uid]
            PLAYING.pop(uid, None)
            self.lobby_dirty = True
            return
        if PLAYING.get(uid) is self:  # boshqa guruhdagi o'yinga kira olsin
            del PLAYING[uid]
        async with self.lock:
            ev = self.game.kill_player(uid)
            if not ev:
                return
            await self.save()
        await self._announce(DAY, ev)


async def restore(bot: Bot) -> None:
    for row in await db.lobbies():  # ro'yxatlar xotirada edi - qayta ishga tushishda yo'qoldi
        await _call(bot.unpin_chat_message, row.chat_id, message_id=row.msg_id)
        await _call(bot.delete_message, row.chat_id, row.msg_id)
        await send(bot, row.chat_id, texts.LOBBY_LOST)
        await db.drop_lobby(row.chat_id)
    for row in await db.running_games():
        r = Runner(bot, row.chat_id, await db.group_settings(row.chat_id))
        r.game, r.meta, r.game_id = Game.from_dict(row.state["game"]), row.state.get("meta", {}), row.id
        for p in r.game.players:
            PLAYING[p.uid] = r
        r.task = asyncio.create_task(r._loop())
        log.info("restored game %s in %s", row.id, row.chat_id)
