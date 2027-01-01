"""Panel: bosh sahifa (e'tibor kerak, raqamlar), o'yin tahlili, jonli stollar (Sirli so'z ham), guruhning hamma sozlamasi, zaxira."""
import asyncio
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, update

from mafia_zone import backup, broadcast, config, crocodile, db, moderation, panel, runner, texts
from mafia_zone.engine.game import Game
from tests.test_access import AnyBot
from tests.test_panel import MOD, OTHER, OWNER, USER, VIEWER, FakeBot, login, run, until

CHAT = -100_700_1


@pytest.fixture(autouse=True)
def clean():
    yield
    for r in list(runner.RUNNERS.values()):
        r.close()
    for r in crocodile.ROUNDS.values():
        if r.task:
            r.task.cancel()
    crocodile.ROUNDS.clear()
    crocodile.CROC.clear()


async def game(chat, winner, players, at=None):
    """players: [(uid, rol, jamoa, yutdimi)]"""
    gid = await db.create_game(chat, {"players": []})
    await db.finish_game(gid, chat, "finished", winner, [(u, r, t, w, w) for u, r, t, w in players])
    if at:
        async with db.Session.begin() as s:
            at = at.astimezone(timezone.utc)  # SQLite vaqt mintaqasini saqlamaydi
            await s.execute(update(db.GameRow).where(db.GameRow.id == gid).values(started_at=at, finished_at=at + timedelta(minutes=10)))
    return gid


def test_insights():
    async def s(c):
        async with db.Session.begin() as ss:
            for t in (db.GameRow, db.GamePlayer):
                await ss.execute(delete(t))
        await login(c, VIEWER)
        noon = datetime.now(panel.TZ).replace(hour=12, minute=30)
        day = lambda n, hour=12: (noon - timedelta(days=n)).replace(hour=hour)
        town = [(OWNER, "don", "mafia", False), (USER, "komissar", "town", True), (OTHER, "tinch", "town", True)]
        mafia = [(OWNER, "don", "mafia", True), (USER, "komissar", "town", False), (OTHER, "tinch", "town", False)]
        await game(CHAT, "town", town, day(1, 23))
        await game(CHAT, "mafia", mafia, day(2))
        await game(CHAT, "mafia", mafia, day(20))
        await game(CHAT, "couple", town, day(1))  # tomonlar boshqa: rol foiziga kirmaydi
        await game(CHAT, "oq", town, day(1))
        await game(CHAT, "couple", town, day(5, 1))  # tungi 01:30: UTC bo'yicha bir kun oldin
        await game(CHAT, "town", [*town, (runner.FAKE_BASE + 1, "doktor", "town", True)], day(1))  # /testgame
        d = await (await c.get("/api/insights", params={"period": "7"})).json()
        roles = {r["code"]: r for r in d["roles"]}
        assert (roles["don"]["games"], roles["don"]["wins"], roles["don"]["pct"]) == (2, 1, 50) and "doktor" not in roles
        assert len(d["hours"]) == 24 and d["hours"][23] == d["hours"][1] == 1 and d["hours"][12] == 3  # Toshkent vaqti; para va Oq-Qora ham o'yin
        month = await (await c.get("/api/insights", params={"period": "30"})).json()
        assert {r["code"]: (r["games"], r["pct"]) for r in month["roles"]}["don"] == (3, 67)
        assert (await (await c.get("/api/insights", params={"period": "x"})).json())["period"] == "30"
        act = {x["date"]: x["n"] for x in month["active"]}
        assert len(month["active"]) == 30 and act[day(1).strftime("%d.%m")] == 3 and act[day(3).strftime("%d.%m")] == 0
        assert act[day(5).strftime("%d.%m")] == 3 and act[day(6).strftime("%d.%m")] == 0  # Toshkent kuni
    run(s)


def test_dashboard_numbers():
    async def s(c):
        await login(c, VIEWER)
        old = await (await c.get("/api/dashboard")).json()
        now = datetime.now(panel.TZ)
        for at in (now, now - timedelta(days=3), now - timedelta(days=9)):
            await game(CHAT, "town", [(USER, "tinch", "town", True)], at)
        rid = await db.croc_start(CHAT - 1, USER, "olma")
        await db.croc_finish(rid, "guessed", OTHER)
        await db.croc_start(CHAT - 2, USER, "nok")  # hali ketyapti
        d = await (await c.get("/api/dashboard")).json()
        assert (d["games_today"] - old["games_today"], d["games_week"] - old["games_week"]) == (1, 2)  # davrga bog'liq emas
        assert d["croc"]["rounds"] - old["croc"]["rounds"] == 1 and d["croc"]["guessed"] - old["croc"]["guessed"] == 1
        assert d["playing_groups"] - old["playing_groups"] == 2  # shu davrda mafiya yoki Sirli so'z o'ynagan guruhlar
        await db.group_settings(CHAT - 1, "So'z guruhi")
        assert (await (await c.get(f"/api/groups/{CHAT - 1}")).json())["croc"] == {"total": 1, "week": 1}
        await db.log_action(MOD, "ban", USER, "sabab")
        for _ in range(8):  # panel har ochilganda yoziladi: bosh sahifada ishlarni siqib chiqarmaydi, jurnalda qoladi
            await db.log_action(MOD, "login")
        log = (await (await c.get("/api/dashboard")).json())["log"]
        assert log[0]["action"] == "ban" and all(e["action"] != "login" for e in log)
        assert (await (await c.get("/api/log")).json())["items"][0]["action"] == "login"
    run(s)


class Demoted(FakeBot):
    """Hamma guruhda oddiy a'zo (adminligi olingan), gone dagilarda - boshqa holat."""
    def __init__(self, gone):
        super().__init__()
        self.gone = gone

    async def get_chat_member(self, chat_id, uid):
        return SimpleNamespace(status=self.gone.get(chat_id, "member"))


def test_home_opens_when_telegram_does_not_answer():
    async def s(c):
        class Silent(Demoted):
            async def get_chat_member(self, chat_id, uid):
                await asyncio.sleep(60)
        await login(c, VIEWER)
        await db.group_settings(CHAT - 13, "Jim")
        await game(CHAT - 13, "town", [(USER, "tinch", "town", True)])
        panel.BOT, panel._chat_cache, old, panel.TG_WAIT = Silent({}), {}, panel.TG_WAIT, 0.05
        try:
            async with db.Session.begin() as ss:
                await ss.execute(update(db.Group).where(db.Group.chat_id == CHAT - 13).values(bot_ok=False))
            r = await asyncio.wait_for(c.get("/api/dashboard"), 10)
            assert r.status == 200 and "groups" not in {x["kind"] for x in (await r.json())["attention"]}
        finally:
            panel.TG_WAIT = old
            async with db.Session.begin() as ss:
                await ss.execute(update(db.Group).values(bot_ok=True))
    run(s)


def test_attention():
    async def s(c):
        async def items():
            return {x["kind"]: x for x in (await (await c.get("/api/dashboard")).json())["attention"]}
        async with db.Session.begin() as ss:
            await ss.execute(delete(db.Broadcast))
            await ss.execute(delete(db.CardOrder))
            await ss.execute(update(db.Group).values(bot_ok=True))
        old_day, config.BACKUP_DAY = config.BACKUP_DAY, f"{datetime.now(panel.TZ):%Y-%m-%d}"
        old_hour = config.BACKUP_HOUR
        try:
            await login(c, OWNER)
            assert await items() == {}
            o = await db.create_card_order(USER, USER, 7)
            await db.move_card_order(o.id, "new", "paid", check_file="F", check_uid="attU")
            await db.group_settings(CHAT - 10, "Haydalgan")
            await db.group_settings(CHAT - 12, "Chiqarilgan")
            for chat in (CHAT - 10, CHAT - 12):
                await game(chat, "town", [(USER, "tinch", "town", True)])
            await db.group_settings(CHAT - 11, "O'yinsiz")  # adminligi olingan, lekin o'yin bo'lmagan - e'tibor shart emas
            panel.BOT, panel._chat_cache = Demoted({CHAT - 12: "left"}), {}
            async with db.Session.begin() as ss:
                await ss.execute(update(db.Group).where(db.Group.chat_id.in_((CHAT - 10, CHAT - 11, CHAT - 12))).values(bot_ok=False))
                b = db.Broadcast(admin_id=OWNER, audience="users", text="<b>Muhim</b> xabar", status="interrupted", finished_at=db.now())
                ss.add_all([b, db.Broadcast(admin_id=OWNER, audience="users", text="eski", status="interrupted",
                                            finished_at=db.now() - timedelta(hours=49))])
            config.BACKUP_DAY, config.BACKUP_HOUR = "2026-12-01", -1  # soatidan bir soat o'tgan, lekin kelmagan
            a = await items()
            assert a["receipts"]["n"] == 1 and a["groups"]["n"] == 1 and a["groups"]["items"] == [{"id": CHAT - 10, "title": "Haydalgan"}]
            lost = await (await c.get("/api/groups", params={"rights": "lost"})).json()  # bosilganda aynan shular chiqadi
            assert lost["total"] == a["groups"]["n"] and [g["chat_id"] for g in lost["items"]] == [CHAT - 10]
            assert a["broadcast"]["id"] == b.id and a["broadcast"]["text"] == "Muhim xabar" and a["backup"]["day"] == "2026-12-01"
            config.BACKUP_HOUR = 24  # hali vaqti kelmagan
            assert "backup" not in await items()
            c.session.cookie_jar.clear()
            await login(c, VIEWER)  # ruxsati yo'q ishlar ko'rinmaydi
            assert set(await items()) == {"groups"}
        finally:
            config.BACKUP_DAY, config.BACKUP_HOUR = old_day, old_hour
            async with db.Session.begin() as ss:
                await ss.execute(update(db.Group).values(bot_ok=True))
    run(s)


def _runner(chat, n=5, **kw) -> runner.Runner:
    r = runner.Runner(panel.BOT, chat, dict(config.DEFAULT_SETTINGS), "Stol guruhi", **kw)
    r.game, r.game_id = Game.create(chat, [(USER + i, f"O'yinchi {i}") for i in range(n)], 1), 77
    return r


def test_live_tables():
    async def s(c):
        panel.BOT = AnyBot()
        hdr = {"X-CSRF": await login(c, MOD)}
        r = _runner(CHAT)
        r.meta["deadline"] = time.time() + 40
        r.game.players[2].alive = False
        pair = _runner(CHAT - 1, couple=True)
        pair.meta["deadline"] = time.time() - 5  # navbatdagi faza e'lon qilinyapti
        lobby = runner.Runner(panel.BOT, CHAT - 2, dict(config.DEFAULT_SETTINGS), "Ro'yxat", teams=True)
        lobby.members, lobby.lobby_deadline = [(USER, "Ali"), (OTHER, "Vali")], time.time() + 90
        rid = await db.croc_start(CHAT - 3, USER, "sirlisoz")
        await db.group_settings(CHAT - 3, "So'z guruhi")
        crocodile.ROUNDS[CHAT - 3] = crocodile.Round(rid, CHAT - 3, USER, "Ali", "sirlisoz", time.time() - 100)
        raw = await (await c.get("/api/games")).text()
        assert "sirlisoz" not in raw  # yashirin so'z panelda ham ko'rinmaydi
        live = {x["chat_id"]: x for x in (await (await c.get("/api/games")).json())["items"]}
        assert (live[CHAT]["kind"], live[CHAT]["phase"], live[CHAT]["alive"], live[CHAT]["total"]) == ("mafia", "night", 4, 5)
        assert 30 < live[CHAT]["left"] <= 40 and live[CHAT - 1]["kind"] == "couple" and live[CHAT - 1]["left"] is None
        assert live[CHAT]["seats"] == [1, 1, 0, 1, 1]  # o'rinlar: kim tirik
        assert (live[CHAT - 2]["kind"], live[CHAT - 2]["phase"]) == ("teams", "lobby") and 80 < live[CHAT - 2]["left"] <= 90
        croc = live[CHAT - 3]
        assert (croc["kind"], croc["title"], croc["host"]["name"]) == ("croc", "So'z guruhi", "Ali") and 190 < croc["left"] <= 200
        # bitta stol: rollarsiz, hamma adminga
        d = await (await c.get(f"/api/games/{CHAT}")).json()
        assert [p["num"] for p in d["players"]] == [1, 2, 3, 4, 5] and not d["players"][2]["alive"] and "role" not in d["players"][0]
        assert (await c.get("/api/games/-5")).status == 404
        # rollar: har admin-o'yin uchun jurnalga bir marta
        logged = (await db.get_log(0, action="view_roles"))[1]
        for _ in range(3):
            p = await (await c.get(f"/api/games/{CHAT}/players")).json()
        assert p["players"][0]["role"] and (await db.get_log(0, action="view_roles"))[1] == logged + 1
        # to'xtatish: mafiya ham, Sirli so'z raundi ham
        assert (await c.post(f"/api/games/{CHAT - 3}/stop", json={"reason": "janjal"}, headers=hdr)).status == 200
        assert CHAT - 3 not in crocodile.ROUNDS
        assert (await c.post(f"/api/games/{CHAT - 3}/stop", json={}, headers=hdr)).status == 404
        e = (await db.get_log(0, action="stop_game", target=CHAT - 3))[0][0]
        assert "janjal" in e["details"]
    run(s)


def test_every_group_setting():
    async def s(c):
        panel.BOT = AnyBot()
        hdr = {"X-CSRF": await login(c, OWNER)}
        await db.group_settings(CHAT - 20, "Sozlama")
        url = f"/api/groups/{CHAT - 20}/settings"

        async def save(**kw):
            r = await c.post(url, json=kw, headers=hdr)
            return r.status, await r.json()
        good = {"lobby": 300, "night": 45, "day": 90, "vote": 30, "items": False, "afk": False, "confirm": False, "rank_tag": False,
                "role_emoji": False, "admins_owner": True, "mod_ads": True, "mod_swear": True, "mod_report": False, "mod_bots": False,
                "mod_ads_act": "ban", "mod_swear_act": "warn", "mod_swear_min": 60, "mod_warn_max": 5, "disabled": ["suitsid", "janob"],
                "game_mode": "croc"}
        assert set(good) == set(config.DEFAULT_SETTINGS)  # birortasi qolib ketmasin
        await moderation.settings(CHAT - 20)  # keshda eski qiymat
        status, d = await save(**good)
        assert status == 200 and d["settings"] == {**good, "disabled": ["janob", "suitsid"]}
        assert await db.group_settings(CHAT - 20) == d["settings"] and CHAT - 20 in crocodile.CROC
        assert (await moderation.settings(CHAT - 20))[0]["mod_ads_act"] == "ban"  # yangi qoida darhol ishlaydi
        bad = [dict(lobby=29), dict(night=3601), dict(day="tez"), dict(vote=True), dict(items=1), dict(mod_bots="ha"), dict(mod_ads_act="kick"),
               dict(mod_swear_act=None), dict(mod_swear_min=7), dict(mod_warn_max=1), dict(mod_warn_max=11), dict(disabled=["don"]),
               dict(disabled=["yoqrol"]), dict(disabled="janob"), dict(game_mode="shaxmat"), dict(bomba=1), {}]
        for b in bad:
            assert (await save(**b))[0] == 400, b
        assert await db.group_settings(CHAT - 20) == d["settings"]
        # raund ketayotganda o'yin turi almashmaydi va boshqa o'zgarish ham yozilmaydi
        rid = await db.croc_start(CHAT - 20, USER, "olma")
        crocodile.ROUNDS[CHAT - 20] = crocodile.Round(rid, CHAT - 20, USER, "Ali", "olma", time.time())
        status, d = await save(game_mode="mafia", night=120)
        assert status == 400 and "raund" in d["error"].lower() and (await db.group_settings(CHAT - 20))["night"] == 45
        crocodile.ROUNDS.clear()
        status, d = await save(game_mode="mafia", night=120)
        assert status == 200 and (d["settings"]["game_mode"], d["settings"]["night"]) == ("mafia", 120) and CHAT - 20 not in crocodile.CROC
        details = (await db.get_log(0, action="group_settings", target=CHAT - 20))[0][0]["details"]
        assert "Tun: 45 soniya → 2 daqiqa" in details and "O'yin: Sirli so'z → Mafiya" in details
    run(s)


def test_price_log_is_readable():
    """Jurnalda buyumlar va qiymatlar nomi bilan: «shield: 100» emas."""
    async def s(c):
        hdr = {"X-CSRF": await login(c, OWNER)}
        old = db.economy()
        try:
            new = {"reward_win": old["reward_win"] + 1, "shop": {"shield": old["shop"]["shield"] + 5}, "shop_off": ["verbena"]}
            assert (await c.post("/api/economy", json=new, headers=hdr)).status == 200
            d = (await db.get_log(0, action="economy"))[0][0]["details"]
            assert f"G'alaba mukofoti: {old['reward_win']} → {new['reward_win']}" in d and f"{texts.ITEMS['shield']}: {old['shop']['shield']} → " in d
            assert f"Sotuvdan olingan: yo'q → {texts.ITEMS['verbena']}" in d
        finally:
            await db.save_settings({k: old[k] for k in ("reward_win", "shop", "shop_off")})
    run(s)


def test_backup_from_the_panel():
    async def s(c):
        sent = []

        async def send_backup(bot, uids):
            sent.append(list(uids))
            return len(sent) == 1
        old, backup.send_backup = backup.send_backup, send_backup
        try:
            hdr = {"X-CSRF": await login(c, OWNER)}
            d = await (await c.get("/api/backup")).json()
            assert d["hour"] == config.BACKUP_HOUR and d["day"] == config.BACKUP_DAY
            for n in (1, 2):
                assert (await c.post("/api/backup", json={}, headers=hdr)).status == 200
                await until(lambda: len(sent) == n)
                assert sent[-1] == [OWNER]  # faqat so'ragan egaga
            await until(lambda: [x[:2] for x in panel.BOT.sent] == [(OWNER, texts.BACKUP_FAIL)])  # ikkinchisi yetmadi - bot aytadi
            assert (await db.get_log(0, action="backup"))[1] == 2
        finally:
            backup.send_backup = old
    run(s)
