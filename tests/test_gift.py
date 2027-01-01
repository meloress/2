"""🎁 Yangi yil qutisi: xabar yetganlar soniga qarab baraban, har kimga bitta sovg'a, ikki bosish bitta."""
import asyncio
import re
from collections import Counter
from types import SimpleNamespace

from sqlalchemy import delete

from mafia_zone import config, db, handlers, pro, texts
from mafia_zone.engine.roles import ROLES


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
        await asyncio.sleep(0.05)  # Windows soati ~16 ms qadamda: oxirgi userlar vaqti GIFT_AT ga teng chiqib qolmasin
        monkeypatch.setattr(config, "GIFT_AT", db.now())
        monkeypatch.setattr(config, "GIFT_PRIZES", {"d300": 10, "g5": 5, "prot": 2, "role": 1, "pro2": 2})
        monkeypatch.setattr(config, "ADMIN_IDS", {77})
        sent = []

        async def fake_send(bot, uid, text, kb=None, **kw):
            sent.append(uid)
            return None if uid == blocked else SimpleNamespace(message_id=1)
        monkeypatch.setattr(handlers, "send", fake_send)
        await db.gift_prepare()
        assert (await db.open_gift(uids[1]))[0] == "none"  # hali yuborilmagan
        await handlers.new_year_gift(None)
        assert set(uids) <= set(sent) and len(sent) == len(set(sent)) and sent[-1] == 77  # oxirida egasiga hisobot
        n = len(sent)
        await handlers.new_year_gift(None)  # qayta ishga tushdi: hech kimga ikkinchi marta bormaydi
        assert len(sent) == n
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
        monkeypatch.setattr(panel, "BOT", "bot")
        told = []

        async def opened(bot, *a, **kw):
            told.append((*a, kw))
        monkeypatch.setattr(handlers, "gift_opened", opened)
        async with TestClient(TestServer(panel.make_app())) as c:
            r = await c.get("/gift")
            html = await r.text()
            assert r.status == 200 and "gift.js" in html
            static = panel.STATIC
            src = (static / "gift.js").read_text(encoding="utf-8") + (static / "gift3d.js").read_text(encoding="utf-8")
            files = ["gift3d.js"] + [p.relative_to(static).as_posix() for d in ("gift", "vendor", "three")
                                     for p in (static / d).iterdir()]
            for f in files:
                assert (await c.get(f"/static/{f}")).status == 200, f
            # sahifa so'raydigan har bir fayl joyida: "gift/..." va "vendor/..." (JS), shriftlar (CSS), HTML dagilar
            css = (static / "gift.css").read_text(encoding="utf-8")
            for f in set(re.findall(r'(?:"|/static/)((?:gift|vendor)/[\w.-]+\.\w+)', src + css + html)):
                assert f in files, f
            arts = set(re.findall(r'art: "(\w+)"', src))  # hikoya plakatlari
            assert len(arts) >= 8 and all(f"gift/p-{n}.webp" in files for n in arts), arts
            # kartadagi ikonka: har bir rol tanlovi va har bir buyum emojisi o'z rasmiga ega
            pic = dict(re.findall(r'"(\S+)": "(\w+)"', src.split("const PIC = ")[1].split("\n")[0]))
            for k in ROLES:  # hikoyadagi sevimli rol ham
                assert f"gift/p-r_{k}.webp" in files, k
            for prize in set(config.GIFT_PRIZES) - {"role"}:
                for e, _ in panel._gift_view(prize)["parts"]:
                    e = e.replace("\ufe0f", "")
                    assert f"gift/p-{pic.get(e)}.webp" in files, (prize, e)
            assert "frame-ancestors https://web.telegram.org" in r.headers["Content-Security-Policy"]
            assert "font-src 'self'" in r.headers["Content-Security-Policy"]  # shriftlar o'zimizda
            assert "blob:" in r.headers["Content-Security-Policy"].split("connect-src")[1].split(";")[0]
            assert "X-Frame-Options" not in r.headers
            assert (await c.post("/api/gift", json={"init": "user=1&hash=x"})).status == 403
            api = lambda uid, **kw: c.post("/api/gift", json={"init": _init(uid), **kw})  # noqa: E731
            assert (await (await api(b)).json())["status"] == "none"
            j = await (await api(a)).json()
            assert j["status"] == "ready" and "games" in j["year"]  # hikoya: "2026-yil siz bilan"
            assert "year" not in await (await api(b)).json()
            j = await (await api(a, open=True)).json()
            assert j["status"] == "ok" and j["prize"] == "prot"
            assert j["parts"] == [["🛡", "Qalqon"], ["🌿", "Verbena"], ["📄", "Hujjat"]]
            j = await (await api(a)).json()
            assert j["prize"] == "prot" and "games" in j["year"]  # taken: sovg'a ham, yil natijalari ham
            assert (await (await api(a, open=True)).json())["status"] == "taken"
            assert told == [(a, "prot", 0, {})]  # botga xabar bir marta: guruhlariga yuborish tugmalari bilan
            demo = panel.make_token("giftdemo", owner, 60)
            for uid, bad in ((b, True), (owner, True), (owner, "1"), (b, demo)):  # sinov faqat o'z imzoli havolasi bilan
                assert (await api(uid, open=True, demo=bad)).status == 403, bad
            assert (await (await api(owner, demo=demo)).json())["status"] == "ready"
            js = [await (await api(owner, open=True, demo=demo)).json() for _ in range(3)]
            assert [j["status"] for j in js] == ["ok", "taken", "taken"] and len({j["prize"] for j in js}) == 1  # bir marta
            assert (await (await api(owner, demo=demo)).json())["status"] == "taken"
            assert told[1:] == [(owner, js[0]["prize"], {"demo": True})]
        async with db.Session() as s:  # sinov hech narsa yozmadi
            assert await s.get(db.Gift, owner) is None
            assert await s.scalar(db.select(db.func.count()).select_from(db.GiftTicket)
                                  .where(db.GiftTicket.user_id.is_(None))) == 2
    asyncio.run(go())


def test_opened_gift_goes_to_the_players_groups(monkeypatch):
    """Quti ochilgach botda: o'ynayotgan guruhlariga yuborish (bir marta), guruhi yo'qqa - o'yinga qaytish havolalari."""
    from mafia_zone.runner import Kb
    p, lone, owner = 8820001, 8820002, 8820003
    here, left, alien, off, adm, frz = (-1008820000 - i for i in range(1, 7))

    class Bot:
        id = 1

        def __init__(self):
            self.out, self.kbs = [], []

        async def get_chat_member(self, chat, uid):
            return SimpleNamespace(status="administrator" if uid == 1 else "left" if chat == left else "member", can_invite_users=True)

        async def get_chat(self, chat):
            return SimpleNamespace(invite_link=f"https://t.me/+x{-chat}")

        async def send_photo(self, chat, photo, caption=None, reply_markup=None, **kw):
            self.out.append((chat, photo if isinstance(photo, str) else photo.path.stem, caption, reply_markup))
            return SimpleNamespace(message_id=len(self.out), photo=[SimpleNamespace(file_id=f"id-{self.out[-1][1]}")],
                                   get_url=lambda: f"https://t.me/c/1/{len(self.out)}")

        async def edit_message_reply_markup(self, chat_id, message_id, reply_markup):
            self.kbs.append(reply_markup)

    def press(bot, uid, data, kb, said):
        async def answer(text=None, show_alert=False):
            said.append((text, show_alert))
        msg = SimpleNamespace(message_id=7, reply_markup=kb)
        return handlers.cb_gift_share(SimpleNamespace(from_user=SimpleNamespace(id=uid, full_name="<Ali>"), message=msg,
                                                      data=data, answer=answer), bot)
    codes = {*config.GIFT_PRIZES} - {"role"} | {f"r_{k}" for k in config.ROLE_PICKS} | {f"g{n}" for n, _ in pro.PACKS.values()}
    assert codes == {f.stem for f in handlers.POSTERS.iterdir()}  # har bir sovg'aning plakati bor, ortiqchasi yo'q

    async def go():
        await db.init()
        handlers._SHARED.clear(); handlers._POSTER_ID.clear(); handlers._LINK_AT.clear()
        monkeypatch.setitem(handlers._RETURN, "at", -1e9)
        monkeypatch.setattr(config, "ADMIN_IDS", config.ADMIN_IDS | {owner})
        for u in (p, lone, owner):
            await db.upsert_user(u, f"s{u}", None)
        async with db.Session.begin() as s:
            s.add_all(db.Group(chat_id=c, title=t, bot_ok=c != off) for c, t in (
                (here, "Bizning guruh"), (left, "Chiqib ketgan"), (alien, "Begona"), (off, "Botsiz"),
                (adm, "𝐀𝐃𝐌𝐈𝐑𝐀𝐋 𝐌𝐀𝐅𝐈𝐀 ⚓️"), (frz, "Frozen Mafia ❄️")))
            s.add_all(db.Donation(chat_id=c, user_id=p, gems=50) for c in (adm, frz))
            s.add(db.Gift(user_id=p, status="opened", prize="prot"))
            s.add(db.Gift(user_id=lone, status="sent"))
        for chat in (left, off, here):
            for u in (p, owner):
                gid = await db.create_game(chat, {})
                await db.finish_game(gid, chat, "finished", "town", [(u, "don", "mafia", True, True)])
        bot, said = Bot(), []
        await handlers.gift_opened(bot, p, "prot")
        (chat, pic, cap, kb), = bot.out
        assert (chat, pic) == (p, "prot") and cap.startswith("🎉") and "Verbena" in cap and texts.GIFT_SHARE in cap
        assert [b.callback_data for r in kb.inline_keyboard for b in r] == [f"sg:{here}"]  # chiqib ketgani va botsizi yo'q
        # tez-tez bosildi: guruhga bitta plakat, tugma ✅ havolaga aylanadi; Toifa egasida ham "prot" yiqilmaydi
        await db.grant_title(p, "Test Owner")
        busy = [3, 19, 19]
        monkeypatch.setattr(handlers, "group_free", lambda c: busy.pop(0))  # guruh band - bo'shashini kutadi
        monkeypatch.setattr(handlers.asyncio, "sleep", lambda s, _real=asyncio.sleep: _real(0))
        await asyncio.gather(*(press(bot, p, f"sg:{here}", kb, said) for _ in range(3)))
        await press(bot, p, f"sg:{here}", kb, said)
        assert len(busy) == 1 and [o[:2] for o in bot.out[1:]] == [(here, "id-prot")]  # rasm qayta yuklanmaydi
        assert "&lt;" in bot.out[1][2] and "Yangi yil" in bot.out[1][2]  # ism belgilari zararsiz
        assert bot.out[1][3].inline_keyboard[0][0].url.endswith("?start=gift")
        assert sorted(t for t, _ in said) == sorted([texts.GIFT_SHARING] * 3 + [texts.GIFT_SHARED])
        b, = bot.kbs[-1].inline_keyboard[0]
        assert "✅ " in b.text and "📨" not in b.text and b.url == "https://t.me/c/1/2" and not b.callback_data
        # begona yoki chiqib ketgan guruh, ochilmagan quti, soxta sovg'a - hech narsa ketmaydi
        for uid, data in ((p, f"sg:{alien}"), (p, f"sg:{left}"), (p, f"sg:{off}"), (lone, f"sg:{here}"), (p, f"sg:{here - 99}:zzz")):
            said.clear()
            await press(bot, uid, data, Kb(inline_keyboard=[]), said)
            assert said == [(texts.GIFT_SHARE_NO, True)], data
        assert len(bot.out) == 2 and None not in handlers._SHARED.values()
        # Toifa egasi Pro o'rniga olmos olgan: guruhga ham olmos plakati
        async with db.Session.begin() as s:
            (await s.get(db.Gift, p)).prize = "pro2"
        handlers._SHARED.clear(); busy.append(19)
        await press(bot, p, f"sg:{here}", None, said)  # juda eski xabar: tugmalari kelmaydi
        assert bot.out[-1][:2] == (here, "g19") and "19 olmos" in bot.out[-1][2]
        # birorta guruhda yo'q: o'yinga qaytish + uchta guruh havolasi (Admiral va Frozen nomi bo'yicha topiladi)
        await handlers.gift_opened(bot, lone, "r_don")
        chat, pic, cap, kb = bot.out[-1]
        assert (chat, pic) == (lone, "r_don") and texts.GIFT_RETURN in cap and texts.GIFT_SHARE not in cap
        assert [r[0].url for r in kb.inline_keyboard] == [config.FEATURED_GROUPS[0][1], f"https://t.me/+x{-adm}", f"https://t.me/+x{-frz}"]
        # sinov: egasiga ikkala ko'rinish; guruh tugmasi guruhga emas, o'ziga ko'rsatadi
        n = len(bot.out)
        await handlers.gift_opened(bot, owner, "g5", demo=True)
        assert [o[0] for o in bot.out[n:]] == [owner] * 2 and all("Sinov" in o[2] for o in bot.out[n:])
        kb = bot.out[n][3]
        await press(bot, owner, kb.inline_keyboard[0][0].callback_data, kb, said)
        assert bot.out[-1][0] == owner and "Sinov" in bot.out[-1][2] and "✅" in bot.kbs[-1].inline_keyboard[0][0].text
        await db.set_pro(p, 0)
        async with db.Session.begin() as s:  # TOP guruhlar testlari bularni ko'rmasin
            for t in (db.Donation, db.GamePlayer, db.GameRow, db.Group):
                await s.execute(delete(t).where(t.chat_id.in_((here, left, alien, off, adm, frz))))
    asyncio.run(go())


def test_year_stats():
    """"2026-yil siz bilan": shu yil tugagan haqiqiy o'yinlar; /testgame va o'tgan yil sanalmaydi."""
    from datetime import datetime, timezone
    from sqlalchemy import update
    from mafia_zone.runner import FAKE_BASE

    async def go():
        await db.init()
        db._YEAR.clear(); db._YEAR_WINS[0] = 0
        me, mate, other, chat = 8810001, 8810002, 8810003, -8810001
        for u in (me, mate, other):
            await db.upsert_user(u, f"y{u}", None)
        async with db.Session.begin() as s:
            s.add(db.Group(chat_id=chat, title="Yil \u2063Guruhi"))
            await s.execute(update(db.User).where(db.User.telegram_id == me)
                            .values(created_at=datetime(2026, 11, 11, 20, tzinfo=timezone.utc)))  # Toshkentda 12-noyabr
        await db.make_couple(me, mate)

        async def game(players, when=datetime(2026, 12, 20, tzinfo=timezone.utc)):  # test qaysi yilda ishlashidan qat'i nazar
            st = {"players": [{"uid": u, "days": 2} for u, *_ in players]}
            gid = await db.create_game(chat, st)
            await db.finish_game(gid, chat, "finished", "town", players)
            async with db.Session.begin() as s:
                await s.execute(update(db.GameRow).where(db.GameRow.id == gid).values(finished_at=when))
        await game([(me, "don", "mafia", True, True), (mate, "tinch", "town", False, False)])
        await game([(me, "don", "mafia", False, False), (mate, "tinch", "town", True, True), (other, "doktor", "town", True, True)])
        await game([(me, "tinch", "town", False, False), (mate, "don", "mafia", True, True)])
        await game([(me, "komissar", "town", True, True), (FAKE_BASE + 1, "don", "mafia", False, False)])  # /testgame
        await game([(me, "komissar", "town", True, True), (other, "don", "mafia", False, False)],
                   when=datetime(2025, 12, 31, 18, tzinfo=timezone.utc))  # Toshkentda 2025-yil
        y = await db.year_stats(me)
        assert (y["games"], y["wins"], y["pct"]) == (3, 1, 33)
        assert (y["role"], y["role_n"], y["roles"]) == ("don", 2, 2)
        assert y["teams"] == {"mafia": 2, "town": 1, "neutral": 0}
        assert (y["alive"], y["days"], y["group_n"]) == (1, 6, 3)
        assert y["mate"] == f"y{mate}" and y["mate_n"] == 3 and y["partner"] == f"y{mate}"
        assert y["group"] == "Yil Guruhi" and y["joined"] == "12-noyabr"
        assert not any("\u2063" in v for v in y.values() if isinstance(v, str))
        assert (await db.year_stats(other))["games"] == 1
        await db.upsert_user(8810009, "yangi", None)
        assert (await db.year_stats(8810009))["games"] == 0
    asyncio.run(go())


def test_no_module_name_defined_twice():
    """GIFT_BTN ikki marta yozilib, «Olmos yuborish» tugmasi «Qutini ochish» bo'lib qolgandi (2026-12-18)."""
    import ast
    from collections import Counter
    from pathlib import Path

    from mafia_zone import texts
    for f in Path(texts.__file__).parent.rglob("*.py"):
        names = Counter()
        for n in ast.parse(f.read_text(encoding="utf-8")).body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names[n.name] += 1
            elif isinstance(n, ast.Assign):
                names.update(x.id for t in n.targets for x in ast.walk(t)
                             if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store))
        assert not [k for k, c in names.items() if c > 1], f.name
    assert texts.GIFT_BTN == "💎 Olmos yuborish" and texts.GIFT_BOX_BTN == "🎁 Qutini ochish"
