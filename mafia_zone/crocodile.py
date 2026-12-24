"""🐊 Krokodil: so'z topish o'yini (egasining talabi 2026-12-23, spec docs/superpowers/specs/2026-12-23-krokodil-design.md).
Guruh /settings → 🎮 O'yin bilan tanlaydi (settings game_mode: "mafia" / "croc"); bir guruhda bir vaqtda bittasi.
Holat xotirada (ROUNDS) va croc_rounds jadvalida: bot qayta ishga tushsa raund davom etadi (restore).
Router handlers.router dan oldin ulanadi; taxminlar handlers.on_group_message dan keladi (moderatsiyadan keyin)."""
import asyncio
import logging
import math
import random
import re
import time
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.filters import Command, CommandObject
from aiogram.types import (BotCommand, BotCommandScopeChat, CallbackQuery, ErrorEvent, InlineKeyboardButton as Btn,
                           InlineKeyboardMarkup as Kb, Message, ReactionTypeEmoji)

from . import db, emoji, handlers, moderation, pro, texts
from .runner import RUNNERS, _call, edit, send, spawn

log = logging.getLogger(__name__)
router = Router()

ROUND_SEC = 300  # raund davomiyligi
FIRST_SEC = 5  # g'olibning keyingi boshlovchi bo'lish ustunligi
IDLE_SEC = 60  # boshlovchi shuncha soniya guruhga yozmasa va so'zni almashtirmasa - raund tugaydi (status "idle")
TOP_N = 25
WORD_MAX = 40
WORDS_FILE = Path(__file__).resolve().parent / "croc_words.txt"

CROC: set[int] = set()  # krokodil tanlangan guruhlar (qayta tayinlanmaydi: filtr shu obyektga bog'langan)
ROUNDS: dict[int, "Round"] = {}  # guruh -> ketayotgan raund
AFTER: dict[int, tuple[int, float]] = {}  # guruh -> (g'olib, ustunligi tugaydigan vaqt, monotonic)
RECENT: dict[int, set] = {}  # guruh -> shu aylanada chiqqan so'zlar (hammasi chiqqach tozalanadi)
WORDS: list[str] = []  # faol so'zlar (bazadan)
AMBIG: set[str] = set()  # apostrofsiz bir xil bo'lib qoladigan so'zlar kaliti (to'y/toy): apostrofsiz javob o'tmaydi
_LOCKS: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
GROUP_TYPES = ("group", "supergroup")
GROUPS = F.chat.type.in_(set(GROUP_TYPES))
ON = F.chat.id.func(CROC.__contains__)

COMMANDS = [  # krokodil yoqilgan guruhning «/» menyusi (BotCommandScopeChat)
    BotCommand(command="start", description="🤫 Yangi raund: siz boshlovchi"),
    BotCommand(command="stop", description="🛑 Raundni to'xtatish (boshlovchi yoki admin)"),
    BotCommand(command="rules", description="📜 Qoidalar", is_ephemeral=True),
    BotCommand(command="rating", description="🏆 Guruh reytingi"),
    BotCommand(command="globalrating", description="🌍 Barcha guruhlar bo'yicha TOP-25"),
    BotCommand(command="chatrating", description="👥 TOP-25 guruh"),
    BotCommand(command="mystats", description="📊 Mening statistikam", is_ephemeral=True),
    BotCommand(command="help", description="ℹ️ Buyruqlar", is_ephemeral=True),
    BotCommand(command="settings", description="⚙️ Sozlamalar: o'yinni almashtirish (admin)"),
]
MAFIA_CMDS = ("game", "couplegame", "groupgame", "testgame", "next", "extend", "leave", "players", "top")


@dataclass
class Round:
    id: int
    chat: int
    host: int
    host_name: str
    word: str
    started: float  # time.time(): qayta ishga tushganda ham to'g'ri qoladi
    changes: int = 0
    seen: list = field(default_factory=list)  # shu raundda ko'rsatilgan so'zlar (Yangi so'z qaytarmaydi)
    msg: int = 0
    task: asyncio.Task | None = None
    username: str | None = None  # ismi ko'rinmasa - @username (_mention)
    last: float = 0.0  # boshlovchining oxirgi xabari yoki "Yangi so'z"i (time.time()); 0 - raund boshlangan vaqt
    talked: bool = False  # boshlovchi guruhga biror narsa yozdimi: yozmaguncha taxminlar hisobga olinmaydi
    near: set = field(default_factory=set)  # 🔥 "yaqin" olgan o'yinchilar (har biriga bir marta)

    def left(self) -> float:
        return ROUND_SEC - (time.time() - self.started)


# ---------- so'zlarni solishtirish ----------
_APOS = dict.fromkeys(map(ord, "`ʻʼ‘’′´ʹ"), "'")
_CYR = {"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ё": "yo", "ж": "j", "з": "z", "и": "i", "й": "y", "к": "k",
        "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "x",
        "ц": "s", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "'", "ь": "", "ы": "i", "э": "e", "ю": "yu", "я": "ya",
        "ў": "o'", "қ": "q", "ғ": "g'", "ҳ": "h"}
_CYR_VOWELS = set("аеёиоуэюяўы")
_JUNK = re.compile(r"[^\w']+")
_VOWELS = set("aeiou")
# o'zakdan keyingi qo'shimchalar (apostrofsiz): qisqa o'zakda (3 harfgacha) faqat shulardan iborat davomi "o'zak" hisoblanadi
SUFFIXES = {"lar", "ni", "ning", "ga", "ka", "qa", "da", "ta", "dan", "tan", "i", "si", "m", "im", "ing", "ng", "miz",
            "imiz", "ngiz", "ingiz", "cha", "chi", "li", "lik", "siz", "dek", "day", "mi", "ku", "di", "dim", "ding",
            "dik", "ib", "gan", "kan", "qan", "yap", "yapti", "ti", "man", "san", "adi", "aydi", "aman", "sin", "ish",
            "moqda", "moqchi", "mas", "ma", "gin", "ar", "ydi", "dir"}


def latin(s: str) -> str:
    """Kirillcha o'zbekcha yozuv lotinga ("тўй" -> "to'y"); е so'z boshida va unlidan keyin - "ye"."""
    out, prev = [], ""
    for ch in s:
        if ch == "е":
            out.append("ye" if not prev or not prev.isalpha() or prev in _CYR_VOWELS or prev in "ъь" else "e")
        else:
            out.append(_CYR.get(ch, ch))
        prev = ch
    return "".join(out)


def words_of(s: str) -> list[str]:
    """Kichik harf, apostroflar bitta ('), kirill -> lotin, tinish belgilarisiz so'zlar ro'yxati."""
    s = latin(unicodedata.normalize("NFC", s or "").lower().translate(_APOS))
    return [t.lstrip("'") for t in _JUNK.sub(" ", s.replace("_", " ")).split() if t.lstrip("'")]


def exact(s: str) -> str:
    return "".join(words_of(s))


def key(s: str) -> str:
    return exact(s).replace("'", "")


def _verb(t: str) -> set[str]:
    """Fe'l shakllarining o'zagi: yuvish / yuvmoq -> yuv, o'qish / o'qimoq -> o'qi. Fe'l bo'lmasa - bo'sh."""
    out = set()
    if t.endswith("moq") and len(t) > 4:
        out.add(t[:-3])
    if t.endswith("ish") and len(t) > 4:
        out.add(t[:-3])
    if t.endswith("sh") and len(t) > 3 and t[-3] in _VOWELS:
        out.add(t[:-2])
    return out


def _tok_eq(g: str, w: str, last: bool, ambig: bool) -> bool:
    """Bitta so'z: teng; oxirgi so'zda qo'shimcha bilan (olmalar, olmami; 3+ harfli so'zga) yoki fe'lning boshqa
    shakli (tish yuvmoq = tish yuvish). Apostrofsiz yozilgan taxmin apostrofsiz so'zga solishtiriladi (to'y/toy
    kabilarda - yo'q); apostrof bilan yozilgani faqat aynan o'ziga (o'lma - olma emas)."""
    if not ambig and "'" not in g:
        w = w.replace("'", "")
    if g == w:
        return True
    if not last:
        return False
    if len(w) >= 3 and g.startswith(w) and _suffix_ok(g[len(w):]):
        return True
    return bool(_verb(g) & _verb(w))


def matches(guess: str, word: str) -> bool:
    """Taxmin to'g'rimi. Katta-kichik harf, bo'shliq, tinish belgisi, apostrof turi farq qilmaydi; apostrofsiz yozilgani
    ham o'tadi (o'rik = orik), faqat apostrofsiz boshqa so'z bo'lib qolmasa (to'y/toy). Egasining talabi 2026-12-23:
    oxirgi so'zdagi qo'shimcha (olmalar, olmami?) va fe'l shakli (yuvish/yuvmoq) ham to'g'ri; xabarda so'zdan tashqari
    ko'pi bilan bitta so'z bo'lishi mumkin ("bu olma") - ro'yxat yozib taxmin qilib bo'lmasin."""
    ambig = key(word) in AMBIG
    g, w = words_of(guess), words_of(word)
    if not g or not w:
        return False
    if exact(guess) == exact(word) or (not ambig and "'" not in exact(guess) and key(guess) == key(word)):
        return True  # "o l m a", "tishyuvish"
    if len(g) > len(w) + 1:
        return False
    n = len(w)
    return any(all(_tok_eq(g[i + j], w[j], j == n - 1, ambig) for j in range(n)) for i in range(len(g) - n + 1))


def _dist1(a: str, b: str) -> bool:
    """Bitta harf farq qiladimi (almashgan, ortiqcha yoki tushib qolgan)."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    if len(a) > len(b):
        a, b = b, a
    return any(b[:i] + b[i + 1:] == a for i in range(len(b)))


def near(guess: str, word: str) -> bool:
    """🔥 yaqin: bitta harf xato (mushk -> mushuk). 4+ harfli so'zlarda, xabar so'zdan uzun bo'lmasa."""
    k, g = key(word), key(guess)
    return len(k) >= 4 and len(words_of(guess)) <= len(words_of(word)) + 1 and _dist1(g, k)


def _suffix_ok(rest: str) -> bool:
    """rest butunlay SUFFIXES dan tuzilganmi (bo'sh - ha)."""
    ok = [True] + [False] * len(rest)
    for i in range(len(rest)):
        if ok[i]:
            for j in range(i + 1, min(len(rest), i + 6) + 1):
                if rest[i:j] in SUFFIXES:
                    ok[j] = True
    return ok[-1]


def _stems(p: str) -> set[str]:
    """So'zning o'zagi va tovush o'zgargan shakllari: yugurmoq -> yugur, burun -> burn(i), yurak -> yurag(i)."""
    out = {p}
    if p.endswith("moq") and len(p) - 3 >= 3:
        out.add(p[:-3])
    if len(p) >= 4 and p[-2] in "iu" and p[-1] not in _VOWELS:
        out.add(p[:-2] + p[-1])
    if len(p) >= 4 and p[-1] in "kq":
        out.add(p[:-1] + "g")
    return out


def leaks(text: str, word: str) -> bool:
    """Boshlovchi so'zni yoki uning o'zagini yozdimi (ko'p so'zli bo'lsa - istalgan qismini)."""
    if key(text) == key(word):  # "o l m a" ham
        return True
    tokens = [t.replace("'", "") for t in words_of(text)]
    for part in (t.replace("'", "") for t in words_of(word)):
        for st in _stems(part):
            for t in tokens:
                if t.startswith(st) and (len(st) >= 4 or _suffix_ok(t[len(st):])):
                    return True
    return False


def clean_word(line: str) -> str:
    """Fayl yoki paneldan kelgan so'z: kichik harf, bitta turdagi apostrof, ortiqcha bo'shliqsiz."""
    s = unicodedata.normalize("NFC", line or "").strip().lower().translate(_APOS)
    return " ".join(s.split())


def valid_word(w: str) -> bool:
    """Panelda qo'shiladigan so'z: lotin harflari (o' g' va tutuq belgisi), bo'shliq/chiziqcha; so'kinish emas."""
    return (2 <= len(w) <= WORD_MAX and bool(re.fullmatch(r"[a-z][a-z' -]*", w)) and len(key(w)) >= 2
            and not moderation.is_swear(w))


def set_words(words: list[str]) -> None:
    WORDS[:] = words
    keys = Counter(key(w) for w in words)
    AMBIG.clear()
    AMBIG.update(k for k, n in keys.items() if n > 1)


def file_words() -> list[str]:
    return [w for w in (clean_word(x) for x in WORDS_FILE.read_text(encoding="utf-8").splitlines())
            if w and not w.startswith("#")]


async def load_words() -> None:
    await db.croc_seed(file_words())
    set_words(await db.croc_words())


def pick(chat: int, avoid=()) -> str:
    """Tasodifiy so'z: ro'yxatdagi hamma so'z bir marta chiqmaguncha guruhda hech biri qaytmaydi (egasining talabi
    2026-12-23); hammasi chiqqach aylana yangidan boshlanadi. avoid - shu raundda ko'rsatilganlar."""
    rec = RECENT.setdefault(chat, set())
    pool = [w for w in WORDS if w not in rec and w not in avoid]
    if not pool:
        rec.clear()
        pool = [w for w in WORDS if w not in avoid] or WORDS
    w = random.choice(pool)
    rec.add(w)
    return w


def cycle(words: list[str]) -> set:
    """Bazadagi so'zlar tarixidan (eskisidan yangisiga) joriy aylana: pick bilan bir xil qoida."""
    rec, allw = set(), set(WORDS)
    for w in words:
        rec.add(w)
        if allw <= rec:
            rec.clear()
    return rec


# ---------- matn va tugmalar ----------
def _mention(uid: int, name: str, username: str | None = None) -> str:
    """Bosiladigan ism (Pro nickname bo'lsa - u). Ismi bo'sh yoki ko'rinmas belgilardan iborat bo'lsa - @username,
    u ham yo'q bo'lsa - «O'yinchi»."""
    seen = pro.short(name or "").replace(emoji.USER, "")
    return texts.mention(uid, name if seen not in ("", "?") else f"@{username}" if username else "O'yinchi")


def round_kb(rid: int) -> Kb:
    return Kb(inline_keyboard=[[Btn(text=texts.CROC_SEE_BTN, callback_data=f"cr:see:{rid}")],  # alohida qatorlarda
                               [Btn(text=texts.CROC_NEXT_BTN, callback_data=f"cr:new:{rid}")]])


def host_kb() -> Kb:
    return Kb(inline_keyboard=[[Btn(text=texts.CROC_HOST_BTN, callback_data="cr:host")]])


def _real(msg: Message) -> bool:
    """Odam o'z nomidan yozgan (kanal/yashirin admin/bot emas)."""
    return bool(msg.from_user) and not msg.from_user.is_bot and not getattr(msg, "sender_chat", None)


# ---------- raund ----------
async def start(bot: Bot, chat, user) -> str | None:
    """Yangi raund, user - boshlovchi. Xato bo'lsa - foydalanuvchiga matn (raund boshlanmadi)."""
    cid = chat.id
    async with _LOCKS[cid]:
        if cid not in CROC:
            return texts.CROC_NOT_HERE
        if r := ROUNDS.get(cid):
            return texts.croc_busy(math.ceil(r.left()))
        w, until = AFTER.get(cid, (0, 0.0))
        if w and w != user.id and (rest := until - time.monotonic()) > 0:
            return texts.croc_first(math.ceil(rest))
        if not WORDS:
            return texts.CROC_NO_WORDS
        await db.group_settings(cid, getattr(chat, "title", "") or "", getattr(chat, "username", None) or "")
        await db.upsert_user(user.id, user.full_name, user.username)
        if cid not in RECENT:
            RECENT[cid] = cycle(await db.croc_recent(cid, len(WORDS)))
        word = pick(cid)
        rid = await db.croc_start(cid, user.id, word)
        if cid not in CROC or cid in ROUNDS:  # await paytida mafiyaga almashtirildi
            await db.croc_finish(rid, "stopped")
            return texts.CROC_NOT_HERE
        r = ROUNDS[cid] = Round(rid, cid, user.id, user.full_name or "", word, time.time(), seen=[word],
                                username=user.username)
        AFTER.pop(cid, None)
        r.task = spawn(_timer(bot, r))
    spawn(_announce(bot, r))  # guruh limiti kutsa ham tugma javobi (so'z) kechikmasin
    return None


async def _announce(bot: Bot, r: Round) -> None:
    m = await send(bot, r.chat, texts.croc_round(_mention(r.host, r.host_name, r.username)), round_kb(r.id))
    if m and getattr(m, "message_id", 0):
        r.msg = m.message_id
        await db.croc_set(r.id, msg_id=r.msg)


async def _timer(bot: Bot, r: Round) -> None:
    """Raund vaqti tugaydi (expired) yoki boshlovchi IDLE_SEC jim bo'lsa (idle) - qaysi biri oldin."""
    while True:
        left, idle = r.left(), (r.last or r.started) + IDLE_SEC - time.time()
        if left <= 0:
            return await end(bot, r, "expired")
        if idle <= 0:
            return await end(bot, r, "idle")
        await asyncio.sleep(min(left, idle) + 0.05)


async def end(bot: Bot, r: Round, status: str, winner=None) -> bool:
    """Raund tugaydi (guessed / expired / idle / cancelled / stopped). Birinchi chaqiruv tugatadi: tekshiruv va ROUNDS dan
    olib tashlash orasida await yo'q - bir vaqtda kelgan ikki to'g'ri javobdan faqat birinchisi g'olib."""
    if ROUNDS.get(r.chat) is not r:
        return False
    del ROUNDS[r.chat]
    if r.task and r.task is not asyncio.current_task():
        r.task.cancel()
    if winner:
        AFTER[r.chat] = (winner.id, time.monotonic() + FIRST_SEC)
    else:
        AFTER.pop(r.chat, None)
    if winner:
        await db.upsert_user(winner.id, winner.full_name, winner.username)
    await db.croc_finish(r.id, status, winner.id if winner else None)
    host = _mention(r.host, r.host_name, r.username)
    text = {"guessed": lambda: texts.croc_guessed(_mention(winner.id, winner.full_name, winner.username), r.word),
            "expired": lambda: texts.croc_timeout(r.word), "cancelled": lambda: texts.croc_leak(host, r.word),
            "idle": lambda: texts.croc_idle(host, r.word),
            "stopped": lambda: texts.croc_stopped(r.word)}[status]()
    await send(bot, r.chat, text, None if status == "stopped" else host_kb())
    return True


async def on_text(msg: Message, bot: Bot) -> bool:
    """Guruh xabari (handlers.drop_commands, eng boshida): to'g'ri javob yoki boshlovchi so'zni aytdi. True - xabar ishlandi.
    end() gacha await qo'shmang: birinchi yozgan g'olib bo'lishi shunga bog'liq."""
    r = ROUNDS.get(msg.chat.id)
    text = msg.text or ""
    if not r or not _real(msg) or getattr(msg, "forward_origin", None) or getattr(msg, "via_bot", None) \
            or text.startswith("/"):
        return False
    if msg.from_user.id == r.host:  # har qanday xabari (ovozli, stiker ham) - tushuntiryapti
        r.last, r.talked = time.time(), True
        return bool(text) and leaks(text, r.word) and await end(bot, r, "cancelled")
    if not text or len(text) > 100 or not r.talked:  # boshlovchi hali yozmagan: so'zni lichkada aytib bo'lmasin
        return False
    if matches(text, r.word):  # yuqorida await yo'q: bu yerga faqat g'olib yetadi
        # xabar effekti (konfetti) guruhda ishlamaydi (Telegram: faqat shaxsiy chat) - o'rniga katta 🎉 reaksiya
        spawn(_call(bot.set_message_reaction, r.chat, msg.message_id, [ReactionTypeEmoji(emoji="🎉")], is_big=True))
        return await end(bot, r, "guessed", msg.from_user)
    if msg.from_user.id not in r.near and near(text, r.word):
        r.near.add(msg.from_user.id)
        spawn(_call(bot.set_message_reaction, r.chat, msg.message_id, [ReactionTypeEmoji(emoji="🔥")]))
    return False


# ---------- o'yinni almashtirish (/settings) ----------
async def set_menu(bot: Bot, chat: int, on: bool) -> None:
    """Guruhning «/» menyusi: krokodil buyruqlari yoki (o'chirilsa) umumiy mafiya menyusi."""
    scope = BotCommandScopeChat(chat_id=chat)
    if on:
        await _call(bot.set_my_commands, COMMANDS, scope=scope)
    else:
        await _call(bot.delete_my_commands, scope=scope)


async def switch(bot: Bot, chat: int, s: dict) -> str | None:
    """Mafiya <-> Krokodil. Xato bo'lsa - alert matni. Tekshiruv va almashish orasida await yo'q."""
    to = "mafia" if s.get("game_mode") == "croc" else "croc"
    if to == "croc" and chat in RUNNERS:
        return texts.CROC_BUSY_MAFIA
    if to == "mafia" and chat in ROUNDS:
        return texts.CROC_BUSY_CROC
    (CROC.add if to == "croc" else CROC.discard)(chat)
    AFTER.pop(chat, None)
    s["game_mode"] = to
    await db.save_group_settings(chat, s)
    await set_menu(bot, chat, to == "croc")
    await send(bot, chat, texts.CROC_ON if to == "croc" else texts.CROC_OFF)
    return None


async def move(bot: Bot | None, old: int, new: int) -> None:
    """Guruh supergroup'ga aylandi (yangi chat ID)."""
    for d in (ROUNDS, AFTER, RECENT):
        if old in d:
            d[new] = d.pop(old)
    if r := ROUNDS.get(new):
        r.chat = new
    if old in CROC:
        CROC.discard(old)
        CROC.add(new)
        if bot:
            await set_menu(bot, new, True)


async def drop(chat: int) -> None:
    """Bot guruhdan chiqarildi: raund jim to'xtaydi."""
    if r := ROUNDS.pop(chat, None):
        if r.task:
            r.task.cancel()
        await db.croc_finish(r.id, "stopped")


async def restore(bot: Bot) -> None:
    """Ishga tushganda: so'zlar, krokodil guruhlari, ketayotgan raundlar (vaqti o'tgani darhol tugaydi), menyular."""
    await load_words()
    CROC.clear()
    CROC.update(await db.croc_mode_chats())
    for row in sorted(await db.croc_active(), key=lambda x: x.id):
        if row.chat_id not in CROC or row.chat_id in ROUNDS:
            await db.croc_finish(row.id, "stopped")
            continue
        u = await db.get_user(row.host_id)
        r = ROUNDS[row.chat_id] = Round(row.id, row.chat_id, row.host_id, u.full_name if u else "", row.word,
                                        db._aware(row.started_at).timestamp(), row.changes or 0, [row.word],
                                        row.msg_id or 0, username=u.username if u else None,
                                        last=time.time(), talked=True)  # qayta ishga tushdi: jimlik qaytadan
        r.task = spawn(_timer(bot, r))
    spawn(_menus(bot, sorted(CROC)))


async def _menus(bot: Bot, chats: list[int]) -> None:
    for chat in chats:
        await set_menu(bot, chat, True)
        await asyncio.sleep(0.1)


# ---------- reyting ----------
async def rating(scope: str, kind: str, period: str, chat: int) -> tuple[str, Kb]:
    """scope: c - shu guruh, g - barcha guruhlar, h - guruhlar TOP; kind: g - topganlar, h - boshlovchilar."""
    since = db.croc_since(period)
    if scope == "h":
        rows = [f"{texts.group_link({'title': t, 'username': u})} — <b>{n}</b>"
                for _, t, u, n in await db.croc_chat_board(since, TOP_N)]
        text = texts.croc_board("TOP guruhlar", f"🎮 Raundlar soni · {texts.CROC_PERIODS[period]}", rows)
    else:
        rows = [f"{_mention(uid, name)} — <b>{n}</b>"
                for uid, name, n in await db.croc_board(kind, chat if scope == "c" else None, since, TOP_N)]
        title = "Guruh reytingi" if scope == "c" else "Umumiy reyting"
        text = texts.croc_board(title, f"{texts.CROC_KINDS[kind]} · {texts.CROC_PERIODS[period]}", rows)
    mark = lambda on, label: f"✅ {label}" if on else label
    kb = []
    if scope != "h":
        kb.append([Btn(text=mark(k == kind, label), callback_data=f"cr:r:{scope}:{k}:{period}")
                   for k, label in texts.CROC_KINDS.items()])
    kb.append([Btn(text=mark(p == period, label), callback_data=f"cr:r:{scope}:{kind}:{p}")
               for p, label in texts.CROC_PERIOD_BTN.items()])
    return text, Kb(inline_keyboard=kb)


# ---------- buyruqlar ----------
@router.message.outer_middleware()
async def drop_handled_commands(handler, msg: Message, data):
    """Shu router ishlagan /buyruq guruhdan o'chiriladi (handlers.drop_commands bu routerga yetmaydi)."""
    res = await handler(msg, data)
    if res is not UNHANDLED and msg.chat.type in GROUP_TYPES and (msg.text or "").startswith("/"):
        await _call(msg.delete)
    return res


@router.message(Command("start", "begin"), GROUPS, ON)
async def cmd_start(msg: Message, bot: Bot):
    if not _real(msg):
        return await handlers.answer_me(msg, texts.CROC_CHANNEL)
    if err := await start(bot, msg.chat, msg.from_user):
        await handlers.answer_me(msg, err)


@router.message(Command("stop"), GROUPS, ON)
async def cmd_stop(msg: Message, bot: Bot):
    r = ROUNDS.get(msg.chat.id)
    if not r:
        return await handlers.answer_me(msg, texts.CROC_NO_ROUND)
    uid = msg.from_user.id if msg.from_user else 0
    if uid != r.host or getattr(msg, "sender_chat", None):
        try:
            admin = await handlers.is_admin(bot, msg.chat.id, uid, msg)
        except Exception:
            admin = False
        if not admin:
            return await handlers.answer_me(msg, texts.CROC_ONLY_HOST)
    await end(bot, r, "stopped")


@router.message(Command("rules"), GROUPS, ON)
async def cmd_rules(msg: Message):
    await handlers.answer_me(msg, texts.CROC_RULES)


@router.message(Command("help"), GROUPS, ON)
async def cmd_help(msg: Message):
    await handlers.answer_me(msg, texts.CROC_HELP)


@router.message(Command("rating", "globalrating", "chatrating"), GROUPS, ON)
async def cmd_rating(msg: Message, bot: Bot, command: CommandObject):
    scope = {"rating": "c", "globalrating": "g", "chatrating": "h"}[command.command.lower()]
    text, kb = await rating(scope, "g", "a", msg.chat.id)
    await send(bot, msg.chat.id, text, kb)


@router.message(Command("mystats"), GROUPS, ON)
async def cmd_mystats(msg: Message):
    if not _real(msg):
        return await handlers.answer_me(msg, texts.CROC_CHANNEL)
    u = msg.from_user
    await handlers.answer_me(msg, texts.croc_stats(_mention(u.id, u.full_name), await db.croc_stats(u.id, msg.chat.id)))


@router.message(Command(*MAFIA_CMDS), GROUPS, ON)
async def cmd_mafia_here(msg: Message):
    await handlers.answer_me(msg, texts.CROC_MAFIA_HERE)


@router.message(Command("rating", "globalrating", "chatrating", "mystats"), GROUPS)
async def cmd_not_here(msg: Message):
    await handlers.answer_me(msg, texts.CROC_NOT_HERE)


@router.callback_query(F.data.startswith("cr:"))
async def cb_croc(cq: CallbackQuery, bot: Bot):
    parts, m = cq.data.split(":"), cq.message
    chat = getattr(getattr(m, "chat", None), "id", None)
    if chat is None:
        return await cq.answer()
    act = parts[1]
    if act in ("see", "new"):
        r = ROUNDS.get(chat)
        if not r or len(parts) < 3 or str(r.id) != parts[2]:
            return await cq.answer(texts.CROC_ENDED, show_alert=True)
        if cq.from_user.id != r.host:
            return await cq.answer(texts.CROC_NOT_YOURS, show_alert=True)
        if act == "new":  # cheklovsiz (egasining talabi 2026-12-23)
            r.word = pick(chat, r.seen)
            r.seen.append(r.word)
            r.changes += 1
            r.last = time.time()  # so'z almashtirdi - AFK emas, IDLE_SEC qaytadan (egasining talabi 2026-12-24)
            spawn(db.croc_set(r.id, word=r.word, changes=r.changes))
        return await cq.answer(texts.croc_word(r.word), show_alert=True)
    if act == "host":
        if err := await start(bot, m.chat, cq.from_user):
            return await cq.answer(err, show_alert=True)
        r = ROUNDS.get(chat)
        mine = r and r.host == cq.from_user.id
        return await cq.answer(texts.croc_word(r.word, new_host=True) if mine else None, show_alert=bool(mine))
    if act == "r" and len(parts) == 5 and parts[2] in ("c", "g", "h") and parts[3] in texts.CROC_KINDS \
            and parts[4] in texts.CROC_PERIODS:
        text, kb = await rating(parts[2], parts[3], parts[4], chat)
        if getattr(m, "message_id", 0):
            await edit(bot, chat, m.message_id, text, kb)
    await cq.answer()


@router.errors()
async def on_error(event: ErrorEvent):
    log.error("krokodil xatosi: %r", event.exception, exc_info=event.exception)
    if cq := event.update.callback_query:
        try:
            await cq.answer()
        except Exception:
            pass
    return True
