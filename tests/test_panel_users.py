"""Panel: foydalanuvchi ustidagi amallar - vaqtinchalik ban, qarzdor balansi; botdagi admin buyruqlari jurnalda."""
from datetime import timedelta
from types import SimpleNamespace

from mafia_zone import config, db, handlers, panel
from tests.test_panel import MOD, OTHER, OWNER, USER, login, run


async def _set(uid: int, **values) -> None:
    async with db.Session.begin() as s:
        await s.execute(db.update(db.User).where(db.User.telegram_id == uid).values(**values))


async def _last_log() -> dict:
    return (await db.get_log(0))[0][0]


def test_temporary_ban_opens_by_itself():
    async def s(c):
        hdr, url = {"X-CSRF": await login(c, MOD)}, f"/api/users/{USER}/ban"
        for days in (-1, 3651, "x", 1.5):
            assert (await c.post(url, json={"banned": True, "days": days}, headers=hdr)).status == 400, days
        r = await c.post(url, json={"banned": True, "days": 1, "reason": "spam"}, headers=hdr)
        assert r.status == 200 and (await r.json())["ban_until"]
        u = await db.get_user(USER)
        assert u.banned and 86_000 < (db._aware(u.ban_until) - db.now()).total_seconds() <= 86_400
        ban = (await (await c.get(f"/api/users/{USER}")).json())["ban"]
        assert ban["until"] and ban["admin"] == "Moder" and "1 kunga" in ban["details"] and "spam" in ban["details"]
        await panel.tick(None)
        assert (await db.get_user(USER)).banned  # hali erta
        await _set(USER, ban_until=db.now() - timedelta(seconds=1))
        await panel.tick(None)
        u, e = await db.get_user(USER), await _last_log()
        assert not u.banned and u.ban_until is None
        assert (e["action"], e["target"], e["admin_id"], e["admin"]) == ("unban", str(USER), 0, "Bot")
        assert await db.unban_expired() == []  # bir marta
        assert (await (await c.get(f"/api/users/{USER}")).json())["ban"] is None
        # butunlay ban muddat bilan ochilmaydi; vaqtinchalikdan butunlayga o'tkazilsa eski muddat o'chadi
        await c.post(url, json={"banned": True, "days": 7}, headers=hdr)
        await c.post(url, json={"banned": True}, headers=hdr)
        u = await db.get_user(USER)
        assert u.banned and u.ban_until is None and await db.unban_expired() == []
        await c.post(url, json={"banned": False}, headers=hdr)
        assert not (await db.get_user(USER)).banned
    run(s)


def test_debtor_can_be_topped_up():
    async def s(c):
        hdr, url = {"X-CSRF": await login(c, OWNER)}, f"/api/users/{OTHER}/balance"
        await _set(OTHER, dollars=-369)
        r = await c.post(url, json={"currency": "dollars", "delta": 100, "notify": False}, headers=hdr)
        assert r.status == 200 and (await r.json())["value"] == -269
        r = await c.post(url, json={"currency": "dollars", "delta": -1, "notify": False}, headers=hdr)
        assert r.status == 400 and (await db.get_user(OTHER)).dollars == -269  # ayirish minusni oshirmaydi
        await _set(OTHER, dollars=0)
    run(s)


def test_strange_input_never_leaves_a_change_without_a_log():
    """Bazaga yozib bo'lmaydigan belgi (NUL, yarim surrogat) sababda kelsa, pul o'zgarib, jurnal yozuvi yiqilib qolardi."""
    async def s(c):
        hdr, me = {"X-CSRF": await login(c, OWNER)}, f"/api/users/{OTHER}"
        was, n = (await db.get_user(OTHER)).dollars, (await db.get_log(0))[1]
        for bad in ("\0x", "\ud800", ["\0"]):
            for url, d in ((f"{me}/balance", {"currency": "dollars", "delta": 5, "notify": False}), (f"{me}/ban", {"banned": False}),
                           (f"{me}/item", {"item": "shield", "delta": 1}), ("/api/bad-words", {"words": "salom"})):
                assert (await c.post(url, json={**d, "reason": bad}, headers=hdr)).status == 400, (url, bad)
        for url in ("/api/users?q=%00", "/api/groups?q=%00", "/api/search?q=a%00", "/api/log?target=%00"):
            assert (await c.get(url)).status == 400, url
        for url, d in ((f"{me}/item", {"item": [], "delta": 1}), ("/api/economy", {"shop_off": [[]]})):
            assert (await c.post(url, json=d, headers=hdr)).status == 400, url
        assert (await db.get_user(OTHER)).dollars == was and (await db.get_log(0))[1] == n
        r = await c.post(f"{me}/balance", json={"currency": "dollars", "delta": 5, "reason": "👨‍👩‍👧 \\u0041", "notify": False}, headers=hdr)
        assert r.status == 200 and (await _last_log())["details"] == "+5 dollars · 👨‍👩‍👧 \\u0041"
        await _set(OTHER, dollars=was)
    run(s)


def test_balance_stays_within_the_column():
    async def s(c):
        hdr, url = {"X-CSRF": await login(c, OWNER)}, f"/api/users/{OTHER}/balance"
        await _set(OTHER, dollars=2_000_000_000)
        r = await c.post(url, json={"currency": "dollars", "delta": 10 ** 9, "notify": False}, headers=hdr)
        assert r.status == 400 and "katta" in (await r.json())["error"] and (await db.get_user(OTHER)).dollars == 2_000_000_000
        await _set(OTHER, dollars=0)
    run(s)


def test_bot_admin_commands_are_logged():
    async def s(c):
        said = []

        async def answer(text, **kw):
            said.append(text)
        msg = SimpleNamespace(from_user=SimpleNamespace(id=OWNER, full_name="Ega", username="ega"), answer=answer,
                              chat=SimpleNamespace(id=OWNER, type="private", title=None), bot=panel.BOT, reply_to_message=None)
        cmd = lambda command, args: SimpleNamespace(command=command, args=args)
        await handlers.cmd_ban(msg, cmd("ban", str(USER)))
        e = await _last_log()
        assert (e["action"], e["target"], e["admin_id"]) == ("ban", str(USER), OWNER) and "bot" in e["details"]
        await handlers.cmd_ban(msg, cmd("unban", str(USER)))
        assert (await _last_log())["action"] == "unban" and not (await db.get_user(USER)).banned
        before = await db.get_user(USER)
        await handlers.cmd_give(msg, cmd("give", f"{USER} 50 2"))
        e, u = await _last_log(), await db.get_user(USER)
        assert (u.dollars, u.diamonds) == (before.dollars + 50, before.diamonds + 2)
        assert e["action"] == "balance" and e["target"] == str(USER) and "+50" in e["details"] and "+2" in e["details"]
        n = (await db.get_log(0))[1]
        for args in ("999 50", "abc"):  # bunday odam yo'q / noto'g'ri yozuv: hech narsa o'zgarmaydi va yozilmaydi
            await handlers.cmd_give(msg, cmd("give", args))
        await handlers.cmd_ban(msg, cmd("ban", "999"))
        assert said[-1] == said[-3] == "Topilmadi" and (await db.get_log(0))[1] == n
        old = config.ORDERS_CHAT
        msg.chat = SimpleNamespace(id=-100_444, type="supergroup", title="Cheklar")
        await handlers.cmd_orders_chat(msg)
        e = await _last_log()
        assert (e["action"], e["target"]) == ("orders_chat", "-100444")
        await db.save_settings({"orders_chat": old})
    run(s)
