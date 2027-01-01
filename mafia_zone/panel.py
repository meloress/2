"""Web admin panel: aiohttp, bot bilan bitta jarayonda (bitta Railway servisi).

Kirish: admin botga /panel yozadi -> bot 5 daqiqalik bir martalik havola beradi -> havola sessiya cookie qo'yadi.
Parol yo'q. Har so'rovda rol bazadan tekshiriladi (admin o'chirilsa darhol kira olmaydi).
O'zgartiruvchi so'rovlar: X-CSRF sarlavhasi + Origin tekshiruvi. Har bir amal admin_log jadvaliga yoziladi.
"""
import asyncio
import hashlib
import hmac
import json
import logging
import random
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

from aiohttp import web
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import (BufferedInputFile, InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb,
                           MenuButtonDefault, MenuButtonWebApp, WebAppInfo)
from urllib.parse import parse_qsl

from . import config, crocodile, db, panel_stats, pro, runner, texts
from .engine.game import CONFIRM, DAY, NIGHT, VOTING
from .engine.roles import MAFIA, NEUTRAL, ROLES, TOWN

log = logging.getLogger(__name__)
STATIC = Path(__file__).resolve().parent / "panel_static"
COOKIE = "mz_session"
SESSION_TTL = 12 * 3600
LOGIN_TTL = 5 * 60
TZ = timezone(timedelta(hours=5))  # Toshkent
# Ruxsat kalitlari: bloklash | o'yin rollari va to'xtatish | guruh sozlamalari | balans, buyum, Pro | xabarlar | cheklar va
# tushum | do'kon narxlari. Bosh admin (ADMIN_IDS) da hammasi + "owner": adminlar, kartalar, so'zlar, zaxira va b.
PERMS = ("ban", "games", "groups", "balance", "messages", "payments", "shop")
PRESETS = {"manager": frozenset(PERMS), "moderator": frozenset({"ban", "games"}), "cashier": frozenset({"payments"}),
           "viewer": frozenset()}
MAX_AMOUNT = 10 ** 9
PAGE = 20  # har bir ro'yxat shunchadan
GIFT_DEMO_TTL = 7 * 86400  # paneldan yuborilgan sinov qutisi shuncha ochiladi
BOT: Bot | None = None


# ---------- tokenlar ----------
def _secret() -> bytes:
    return (config.PANEL_SECRET or hashlib.sha256(f"mz-panel:{config.BOT_TOKEN}".encode()).hexdigest()).encode()


def _sign(body: str) -> str:
    return hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()


def make_token(kind: str, uid: int, ttl: int) -> str:
    body = f"{kind}.{uid}.{int(time.time()) + ttl}.{secrets.token_urlsafe(12)}"
    return f"{body}.{_sign(body)}"


def read_token(token: str, kind: str) -> tuple[int, str] | None:
    """(uid, nonce) yoki None: imzo, tur va muddat tekshiriladi."""
    parts = (token or "").split(".")
    if len(parts) != 5:
        return None
    k, uid, exp, nonce, sig = parts
    if k != kind or not hmac.compare_digest(sig, _sign(".".join(parts[:4]))):
        return None
    try:
        uid_i, exp_i = int(uid), int(exp)
    except ValueError:
        return None
    return (uid_i, nonce) if exp_i > time.time() else None


_used: dict[str, float] = {}  # bir martalik havolalar (ponytail: xotirada; qayta ishga tushsa 5 daqiqa ichida qayta ishlaydi)


def _use_once(nonce: str) -> bool:
    t = time.time()
    for n in [n for n, exp in _used.items() if exp < t]:
        del _used[n]
    if nonce in _used:
        return False
    _used[nonce] = t + LOGIN_TTL
    return True


def login_link(uid: int) -> str:
    return f"{config.PANEL_URL}/auth?t={make_token('login', uid, LOGIN_TTL)}"


TG_AUTH_TTL = 3600  # mini app initData shuncha soniya amal qiladi (har ochilishda Telegram yangisini beradi)
MENU_TEXT = "Admin panel"


def tg_init_uid(init: str) -> int | None:
    """Telegram mini app initData imzosi (core.telegram.org/bots/webapps#validating-data) -> foydalanuvchi id."""
    try:
        data = dict(parse_qsl(init or "", keep_blank_values=True, strict_parsing=True))
    except ValueError:
        return None
    got = data.pop("hash", "")
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    key = hmac.new(b"WebAppData", config.BOT_TOKEN.encode(), hashlib.sha256).digest()
    if not got or not hmac.compare_digest(got, hmac.new(key, check.encode(), hashlib.sha256).hexdigest()):
        return None
    try:
        if time.time() - int(data.get("auth_date", 0)) > TG_AUTH_TTL:
            return None
        uid = json.loads(data.get("user", "{}")).get("id")
    except (ValueError, AttributeError):
        return None
    return uid if isinstance(uid, int) else None


async def set_menu(bot: Bot, uid: int, on: bool) -> None:
    """Admin chatidagi pastki ko'k tugma: panel (mini app) yoki oddiy menyu. https bo'lmasa - qo'yilmaydi."""
    if not config.PANEL_URL.startswith("https://"):  # panel sozlanmagan / lokal sinov - tugmaga tegmaymiz
        return
    btn = MenuButtonWebApp(text=MENU_TEXT, web_app=WebAppInfo(url=config.PANEL_URL + "/")) if on else MenuButtonDefault()
    await runner._call(bot.set_chat_menu_button, chat_id=uid, menu_button=btn)


def csrf_for(session_nonce: str) -> str:
    return _sign(f"csrf.{session_nonce}")


# ---------- yordamchilar ----------
class Bad(web.HTTPBadRequest):
    def __init__(self, msg: str):
        super().__init__(text=json.dumps({"error": msg}), content_type="application/json")


class Forbidden(web.HTTPForbidden):
    def __init__(self, msg: str = "Bu amal uchun huquqingiz yo'q"):
        super().__init__(text=json.dumps({"error": msg}), content_type="application/json")


class NotFound(web.HTTPNotFound):
    def __init__(self, msg: str = "Topilmadi"):
        super().__init__(text=json.dumps({"error": msg}), content_type="application/json")


def ok(data=None) -> web.Response:
    return web.json_response({"ok": True, **(data or {})}, dumps=lambda o: json.dumps(o, ensure_ascii=False))


def need(req: web.Request, perm: str) -> None:
    """perm - PERMS kaliti yoki "owner" (faqat bosh admin)."""
    if perm not in req["perms"]:
        raise Forbidden()


def not_self(req: web.Request, uid: int) -> None:
    """Pul, olmos, buyum, Pro: bosh admindan boshqa hech kim o'ziga bera olmaydi."""
    if uid == req["uid"] and "owner" not in req["perms"]:
        raise Forbidden("O'z hisobingizni o'zgartira olmaysiz: buni bosh admin qiladi")


async def body(req: web.Request) -> dict:
    try:
        data = await req.json()
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        raise Bad("Noto'g'ri so'rov")
    if not isinstance(data, dict):
        raise Bad("Noto'g'ri so'rov")
    return data


def as_int(v, lo: int, hi: int, name: str) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, str)):
        raise Bad(f"{name}: butun son kiriting")
    try:
        n = int(str(v).strip())
    except ValueError:
        raise Bad(f"{name}: butun son kiriting")
    if not lo <= n <= hi:
        raise Bad(f"{name}: {lo} dan {hi} gacha bo'lishi kerak")
    return n


def as_str(v, hi: int, name: str, required: bool = False) -> str:
    s = v.strip() if isinstance(v, str) else ""
    if v is not None and not isinstance(v, str):
        raise Bad(f"{name}: matn kiriting")
    if required and not s:
        raise Bad(f"{name}: to'ldiring")
    if len(s) > hi:
        raise Bad(f"{name}: {hi} belgidan oshmasin")
    return s


def day_arg(req: web.Request, key: str) -> datetime | None:
    """?from=2027-01-01 - Toshkent kuni boshi."""
    v = req.query.get(key, "")
    try:
        return datetime.strptime(v, "%Y-%m-%d").replace(tzinfo=TZ) if v else None
    except ValueError:
        raise Bad("Sana noto'g'ri (masalan 2027-01-31)")


def paged(items: list, total: int, page: int, **more) -> web.Response:
    return ok({"items": items, "total": total, "page": page, "size": PAGE, **more})


def page_arg(req: web.Request) -> int:
    try:
        return max(0, min(int(req.query.get("page", 0)), 10 ** 6))
    except ValueError:
        return 0


def path_int(req: web.Request, key: str, hi: int = 2 ** 63 - 1) -> int:
    """hi - ustun sig'imi: undan katta son bazada bo'lishi mumkin emas (Postgres xato berardi)."""
    try:
        n = int(req.match_info[key])
    except (KeyError, ValueError):
        raise NotFound()
    if abs(n) > hi:
        raise NotFound()
    return n


def iso(t: datetime | None) -> str | None:
    return db._aware(t).isoformat() if t else None


async def audit(req: web.Request, action: str, target="", details: str = "") -> None:
    await db.log_action(req["uid"], action, target, details)


# ---------- middleware ----------
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; "
       "font-src https://fonts.gstatic.com; img-src 'self' data: blob:; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")


def _https(req: web.Request) -> bool:
    return req.headers.get("X-Forwarded-Proto", req.scheme).split(",")[0].strip() == "https"


@web.middleware
async def security(req: web.Request, handler):
    try:
        resp = await handler(req)
    except web.HTTPException as e:
        _harden(req, e)
        raise
    except Exception:
        log.exception("panel: %s %s", req.method, req.path)
        resp = web.json_response({"error": "Server xatosi. Qayta urinib ko'ring."}, status=500)
    _harden(req, resp)
    return resp


# sovg'a sahifasida cookie/sessiya yo'q (faqat initData) - web.telegram.org ichida ochilishi mumkin
# blob: - three.js GLB ichidagi teksturalarni blob URL orqali fetch qiladi
GIFT_CSP = (CSP.replace("frame-ancestors 'none'", "frame-ancestors https://web.telegram.org")
            .replace("connect-src 'self'", "connect-src 'self' blob:")
            .replace("font-src https://fonts.gstatic.com", "font-src 'self'"))


def _harden(req: web.Request, resp) -> None:
    h = resp.headers
    h["Content-Security-Policy"] = GIFT_CSP if req.path == "/gift" else CSP
    h["X-Content-Type-Options"] = "nosniff"
    if req.path != "/gift":
        h["X-Frame-Options"] = "DENY"
    h["Referrer-Policy"] = "no-referrer"
    h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    h["Cross-Origin-Opener-Policy"] = "same-origin"
    if _https(req):
        h["Strict-Transport-Security"] = "max-age=31536000"
    if req.path.startswith("/api/") or req.path in ("/", "/auth", "/gift"):
        h["Cache-Control"] = "no-store"


_roles_cache: dict[int, tuple[float, tuple[str, frozenset] | None]] = {}


def effective(role: str, perms: list | None) -> frozenset:
    if role == "owner":
        return frozenset(PERMS) | {"owner"}
    return PRESETS[role] if perms is None else frozenset(perms) & frozenset(PERMS)


async def access_of(uid: int) -> tuple[str, frozenset] | None:
    """(rol, ruxsatlar) yoki None - admin emas."""
    hit = _roles_cache.get(uid)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    a = await db.panel_access(uid)
    access = (a[0], effective(*a)) if a else None
    _roles_cache[uid] = (time.monotonic() + 15, access)  # admin o'chirilsa 15 s ichida chiqariladi
    return access


PUBLIC_API = {"/api/public", "/api/tg-auth", "/api/gift"}


@web.middleware
async def auth(req: web.Request, handler):
    if not req.path.startswith("/api/") or req.path in PUBLIC_API:
        return await handler(req)
    tok = read_token(req.cookies.get(COOKIE, ""), "s")
    access = await access_of(tok[0]) if tok else None
    if not tok or not access:
        return web.json_response({"error": "Kirish kerak"}, status=401)
    if req.method not in ("GET", "HEAD"):
        origin = req.headers.get("Origin")
        if origin and origin.split("://", 1)[-1] != req.host:
            return web.json_response({"error": "Ruxsat etilmagan manba"}, status=403)
        if not hmac.compare_digest(req.headers.get("X-CSRF", ""), csrf_for(tok[1])):
            return web.json_response({"error": "Sessiya eskirgan. Sahifani yangilang."}, status=403)
    req["uid"], req["nonce"], (req["role"], req["perms"]) = tok[0], tok[1], access
    return await handler(req)


# ---------- kirish ----------
async def page_auth(req: web.Request) -> web.Response:  # noqa: RET503 (redirect raise bilan)
    tok = read_token(req.query.get("t", ""), "login")
    if not tok or not _use_once(tok[1]) or not await access_of(tok[0]):
        raise web.HTTPSeeOther("/#/login?err=link")
    resp = web.HTTPSeeOther("/")
    resp.set_cookie(COOKIE, make_token("s", tok[0], SESSION_TTL), max_age=SESSION_TTL, httponly=True,
                    secure=_https(req), samesite="Lax", path="/")
    await db.log_action(tok[0], "login", "", req.headers.get("User-Agent", "")[:200])
    raise resp


async def api_tg_auth(req: web.Request) -> web.Response:
    """Mini app (pastki "Admin panel" tugmasi) orqali kirish: Telegram imzolagan initData -> sessiya."""
    uid = tg_init_uid(str((await body(req)).get("init", ""))[:4096])
    if not uid or not await access_of(uid):
        return web.json_response({"error": "Kirish rad etildi"}, status=403)
    resp = ok()
    resp.set_cookie(COOKIE, make_token("s", uid, SESSION_TTL), max_age=SESSION_TTL, httponly=True,
                    secure=_https(req), samesite="Lax", path="/")
    await db.log_action(uid, "login", "", "mini app")
    return resp


async def api_public(req: web.Request) -> web.Response:
    return ok({"bot": runner.BOT_USERNAME})


async def api_me(req: web.Request) -> web.Response:
    u = await db.get_user(req["uid"])
    return ok({
        "id": req["uid"], "name": u.full_name if u else str(req["uid"]), "role": req["role"],
        "perms": sorted(req["perms"] - {"owner"}), "csrf": csrf_for(req["nonce"]), "bot": runner.BOT_USERNAME,
        "roles": {c: {"name": r.name, "team": r.team} for c, r in ROLES.items()},
        "items": {c: {"name": n, "about": texts.ITEM_ABOUT.get(c, "")} for c, n in texts.ITEMS.items()},
    })


async def api_logout(req: web.Request) -> web.Response:
    resp = ok()
    resp.del_cookie(COOKIE, path="/")
    return resp


# ---------- boshqaruv paneli ----------
PHASE = {NIGHT: "night", DAY: "day", VOTING: "voting", CONFIRM: "confirm"}


def live_games() -> list[dict]:
    out = []
    for chat_id, r in list(runner.RUNNERS.items()):
        g = r.game
        if g:
            alive = g.alive()
            started = r.meta.get("started")
            out.append({"chat_id": chat_id, "title": r.title or str(chat_id), "phase": PHASE.get(g.phase, g.phase),
                        "day": g.day, "alive": len(alive), "total": len(g.players),
                        "mafia": sum(p.team == MAFIA for p in alive),
                        "started": datetime.fromtimestamp(started, timezone.utc).isoformat() if started else None})
        else:
            out.append({"chat_id": chat_id, "title": r.title or str(chat_id), "phase": "lobby", "day": 0,
                        "alive": len(r.members), "total": len(r.members), "mafia": None, "started": None,
                        "lobby_left": max(0, int(r.lobby_deadline - time.time()))})
    out.sort(key=lambda x: -x["total"])
    return out


def period_start(period: str) -> datetime | None:
    t = datetime.now(TZ)
    if period == "today":
        return t.replace(hour=0, minute=0, second=0, microsecond=0)
    if period in ("7", "30"):
        return t - timedelta(days=int(period))
    return None


TEAM_KEYS = ("town", "mafia", "neutral", "mode", "draw")  # mode: 💞 Para va ⚪⚫ Oq-Qora o'yinlari (tomonlar boshqa)


def team_of(winner: str) -> str:
    return {TOWN: "town", MAFIA: "mafia", "draw": "draw", "couple": "mode", "oq": "mode", "qora": "mode"}.get(winner, "neutral")


async def api_dashboard(req: web.Request) -> web.Response:
    period = req.query.get("period", "today")
    if period not in ("today", "7", "30", "all"):
        period = "today"
    since = period_start(period)
    today = datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    chart_from = today - timedelta(days=13)
    d = await db.dashboard(since, chart_from)
    days = [(chart_from + timedelta(days=i)).date() for i in range(14)]
    games, users = {k: 0 for k in days}, {k: 0 for k in days}
    for t in d.pop("chart_games"):
        games[t.astimezone(TZ).date()] = games.get(t.astimezone(TZ).date(), 0) + 1
    for t in d.pop("chart_users"):
        users[t.astimezone(TZ).date()] = users.get(t.astimezone(TZ).date(), 0) + 1
    teams = dict.fromkeys(TEAM_KEYS, 0)
    for w, n in d.pop("winners").items():
        teams[team_of(w)] += n
    entries, _ = await db.get_log(0, 6)
    live = live_games()
    return ok({**d, "period": period, "teams": teams, "live": live[:8], "live_count": len(live),
               "playing": len(runner.PLAYING), "log": entries,
               "chart": [{"date": k.strftime("%d.%m"), "games": games[k], "users": users[k]} for k in days]})


# ---------- foydalanuvchilar ----------
def user_status(u: db.User) -> str:
    if u.banned:
        return "banned"
    if u.telegram_id in runner.PLAYING:
        return "playing"
    created, seen = db._aware(u.created_at), db._aware(u.last_seen)
    if created and created > db.now() - timedelta(days=1):
        return "new"
    if seen and seen > db.now() - timedelta(days=7):
        return "active"
    return "idle"


def user_row(u: db.User) -> dict:
    return {"id": u.telegram_id, "name": u.full_name, "username": u.username, "dollars": u.dollars,
            "diamonds": u.diamonds, "games": u.games, "wins": u.wins, "banned": u.banned, "status": user_status(u)}


async def api_users(req: web.Request) -> web.Response:
    q = req.query.get("q", "")[:64]
    filt = req.query.get("filter", "all")
    if filt not in ("all", "active", "banned", "rich", "games"):
        filt = "all"
    page = page_arg(req)
    rows, total = await db.users_page(q, filt, page)
    return paged([user_row(u) for u in rows], total, page)


async def api_search(req: web.Request) -> web.Response:
    """Bitta maydondan: odam, guruh yoki to'lov raqami (TOP-123)."""
    d = await panel_stats.search(req.query.get("q", ""), "payments" in req["perms"])
    return ok({**d, "users": [user_row(u) for u in d["users"]]})


async def need_user(uid: int) -> db.User:
    u = await db.get_user(uid)
    if not u:
        raise NotFound("Foydalanuvchi topilmadi")
    return u


async def api_user_games(req: web.Request) -> web.Response:
    uid, page = path_int(req, "uid"), page_arg(req)
    await need_user(uid)
    return paged(*await db.user_games(uid, page), page)


async def api_user_transfers(req: web.Request) -> web.Response:
    uid, page = path_int(req, "uid"), page_arg(req)
    await need_user(uid)
    return paged(await db.user_transfers(uid, PAGE, page * PAGE), await db.count_transfers(uid), page)


async def api_suspicious(req: web.Request) -> web.Response:
    days, page = 30 if req.query.get("days") == "30" else 7, page_arg(req)
    return paged(*await panel_stats.suspicious(days, page), page, days=days)


async def api_user(req: web.Request) -> web.Response:
    uid = path_int(req, "uid")
    u = await need_user(uid)
    inv = {i.item: i for i in await db.inventory(uid)}
    p = await db.partner(uid)
    pu = await db.get_user(p) if p else None
    ban = None
    if u.banned:
        last = (await db.get_log(0, 1, action="ban", target=uid))[0]  # kim, qachon, nima uchun
        ban = {"until": iso(u.ban_until), **({k: last[0][k] for k in ("at", "admin", "details")} if last else {})}
    return ok({**user_row(u), "ban": ban, "created_at": iso(u.created_at), "last_seen": iso(u.last_seen),
               "rank": texts.rank(u.wins), "admin_role": await db.panel_role(uid),
               "partner": {"id": p, "name": pu.full_name if pu else str(p)} if p else None,
               "items": [{"code": c, "name": n, "qty": inv[c].qty if c in inv else 0,
                          "enabled": inv[c].enabled if c in inv else True} for c, n in texts.ITEMS.items()],
               "pro_until": iso(pro.until(uid)), "pro_tier": pro.tier(uid), "pro_title": pro.title(uid),
               "nickname": u.nickname})


async def _notify(uid: int, text: str) -> None:
    if BOT:
        await runner.send(BOT, uid, text)


async def api_balance(req: web.Request) -> web.Response:
    need(req, "balance")
    uid = path_int(req, "uid")
    not_self(req, uid)
    d = await body(req)
    cur = d.get("currency")
    if cur not in ("dollars", "diamonds"):
        raise Bad("Valyutani tanlang")
    delta = as_int(d.get("delta"), -MAX_AMOUNT, MAX_AMOUNT, "Miqdor")
    if delta == 0:
        raise Bad("Miqdor 0 bo'lmasin")
    reason = as_str(d.get("reason"), 200, "Sabab")
    await need_user(uid)
    new = await db.change_balance(uid, cur, delta)
    if new is None:
        raise Bad("Balans yetmaydi: ayirgandan keyin manfiy bo'lib qoladi")
    sign = "💵" if cur == "dollars" else "💎"
    await audit(req, "balance", uid, f"{delta:+d} {cur}" + (f" · {reason}" if reason else ""))
    if d.get("notify", True):
        await _notify(uid, f"🎁 Administrator hisobingizni o'zgartirdi: <b>{delta:+d} {sign}</b>"
                           + (f"\nSabab: {texts.escape(reason)}" if reason else ""))
    return ok({"value": new})


async def api_item(req: web.Request) -> web.Response:
    need(req, "balance")
    uid = path_int(req, "uid")
    not_self(req, uid)
    d = await body(req)
    item = d.get("item")
    if item not in texts.ITEMS:
        raise Bad("Bunday buyum yo'q")
    delta = as_int(d.get("delta"), -1000, 1000, "Miqdor")
    await need_user(uid)
    qty = await db.item_qty(uid, item, delta)
    await audit(req, "item", uid, f"{item} {delta:+d} -> {qty}")
    return ok({"qty": qty})


async def api_pro(req: web.Request) -> web.Response:
    """Pro berish (days > 0, muddat ustiga qo'shiladi; tier 1..3, standart 3) yoki olib tashlash (days = 0)."""
    need(req, "balance")
    uid = path_int(req, "uid")
    not_self(req, uid)
    d = await body(req)
    days = as_int(d.get("days"), 0, 3650, "Kun")
    tier = as_int(d.get("tier", 3), 1, 3, "Daraja")
    await need_user(uid)
    end = await db.set_pro(uid, days, tier)
    await audit(req, "pro", uid, f"Pro {tier} +{days} kun" if days else "olib tashlandi")
    if d.get("notify") is True and end:
        await _notify(uid, texts.pro_done(end, tier))
    return ok({"pro_until": iso(end)})


async def api_gift_demo(req: web.Request) -> web.Response:
    """🎁 Yangi yil qutisini sinov uchun yuborish: xabar va mini ilova haqiqiydek, sovg'a hisobga tushmaydi.
    Havola imzolangan va faqat shu odamda ochiladi (api_gift: demo)."""
    need(req, "owner")
    uid = path_int(req, "uid")
    await need_user(uid)
    if not BOT or not config.PANEL_URL.startswith("https://"):
        raise Bad("Mini ilova ishlamaydi: panel manzili (https) sozlanmagan")
    from .handlers import gift_kb
    if await runner.send(BOT, uid, texts.GIFT_PM, gift_kb(make_token("giftdemo", uid, GIFT_DEMO_TTL))) is None:
        raise Bad("Xabar yetib bormadi: foydalanuvchi botni bloklagan yoki hali /start bosmagan")
    await audit(req, "gift_demo", uid)
    return ok()


async def api_nickname(req: web.Request) -> web.Response:
    """Nickname'ni o'chirish (haqoratli/aldovchi laqab)."""
    need(req, "ban")
    uid = path_int(req, "uid")
    await need_user(uid)
    await db.set_nickname(uid, None)
    await audit(req, "nickname", uid, "o'chirildi")
    return ok({"nickname": None})


async def api_ban(req: web.Request) -> web.Response:
    need(req, "ban")
    uid = path_int(req, "uid")
    d = await body(req)
    banned = d.get("banned")
    if not isinstance(banned, bool):
        raise Bad("Noto'g'ri so'rov")
    reason = as_str(d.get("reason"), 200, "Sabab")
    days = as_int(d.get("days", 0), 0, 3650, "Kun")  # 0 - butunlay
    until = db.now() + timedelta(days=days) if banned and days else None
    if await db.panel_role(uid):
        raise Bad("Adminni ban qilib bo'lmaydi. Avval adminlikdan oling.")
    if not await db.set_banned(uid, banned, until):
        raise NotFound("Foydalanuvchi topilmadi")
    how = f"{days} kunga" if days else "butunlay"
    await audit(req, "ban" if banned else "unban", uid, (f"{how}: {reason}" if reason else how) if banned else reason)
    return ok({"banned": banned, "ban_until": iso(until)})


# ---------- o'yinlar ----------
async def api_games(req: web.Request) -> web.Response:
    return ok({"items": live_games()})


async def api_game_players(req: web.Request) -> web.Response:
    need(req, "games")
    chat = path_int(req, "chat")
    r = runner.RUNNERS.get(chat)
    if not r:
        raise NotFound("O'yin tugagan")
    if r.game:
        players = [{"id": p.uid, "name": p.name, "role": p.role, "team": p.team, "alive": p.alive}
                   for p in r.game.players]
    else:
        players = [{"id": u, "name": n, "role": None, "team": None, "alive": True} for u, n in r.members]
    await audit(req, "view_roles", chat, r.title)
    return ok({"players": players, "title": r.title, "lobby": r.game is None})


async def api_game_stop(req: web.Request) -> web.Response:
    need(req, "games")
    chat = path_int(req, "chat")
    d = await body(req)
    reason = as_str(d.get("reason"), 200, "Sabab")
    r = runner.RUNNERS.get(chat)
    if not r:
        raise NotFound("O'yin allaqachon tugagan")
    await r.abort("🛑 O'yin administrator tomonidan to'xtatildi." + (f"\nSabab: {texts.escape(reason)}" if reason else ""))
    await audit(req, "stop_game", chat, reason or r.title)
    return ok()


# ---------- guruhlar ----------
_chat_cache: dict[int, tuple[float, dict]] = {}


async def chat_info(chat_id: int) -> dict:
    hit = _chat_cache.get(chat_id)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    info = {"members": None, "rights": "unknown"}
    if BOT:
        me = await runner._call(BOT.get_chat_member, chat_id, BOT.id)
        if me is None or me.status in ("left", "kicked"):
            info["rights"] = "none"
        elif me.status == "administrator":
            full = all(getattr(me, k, False) for k in ("can_delete_messages", "can_restrict_members",
                                                       "can_pin_messages"))
            info["rights"] = "full" if full else "partial"
        elif me.status == "creator":
            info["rights"] = "full"
        else:
            info["rights"] = "member"
        if info["rights"] != "none":
            info["members"] = await runner._call(BOT.get_chat_member_count, chat_id)
    _chat_cache[chat_id] = (time.monotonic() + 600, info)
    return info


RIGHTS_FILTER = {"bad": ("partial", "member"), "none": ("none",)}


async def api_groups(req: web.Request) -> web.Response:
    q = req.query.get("q", "")[:64]
    sort = req.query.get("sort", "week")
    if sort not in ("week", "total", "new"):
        sort = "week"
    page, rights = page_arg(req), RIGHTS_FILTER.get(req.query.get("rights", ""))
    if rights:  # huquq faqat Telegramda: hamma guruh tekshiriladi (chat_info 10 daqiqa eslab qoladi)
        # ponytail: bir necha yuz guruhga yetadi; minglab bo'lsa - huquqni my_chat_member da bazaga yozish kerak
        rows, _ = await db.groups_page(q, sort, 0, 10 ** 6)
        gate = asyncio.Semaphore(10)

        async def info_of(g):
            async with gate:
                return await chat_info(g["chat_id"])
        infos = await asyncio.gather(*map(info_of, rows))
        rows = [g for g, i in zip(rows, infos) if i["rights"] in rights]
        total, rows = len(rows), rows[page * 20:(page + 1) * 20]
    else:
        rows, total = await db.groups_page(q, sort, page)
    infos = await asyncio.gather(*(chat_info(g["chat_id"]) for g in rows))
    live = {g["chat_id"] for g in live_games()}
    for g, info in zip(rows, infos):
        g.update(info, live=g["chat_id"] in live)
    return paged(rows, total, page)


async def api_group(req: web.Request) -> web.Response:
    """Bitta guruh sahifasi. Havola TOP guruhlardagi bilan bir xil (handlers.check_group yangilab turadi)."""
    from . import handlers
    chat = path_int(req, "chat")
    g = await db.group_page(chat)
    if not g:
        raise NotFound("Guruh topilmadi")
    info = await chat_info(chat)
    owner = None
    if BOT and info["rights"] != "none":
        await handlers.check_group(BOT, g)  # yopiq guruh havolasi g["invite"] ga
        for m in await runner._call(BOT.get_chat_administrators, chat) or []:
            if m.status == "creator":
                owner = {"id": m.user.id, "name": m.user.full_name, "username": m.user.username,
                         "known": await db.get_user(m.user.id) is not None}
    username, invite = g.pop("username"), g.pop("invite")
    teams = dict.fromkeys(TEAM_KEYS, 0)
    for w, n in g.pop("winners").items():
        teams[team_of(w)] += n
    place = next((r for r in await db.top_groups(None) if r["chat_id"] == chat), {})
    return ok({**g, **info, "teams": teams, "owner": owner, "link": f"https://t.me/{username}" if username else invite,
               "live": chat in runner.RUNNERS, "place": place.get("place"), "points": place.get("points", 0)})


async def need_group(chat: int) -> None:
    if not await db.group_exists(chat):
        raise NotFound("Guruh topilmadi")


async def api_group_games(req: web.Request) -> web.Response:
    chat, page = path_int(req, "chat"), page_arg(req)
    await need_group(chat)
    items, total = await db.group_games(chat, page)
    return paged([{**r, "team": team_of(r["winner"] or "")} for r in items], total, page)


async def api_group_players(req: web.Request) -> web.Response:
    chat, page = path_int(req, "chat"), page_arg(req)
    await need_group(chat)
    items = [{"id": u, "name": n, "wins": int(w), "games": int(g)} for u, n, w, g in await db.top(chat, PAGE, offset=page * PAGE)]
    return paged(items, await db.top_count(chat), page)


SETTING_RANGES = {k: (lo, hi) for k, (lo, hi, _) in config.TIMER_RANGES.items()}


async def api_group_settings(req: web.Request) -> web.Response:
    need(req, "groups")
    chat = path_int(req, "chat")
    await need_group(chat)
    d = await body(req)
    cur = await db.group_settings(chat)
    new = dict(cur)
    for k, (lo, hi) in SETTING_RANGES.items():
        if k in d:
            new[k] = as_int(d[k], lo, hi, k)
    for k in ("items", "afk", "confirm", "rank_tag", "role_emoji", "admins_owner"):
        if k in d:
            if not isinstance(d[k], bool):
                raise Bad(f"{k}: ha/yo'q")
            new[k] = d[k]
    await db.save_group_settings(chat, new)
    diff = ", ".join(f"{k}: {cur.get(k)} → {v}" for k, v in new.items() if cur.get(k) != v)
    await audit(req, "group_settings", chat, diff or "o'zgarishsiz")
    return ok({"settings": new})


async def api_group_leave(req: web.Request) -> web.Response:
    need(req, "groups")
    chat = path_int(req, "chat")
    if chat >= 0:
        raise Bad("Bu guruh emas")
    if r := runner.RUNNERS.get(chat):
        await r.abort()
    left = await runner._call(BOT.leave_chat, chat) if BOT else None
    _chat_cache.pop(chat, None)
    await audit(req, "leave_group", chat, "chiqdi" if left else "chiqib bo'lmadi")
    if not left:
        raise Bad("Guruhdan chiqib bo'lmadi: bot allaqachon chiqarilgan bo'lishi mumkin")
    return ok()


# ---------- to'lovlar ----------
INT4 = 2 ** 31 - 1  # o'sib boruvchi id ustunlari


async def need_order(req: web.Request) -> db.CardOrder:
    need(req, "payments")
    o = await db.get_card_order(path_int(req, "oid", INT4))
    if not o:
        raise NotFound("Bunday to'lov yo'q")
    return o


async def api_payments(req: web.Request) -> web.Response:
    need(req, "payments")
    kind, page = req.query.get("kind", "wait"), page_arg(req)
    if kind != "stars" and kind not in panel_stats.STATUSES:
        kind = "all"
    user = as_int(req.query["user"], 1, 10 ** 15, "Foydalanuvchi") if req.query.get("user") else None
    return paged(*await panel_stats.payments(kind, user, page), page, kind=kind)


async def api_payment(req: web.Request) -> web.Response:
    return ok(await panel_stats.payment((await need_order(req)).id))


def image_type(data: bytes) -> str | None:
    """Faqat haqiqiy rasm (birinchi baytlari bo'yicha): boshqa fayl panel manzilidan hech qachon berilmaydi."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    return "image/webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else None


async def api_payment_check(req: web.Request) -> web.Response:
    """Chek rasmi (bot Telegramdan oladi, panelda saqlanmaydi)."""
    o = await need_order(req)
    if not o.check_file:
        raise NotFound("Chek yuborilmagan")
    f = await runner._call(BOT.download, o.check_file) if BOT else None  # 20 MB dan katta yoki o'chgan - None
    if f is None:
        raise NotFound("Chekni Telegramdan olib bo'lmadi")
    data = f.read()
    if not (kind := image_type(data)):
        return web.json_response({"error": "Chek rasm emas (masalan PDF). Uni botda oching."}, status=415)
    return web.Response(body=data, content_type=kind)


async def api_payment_check_send(req: web.Request) -> web.Response:
    """Chekni (PDF ham) bot shu adminning shaxsiy chatiga yuboradi."""
    o = await need_order(req)
    if not BOT or not o.check_file:
        raise Bad("Chek yuborilmagan")
    kw = {"caption": texts.order_no(o.id)}
    if not (await runner._call(BOT.send_photo, req["uid"], o.check_file, **kw) or await runner._call(BOT.send_document, req["uid"], o.check_file, **kw)):
        raise Bad("Bot sizga yoza olmadi: botni ochib /start bosing")
    return ok()


async def api_payment_decide(req: web.Request) -> web.Response:
    """{"decision": "1" - tasdiq | "n" | "s" | "c" - rad sababi}. Bot tugmasi bilan bitta funksiya: bir marta ishlaydi."""
    from . import handlers
    o = await need_order(req)
    if req["uid"] in (o.payer, o.target) and "owner" not in req["perms"]:
        raise Forbidden("O'zingizning to'lovingizni o'zingiz hal qila olmaysiz: buni bosh admin qiladi")
    why = (await body(req)).get("decision")
    if why != "1" and (not isinstance(why, str) or why not in texts.REJECT_WHY):
        raise Bad("Qarorni tanlang")
    if err := await handlers.decide_order(o, req["uid"], why):
        raise Bad(err)
    if BOT:
        runner.spawn(handlers.order_told(BOT, o, why))
    return ok(await panel_stats.payment(o.id))


async def api_income(req: web.Request) -> web.Response:
    need(req, "payments")
    return ok(await panel_stats.income())


# ---------- iqtisod ----------
ECON_RANGES = {"reward_win": (0, 100_000), "reward_play": (0, 100_000),
               "ref_bonus": (0, 100_000), "diamond_rate": (1, 1_000_000)}


async def api_economy(req: web.Request) -> web.Response:
    return ok({"values": db.economy()})


async def api_economy_save(req: web.Request) -> web.Response:
    need(req, "shop")
    d = await body(req)
    old = db.economy()
    new: dict = {}
    for k, (lo, hi) in ECON_RANGES.items():
        if k in d:
            new[k] = as_int(d[k], lo, hi, k)
    if "shop" in d:
        if not isinstance(d["shop"], dict) or set(d["shop"]) - set(config.SHOP):
            raise Bad("Do'kon narxlari noto'g'ri")
        new["shop"] = {**old["shop"], **{k: as_int(v, 1, 1_000_000, texts.ITEMS[k]) for k, v in d["shop"].items()}}
    for key, ref, name in (("shop_gems", config.SHOP_GEMS, lambda k: texts.ITEMS[k]),
                           ("role_picks", config.ROLE_PICKS, lambda k: texts.ITEMS[f"r_{k}"])):
        if key in d:  # olmos narxlari: 1..1000
            if not isinstance(d[key], dict) or set(d[key]) - set(ref):
                raise Bad("Olmos narxlari noto'g'ri")
            new[key] = {**old[key], **{k: as_int(v, 1, 1000, name(k)) for k, v in d[key].items()}}
    if "shop_off" in d:
        if not isinstance(d["shop_off"], list) or set(d["shop_off"]) - set(config.SHOP):
            raise Bad("Do'kon holati noto'g'ri")
        new["shop_off"] = sorted(set(d["shop_off"]))
    if not new:
        raise Bad("O'zgarish yo'q")
    await db.save_settings(new)
    changes = []
    for k, v in new.items():
        if k in ("shop", "shop_gems", "role_picks"):
            changes += [f"{i}: {old[k][i]} → {p}" for i, p in v.items() if old[k][i] != p]
        elif old.get(k) != v:
            changes.append(f"{k}: {old.get(k)} → {v}")
    await audit(req, "economy", "", "; ".join(changes) or "o'zgarishsiz")
    return ok({"values": db.economy()})


# ---------- to'lov kartalari ----------
CARD_SLOTS = {"uz": "O'zbekiston kartasi", "xorij": "Chet el kartasi"}


def _plain(v, limit: int) -> str:
    """Bir qatorli matn: boshqaruv belgilarisiz, ortiqcha bo'shliqsiz (karta va matnda ko'rinadi)."""
    return " ".join("".join(c for c in str(v or "") if c.isprintable()).split())[:limit]


def clean_card(d, label: str) -> dict | None:
    """Paneldan kelgan karta. Hammasi bo'sh - None (karta o'chiriladi). Raqam/ism/telefon tekshiriladi."""
    if not isinstance(d, dict):
        raise Bad(f"{label}: noto'g'ri ma'lumot")
    n = "".join(c for c in str(d.get("n") or "") if c.isdigit())
    o, b, k = _plain(d.get("o"), 40), _plain(d.get("b"), 30), _plain(d.get("k"), 16)
    t = re.sub(r"[\s()-]", "", str(d.get("t") or ""))
    if not (n or o or b or t):
        return None
    if not 13 <= len(n) <= 19:
        raise Bad(f"{label}: karta raqami 16 ta raqamdan iborat bo'lishi kerak")
    if len(o) < 3:
        raise Bad(f"{label}: karta egasining ism familiyasini yozing")
    if t and not re.fullmatch(r"\+?\d{9,15}", t):
        raise Bad(f"{label}: telefon raqami noto'g'ri (masalan +998901234567)")
    if k and k not in config.CARD_TYPES:
        raise Bad(f"{label}: karta turini ro'yxatdan tanlang")
    c = {"n": n, "o": o}
    if t:
        c["t"] = t if t.startswith("+") else "+" + t
    if b:
        c["b"] = b
    if k:
        c["k"] = k
    return c


def _card_note(c: dict | None) -> str:
    if not c:
        return "o'chirildi"
    return "···· " + c["n"][-4:] + "".join(f", {c[x]}" for x in ("b", "k") if c.get(x))


async def api_cards(req: web.Request) -> web.Response:
    need(req, "owner")
    return ok({"cards": config.CARDS, "types": list(config.CARD_TYPES), "env": bool(config.CARD_NUMBER)})


async def api_cards_save(req: web.Request) -> web.Response:
    need(req, "owner")
    d = await body(req)
    if not d or set(d) - set(CARD_SLOTS):
        raise Bad("Noto'g'ri so'rov")
    old = {k: dict(v) for k, v in config.CARDS.items()}
    new = dict(old)
    for slot, v in d.items():
        c = clean_card(v, CARD_SLOTS[slot])
        if c:
            new[slot] = c
        else:
            new.pop(slot, None)
    await db.save_settings({"cards": new})
    changes = [f"{CARD_SLOTS[k]}: {_card_note(new.get(k))}" for k in CARD_SLOTS if old.get(k) != new.get(k)]
    await audit(req, "cards", "", "; ".join(changes) or "o'zgarishsiz")  # jurnalda raqamning faqat oxiri
    return ok({"cards": config.CARDS, "types": list(config.CARD_TYPES), "env": bool(config.CARD_NUMBER)})


# ---------- 💍 para qulfi (hazil): bu juft /uncouple qila olmaydi ----------
async def _lock_view() -> dict:
    users = []
    for uid in sorted(await db.couple_lock()):
        u = await db.get_user(uid)
        users.append({"id": uid, "name": (u.full_name if u else "") or "?"})
    return {"lock": users}


async def api_couple_lock(req: web.Request) -> web.Response:
    need(req, "owner")
    return ok(await _lock_view())


async def api_couple_lock_save(req: web.Request) -> web.Response:
    """{"a": id, "b": id} - majburan para qilib qulflash (eski paralari uziladi); {"clear": true} - olib tashlash."""
    need(req, "owner")
    d = await body(req)
    if d.get("clear"):
        await db.set_couple_lock(None)
        await audit(req, "couple_lock", "", "olib tashlandi")
        return ok(await _lock_view())
    a = as_int(d.get("a"), 1, 10 ** 15, "1-o'yinchi ID")
    b = as_int(d.get("b"), 1, 10 ** 15, "2-o'yinchi ID")
    if a == b:
        raise Bad("Ikki xil o'yinchi kerak")
    if not await db.get_user(a) or not await db.get_user(b):
        raise Bad("Bunday ID li o'yinchi botda yo'q (ID ni tekshiring)")
    await db.set_couple_lock([a, b])
    await audit(req, "couple_lock", f"{a},{b}", "qulflandi")
    return ok(await _lock_view())


# ---------- 🧪 sinov guruhlari: bot egasi uchun tarqatmada 1 s qoidasi yo'q (id'lar faqat bazada - repo ochiq) ----------
TEST_CHATS_MAX = 5


async def api_test_chats(req: web.Request) -> web.Response:
    need(req, "owner")
    return ok({"chats": sorted(config.TEST_CHATS)})


async def api_test_chats_save(req: web.Request) -> web.Response:
    """{"chats": "-100..\n-100.."} - butun ro'yxat almashadi. Faqat bosh admin, jurnalga yoziladi."""
    need(req, "owner")
    raw = (await body(req)).get("chats")
    if not isinstance(raw, str) or len(raw) > 500:
        raise Bad("Guruh id'lari noto'g'ri")
    parts = [x.strip() for x in raw.replace(",", "\n").split("\n") if x.strip()]
    if any(not x.startswith("-") or not x[1:].isdigit() for x in parts):
        raise Bad("Guruh id'si minus bilan boshlanadigan son bo'ladi, masalan -1001234567890")
    chats = sorted({int(x) for x in parts})
    if len(chats) > TEST_CHATS_MAX:
        raise Bad(f"Ko'pi bilan {TEST_CHATS_MAX} ta sinov guruhi")
    await db.save_settings({"test_chats": chats})
    await audit(req, "test_chats", "", f"{len(chats)} ta guruh")
    return ok({"chats": chats})


# ---------- 🤬 qo'shimcha so'kinish so'zlari (asosiylari moderation.py da; bular faqat bazada - repo ochiq) ----------
BAD_WORDS_MAX = 500


async def api_bad_words(req: web.Request) -> web.Response:
    need(req, "owner")
    return ok({"words": config.BAD_WORDS})


async def api_bad_words_save(req: web.Request) -> web.Response:
    """{"words": "so'z1, so'z2\nso'z3"} - butun ro'yxat almashadi (bo'sh - hammasi o'chadi)."""
    need(req, "owner")
    d = await body(req)
    raw = d.get("words")
    if not isinstance(raw, str) or len(raw) > 20000:
        raise Bad("So'zlar ro'yxati noto'g'ri")
    words = sorted({w.strip().lower() for w in raw.replace(",", "\n").split("\n") if w.strip()})
    if len(words) > BAD_WORDS_MAX or any(len(w) > 40 or len(w) < 3 for w in words):
        raise Bad(f"Har so'z 3–40 harf, ko'pi bilan {BAD_WORDS_MAX} ta")
    await db.save_settings({"bad_words": words})
    await audit(req, "bad_words", "", f"{len(words)} ta so'z")
    return ok({"words": config.BAD_WORDS})


# ---------- 🐊 Krokodil so'zlari ----------
CROC_WORDS_MAX = 20000


async def api_croc_words(req: web.Request) -> web.Response:
    need(req, "owner")
    return ok({"words": list(crocodile.WORDS)})


async def api_croc_words_save(req: web.Request) -> web.Response:
    """{"words": "olma\nnok"} - faol ro'yxat butunlay almashadi (yo'qlari o'chadi, yangilari qo'shiladi).
    Faqat bosh admin, jurnalga yoziladi; o'yinda darhol (keyingi so'zdan) ishlaydi."""
    need(req, "owner")
    raw = (await body(req)).get("words")
    if not isinstance(raw, str) or len(raw) > 400_000:
        raise Bad("So'zlar ro'yxati noto'g'ri")
    words = sorted({crocodile.clean_word(x) for x in raw.replace(",", "\n").split("\n")} - {""})
    bad = [w for w in words if not crocodile.valid_word(w)]
    if bad:
        raise Bad("Noto'g'ri so'z (lotin harflari, 2–40 belgi, so'kinishsiz): " + ", ".join(bad[:5]))
    if not words or len(words) > CROC_WORDS_MAX:
        raise Bad(f"Kamida 1 ta, ko'pi bilan {CROC_WORDS_MAX} ta so'z")
    on, off = await db.croc_set_words(words)
    crocodile.set_words(await db.croc_words())
    await audit(req, "croc_words", "", f"+{on} / -{off}, jami {len(crocodile.WORDS)}")
    return ok({"words": list(crocodile.WORDS), "added": on, "removed": off})


# ---------- adminlar va jurnal ----------
async def _admins_view() -> dict:
    return {"items": [{**a, "perms": sorted(effective(a["role"], a["perms"]) - {"owner"}), "custom": a["perms"] is not None}
                      for a in await db.list_admins()],
            "presets": {r: sorted(p) for r, p in PRESETS.items()}}


async def api_admins(req: web.Request) -> web.Response:
    need(req, "owner")
    return ok(await _admins_view())


async def api_admin_add(req: web.Request) -> web.Response:
    need(req, "owner")
    d = await body(req)
    who = as_str(d.get("who"), 64, "Foydalanuvchi", required=True)
    role = d.get("role")
    if role not in db.ROLES_PANEL:
        raise Bad("Rolni tanlang")
    perms = d.get("perms")  # bo'lmasa - roldagi standart
    if perms is not None:
        if not isinstance(perms, list) or any(p not in PERMS for p in perms):
            raise Bad("Ruxsatlar noto'g'ri")
        perms = None if set(perms) == PRESETS[role] else sorted(set(perms))
    u = await db.user_by_username(who) if who.startswith("@") else (
        await db.get_user(int(who)) if who.isdigit() and len(who) < 19 else None)
    if not u:
        raise Bad("Foydalanuvchi topilmadi. U avval botga /start yozgan bo'lishi kerak.")
    if u.telegram_id in config.ADMIN_IDS:
        raise Bad("Bu bosh admin: uning rolini faqat ADMIN_IDS orqali o'zgartirish mumkin")
    await db.set_admin(u.telegram_id, role, req["uid"], perms)
    _roles_cache.pop(u.telegram_id, None)
    if BOT:
        await set_menu(BOT, u.telegram_id, True)
    await audit(req, "admin_set", u.telegram_id, role if perms is None else f"{role}: {', '.join(perms) or 'hech narsa'}")
    return ok(await _admins_view())


async def api_admin_remove(req: web.Request) -> web.Response:
    need(req, "owner")
    uid = path_int(req, "uid")
    if uid in config.ADMIN_IDS:
        raise Bad("Bosh adminni paneldan o'chirib bo'lmaydi")
    if not await db.remove_admin(uid):
        raise NotFound("Admin topilmadi")
    _roles_cache.pop(uid, None)
    if BOT:
        await set_menu(BOT, uid, False)
    await audit(req, "admin_remove", uid)
    return ok(await _admins_view())


async def api_log(req: web.Request) -> web.Response:
    """Filtrlar: admin (id), action, target (odam yoki guruh id), from / to (Toshkent kunlari, ikkalasi ham kiradi)."""
    page, q = page_arg(req), req.query
    admin = as_int(q["admin"], 0, 10 ** 15, "Admin") if q.get("admin") else None
    until = day_arg(req, "to")
    items, total = await db.get_log(page, PAGE, admin, q.get("action", "")[:32], q.get("target", "")[:64],
                                    day_arg(req, "from"), until and until + timedelta(days=1))
    return paged(items, total, page, **await db.log_filters())


# ---------- e'lonlar ----------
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


BROADCAST: dict = {"id": None, "cancel": False}  # bir vaqtda bitta e'lon
AUDIENCES = ("users", "active", "groups")


async def audience_ids(audience: str) -> list[int]:
    if audience == "groups":
        return await db.group_ids()
    if audience == "active":
        return await db.active_user_ids(7)
    return await db.all_user_ids()


def b_row(b: db.Broadcast) -> dict:
    return {"id": b.id, "audience": b.audience, "text": b.text, "photo": b.photo, "total": b.total, "sent": b.sent,
            "blocked": b.blocked, "failed": b.failed, "status": b.status, "created_at": iso(b.created_at),
            "finished_at": iso(b.finished_at), "buttons": b.buttons or []}


async def api_broadcast_info(req: web.Request) -> web.Response:
    return ok({"counts": {"users": await db.count_users(), "active": await db.count_active(7),
                          "groups": len(await db.group_ids())},
               "history": [b_row(b) for b in await db.broadcasts()], "running": BROADCAST["id"]})


def _kb(buttons: list) -> Kb | None:
    return Kb(inline_keyboard=[[Btn(text=b["text"], url=b["url"])] for b in buttons]) if buttons else None


async def _deliver(chat: int, text: str, kb, photo: bytes | None, file_id: list) -> str:
    """'sent' / 'blocked' / 'failed'. file_id: rasm bir marta yuklanadi, keyin qayta ishlatiladi."""
    for _ in range(3):
        await runner.pace()
        try:
            if photo is not None:
                m = await BOT.send_photo(chat, file_id[0] if file_id else BufferedInputFile(photo, "photo.jpg"),
                                         caption=text or None, reply_markup=kb)
                if not file_id and m.photo:
                    file_id.append(m.photo[-1].file_id)
            else:
                await BOT.send_message(chat, text, reply_markup=kb, disable_web_page_preview=True)
            return "sent"
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
        except TelegramForbiddenError:
            return "blocked"
        except TelegramBadRequest as e:
            log.info("broadcast %s: %s", chat, e)
            return "failed"
        except Exception:
            log.exception("broadcast %s", chat)
            return "failed"
    return "failed"


async def _run_broadcast(bid: int, ids: list[int], text: str, kb, photo: bytes | None) -> None:
    n = {"sent": 0, "blocked": 0, "failed": 0}
    file_id: list = []
    status = "done"
    try:
        for i, chat in enumerate(ids):
            if BROADCAST["cancel"]:
                status = "cancelled"
                break
            n[await _deliver(chat, text, kb, photo, file_id)] += 1
            if i % 20 == 19:
                await db.update_broadcast(bid, **n)
    except Exception:
        log.exception("broadcast %s", bid)
        status = "interrupted"
    finally:
        await db.update_broadcast(bid, **n, status=status, finished_at=db.now())
        BROADCAST.update(id=None, cancel=False)


MAX_PHOTO = 10 * 1024 * 1024


async def api_broadcast_send(req: web.Request) -> web.Response:
    need(req, "messages")
    if not BOT:
        raise Bad("Bot ishlamayapti")
    try:
        form = await req.post()
    except (ValueError, web.HTTPRequestEntityTooLarge):
        raise Bad(f"Fayl juda katta (ko'pi {MAX_PHOTO // 1024 // 1024} MB)")
    audience = form.get("audience")
    if audience not in AUDIENCES:
        raise Bad("Kimga yuborishni tanlang")
    text = form.get("text") if isinstance(form.get("text"), str) else ""
    text = text.strip()
    if len(text) > 12000:
        raise Bad("Matn juda uzun")
    photo_f = form.get("photo")
    photo = None
    if photo_f is not None and not isinstance(photo_f, str):
        if (photo_f.content_type or "") not in ("image/jpeg", "image/png", "image/webp"):
            raise Bad("Rasm JPG, PNG yoki WEBP bo'lsin")
        photo = photo_f.file.read(MAX_PHOTO + 1)
        if len(photo) > MAX_PHOTO:
            raise Bad("Rasm 10 MB dan katta")
        if not photo:
            photo = None
    if not text and photo is None:
        raise Bad("Matn yozing yoki rasm qo'shing")
    text = normalize_html(text)
    err, length = check_html(text)
    if err:
        raise Bad(err)
    limit = 1024 if photo is not None else 4096
    if length > limit:
        raise Bad(f"Matn {limit} belgidan oshmasin" + (" (rasm izohi)" if photo is not None else ""))
    try:
        raw = json.loads(form.get("buttons") or "[]")
    except (json.JSONDecodeError, TypeError):
        raise Bad("Tugmalar noto'g'ri")
    if not isinstance(raw, list) or len(raw) > 6:
        raise Bad("Ko'pi bilan 6 ta tugma")
    buttons = []
    for b in raw:
        if not isinstance(b, dict):
            raise Bad("Tugmalar noto'g'ri")
        t = as_str(b.get("text"), 64, "Tugma matni", required=True)
        u = as_str(b.get("url"), 512, "Tugma havolasi", required=True)
        if not URL_RE.match(u):
            raise Bad(f"«{t}» havolasi https:// yoki tg:// bilan boshlansin")
        buttons.append({"text": t, "url": u})
    kb = _kb(buttons)
    if form.get("test") == "1":
        res = await _deliver(req["uid"], text, kb, photo, [])
        if res != "sent":
            raise Bad("Sinov yuborilmadi: botni bloklamaganingizni tekshiring yoki matnni tekshiring")
        return ok({"test": True})
    if BROADCAST["id"]:
        raise Bad("Boshqa e'lon hali yuborilmoqda")
    ids = [i for i in await audience_ids(audience) if i < runner.FAKE_BASE]
    if not ids:
        raise Bad("Bu auditoriyada hech kim yo'q")
    bid = await db.create_broadcast(req["uid"], audience, text, buttons, photo is not None, len(ids))
    BROADCAST.update(id=bid, cancel=False)
    runner.spawn(_run_broadcast(bid, ids, text, kb, photo))
    await audit(req, "broadcast", bid, f"{audience}: {len(ids)} ta")
    return ok({"id": bid, "total": len(ids)})


async def api_broadcast_cancel(req: web.Request) -> web.Response:
    need(req, "messages")
    bid = path_int(req, "bid")
    if BROADCAST["id"] != bid:
        raise Bad("Bu e'lon yuborilmayapti")
    BROADCAST["cancel"] = True
    await audit(req, "broadcast_cancel", bid)
    return ok()


# ---------- statik fayllar ----------
_index_cache: dict = {}


async def page_index(req: web.Request) -> web.Response:
    """index.html: ?v= fayllar o'zgarish vaqtidan — yangi deploydan keyin brauzer eski JS'ni ishlatmaydi."""
    if "html" not in _index_cache:
        v = str(int(max((STATIC / f).stat().st_mtime for f in ("app.js", "app.css"))))
        _index_cache["html"] = (STATIC / "index.html").read_text(encoding="utf-8").replace("__V__", v)
    return web.Response(text=_index_cache["html"], content_type="text/html", charset="utf-8")


async def page_gift(req: web.Request) -> web.Response:
    """🎁 Yangi yil qutisi mini ilovasi (sovg'a xabaridagi tugma)."""
    if "gift" not in _index_cache:
        v = str(int(max((STATIC / f).stat().st_mtime for f in ("gift.js", "gift.css", "gift3d.js"))))
        _index_cache["gift"] = (STATIC / "gift.html").read_text(encoding="utf-8").replace("__V__", v)
    return web.Response(text=_index_cache["gift"], content_type="text/html", charset="utf-8")


def _gift_view(prize: str | None, swap: int = 0) -> dict:
    """Sahifa uchun oddiy matn: [[emoji, nom], ...] (bir nechta buyum bo'lsa - har biri alohida)."""
    if not prize:
        return {}
    name = texts.ITEMS[prize] if prize in texts.ITEMS else re.sub(r"<[^>]+>", "", texts.gift_name(prize))  # rol: o'z emojisi
    parts = [f"💎 {swap} olmos"] if swap else name.split(" + ")
    return {"prize": prize, "parts": [p.split(" ", 1) for p in parts],
            "note": f"Sizda cheksiz Pro bor — {name} o'rniga" if swap else ""}


async def _year(uid: int) -> dict:
    """Hikoya slaydlari uchun: db.year_stats + rol nomi va unvon (emojisiz: sahifa o'z rasmini qo'yadi)."""
    y = dict(await db.year_stats(uid))
    if y.get("games"):
        y["role_name"] = ROLES[y["role"]].name.split(" ", 1)[1]
        y["rank"] = texts.rank(y.pop("all_wins")).split(" ", 1)[1]
    return y


_DEMO: dict[str, str] = {}  # ochilgan sinov qutilari: token -> sovg'a (ponytail: xotirada, faqat sinov)


async def api_gift(req: web.Request) -> web.Response:
    """Mini app: {init, open, demo}. Kim ekanini faqat Telegram imzosi (initData) aytadi.
    open bo'lmasa - holat; open - db.open_gift (bir marta, tranzaksiyada) + botga xabar (handlers.gift_opened).
    demo - sinov qutisi (/giftdemo yoki paneldan, imzoli token): haqiqiydek bir marta ochiladi, sovg'a tasodifiy,
    bazaga hech narsa yozilmaydi."""
    from .handlers import gift_opened
    data = await body(req)
    uid = tg_init_uid(str(data.get("init", ""))[:4096])
    if not uid:
        return web.json_response({"error": "Telegram orqali oching"}, status=403)
    base = {"bot": runner.BOT_USERNAME}
    if data.get("demo"):
        token = read_token(key := str(data["demo"])[:512], "giftdemo")
        if not token or token[0] != uid:
            return web.json_response({"error": "Ruxsat yo'q"}, status=403)
        status = "taken" if key in _DEMO else "ready"
        if status == "ready" and data.get("open"):
            prize = random.choices(list(config.GIFT_PRIZES), weights=list(config.GIFT_PRIZES.values()))[0]
            _DEMO[key] = f"r_{random.choice(sorted(config.ROLE_PICKS))}" if prize == "role" else prize
            status = "ok"
            if BOT:
                runner.spawn(gift_opened(BOT, uid, _DEMO[key], demo=True))
        year = {} if data.get("open") else {"year": await _year(uid)}
        return ok({**base, "status": status, **_gift_view(_DEMO.get(key)), **year})
    if not data.get("open"):
        status, prize = await db.gift_status(uid)
        year = {"year": await _year(uid)} if status in ("ready", "taken") else {}
        return ok({**base, "status": status, **_gift_view(prize), **year})
    status, prize, swap = await db.open_gift(uid)
    if status == "ok" and BOT:
        runner.spawn(gift_opened(BOT, uid, prize, swap))
    return ok({**base, "status": status, **_gift_view(prize, swap)})


async def healthz(req: web.Request) -> web.Response:
    return web.Response(text="ok")


def make_app() -> web.Application:
    app = web.Application(middlewares=[security, auth], client_max_size=MAX_PHOTO + 512 * 1024)
    r = app.router
    r.add_get("/", page_index)
    r.add_get("/auth", page_auth)
    r.add_get("/healthz", healthz)
    r.add_get("/gift", page_gift)
    r.add_post("/api/gift", api_gift)
    r.add_static("/static/", STATIC, append_version=False)
    r.add_get("/api/public", api_public)
    r.add_post("/api/tg-auth", api_tg_auth)
    r.add_get("/api/me", api_me)
    r.add_post("/api/logout", api_logout)
    r.add_get("/api/dashboard", api_dashboard)
    r.add_get("/api/search", api_search)
    r.add_get("/api/suspicious", api_suspicious)
    r.add_get("/api/users", api_users)
    r.add_get("/api/users/{uid}", api_user)
    r.add_get("/api/users/{uid}/games", api_user_games)
    r.add_get("/api/users/{uid}/transfers", api_user_transfers)
    r.add_post("/api/users/{uid}/balance", api_balance)
    r.add_post("/api/users/{uid}/item", api_item)
    r.add_post("/api/users/{uid}/ban", api_ban)
    r.add_post("/api/users/{uid}/pro", api_pro)
    r.add_post("/api/users/{uid}/nickname", api_nickname)
    r.add_post("/api/users/{uid}/gift-demo", api_gift_demo)
    r.add_get("/api/games", api_games)
    r.add_get("/api/games/{chat}/players", api_game_players)
    r.add_post("/api/games/{chat}/stop", api_game_stop)
    r.add_get("/api/groups", api_groups)
    r.add_get("/api/groups/{chat}", api_group)
    r.add_get("/api/groups/{chat}/games", api_group_games)
    r.add_get("/api/groups/{chat}/players", api_group_players)
    r.add_post("/api/groups/{chat}/settings", api_group_settings)
    r.add_post("/api/groups/{chat}/leave", api_group_leave)
    r.add_get("/api/payments", api_payments)
    r.add_get("/api/payments/{oid}", api_payment)
    r.add_post("/api/payments/{oid}", api_payment_decide)
    r.add_get("/api/payments/{oid}/check", api_payment_check)
    r.add_post("/api/payments/{oid}/check", api_payment_check_send)
    r.add_get("/api/income", api_income)
    r.add_get("/api/economy", api_economy)
    r.add_post("/api/economy", api_economy_save)
    r.add_get("/api/cards", api_cards)
    r.add_post("/api/cards", api_cards_save)
    r.add_get("/api/couple-lock", api_couple_lock)
    r.add_post("/api/couple-lock", api_couple_lock_save)
    r.add_get("/api/test-chats", api_test_chats)
    r.add_post("/api/test-chats", api_test_chats_save)
    r.add_get("/api/bad-words", api_bad_words)
    r.add_post("/api/bad-words", api_bad_words_save)
    r.add_get("/api/croc-words", api_croc_words)
    r.add_post("/api/croc-words", api_croc_words_save)
    r.add_get("/api/admins", api_admins)
    r.add_post("/api/admins", api_admin_add)
    r.add_delete("/api/admins/{uid}", api_admin_remove)
    r.add_get("/api/log", api_log)
    r.add_get("/api/broadcast", api_broadcast_info)
    r.add_post("/api/broadcast", api_broadcast_send)
    r.add_post("/api/broadcast/{bid}/cancel", api_broadcast_cancel)
    return app


async def tick(bot: Bot | None) -> None:
    """Har daqiqa: muddati tugagan banlar ochiladi."""
    for uid in await db.unban_expired():
        await db.log_action(0, "unban", uid, "muddati tugadi")


async def loop(bot: Bot) -> None:
    while True:
        try:
            await tick(bot)
        except Exception:
            log.exception("panel: daqiqalik ish")
        await asyncio.sleep(60)


async def start(bot: Bot) -> web.AppRunner | None:
    """Bot bilan birga ishga tushadi. Port band bo'lsa bot baribir ishlayveradi."""
    global BOT
    BOT = bot
    await db.interrupt_broadcasts()
    app_runner = web.AppRunner(make_app(), access_log=None)
    await app_runner.setup()
    try:
        await web.TCPSite(app_runner, "0.0.0.0", config.PORT).start()
    except OSError as e:
        log.error("admin panel ishga tushmadi (port %s): %s", config.PORT, e)
        return None
    log.info("admin panel: port %s, manzil: %s", config.PORT, config.PANEL_URL or "(PANEL_URL yo'q)")
    for a in await db.list_admins():  # pastki ko'k "Admin panel" tugmasi - faqat adminlarda
        runner.spawn(set_menu(bot, a["id"], True))
    return app_runner
