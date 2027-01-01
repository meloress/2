"""Panel ro'yxatlari: jurnal filtrlari, umumiy qidiruv, sahifalangan tarix va shubhali o'tkazmalar."""
from datetime import timedelta

from mafia_zone import db, panel, runner
from tests.test_panel import MOD, OWNER, USER, VIEWER, login, run


async def _get(c, url, want=200, **params):
    r = await c.get(url, params={k.rstrip("_"): str(v) for k, v in params.items()})
    assert r.status == want, (url, params, await r.text())
    return await r.json()


def test_log_filters_and_names():
    async def s(c):
        chat = -100_771_001
        await db.group_settings(chat, "Jurnal guruhi")
        await db.log_action(MOD, "ban", USER, "x1")
        await db.log_action(MOD, "stop_game", chat, "x2")
        await db.log_action(OWNER, "broadcast", USER, "x3")  # e'lon raqami tasodifan odam id'siga teng bo'lsa ham - ism emas
        await login(c, VIEWER)
        mine = await _get(c, "/api/log", admin=MOD)
        assert {e["admin_id"] for e in mine["items"]} == {MOD} and mine["size"] == 20
        d = await _get(c, "/api/log", action="stop_game", target=chat)
        assert d["total"] == 1 and d["items"][0]["target_name"] == "Jurnal guruhi" and d["items"][0]["details"] == "x2"
        d = await _get(c, "/api/log", target=USER, action="ban")
        assert d["items"][0]["target_name"] == "Ali 100%_"
        assert (await _get(c, "/api/log", target=USER, action="broadcast"))["items"][0]["target_name"] is None
        day = lambda n: (db.now() + db.TASHKENT - timedelta(days=n)).date().isoformat()
        assert (await _get(c, "/api/log", admin=MOD, from_=day(0), to=day(0)))["total"] == mine["total"]
        assert (await _get(c, "/api/log", admin=MOD, to=day(1)))["total"] == 0
        for bad in ({"from_": "abc"}, {"to": "2027-13-01"}, {"from_": "0001-01-01"}, {"admin": "x"}):
            await _get(c, "/api/log", 400, **bad)
        far = await _get(c, "/api/log", page=9999)
        assert far["items"] == [] and far["total"] > 0
        assert {"id": MOD, "name": "Moder"} in far["admins"] and "stop_game" in far["actions"]
    run(s)


def test_search_finds_people_groups_and_payments():
    async def s(c):
        g = -100_771_002
        await db.group_settings(g, "Qidiruv klubi", "klub_link")
        o = await db.create_card_order(USER, USER, 7)
        await login(c, OWNER)
        d = await _get(c, "/api/search", q="qidiruv kl")
        assert [x["chat_id"] for x in d["groups"]] == [g] and d["users"] == d["payments"] == []
        assert [x["chat_id"] for x in (await _get(c, "/api/search", q="@klub_link"))["groups"]] == [g]
        assert [x["chat_id"] for x in (await _get(c, "/api/search", q=g))["groups"]] == [g]
        assert USER in [u["id"] for u in (await _get(c, "/api/search", q="ali 100%"))["users"]]
        assert [u["id"] for u in (await _get(c, "/api/search", q=USER))["users"]] == [USER]
        for q in (f"TOP-{o.id}", f"top{o.id}", f"#{o.id}", o.id):
            p = (await _get(c, "/api/search", q=q))["payments"]
            assert [x["id"] for x in p] == [o.id] and p[0]["payer"]["name"] == "Ali 100%_" and p[0]["amount"] == o.amount, q
        for q in ("", "%", "_", "' OR 1=1 --", "x" * 500, "9" * 40):
            assert len((await _get(c, "/api/search", q=q))["users"]) <= 5
        assert (await _get(c, "/api/search", q=""))["users"] == []
        c.session.cookie_jar.clear()
        await login(c, VIEWER)
        assert (await _get(c, "/api/search", q=f"TOP-{o.id}"))["payments"] == []  # cheklarga ruxsati yo'q
    run(s)


def test_history_is_paged():
    async def s(c):
        uid, mate, chat = 7_771_001, 7_771_002, -100_771_003
        for u in (uid, mate):
            await db.upsert_user(u, f"Tarix {u}", None)
        await db.group_settings(chat, "Tarix guruhi")
        for i in range(23):
            gid = await db.create_game(chat, {})
            await db.finish_game(gid, chat, "finished", "town", [(uid, "don", "mafia", False, False), (mate, "tinch", "town", True, True)])
        gid = await db.create_game(chat, {})  # /testgame: bot-o'yinchi guruh o'yinchilarida ko'rinmaydi
        await db.finish_game(gid, chat, "finished", "mafia", [(mate, "don", "mafia", True, True), (runner.FAKE_BASE + 1, "tinch", "town", False, False)])
        await db.add_balance(uid, 10_000)
        for _ in range(25):
            assert await db.transfer(uid, mate, 7)
        give = await db.create_giveaway(chat, mate, 5, 2)
        assert await db.claim(give, uid)
        await login(c, VIEWER)
        for url, total in ((f"/api/users/{uid}/games", 23), (f"/api/users/{uid}/transfers", 26), (f"/api/groups/{chat}/games", 24)):
            pages = [await _get(c, url, page=p) for p in (0, 1, 9)]
            assert [len(p["items"]) for p in pages] == [20, total - 20, 0] and {p["total"] for p in pages} == {total}, url
            at = [x["at"] for p in pages for x in p["items"]]
            assert at == sorted(at, reverse=True)
        assert (await _get(c, f"/api/groups/{chat}/games"))["items"][1]["players"] == 2
        d = await _get(c, f"/api/groups/{chat}/players")
        assert [(p["id"], p["wins"], p["games"]) for p in d["items"]] == [(mate, 24, 24), (uid, 0, 23)] and d["total"] == 2
        await _get(c, "/api/groups/-100999/games", 404)
        await _get(c, "/api/users/999/games", 404)
    run(s)


def test_suspicious_transfers():
    """Bitta odamga ko'p hisobdan kelgan pul: nechta odam, ulardan nechtasi deyarli o'ynamagan, nechtasini o'zi taklif qilgan."""
    async def s(c):
        boss, friend, alts = 7_772_001, 7_772_002, [7_772_010 + i for i in range(4)]
        for u in (boss, friend, *alts):
            await db.upsert_user(u, f"Hisob {u}", None)
        async with db.Session.begin() as ss:
            await ss.execute(db.update(db.User).where(db.User.telegram_id.in_(alts[:2])).values(referred_by=boss))
            await ss.execute(db.update(db.User).where(db.User.telegram_id == alts[3]).values(games=40))
            t = db.now() - timedelta(days=1)
            ss.add_all([db.Transfer(src=a, dst=boss, amount=100, currency="dollars", created_at=t) for a in alts[:3] for _ in range(2)])
            ss.add(db.Transfer(src=alts[3], dst=boss, amount=3, currency="diamonds", created_at=db.now() - timedelta(days=12)))
            ss.add_all([db.Transfer(src=friend, dst=alts[0], amount=500, currency="dollars", created_at=t) for _ in range(30)])
        await login(c, VIEWER)
        d = await _get(c, "/api/suspicious", days=7)
        row = next(x for x in d["items"] if x["id"] == boss)
        assert (row["senders"], row["weak"], row["invited"], row["dollars"], row["diamonds"]) == (3, 3, 2, 600, 0)
        assert row["name"] == f"Hisob {boss}" and {x["id"] for x in row["from"]} == set(alts[:3]) and row["from"][0]["dollars"] == 200
        assert alts[0] not in [x["id"] for x in d["items"]]  # ikki kishi orasidagi o'tkazma - oddiy hol
        d = await _get(c, "/api/suspicious", days=30)
        row = next(x for x in d["items"] if x["id"] == boss)
        assert (row["senders"], row["weak"], row["diamonds"]) == (4, 3, 3)
        assert (await _get(c, "/api/suspicious", days="abc"))["days"] == 7
        assert (await _get(c, "/api/suspicious", page=99))["items"] == []
    run(s)
