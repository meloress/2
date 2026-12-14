"""Animatsion (custom) emoji. Ishga tushishda config.EMOJI_PACK to'plamidan oddiy emoji -> custom_emoji_id
olinadi; session middleware har bir xabar va tugmada to'plamda bor emojilarni almashtiradi, qolgani oddiy qoladi.
Telegram rad etsa (masalan, bot egasida Premium yo'q), xabar oddiy emoji bilan qayta yuboriladi va almashtirish
shu ishga tushish davomida o'chiriladi (har xabar ikki marta ketmasin).
"""
import logging
import re

from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import (EditEphemeralMessageReplyMarkup, EditEphemeralMessageText, EditMessageCaption,
                             EditMessageReplyMarkup, EditMessageText, SendAnimation,
                             SendDocument, SendMessage, SendPhoto)
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

log = logging.getLogger(__name__)
VS16 = "️"
IDS: dict[str, str] = {}  # oddiy emoji (VS16siz) -> custom_emoji_id
ROLE_KEYS: set[str] = set()  # IDS dagi rol portretlari (load_roles); guruh o'chirsa - shular oddiy qoladi
TEAM_ICONS = {"🏘", "🪙"}  # jamoa sarlavhalari: rol emojisi o'chirilsa - ular ham oddiy
ROLES_OFF: set[int] = set()  # rol emojisi o'chirilgan guruhlar (role_emoji sozlamasi; db.save_group_settings yangilaydi)
GROUP_OF = lambda chat_id: chat_id  # noqa: E731  shaxsiy chat -> o'yinchining guruhi (runner almashtiradi)
_pattern: re.Pattern | None = None


def norm(s: str) -> str:
    return s.replace(VS16, "")


def load(mapping: dict[str, str]) -> None:
    global _pattern
    IDS.clear()
    for k, v in mapping.items():
        IDS.setdefault(norm(k), v)  # to'plamda takrorlansa - birinchisi
    keys = sorted(IDS, key=len, reverse=True)  # ZWJ ketma-ketliklari birinchi
    # har belgidan keyin VS16 ixtiyoriy: "⚖" va "⚖️" ikkalasi mos keladi.
    # Uzunroq emojining bo'lagi almashtirilmasin: oldida/ortida ZWJ yoki teri rangi bo'lmasin (👨‍💼 ichidagi 💼)
    opt = re.escape(VS16) + "?"
    body = "|".join(opt.join(map(re.escape, k)) + opt for k in keys)
    _pattern = re.compile(f"(?<!‍)(?:{body})(?![‍\U0001F3FB-\U0001F3FF])") if keys else None


def load_roles(ids: dict[str, str], icons: dict[str, str] | None = None) -> None:
    """Rol portretlari: rol emojisi (Role.name boshidagi, teri rangi bilan) -> custom_emoji_id (config.ROLE_EMOJI),
    plus boshqa belgilar (config.ICON_EMOJI: oddiy emoji -> id)."""
    from .engine.roles import ROLES
    load({ROLES[c].name.split()[0]: i for c, i in ids.items() if c in ROLES} | (icons or {}))
    portraits = set(ids.values())  # belgi rol portreti bilan bir xil bo'lsa (🤵 = Don) - u ham rol
    ROLE_KEYS.clear()  # jamoa sarlavhalari (🏘 Tinch aholilar, 🪙 Yakka rollar) ham rollar qatori (egasining talabi)
    ROLE_KEYS.update(k for k, v in IDS.items() if v in portraits or k in TEAM_ICONS)


def roles_on(chat_id) -> bool:
    return GROUP_OF(chat_id) not in ROLES_OFF


async def load_pack(bot, name: str) -> None:
    if not name:
        return
    try:
        s = await bot.get_sticker_set(name)
    except Exception as e:  # to'plam topilmasa bot oddiy emoji bilan ishlayveradi
        log.warning("emoji to'plami %s yuklanmadi: %s", name, e)
        return
    load({x.emoji: x.custom_emoji_id for x in s.stickers if x.emoji and x.custom_emoji_id})
    log.info("emoji to'plami %s: %d ta", name, len(IDS))


# havola (o'yinchi ismlari), code/pre va mavjud tg-emoji ichiga tegilmaydi: ichma-ich entity rad etilishi mumkin
# USER: o'yinchi yozgan matn (texts.said) ikki tomonidan shu ko'rinmas belgi bilan o'ralgan - u aynan yuborilgandek qoladi
USER = "\u2063"
SKIP = re.compile(r"<(a|code|pre|tg-emoji)\b.*?</\1>|" + USER + ".*?" + USER, re.S)


def _tg(m: re.Match, roles: bool) -> str:
    k = norm(m.group())
    return m.group() if not roles and k in ROLE_KEYS else f'<tg-emoji emoji-id="{IDS[k]}">{m.group()}</tg-emoji>'


def premiumize(html: str, roles: bool = True) -> str:
    """Matndagi oddiy emoji -> to'plamdagi animatsion emoji (roles=False: rol portretlari oddiy qoladi).
    USER belgilari har doim olib tashlanadi."""
    if not _pattern or not html:
        return html.replace(USER, "") if html else html
    sub = lambda s: _pattern.sub(lambda m: _tg(m, roles), s)
    out, i = [], 0
    for m in SKIP.finditer(html):
        out += [sub(html[i:m.start()]), m.group()]
        i = m.end()
    return ("".join(out) + sub(html[i:])).replace(USER, "")


def _icon_button(b: InlineKeyboardButton, roles: bool = True) -> InlineKeyboardButton:
    if b.icon_custom_emoji_id or not _pattern:
        return b
    m = _pattern.match(b.text)
    if not m or not b.text[m.end():].strip() or (not roles and norm(m.group()) in ROLE_KEYS):
        return b
    return b.model_copy(update={"text": b.text[m.end():].strip(), "icon_custom_emoji_id": IDS[norm(m.group())]})


def iconize(kb, roles: bool = True):
    if not isinstance(kb, InlineKeyboardMarkup) or not _pattern:
        return kb
    return InlineKeyboardMarkup(inline_keyboard=[[_icon_button(b, roles) for b in row] for row in kb.inline_keyboard])


def unmark(kb):
    """Tugma matnlaridan USER belgilari (ismlar) olib tashlanadi - Telegramga bormasin."""
    if not isinstance(kb, InlineKeyboardMarkup) or not any(USER in b.text for r in kb.inline_keyboard for b in r):
        return kb
    return InlineKeyboardMarkup(inline_keyboard=[[b.model_copy(update={"text": b.text.replace(USER, "")}) for b in row]
                                                 for row in kb.inline_keyboard])


TG_EMOJI = re.compile(r'<tg-emoji emoji-id="\d+">(.*?)</tg-emoji>', re.S)
DISABLED = False  # Telegram bir marta rad etgach: custom emoji'siz yuboriladi (qayta ishga tushguncha)
METHODS = (SendMessage, EditMessageText, EditMessageReplyMarkup, SendAnimation, SendPhoto, SendDocument,
           EditMessageCaption, EditEphemeralMessageText, EditEphemeralMessageReplyMarkup)
CAPTIONED = (SendAnimation, SendPhoto, SendDocument, EditMessageCaption)  # matn "caption" maydonida


def _field(method) -> str:
    return "caption" if isinstance(method, CAPTIONED) else "text"


def plain(method):
    """Custom emoji'siz nusxa: matndagi <tg-emoji> -> ichidagi oddiy emoji, tugma ikonkalari olib tashlanadi."""
    upd = {}
    if (t := getattr(method, _field(method), None)) is not None:
        upd[_field(method)] = TG_EMOJI.sub(r"\1", t)
    kb = method.reply_markup
    if isinstance(kb, InlineKeyboardMarkup):
        upd["reply_markup"] = InlineKeyboardMarkup(inline_keyboard=[
            [b.model_copy(update={"icon_custom_emoji_id": None}) for b in row] for row in kb.inline_keyboard])
    return method.model_copy(update=upd)


def _has_custom(method) -> bool:
    t = getattr(method, _field(method), None) or ""
    kb = method.reply_markup
    icons = isinstance(kb, InlineKeyboardMarkup) and any(b.icon_custom_emoji_id for r in kb.inline_keyboard for b in r)
    return "<tg-emoji" in t or icons


class PremiumEmoji(BaseRequestMiddleware):
    async def __call__(self, make_request, bot, method):
        global DISABLED
        if not isinstance(method, METHODS):
            return await make_request(bot, method)
        text, kb = getattr(method, _field(method), None), method.reply_markup
        upd = {"reply_markup": unmark(kb)} if kb is not None else {}
        if text and USER in text:  # belgilar Telegramga bormasin
            upd[_field(method)] = text.replace(USER, "")
        method = method.model_copy(update=upd) if upd else method
        if DISABLED:
            return await make_request(bot, plain(method))
        roles = roles_on(getattr(method, "chat_id", None))  # guruh rol emojisini o'chirgan bo'lsa - rollar oddiy
        new = method.model_copy(update={"reply_markup": unmark(iconize(kb, roles))}  # ism bilan boshlangan tugma ikonka olmaydi
                                | ({_field(method): premiumize(text, roles)} if text is not None else {}))
        if not _has_custom(new):
            return await make_request(bot, method)
        try:
            return await make_request(bot, new)
        except TelegramBadRequest as e:
            if "not modified" in str(e).lower():
                raise
            res = await make_request(bot, plain(method))  # shu ham yiqilsa - xato emojida emas, odatdagidek ko'tariladi
            log.warning("custom emoji rad etildi, o'chirildi: %s", e)
            DISABLED = True
            load({})
            return res
