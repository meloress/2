"""🎁 Yangi yil qutisi: xabar yetganlar soniga qarab baraban, har kimga bitta sovg'a, ikki bosish bitta."""
import asyncio
import re
from collections import Counter
from types import SimpleNamespace

from sqlalchemy import delete

from mafia_zone import config, db, handlers, pro, texts


def test_gift_counts_keep_the_shares():
    assert db.gift_counts(1500) == config.GIFT_PRIZES and sum(config.GIFT_PRIZES.values()) == 1500
    c = db.gift_counts(800)
    assert sum(c.values()) == 800 and c["d300"] == 267 and c["pro3"] == 12 and c["d2027"] == 5
    assert sum(db.gift_counts(7).values()) == 7


def test_new_year_gift_flow(monkeypatch):
    async def go():
        await db.init()
        async with db.Session.begin() as s:
            await s.execute(delete(db.Gift))
            await s.execute(delete(db.GiftTicket))
        uids = list(range(8800001, 8800021))
        for u in uids:
            await db.upsert_user(u, f"g{u}", None)
        await db.grant_title(uids[0], "Test Owner")  # cheksiz Pro: Pro chiptasi o'rniga olmos
        blocked = uids[-1]
        monkeypatch.setattr(config, "GIFT_AT", db.now())
        monkeypatch.setattr(config, "GIFT_PRIZES", {"d300": 10, "g5": 5, "prot": 2, "role": 1, "pro2": 2})
        sent = []

        async def fake_send(bot, uid, text, kb=None, **kw):
            sent.append(uid)
            return None if uid == blocked else SimpleNamespace(message_id=1)
        monkeypatch.setattr(handlers, "send", fake_send)
        await db.gift_prepare()
        assert (await db.open_gift(uids[1]))[0] == "none"  # hali yuborilmagan
        await handlers.new_year_gift(None)
        assert set(uids) <= set(sent)
        mine = [u for u in uids if u != blocked]
        assert (await db.open_gift(blocked))[0] == "none"
        async with db.Session() as s:
            total = await s.scalar(db.select(db.func.count()).select_from(db.GiftTicket))
            n_sent = await s.scalar(db.select(db.func.count()).select_from(db.Gift).where(db.Gift.status == "sent"))
        assert total == n_sent >= len(mine)
        # ikki marta bir vaqtda bosish - bitta sovg'a
        res = await asyncio.gather(*(db.open_gift(mine[1]) for _ in range(3)))
        assert sorted(r[0] for r in res) == ["ok", "taken", "taken"]
        got = Counter()
        for u in mine[2:]:
            status, prize, swap = await db.open_gift(u)
            assert status == "ok" and prize
            got["role" if prize.startswith("r_") else prize] += 1
        assert set(got) <= set(config.GIFT_PRIZES)
        status, prize, swap = await db.open_gift(uids[0])
        assert status == "ok"
        if prize == "pro2":
            assert swap == pro.PACKS[2][0]
        assert (await db.open_gift(uids[0]))[:2] == ("taken", prize)
        for u in mine[1:]:  # sovg'a haqiqatan tushdi
            usr = await db.get_user(u)
            inv = {i.item: i.qty for i in await db.inventory(u)}
            async with db.Session() as s:
                p = (await s.get(db.Gift, u)).prize
            want = {"d300": usr.dollars >= 300, "g5": usr.diamonds >= 5, "prot": inv.get("shield") == 1 == inv.get("doc"),
                    "pro2": pro.tier(u) == 2}
            assert want.get(p, inv.get(p) == 1), (p, usr.dollars, usr.diamonds, inv)
        for p in ("d300", "prot", "pro3", "r_komissar"):
            assert texts.gift_won(p).startswith("🎉")
        assert "olmos" in texts.gift_won("pro2", 19)
        monkeypatch.setattr(config, "GIFT_UNTIL", db.now())
        assert (await db.open_gift(mine[-1]))[0] == "late"
        for u in uids:  # boshqa testlar (pro_expiring) bu Pro'larni ko'rmasin
            await db.set_pro(u, 0)
    asyncio.run(go())


def _init(uid: int) -> str:
    import hashlib, hmac, json, time
    from urllib.parse import urlencode
    data = {"auth_date": str(int(time.time())), "user": json.dumps({"id": uid})}
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    key = hmac.new(b"WebAppData", config.BOT_TOKEN.encode(), hashlib.sha256).digest()
    return urlencode({**data, "hash": hmac.new(key, check.encode(), hashlib.sha256).hexdigest()})


def test_gift_mini_app(monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer
    from mafia_zone import panel
    a, b, owner = 8800101, 8800102, 8800103

    async def go():
        await db.init()
        async with db.Session.begin() as s:
            await s.execute(delete(db.Gift))
            await s.execute(delete(db.GiftTicket))
            s.add(db.Gift(user_id=a, status="sent"))
            s.add_all(db.GiftTicket(prize="prot") for _ in range(3))
        for u in (a, b, owner):
            await db.upsert_user(u, f"g{u}", None)
        monkeypatch.setattr(config, "ADMIN_IDS", config.ADMIN_IDS | {owner})
        monkeypatch.setattr(panel, "BOT", None)
        async with TestClient(TestServer(panel.make_app())) as c:
            r = await c.get("/gift")
            assert r.status == 200 and "gift.js" in await r.text()
            static = panel.STATIC
            src = (static / "gift.js").read_text(encoding="utf-8") + (static / "gift3d.js").read_text(encoding="utf-8")
            files = ["gift3d.js"] + [p.relative_to(static).as_posix() for d in ("gift", "vendor", "three")
                                     for p in (static / d).iterdir()]
            for f in files:
                assert (await c.get(f"/static/{f}")).status == 200, f
            # sahifa so'raydigan har bir fayl joyida (gift.js / gift3d.js dagi "gift/..." va "vendor/...")
            for f in set(re.findall(r'"((?:gift|vendor)/[\w.-]+\.\w+)"', src)):
                assert f in files, f
            for name in re.findall(r'\[\d+, \d+, \d+, "(\w+)"\]', src):  # osilgan o'yinchoqlar
                assert f"gift/orn-{name}.webp" in files, name
            # kartadagi ikonka: har bir rol tanlovi va har bir buyum emojisi o'z rasmiga ega
            pic = dict(re.findall(r'"(\S+)": "(\w+)"', src.split("const PIC = ")[1].split("\n")[0]))
            for k in config.ROLE_PICKS:
                assert f"gift/p-r_{k}.webp" in files, k
            for prize in set(config.GIFT_PRIZES) - {"role"}:
                for e, _ in panel._gift_view(prize)["parts"]:
                    e = e.replace("\ufe0f", "")
                    assert f"gift/p-{pic.get(e)}.webp" in files, (prize, e)
            assert "frame-ancestors https://web.telegram.org" in r.headers["Content-Security-Policy"]
            assert "blob:" in r.headers["Content-Security-Policy"].split("connect-src")[1].split(";")[0]
            assert "X-Frame-Options" not in r.headers
            assert (await c.post("/api/gift", json={"init": "user=1&hash=x"})).status == 403
            api = lambda uid, **kw: c.post("/api/gift", json={"init": _init(uid), **kw})  # noqa: E731
            assert (await (await api(b)).json())["status"] == "none"
            assert (await (await api(a)).json())["status"] == "ready"
            j = await (await api(a, open=True)).json()
            assert j["status"] == "ok" and j["prize"] == "prot"
            assert j["parts"] == [["🛡", "Qalqon"], ["🌿", "Verbena"], ["📄", "Hujjat"]]
            assert (await (await api(a)).json())["prize"] == "prot"  # holat: taken, sovg'a bilan
            assert (await (await api(a, open=True)).json())["status"] == "taken"
            assert (await api(b, open=True, demo=True)).status == 403  # sinov faqat egaga
            j = await (await api(owner, open=True, demo=True)).json()
            assert j["status"] == "ok" and j["parts"]
        async with db.Session() as s:  # sinov hech narsa yozmadi
            assert await s.get(db.Gift, owner) is None
            assert await s.scalar(db.select(db.func.count()).select_from(db.GiftTicket)
                                  .where(db.GiftTicket.user_id.is_(None))) == 2
    asyncio.run(go())
