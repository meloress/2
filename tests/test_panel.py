"""Web admin panel: kirish, sessiya, CSRF, rollar va har bir o'zgartiruvchi amal."""
import asyncio
import json
from types import SimpleNamespace

from aiohttp import FormData
from aiohttp.test_utils import TestClient, TestServer

from mafia_zone import broadcast, config, db, handlers, panel, runner

runner.GLOBAL_INTERVAL = 0
OWNER, MOD, VIEWER, USER, OTHER = 8_100_001, 8_100_002, 8_100_003, 8_100_004, 8_100_005


class FakeBot:
    id = 42

    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kw):
        self.sent.append((chat_id, text, kw.get("reply_markup")))
        return SimpleNamespace(message_id=1)

    async def send_photo(self, chat_id, photo, caption=None, **kw):
        self.sent.append((chat_id, caption, "photo"))
        return SimpleNamespace(message_id=1, photo=[SimpleNamespace(file_id="ph")])

    async def delete_message(self, chat_id, message_id):
        return True

    async def get_chat_member(self, chat_id, uid):
        return SimpleNamespace(status="administrator", can_delete_messages=True, can_restrict_members=True,
                               can_pin_messages=False)

    async def get_chat_member_count(self, chat_id):
        return 123

    async def get_chat_administrators(self, chat_id):
        return []

    async def leave_chat(self, chat_id):
        return True


def run(scenario):
    async def go():
        await db.init()
        config.ADMIN_IDS.add(OWNER)
        for uid, name, un in [(OWNER, "Ega", "ega"), (MOD, "Moder", "moder"), (VIEWER, "Kuzat", "kuzat"),
                              (USER, "Ali 100%_", "ali_uz"), (OTHER, "Vali", None)]:
            await db.upsert_user(uid, name, un)
        await db.set_admin(MOD, "moderator", OWNER)
        await db.set_admin(VIEWER, "viewer", OWNER)
        panel._roles_cache.clear()
        panel.BOT = FakeBot()
        async with TestClient(TestServer(panel.make_app())) as c:
            await scenario(c)
    asyncio.run(go())


async def until(ready) -> None:
    """Fondagi ish tugashini kutadi: vaqtni emas, holatni (band kompyuterda ham bir xil ishlaydi)."""
    for _ in range(2000):
        if ready():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("kutilgan holat bo'lmadi")


async def login(c: TestClient, uid: int) -> str:
    """Kirish havolasi orqali sessiya; CSRF tokenni qaytaradi."""
    tok = panel.make_token("login", uid, 60)
    r = await c.get(f"/auth?t={tok}", allow_redirects=False)
    assert r.status == 303 and r.headers["Location"] == "/"
    me = await (await c.get("/api/me")).json()
    return me["csrf"]


def test_security_headers_and_index():
    async def s(c):
        r = await c.get("/")
        body = await r.text()
        assert r.status == 200 and "__V__" not in body and "/static/app.js?v=" in body
        assert "script-src 'self'" in r.headers["Content-Security-Policy"]
        assert r.headers["X-Frame-Options"] == "DENY" and r.headers["Referrer-Policy"] == "no-referrer"
        assert (await c.get("/static/app.js")).status == 200
        assert (await c.get("/static/../panel.py")).status in (403, 404)
        assert (await c.get("/healthz")).status == 200
    run(s)


def test_login_flow_and_one_time_link():
    async def s(c):
        assert (await c.get("/api/me")).status == 401
        assert (await c.get("/api/public")).status == 200
        bad = await c.get("/auth?t=garbage", allow_redirects=False)
        assert bad.status == 303 and "err=link" in bad.headers["Location"]
        forged = panel.make_token("login", OWNER, 60)[:-4] + "0000"
        assert "err=link" in (await c.get(f"/auth?t={forged}", allow_redirects=False)).headers["Location"]
        expired = panel.make_token("login", OWNER, -1)
        assert "err=link" in (await c.get(f"/auth?t={expired}", allow_redirects=False)).headers["Location"]
        stranger = panel.make_token("login", USER, 60)  # admin emas
        assert "err=link" in (await c.get(f"/auth?t={stranger}", allow_redirects=False)).headers["Location"]
        session_as_login = panel.make_token("s", OWNER, 60)  # boshqa turdagi token kirish uchun ishlamaydi
        assert "err=link" in (await c.get(f"/auth?t={session_as_login}", allow_redirects=False)).headers["Location"]

        tok = panel.make_token("login", OWNER, 60)
        r = await c.get(f"/auth?t={tok}", allow_redirects=False)
        assert r.status == 303 and r.headers["Location"] == "/"
        cookie = r.cookies[panel.COOKIE]
        assert cookie["httponly"] and cookie["samesite"] == "Lax"
        me = await (await c.get("/api/me")).json()
        assert me["role"] == "owner" and me["csrf"] and "don" in me["roles"]
        c.session.cookie_jar.clear()
        again = await c.get(f"/auth?t={tok}", allow_redirects=False)  # bir martalik
        assert "err=link" in again.headers["Location"]
    run(s)


def test_csrf_origin_and_roles():
    async def s(c):
        csrf = await login(c, VIEWER)
        url = f"/api/users/{USER}/ban"
        assert (await c.post(url, json={"banned": True})).status == 403  # CSRF yo'q
        assert (await c.post(url, json={"banned": True}, headers={"X-CSRF": "x"})).status == 403
        r = await c.post(url, json={"banned": True}, headers={"X-CSRF": csrf})
        assert r.status == 403 and "huquq" in (await r.json())["error"]  # kuzatuvchi ban qila olmaydi
        assert (await c.get("/api/admins")).status == 403
        c.session.cookie_jar.clear()

        csrf = await login(c, MOD)
        evil = await c.post(url, json={"banned": True}, headers={"X-CSRF": csrf, "Origin": "https://evil.example"})
        assert evil.status == 403
        assert (await c.post(url, json={"banned": True}, headers={"X-CSRF": csrf})).status == 200
        assert (await db.get_user(USER)).banned
        r = await c.post(f"/api/users/{OWNER}/ban", json={"banned": True}, headers={"X-CSRF": csrf})
        assert r.status == 400  # adminni ban qilib bo'lmaydi
        r = await c.post(f"/api/users/{USER}/balance", json={"currency": "dollars", "delta": 5}, headers={"X-CSRF": csrf})
        assert r.status == 403  # moderator pul bera olmaydi
        assert (await c.post(url, json={"banned": False}, headers={"X-CSRF": csrf})).status == 200

        await db.remove_admin(MOD)  # adminlikdan olindi: kesh tozalangach kira olmaydi
        panel._roles_cache.clear()
        assert (await c.get("/api/me")).status == 401
        await db.set_admin(MOD, "moderator", OWNER)
    run(s)


def test_balance_items_and_audit_log():
    async def s(c):
        csrf = await login(c, OWNER)
        hdr = {"X-CSRF": csrf}
        before = (await db.get_user(USER)).dollars
        r = await c.post(f"/api/users/{USER}/balance", json={"currency": "dollars", "delta": 500, "reason": "konkurs"},
                         headers=hdr)
        assert r.status == 200 and (await r.json())["value"] == before + 500
        assert any(chat == USER and "+500" in t for chat, t, _ in panel.BOT.sent)  # foydalanuvchiga xabar
        too_much = await c.post(f"/api/users/{USER}/balance", json={"currency": "dollars", "delta": -(before + 501)},
                                headers=hdr)
        assert too_much.status == 400 and (await db.get_user(USER)).dollars == before + 500  # manfiyga tushmaydi
        for bad in [{"currency": "dollars", "delta": 0}, {"currency": "btc", "delta": 1},
                    {"currency": "dollars", "delta": "abc"}, {"currency": "dollars", "delta": 10 ** 12},
                    {"currency": "dollars", "delta": True}]:
            assert (await c.post(f"/api/users/{USER}/balance", json=bad, headers=hdr)).status == 400, bad
        assert (await c.post(f"/api/users/{USER}/balance", data="not json", headers=hdr)).status == 400
        assert (await c.post("/api/users/999/balance", json={"currency": "dollars", "delta": 1},
                             headers=hdr)).status == 404

        r = await c.post(f"/api/users/{USER}/item", json={"item": "shield", "delta": 2}, headers=hdr)
        assert (await r.json())["qty"] == 2
        logged = (await db.get_log(0, action="item"))[1]
        for bad in ({"item": "shield", "delta": -5}, {"item": "mask", "delta": -1}):  # yetmaydi: o'zgarmaydi, «o'zgartirdi» deb yozilmaydi ham
            r = await c.post(f"/api/users/{USER}/item", json=bad, headers=hdr)
            assert r.status == 400 and "yetmaydi" in (await r.json())["error"], bad
        assert (await db.get_log(0, action="item"))[1] == logged
        assert (await c.post(f"/api/users/{USER}/item", json={"item": "bomb", "delta": 1}, headers=hdr)).status == 400

        detail = await (await c.get(f"/api/users/{USER}")).json()
        assert detail["dollars"] == before + 500 and {"code": "shield", "name": detail["items"][0]["name"],
                                                       "qty": 2, "enabled": True} in detail["items"]
        log = await (await c.get("/api/log")).json()
        actions = [e["action"] for e in log["items"]]
        assert "balance" in actions and "item" in actions and "login" in actions
        assert any("konkurs" in e["details"] for e in log["items"])
    run(s)


def test_users_search_is_safe():
    async def s(c):
        await login(c, VIEWER)
        for q in ["%", "_", "100%_", "ali", "@ali_uz", str(USER), "'; drop table users; --", "9" * 40, "²", "--5"]:  # ² - isdigit() da raqam, int() da xato
            for url in ("/api/users", "/api/groups", "/api/search"):
                assert (await c.get(url, params={"q": q})).status == 200, (url, q)
        found = await (await c.get("/api/users", params={"q": "100%_"})).json()
        assert [u["id"] for u in found["items"]] == [USER]  # % va _ oddiy belgi sifatida
        pct = await (await c.get("/api/users", params={"q": "%"})).json()
        assert [u["id"] for u in pct["items"]] == [USER]  # faqat ismida % borlar, hamma emas
        by_id = await (await c.get("/api/users", params={"q": str(USER)})).json()
        assert by_id["items"][0]["id"] == USER
        for f in ["all", "active", "banned", "rich", "games", "nonsense"]:
            assert (await c.get("/api/users", params={"filter": f, "page": "-3"})).status == 200
        assert (await c.get("/api/users/abc")).status == 404
    run(s)


def test_economy_settings_apply_and_persist():
    async def s(c):
        csrf = await login(c, OWNER)
        hdr = {"X-CSRF": csrf}
        old_win, old_price = config.REWARD_WIN, config.SHOP["shield"]
        r = await c.post("/api/economy", json={"reward_win": 55, "shop": {"shield": 130}, "shop_off": ["doc"]},
                         headers=hdr)
        assert r.status == 200
        assert config.REWARD_WIN == 55 and config.SHOP["shield"] == 130 and config.SHOP_OFF == {"doc"}
        assert not await db.buy(USER, "doc")  # sotuvdan olingan
        for bad in [{"reward_win": -1}, {"diamond_rate": 0}, {"shop": {"bomb": 1}}, {"shop": {"shield": 0}},
                    {"shop_off": ["bomb"]}, {}]:
            assert (await c.post("/api/economy", json=bad, headers=hdr)).status == 400, bad
        config.REWARD_WIN, config.SHOP["shield"] = 1, 1  # "qayta ishga tushish": bazadan yuklanadi
        config.SHOP_OFF.clear()
        await db.load_settings()
        assert config.REWARD_WIN == 55 and config.SHOP["shield"] == 130 and config.SHOP_OFF == {"doc"}
        await c.post("/api/economy", json={"reward_win": old_win, "shop": {"shield": old_price}, "shop_off": []},
                     headers=hdr)
        assert config.REWARD_WIN == old_win and not config.SHOP_OFF
        # 💎 olmosli buyumlar va rol tanlash narxlari
        old_mask, old_don = config.SHOP_GEMS["mask"], config.ROLE_PICKS["don"]
        r = await c.post("/api/economy", json={"shop_gems": {"mask": 5}, "role_picks": {"don": 7}}, headers=hdr)
        assert r.status == 200 and config.SHOP_GEMS["mask"] == 5 and config.ROLE_PICKS["don"] == 7
        assert (await r.json())["values"]["role_picks"]["don"] == 7 and db.gem_price("r_don") == 7
        for bad in [{"shop_gems": {"mask": 0}}, {"shop_gems": {"shield": 3}}, {"role_picks": {"tinch": 1}},
                    {"role_picks": {"don": 1001}}]:
            assert (await c.post("/api/economy", json=bad, headers=hdr)).status == 400, bad
        config.SHOP_GEMS["mask"] = 1
        await db.load_settings()
        assert config.SHOP_GEMS["mask"] == 5  # bazadan qayta yuklanadi
        await c.post("/api/economy", json={"shop_gems": {"mask": old_mask}, "role_picks": {"don": old_don}}, headers=hdr)
        assert config.SHOP_GEMS["mask"] == old_mask and config.ROLE_PICKS["don"] == old_don
    run(s)


def test_admins_management():
    async def s(c):
        csrf = await login(c, OWNER)
        hdr = {"X-CSRF": csrf}
        r = await c.post("/api/admins", json={"who": "@nobody_here", "role": "moderator"}, headers=hdr)
        assert r.status == 400
        assert (await c.post("/api/admins", json={"who": str(OTHER), "role": "god"}, headers=hdr)).status == 400
        assert (await c.post("/api/admins", json={"who": "²", "role": "viewer"}, headers=hdr)).status == 400
        assert (await c.post("/api/admins", json={"who": str(OWNER), "role": "viewer"}, headers=hdr)).status == 400
        r = await c.post("/api/admins", json={"who": str(OTHER), "role": "viewer"}, headers=hdr)
        items = (await r.json())["items"]
        assert {"id": OTHER, "role": "viewer"}.items() <= next(a for a in items if a["id"] == OTHER).items()
        assert next(a for a in items if a["id"] == OWNER)["role"] == "owner"
        assert (await c.delete(f"/api/admins/{OWNER}", headers=hdr)).status == 400
        assert (await c.delete(f"/api/admins/{OTHER}", headers=hdr)).status == 200
        assert await db.panel_role(OTHER) is None
    run(s)


def test_broadcast_validation_and_test_send():
    async def s(c):
        csrf = await login(c, OWNER)
        hdr = {"X-CSRF": csrf}

        def form(**kw):
            f = FormData()
            for k, v in {"audience": "users", "text": "Salom", "buttons": "[]", "test": "1", **kw}.items():
                f.add_field(k, v)
            return f
        cases = [
            (dict(audience="all"), "Kimga"),
            (dict(text=""), "Matn yozing"),
            (dict(text="<b>ochiq"), "yopilmagan"),
            (dict(text='<a href="javascript:alert(1)">x</a>'), "Havola"),
            (dict(text="x" * 5000), "4096"),
            (dict(buttons="{bad"), "Tugmalar"),
            (dict(buttons=json.dumps([{"text": "a", "url": "ftp://x"}])), "havolasi"),
            (dict(buttons=json.dumps([{"text": "", "url": "https://t.me/x"}])), "Tugma matni"),
            (dict(buttons=json.dumps([{"text": "a", "url": "https://t.me/x"}] * 7)), "6 ta"),
        ]
        for kw, msg in cases:
            r = await c.post("/api/broadcast", data=form(**kw), headers=hdr)
            assert r.status == 400 and msg in (await r.json())["error"], (kw, await r.text())
        r = await c.post("/api/broadcast", data=form(text="<img src=x onerror=alert(1)>"), headers=hdr)
        assert r.status == 200 and panel.BOT.sent[-1][1].startswith("&lt;img")  # teg emas, oddiy matn bo'lib ketadi
        ok_form = form(text="Tom & Jerry <3 <b>qalin</b>",
                       buttons=json.dumps([{"text": "Kanal", "url": "https://t.me/kanal"}]))
        r = await c.post("/api/broadcast", data=ok_form, headers=hdr)
        assert r.status == 200 and (await r.json())["test"]
        chat, text, kb = panel.BOT.sent[-1]
        assert chat == OWNER and text == "Tom &amp; Jerry &lt;3 <b>qalin</b>" and kb.inline_keyboard[0][0].url

        photo = form(text="rasm")
        photo.add_field("photo", b"\x89PNG fake", filename="a.png", content_type="image/png")
        assert (await c.post("/api/broadcast", data=photo, headers=hdr)).status == 200
        assert panel.BOT.sent[-1][2] == "photo"
        bad_type = form()
        bad_type.add_field("photo", b"MZ", filename="a.exe", content_type="application/octet-stream")
        assert (await c.post("/api/broadcast", data=bad_type, headers=hdr)).status == 400

        n = len(panel.BOT.sent)
        r = await c.post("/api/broadcast", data=form(test="0", audience="users"), headers=hdr)
        bid = (await r.json())["id"]
        for _ in range(100):
            await asyncio.sleep(0.02)
            if broadcast.RUNNING["id"] is None:
                break
        info = await (await c.get("/api/broadcast")).json()
        row = next(b for b in info["items"] if b["id"] == bid)
        assert row["status"] == "done" and row["sent"] == row["total"] == len(panel.BOT.sent) - n
        csrf_v = None
        c.session.cookie_jar.clear()
        csrf_v = await login(c, MOD)
        assert (await c.post("/api/broadcast", data=form(), headers={"X-CSRF": csrf_v})).status == 403
    run(s)


def test_dashboard_games_groups():
    async def s(c):
        csrf = await login(c, OWNER)
        await db.group_settings(-100777, "Test guruh")
        d = await (await c.get("/api/dashboard", params={"period": "7"})).json()
        assert len(d["chart"]) == 14 and d["users"] >= 5 and set(d["teams"]) == {"town", "mafia", "neutral", "mode", "draw"}
        assert (await c.get("/api/dashboard", params={"period": "bogus"})).status == 200
        assert (await (await c.get("/api/games")).json())["items"] == []
        assert (await c.post("/api/games/-1/stop", json={}, headers={"X-CSRF": csrf})).status == 404
        g = await (await c.get("/api/groups", params={"q": "test"})).json()
        row = next(x for x in g["items"] if x["chat_id"] == -100777)
        assert row["members"] == 123 and row["rights"] == "partial"  # pin huquqi yo'q
        r = await c.post("/api/groups/-100777/settings", json={"night": 45, "afk": False},
                         headers={"X-CSRF": csrf})
        assert r.status == 200 and (await db.group_settings(-100777))["night"] == 45
        assert (await c.post("/api/groups/-100777/settings", json={"night": 5},
                             headers={"X-CSRF": csrf})).status == 400
        assert (await c.post("/api/groups/-100777/settings", json={"afk": "yes"},
                             headers={"X-CSRF": csrf})).status == 400
        assert (await c.post("/api/groups/-5/settings", json={}, headers={"X-CSRF": csrf})).status == 404
        assert (await c.post("/api/groups/-100777/leave", json={}, headers={"X-CSRF": csrf})).status == 200
        assert (await c.get("/api/nope")).status == 404
    run(s)


def test_group_page_and_rights_filter():
    async def s(c):
        await login(c, VIEWER)
        chat, full, gone = -100881, -100882, -100883
        for g in (chat, full, gone):
            await db.group_settings(g, f"Sahifa {g}")
        for i, (win, status) in enumerate([("town", "finished"), ("town", "finished"), ("qotil", "finished"), (None, "aborted"), ("oq", "finished")]):
            gid = await db.create_game(chat, {})
            await db.finish_game(gid, chat, status, win, [(USER, "don", "mafia", True, i == 2), (OTHER, "tinch", "town", True, True),
                                                          (runner.FAKE_BASE + 1, "tinch", "town", True, True)])
        await db.change_balance(USER, "diamonds", 9)
        await db.donate(USER, chat, 4)
        await db.donate(USER, chat, 5)

        async def member(chat_id, uid):
            if chat_id == gone:
                return SimpleNamespace(status="kicked")
            return SimpleNamespace(status="administrator", can_delete_messages=True, can_restrict_members=True,
                                   can_pin_messages=chat_id != chat, can_invite_users=False)

        async def admins(chat_id):
            return [SimpleNamespace(status="creator", user=SimpleNamespace(id=USER, full_name="Ali", username=None))]
        panel.BOT.get_chat_member, panel.BOT.get_chat_administrators = member, admins
        g = await (await c.get(f"/api/groups/{chat}")).json()
        assert (g["total"], g["week"], g["players"], g["gems"]) == (4, 4, 2, 9)
        assert g["teams"] == {"town": 2, "mafia": 0, "neutral": 1, "mode": 1, "draw": 0}
        players = (await (await c.get(f"/api/groups/{chat}/players")).json())["items"]
        assert [(p["id"], p["wins"], p["games"]) for p in players] == [(OTHER, 4, 4), (USER, 1, 4)]
        assert [(p["id"], p["gems"]) for p in g["donors"]] == [(USER, 9)]
        recent = (await (await c.get(f"/api/groups/{chat}/games")).json())["items"]
        assert [r["team"] for r in recent] == ["mode", "neutral", "town", "town"] and recent[0]["players"] == 3
        assert g["owner"]["id"] == USER and g["owner"]["known"] and g["rights"] == "partial" and g["place"]
        assert (await c.get("/api/groups/-100999")).status == 404
        assert (await c.get("/api/groups/abc")).status == 404
        ids = lambda d: {x["chat_id"] for x in d["items"]} & {chat, full, gone}
        for rights, want in (("bad", {chat}), ("none", {gone}), ("", {chat, full, gone}), ("x", {chat, full, gone})):
            d = await (await c.get("/api/groups", params={"q": "Sahifa", "rights": rights})).json()
            assert ids(d) == want and d["total"] == len(want)
    run(s)


def test_last_seen_and_migration():
    async def s(c):
        u = await db.get_user(USER)
        assert u.last_seen is not None  # upsert_user yozadi
    run(s)


def test_pro_grant_remove_and_nickname():
    from mafia_zone import pro

    async def s(c):
        csrf = await login(c, MOD)
        hdr = {"X-CSRF": csrf}
        assert (await c.post(f"/api/users/{USER}/pro", json={"days": 7}, headers=hdr)).status == 403  # faqat owner
        csrf = await login(c, OWNER)
        hdr = {"X-CSRF": csrf}
        r = await c.post(f"/api/users/{USER}/pro", json={"days": 7, "notify": True}, headers=hdr)
        assert r.status == 200 and (await r.json())["pro_until"] and pro.is_pro(USER)
        assert any(chat == USER and "Pro 3" in t for chat, t, _ in panel.BOT.sent) and pro.tier(USER) == 3
        r = await c.post(f"/api/users/{USER}/pro", json={"days": 7, "tier": 2}, headers=hdr)
        assert r.status == 200 and pro.tier(USER) == 2
        for bad in ({"days": -1}, {"days": "x"}, {"days": 99999}):
            assert (await c.post(f"/api/users/{USER}/pro", json=bad, headers=hdr)).status == 400, bad
        await db.set_nickname(USER, "Shoh")
        detail = await (await c.get(f"/api/users/{USER}")).json()
        assert detail["pro_until"] and detail["nickname"] == "Shoh"
        assert (await c.post(f"/api/users/{USER}/nickname", json={}, headers=hdr)).status == 200
        assert (await db.get_user(USER)).nickname is None
        r = await c.post(f"/api/users/{USER}/pro", json={"days": 0}, headers=hdr)
        assert r.status == 200 and (await r.json())["pro_until"] is None and not pro.is_pro(USER)
        actions = [e["action"] for e in (await (await c.get("/api/log")).json())["items"]]
        assert "pro" in actions and "nickname" in actions
    run(s)


def test_panel_couple_lock_set_and_clear():
    """💍 Para qulfi panelda: faqat bosh admin; para bo'lmasa ham majburan para qiladi (eski paralar uziladi)."""
    async def s(c):
        csrf = await login(c, OWNER)
        hdr = {"X-CSRF": csrf}
        a, b, x, y = 7_881_001, 7_881_002, 7_881_003, 7_881_004
        for u in (a, b, x, y):
            await db.upsert_user(u, f"u{u}", None)
            await db.break_couple(u)
        assert await db.make_couple(a, b) and await db.make_couple(x, y)
        assert (await c.post("/api/couple-lock", json={"a": a, "b": a}, headers=hdr)).status == 400
        assert (await c.post("/api/couple-lock", json={"a": a, "b": 7_881_999}, headers=hdr)).status == 400  # botda yo'q
        r = await c.post("/api/couple-lock", json={"a": str(a), "b": x}, headers=hdr)  # a-b va x-y paralar edi
        assert r.status == 200 and {u["id"] for u in (await r.json())["lock"]} == {a, x}
        assert await db.couple_lock() == {a, x}
        assert await db.partner(a) == x and await db.partner(x) == a
        assert await db.partner(b) is None and await db.partner(y) is None
        r = await c.post("/api/couple-lock", json={"clear": True}, headers=hdr)
        assert r.status == 200 and (await r.json())["lock"] == [] and await db.couple_lock() == set()
        assert any(x["action"] == "couple_lock" for x in (await (await c.get("/api/log")).json())["items"])
        mcsrf = await login(c, MOD)
        assert (await c.get("/api/couple-lock")).status == 403
        assert (await c.post("/api/couple-lock", json={"clear": True}, headers={"X-CSRF": mcsrf})).status == 403
    run(s)


def test_panel_bad_words():
    """🤬 Qo'shimcha so'kinish so'zlari: faqat bosh admin, tozalab saqlanadi, darhol ishlaydi va qayta yuklanadi."""
    from mafia_zone import moderation

    async def s(c):
        hdr = {"X-CSRF": await login(c, OWNER)}
        old = list(config.BAD_WORDS)
        try:
            r = await c.post("/api/bad-words", json={"words": " Zormaxsus ,\nyangiso'z\n\nzormaxsus"}, headers=hdr)
            assert r.status == 200 and (await r.json())["words"] == ["yangiso'z", "zormaxsus"]
            assert moderation.is_swear("ZORMAXSUSlar", moderation.extra_words())
            for bad in [{"words": "ab"}, {"words": 5}, {"words": "x" * 41}]:
                assert (await c.post("/api/bad-words", json=bad, headers=hdr)).status == 400, bad
            config.BAD_WORDS.clear()
            await db.load_settings()
            assert config.BAD_WORDS == ["yangiso'z", "zormaxsus"]
            mcsrf = await login(c, MOD)
            assert (await c.get("/api/bad-words")).status == 403
            assert (await c.post("/api/bad-words", json={"words": ""}, headers={"X-CSRF": mcsrf})).status == 403
        finally:
            await db.save_settings({"bad_words": old})
    run(s)


def test_panel_test_chats():
    """🧪 Sinov guruhlari: faqat bosh admin; odamlar o'ynagan guruh ham qo'shiladi (egasining sinov guruhi); qayta yuklanadi."""
    async def s(c):
        hdr = {"X-CSRF": await login(c, OWNER)}
        old = sorted(config.TEST_CHATS)
        played = -100_777_001
        gid = await db.create_game(played, {})  # bu guruhda boshqa odam o'ynagan
        await db.finish_game(gid, played, "finished", "town", [(OWNER + 500, "tinch", "town", True, True)])
        try:
            r = await c.post("/api/test-chats", json={"chats": "-100777000, -100777000\n-100777002"}, headers=hdr)
            assert r.status == 200 and (await r.json())["chats"] == [-100777002, -100777000]
            for bad in [{"chats": "123"}, {"chats": "abc"}, {"chats": "-²"}, {"chats": 5}, {"chats": "\n".join(str(-i) for i in range(1, 7))}]:
                assert (await c.post("/api/test-chats", json=bad, headers=hdr)).status == 400, bad
            r = await c.post("/api/test-chats", json={"chats": f"-100777000\n{played}"}, headers=hdr)
            assert r.status == 200 and (await r.json())["chats"] == [played, -100777000]  # do'stlar o'ynagan sinov guruhi
            config.TEST_CHATS.clear()
            await db.load_settings()
            assert config.TEST_CHATS == {played, -100777000}
            mcsrf = await login(c, MOD)
            assert (await c.get("/api/test-chats")).status == 403
            assert (await c.post("/api/test-chats", json={"chats": ""}, headers={"X-CSRF": mcsrf})).status == 403
        finally:
            await db.save_settings({"test_chats": old})
    run(s)


def _init_data(uid: int, age: int = 0, token: str | None = None) -> str:
    """Telegram mini app initData (o'zimiz imzolaymiz, bot tokeni bilan)."""
    import hashlib, hmac, time
    from urllib.parse import urlencode
    data = {"auth_date": str(int(time.time()) - age), "query_id": "AAE",
            "user": json.dumps({"id": uid, "first_name": "Ega"}, separators=(",", ":"))}
    check = chr(10).join(f"{k}={v}" for k, v in sorted(data.items()))
    key = hmac.new(b"WebAppData", (token or config.BOT_TOKEN).encode(), hashlib.sha256).digest()
    data["hash"] = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(data)


def test_mini_app_login_and_menu_button():
    async def s(c):
        bad = [_init_data(OWNER, token="boshqa:token"), _init_data(OWNER, age=panel.TG_AUTH_TTL + 60),
               _init_data(USER), _init_data(OWNER).replace("Ega", "Egb"), "hash=0", ""]
        for init in bad:  # soxta imzo, eskirgan, admin emas, o'zgartirilgan, bo'sh
            r = await c.post("/api/tg-auth", json={"init": init})
            assert r.status == 403 and panel.COOKIE not in r.cookies
        r = await c.post("/api/tg-auth", json={"init": _init_data(MOD)})
        assert r.status == 200 and r.cookies[panel.COOKIE]["httponly"]
        me = await (await c.get("/api/me")).json()
        assert me["id"] == MOD and me["role"] == "moderator"
        # menyu tugmasi: admin qo'shilsa - panel, o'chirilsa - oddiy menyu
        calls = []

        async def set_chat_menu_button(chat_id, menu_button):
            calls.append((chat_id, menu_button.type))
            return True
        panel.BOT.set_chat_menu_button = set_chat_menu_button
        old, config.PANEL_URL = config.PANEL_URL, "https://panel.example"
        try:
            await panel.set_menu(panel.BOT, OTHER, True)
            await panel.set_menu(panel.BOT, OTHER, False)
            assert calls == [(OTHER, "web_app"), (OTHER, "default")]
            config.PANEL_URL = "http://localhost:8080"  # https emas - tugma qo'yilmaydi
            await panel.set_menu(panel.BOT, OTHER, True)
            assert len(calls) == 2
        finally:
            config.PANEL_URL = old
    run(s)


def test_gift_demo_to_a_chosen_user(monkeypatch):
    """Paneldan sinov qutisi: xabar boradi, faqat o'sha odam ochadi, hisobiga va bazaga hech narsa tushmaydi."""
    from urllib.parse import parse_qs, urlparse

    from tests.test_gift import _init

    async def s(c):
        csrf = await login(c, OWNER)
        hdr, url = {"X-CSRF": csrf}, f"/api/users/{USER}/gift-demo"
        monkeypatch.setattr(config, "PANEL_URL", "http://x")
        assert (await c.post(url, json={}, headers=hdr)).status == 400  # mini ilovasiz haqiqiy quti tugmasi ketmasin
        assert not panel.BOT.sent
        monkeypatch.setattr(config, "PANEL_URL", "https://p.example")
        assert (await c.post("/api/users/999/gift-demo", json={}, headers=hdr)).status == 404
        assert (await c.post(url, json={}, headers=hdr)).status == 200
        (chat, _, kb), = panel.BOT.sent
        demo = parse_qs(urlparse(kb.inline_keyboard[0][0].web_app.url).query)["demo"][0]
        assert chat == USER
        before, inv = await db.get_user(USER), len(await db.inventory(USER))
        told = []

        async def opened(bot, uid, prize, **kw):
            told.append((uid, prize, kw))
        monkeypatch.setattr(handlers, "gift_opened", opened)

        async def gift(uid, **kw):
            return await c.post("/api/gift", json={"init": _init(uid), **kw})
        j = await (await gift(USER, demo=demo)).json()
        assert j["status"] == "ready" and "games" in j["year"]
        js = [await (await gift(USER, demo=demo, open=True)).json() for _ in range(3)]
        assert [j["status"] for j in js] == ["ok", "taken", "taken"] and js[2]["parts"]  # haqiqiydek bir marta
        assert told == [(USER, js[0]["prize"], {"demo": True})]
        assert (await gift(OTHER, demo=demo, open=True)).status == 403  # birovning havolasi
        for bad in ("1", demo[:-2] + "00", panel.make_token("login", USER, 60), panel.make_token("giftdemo", USER, -1)):
            assert (await gift(USER, demo=bad, open=True)).status == 403, bad
        u = await db.get_user(USER)
        assert (u.dollars, u.diamonds, len(await db.inventory(USER))) == (before.dollars, before.diamonds, inv)
        async with db.Session() as ss:
            assert await ss.get(db.Gift, USER) is None
        assert len(panel.BOT.sent) == 1

        async def gone(*a, **kw):
            return None
        monkeypatch.setattr(runner, "send", gone)
        assert (await c.post(url, json={}, headers=hdr)).status == 400  # bloklagan
        monkeypatch.undo()
        c.session.cookie_jar.clear()
        assert (await c.post(url, json={}, headers={"X-CSRF": await login(c, MOD)})).status == 403
    run(s)


def test_panel_croc_words():
    """🐊 Krokodil so'zlari: faqat bosh admin; butun ro'yxat almashadi, noto'g'ri so'z rad, o'yinda darhol."""
    from mafia_zone import crocodile

    async def s(c):
        await crocodile.load_words()
        old = list(crocodile.WORDS)
        hdr = {"X-CSRF": await login(c, OWNER)}
        try:
            r = await c.get("/api/croc-words")
            assert r.status == 200 and (await r.json())["words"] == old and len(old) >= 1000
            r = await c.post("/api/croc-words", json={"words": "Olma\nnok, oʻrik\n\nolma\nmuz qaymoq"}, headers=hdr)
            d = await r.json()
            assert r.status == 200 and d["words"] == ["muz qaymoq", "nok", "o'rik", "olma"] and d["removed"] >= 1000
            assert crocodile.WORDS == ["muz qaymoq", "nok", "o'rik", "olma"]
            for bad in [{"words": "olma\n123"}, {"words": "nok\nолма"}, {"words": ""}, {"words": 5},
                        {"words": "a" * 41}, {"words": "nok\nsuka"}]:
                assert (await c.post("/api/croc-words", json=bad, headers=hdr)).status == 400, bad
            assert crocodile.WORDS == ["muz qaymoq", "nok", "o'rik", "olma"]
            await crocodile.load_words()  # qayta ishga tushish: fayldan o'chirilganlar qaytmaydi, yangisi qoladi
            assert crocodile.WORDS == ["muz qaymoq", "nok", "o'rik", "olma"]
            mcsrf = await login(c, MOD)
            assert (await c.get("/api/croc-words")).status == 403
            assert (await c.post("/api/croc-words", json={"words": "nok"}, headers={"X-CSRF": mcsrf})).status == 403
        finally:
            hdr = {"X-CSRF": await login(c, OWNER)}
            assert (await c.post("/api/croc-words", json={"words": "\n".join(old)}, headers=hdr)).status == 200
            assert crocodile.WORDS == sorted(old)
    run(s)
