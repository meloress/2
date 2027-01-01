"""Panel ruxsatlari: har bir manzil qaysi rolga ochiq (to'liq matritsa), shaxsiy kalitlar, o'ziga pul bera olmaslik."""
import re
from types import SimpleNamespace

from mafia_zone import db, panel
from tests.test_panel import MOD, OTHER, OWNER, USER, VIEWER, FakeBot, login, run

MANAGER, CASHIER = 8_100_011, 8_100_012
# Manzil -> ruxsat kaliti. None - har qanday admin, "owner" - faqat bosh admin. Yangi manzil bu ro'yxatsiz testdan o'tmaydi.
RULES = {
    ("GET", "/api/me"): None,
    ("POST", "/api/logout"): None,
    ("GET", "/api/dashboard"): None,
    ("GET", "/api/search"): None,
    ("GET", "/api/suspicious"): None,
    ("GET", "/api/users"): None,
    ("GET", "/api/users/{uid}/games"): None,
    ("GET", "/api/users/{uid}/transfers"): None,
    ("GET", "/api/groups/{chat}/games"): None,
    ("GET", "/api/groups/{chat}/players"): None,
    ("GET", "/api/users/{uid}"): None,
    ("POST", "/api/users/{uid}/balance"): "balance",
    ("POST", "/api/users/{uid}/item"): "balance",
    ("POST", "/api/users/{uid}/pro"): "balance",
    ("POST", "/api/users/{uid}/ban"): "ban",
    ("POST", "/api/users/{uid}/nickname"): "ban",
    ("POST", "/api/users/{uid}/gift-demo"): "owner",
    ("GET", "/api/games"): None,
    ("GET", "/api/insights"): None,
    ("GET", "/api/games/{chat}"): None,
    ("GET", "/api/games/{chat}/players"): "games",
    ("POST", "/api/games/{chat}/stop"): "games",
    ("GET", "/api/groups"): None,
    ("GET", "/api/groups/{chat}"): None,
    ("POST", "/api/groups/{chat}/settings"): "groups",
    ("POST", "/api/groups/{chat}/leave"): "groups",
    ("GET", "/api/payments"): "payments",
    ("GET", "/api/payments/{oid}"): "payments",
    ("POST", "/api/payments/{oid}"): "payments",
    ("GET", "/api/payments/{oid}/check"): "payments",
    ("POST", "/api/payments/{oid}/check"): "payments",
    ("GET", "/api/income"): "payments",
    ("GET", "/api/economy"): None,
    ("POST", "/api/economy"): "shop",
    ("GET", "/api/cards"): "owner",
    ("POST", "/api/cards"): "owner",
    ("GET", "/api/couple-lock"): "owner",
    ("POST", "/api/couple-lock"): "owner",
    ("GET", "/api/test-chats"): "owner",
    ("POST", "/api/test-chats"): "owner",
    ("GET", "/api/bad-words"): "owner",
    ("POST", "/api/bad-words"): "owner",
    ("GET", "/api/croc-words"): "owner",
    ("POST", "/api/croc-words"): "owner",
    ("GET", "/api/backup"): "owner",
    ("POST", "/api/backup"): "owner",
    ("GET", "/api/admins"): "owner",
    ("POST", "/api/admins"): "owner",
    ("DELETE", "/api/admins/{uid}"): "owner",
    ("GET", "/api/log"): None,
    ("GET", "/api/broadcast"): None,
    ("POST", "/api/broadcast"): "messages",
    ("POST", "/api/broadcast/{bid}/cancel"): "messages",
    ("POST", "/api/broadcast/{bid}/resume"): "messages",
    ("POST", "/api/broadcast/{bid}/recall"): "messages",
}
PUBLIC = {("GET", "/api/public"), ("POST", "/api/tg-auth"), ("POST", "/api/gift")}
ALLOW = {"manager": {"ban", "games", "groups", "balance", "messages", "payments", "shop"},
         "moderator": {"ban", "games"}, "cashier": {"payments"}, "viewer": set()}


class AnyBot(FakeBot):
    """Hamma usulga javob beradi (ruxsat berilgan amallar haqiqatan bajariladi)."""
    def __getattr__(self, name):
        async def f(*a, **k):
            return SimpleNamespace(message_id=1, photo=[])
        return f


def _routes():
    return {(r.method, r.resource.canonical) for r in panel.make_app().router.routes()
            if r.method != "HEAD" and r.resource.canonical.startswith("/api/")}


def test_every_endpoint_has_a_rule():
    assert _routes() == set(RULES) | PUBLIC


def test_permission_matrix():
    async def s(c):
        panel.BOT = AnyBot()
        for uid, name, role in ((MANAGER, "Menejer", "manager"), (CASHIER, "Kassir", "cashier")):
            await db.upsert_user(uid, name, None)
            await db.set_admin(uid, role, OWNER)
        for uid, role in ((OWNER, "owner"), (MANAGER, "manager"), (MOD, "moderator"), (CASHIER, "cashier"), (VIEWER, "viewer")):
            c.session.cookie_jar.clear()
            hdr = {"X-CSRF": await login(c, uid)}
            for (method, path), rule in RULES.items():
                if path == "/api/logout":  # cookie o'chadi: qolganlari 401 bo'lib qolardi
                    continue
                url = re.sub(r"\{(\w+)\}", lambda m: {"uid": str(USER), "chat": "-100555"}.get(m[1], "999999"), path)
                r = await c.request(method, url, headers=hdr, **({} if method == "GET" else {"json": {}}))
                open_ = rule is None or role == "owner" or rule in ALLOW[role]
                assert (r.status != 403) == open_ and r.status not in (401, 500), (role, method, path, r.status, await r.text())
    run(s)


def test_custom_permissions_override_the_role():
    async def s(c):
        async def add(**kw):
            r = await c.post("/api/admins", json={"who": str(OTHER), **kw}, headers=hdr)
            row = next((a for a in (await r.json()).get("items", []) if a["id"] == OTHER), None)
            return r.status, row
        hdr = {"X-CSRF": await login(c, OWNER)}
        status, row = await add(role="viewer", perms=["ban"])
        assert status == 200 and row["role"] == "viewer" and row["perms"] == ["ban"] and row["custom"]
        assert await db.panel_access(OTHER) == ("viewer", ["ban"])
        c.session.cookie_jar.clear()
        ohdr = {"X-CSRF": await login(c, OTHER)}
        assert (await (await c.get("/api/me")).json())["perms"] == ["ban"]
        assert (await c.post(f"/api/users/{USER}/ban", json={"banned": False}, headers=ohdr)).status == 200
        assert (await c.post("/api/economy", json={}, headers=ohdr)).status == 403
        c.session.cookie_jar.clear()
        hdr = {"X-CSRF": await login(c, OWNER)}
        status, row = await add(role="moderator", perms=["games", "ban"])  # roldagi standart bilan bir xil: saqlanmaydi
        assert status == 200 and not row["custom"] and await db.panel_access(OTHER) == ("moderator", None)
        status, row = await add(role="manager", perms=[])  # hamma kalit o'chirilgan menejer - bu ham sozlangan
        assert row["custom"] and row["perms"] == [] and await db.panel_access(OTHER) == ("manager", [])
        for bad in ({"role": "viewer", "perms": ["owner"]}, {"role": "viewer", "perms": ["bomba"]},
                    {"role": "viewer", "perms": "ban"}, {"role": "viewer", "perms": [1]}, {"role": "owner"}):
            assert (await add(**bad))[0] == 400, bad
        await db.remove_admin(OTHER)
        assert await db.panel_access(OTHER) is None and await db.panel_access(OWNER) == ("owner", None)
    run(s)


def test_only_the_owner_can_reward_himself():
    async def s(c):
        await db.upsert_user(MANAGER, "Menejer", None)
        await db.set_admin(MANAGER, "manager", OWNER)
        bodies = {"balance": {"currency": "dollars", "delta": 5}, "item": {"item": "shield", "delta": 1}, "pro": {"days": 1}}
        for uid, own in ((MANAGER, 403), (OWNER, 200)):
            c.session.cookie_jar.clear()
            hdr = {"X-CSRF": await login(c, uid)}
            for act, data in bodies.items():
                r = await c.post(f"/api/users/{uid}/{act}", json=data, headers=hdr)
                assert r.status == own, (uid, act, await r.text())
                assert (await c.post(f"/api/users/{USER}/{act}", json=data, headers=hdr)).status == 200, (uid, act)
        assert (await db.get_user(MANAGER)).dollars == 0
        await db.set_pro(USER, 0)
        await db.set_pro(OWNER, 0)
    run(s)
