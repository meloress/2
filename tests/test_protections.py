"""Himoya buyumlari boshidan oxirigacha: do'kon -> inventar -> o'yinga tushishi -> ishlashi -> bazadan yechilishi.
Osishdan himoya tasdiqlash (👍/👎) yoqilgan va o'chirilgan o'yinda, qayta ishga tushirishdan (saqlash/tiklash) keyin ham."""
import asyncio

from mafia_zone import db, runner, texts
from mafia_zone.engine.game import CONFIRM, DAY, VOTING, Game, Player

BASE = 7_300_000


def _game(roles, items, confirm):
    ps = [Player(BASE + i, f"p{i}", r, items=dict(items.get(BASE + i, {}))) for i, r in enumerate(roles)]
    return Game(-1, 7, ps, afk_limit=0, confirm=confirm)


def _hang_vote(g, target):
    g.phase = DAY
    g.start_voting()
    assert g.phase == VOTING
    for p in g.alive():
        if p.uid != target:
            g.cast_vote(p.uid, target)
    ev = g.resolve_vote()
    if g.phase == CONFIRM:
        g = Game.from_dict(g.to_dict())  # 👍/👎 paytida bot qayta ishga tushdi
        for p in g.alive():
            if g.can_confirm(p.uid):
                g.cast_confirm(p.uid, True)
        ev = g.resolve_confirm()
    return g, ev


def test_every_protection_end_to_end():
    async def t():
        await db.init()
        roles = ["don", "mafiya", "komissar", "vampir", "tinch", "tinch", "tinch", "tinch", "doktor", "tinch",
                 "tinch", "tinch"]
        uids = [BASE + i for i in range(len(roles))]
        for u in uids:
            await db.upsert_user(u, f"p{u}", None)
            await db.add_balance(u, 10_000, 50)
        shop = {uids[4]: "votesave", uids[5]: "shield", uids[6]: "verbena", uids[1]: "doc", uids[7]: "votesave"}
        for u, item in shop.items():
            assert await db.buy(u, item), item
        items = await db.game_items(uids)
        assert {u: list(v) for u, v in items.items()} == {u: [i] for u, i in shop.items()}

        for confirm in (True, False):
            g = _game(roles, items, confirm)
            g = Game.from_dict(g.to_dict())  # o'yin boshlanib saqlandi/tiklandi - buyumlar yo'qolmaydi

            # ⚖️ Ovoz himoyasi: osilmaydi, guruhga e'lon, bazadan 1 ta yechiladi
            g, ev = _hang_vote(g, uids[4])
            assert g.get(uids[4]).alive and "vote_saved" in [e.kind for e in ev], (confirm, [e.kind for e in ev])
            pub, priv = texts.morning(g, ev)
            assert any("Ovoz himoyasi" in x for x in pub)
            # ikkinchi marta shu o'yinda - endi osiladi (bir o'yinda bir marta)
            g, ev = _hang_vote(g, uids[4])
            assert not g.get(uids[4]).alive

            # 🛡 Qalqon - mafiya hujumidan, 🌿 Verbena - Vampir tishlashidan, 📄 Hujjat - Komissar tekshiruvidan
            g.phase = DAY
            g.start_voting()
            g.resolve_vote()
            if g.phase == CONFIRM:
                g.resolve_confirm()
            g.submit(uids[0], "mafia_kill", uids[5])
            g.submit(uids[3], "bite", uids[6])
            g.submit(uids[2], "check", uids[1])
            ev = g.resolve_night()
            kinds = [(e.kind, e.uid, e.data.get("item")) for e in ev if e.kind == "item_used"]
            assert ("item_used", uids[5], "shield") in kinds and g.get(uids[5]).alive
            assert ("item_used", uids[6], "verbena") in kinds and g.get(uids[6]).alive
            assert ("item_used", uids[1], "doc") in kinds
            assert [e.data["result"] for e in ev if e.kind == "checked"] == ["tinch"]

        # bazadan yechilishi (runner._economy - har ishlatilgan buyum uchun -1)
        r = runner.Runner(None, -7301, {})
        await r._economy([e for e in ev if e.kind == "item_used"])
        r.close()
        left = {u: {i.item: i.qty for i in await db.inventory(u)} for u in (uids[5], uids[6], uids[1])}
        assert left[uids[5]].get("shield", 0) == 0 and left[uids[6]].get("verbena", 0) == 0
        assert left[uids[1]].get("doc", 0) == 0
    asyncio.run(t())


def test_items_off_in_group_or_profile_means_no_protection():
    """Guruh sozlamasida 🎒 Buyumlar o'chiq yoki profilda buyum OFF - o'yinga tushmaydi (shuning uchun ishlamaydi)."""
    async def t():
        await db.init()
        u = BASE + 99
        await db.upsert_user(u, "x", None)
        await db.add_balance(u, 0, 10)
        assert await db.buy(u, "votesave")
        assert (await db.game_items([u]))[u] == {"votesave": 1}
        await db.toggle_item(u, "votesave")
        assert u not in await db.game_items([u])
    asyncio.run(t())


def test_item_switched_on_mid_game_works_at_once():
    """O'yin paytida yoqilgan/sotib olingan himoya shu o'yinda darhol ishlaydi; o'chirilsa - o'yindan ham chiqadi."""
    async def t():
        await db.init()
        don, kom = BASE + 200, BASE + 201
        for u in (don, kom):
            await db.upsert_user(u, "x", None)
            await db.add_balance(u, 10_000, 0)
        g = _game(["don", "komissar", "tinch", "tinch", "tinch"], {}, False)
        g.players[0].uid, g.players[1].uid = don, kom
        r = runner.Runner(None, -7302, {"items": True})
        r.game, r.game_id = g, None
        assert await db.buy(kom, "shield")  # o'yin paytida sotib oldi
        await r.sync_item(kom, "shield")
        assert g.get(kom).items == {"shield": 1}
        assert g.submit(don, "mafia_kill", kom)
        ev = g.resolve_night()
        assert g.get(kom).alive and ("item_used", kom) in [(e.kind, e.uid) for e in ev]
        await db.toggle_item(kom, "shield")  # OFF - o'yindan ham chiqadi
        await r.sync_item(kom, "shield")
        assert "shield" not in g.get(kom).items
        r.s["items"] = False  # guruhda buyumlar o'chiq - yoqish ta'sir qilmaydi
        await db.toggle_item(kom, "shield")
        await r.sync_item(kom, "shield")
        assert "shield" not in g.get(kom).items
        r.close()
    asyncio.run(t())


def test_saved_message_names_the_protection():
    """Tunda qutqarilganini guruh aniq biladi: Qalqon / Verbena o'z emojisi bilan; Doktor qutqarsa - eski matn."""
    roles = ["don", "komissar", "vampir", "tinch", "tinch", "doktor", "tinch"]
    for item, attacker, kind, mark in (("shield", 0, "mafia_kill", "🛡"), ("verbena", 2, "bite", "🌿")):
        g = _game(roles, {BASE + 3: {item: 1}}, False)
        g.submit(BASE + attacker, kind, BASE + 3)
        ev = g.resolve_night()
        assert g.get(BASE + 3).alive
        pub, _ = texts.morning(g, ev)
        saved = [m for m in pub if "omon qoldi" in m]
        assert len(saved) == 1 and saved[0].startswith(mark) and texts.ITEMS[item].split(" ", 1)[1] in saved[0]
    g = _game(roles, {}, False)
    g.submit(BASE, "mafia_kill", BASE + 3)
    g.submit(BASE + 5, "heal", BASE + 3)
    pub, _ = texts.morning(g, g.resolve_night())
    assert any(m in texts.SAVED for m in pub)
