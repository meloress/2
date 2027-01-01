"""Panel: to'lovlar bo'limi - chekni ko'rish, tasdiqlash / rad etish (bot bilan bitta yo'l), ro'yxat filtrlari, tushum."""
import asyncio
import io
from datetime import timedelta
from types import SimpleNamespace

from aiogram.exceptions import TelegramBadRequest

from mafia_zone import db, handlers, panel, pro, texts
from tests.test_panel import MOD, OTHER, OWNER, USER, login, run

CASHIER = 8_100_012
JPEG, PDF = b"\xff\xd8\xff\xe0" + b"x" * 50, b"%PDF-1.7 chek"


async def _order(payer=USER, target=None, diamonds=7, tier=None, uid="U") -> db.CardOrder:
    o = await db.create_card_order(payer, target or payer, diamonds, tier)
    assert await db.move_card_order(o.id, "new", "paid", check_file="FILE", check_uid=f"{uid}{o.id}")
    return o


async def _cashier(c) -> dict:
    await db.upsert_user(CASHIER, "Kassir", "kassir")
    await db.set_admin(CASHIER, "cashier", OWNER)
    c.session.cookie_jar.clear()
    return {"X-CSRF": await login(c, CASHIER)}


async def _told(chat: int) -> list[str]:
    """Fondagi xabarlar ketguncha kutadi."""
    for _ in range(50):
        if any(x[0] == chat for x in panel.BOT.sent):
            break
        await asyncio.sleep(0.01)
    return [x[1] for x in panel.BOT.sent if x[0] == chat]


def test_decision_in_the_panel():
    async def s(c):
        hdr = await _cashier(c)
        o = await _order(target=OTHER)
        before = (await db.get_user(OTHER)).diamonds
        row = next(x for x in (await (await c.get("/api/payments", params={"kind": "wait"})).json())["items"] if x["id"] == o.id)
        assert row["payer"]["name"] == "Ali 100%_" and row["target"]["id"] == OTHER and row["amount"] == o.amount and row["has_check"]
        rs = await asyncio.gather(*(c.post(f"/api/payments/{o.id}", json={"decision": "1"}, headers=hdr) for _ in range(3)))
        assert sorted(r.status for r in rs) == [200, 400, 400]  # uch marta bosilsa ham bitta to'lov
        assert all(["allaqachon" in (await r.json())["error"] for r in rs if r.status == 400])
        assert (await db.get_user(OTHER)).diamonds == before + 7
        done = await db.get_card_order(o.id)
        assert (done.status, done.admin_id) == ("approved", CASHIER)
        e = (await db.get_log(0, action="payment", target=o.id))[0]
        assert len(e) == 1 and e[0]["admin_id"] == CASHIER and "tasdiqlandi" in e[0]["details"] and e[0]["target_name"] is None
        assert await _told(USER) and await _told(OTHER)  # to'lovchiga ham, oluvchiga ham xabar
        panel.BOT.sent.clear()
        o = await _order()
        assert (await c.post(f"/api/payments/{o.id}", json={"decision": "n"}, headers=hdr)).status == 200
        done = await db.get_card_order(o.id)
        assert (done.status, done.reason) == ("rejected", "n") and texts.REJECT_TELL["n"] in (await _told(USER))[0]
        assert "rad etildi" in (await db.get_log(0, action="payment", target=o.id))[0][0]["details"]
        o = await _order()
        for bad in ({"decision": "x"}, {"decision": ""}, {}, {"decision": 1}):
            assert (await c.post(f"/api/payments/{o.id}", json=bad, headers=hdr)).status == 400, bad
        assert (await db.get_card_order(o.id)).status == "paid"
        assert (await c.post("/api/payments/99999999", json={"decision": "1"}, headers=hdr)).status == 404
        d = await (await c.get(f"/api/payments/{o.id}")).json()
        assert d["item"]["id"] == o.id and d["item"]["paid_before"] >= 0 and "next" in d
    run(s)


def test_pro_order_and_missing_recipient():
    async def s(c):
        hdr = await _cashier(c)
        o = await _order(tier=2)
        assert (await c.post(f"/api/payments/{o.id}", json={"decision": "1"}, headers=hdr)).status == 200
        assert pro.tier(USER) == 2
        await db.set_pro(USER, 0)
        o = await _order(target=999)  # qabul qiluvchi bazada yo'q: hech narsa o'zgarmaydi
        r = await c.post(f"/api/payments/{o.id}", json={"decision": "1"}, headers=hdr)
        assert r.status == 400 and (await db.get_card_order(o.id)).status == "paid"
        assert (await db.get_log(0, action="payment", target=o.id))[1] == 0
    run(s)


def test_nobody_but_the_owner_approves_his_own_payment():
    async def s(c):
        hdr = await _cashier(c)
        orders = [await _order(payer=CASHIER, target=OTHER), await _order(target=CASHIER)]
        for o in orders:
            for d in ("1", "n"):
                assert (await c.post(f"/api/payments/{o.id}", json={"decision": d}, headers=hdr)).status == 403
            assert (await db.get_card_order(o.id)).status == "paid"
        own = await _order(payer=OWNER)
        c.session.cookie_jar.clear()
        hdr = {"X-CSRF": await login(c, OWNER)}
        for o in (*orders, own):
            assert (await c.post(f"/api/payments/{o.id}", json={"decision": "1"}, headers=hdr)).status == 200
    run(s)


def test_receipt_picture():
    async def s(c):
        hdr = await _cashier(c)
        o, box = await _order(), [JPEG]

        async def download(file_id):
            if box[0] is None:
                raise TelegramBadRequest(SimpleNamespace(), "file is too big")
            return io.BytesIO(box[0])
        panel.BOT.download = download
        r = await c.get(f"/api/payments/{o.id}/check")
        assert r.status == 200 and r.content_type == "image/jpeg" and await r.read() == JPEG
        assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["Cache-Control"] == "no-store"
        for body, status in ((PDF, 415), (b"<html><script>alert(1)</script>", 415), (b"", 415), (None, 404)):
            box[0] = body
            r = await c.get(f"/api/payments/{o.id}/check")
            assert r.status == status and (await r.json())["error"], body
        new = await db.create_card_order(USER, USER, 7)
        assert (await c.get(f"/api/payments/{new.id}/check")).status == 404  # chek hali yo'q
        # PDF chek: bot adminning shaxsiy chatiga yuboradi
        sent = []

        async def send_photo(chat, file, **kw):
            raise TelegramBadRequest(SimpleNamespace(), "wrong type of file")

        async def send_document(chat, file, **kw):
            sent.append((chat, file))
            return SimpleNamespace(message_id=1)
        panel.BOT.send_photo, panel.BOT.send_document = send_photo, send_document
        assert (await c.post(f"/api/payments/{o.id}/check", json={}, headers=hdr)).status == 200
        assert sent == [(CASHIER, "FILE")]
        panel.BOT.send_document = send_photo
        assert (await c.post(f"/api/payments/{o.id}/check", json={}, headers=hdr)).status == 400
    run(s)


def test_payment_list_filters():
    async def s(c):
        await _cashier(c)
        payer = 7_773_001
        await db.upsert_user(payer, "To'lovchi", None)
        a, b, w = [await _order(payer=payer) for _ in range(3)]
        await db.approve_card_order(a.id, OWNER)
        await db.move_card_order(b.id, "paid", "rejected", admin_id=OWNER, reason="c")
        await db.move_card_order(w.id, "paid", "paid", check_uid=f"U{a.id}")  # shu chek avval a da yuborilgan
        gone = await db.create_card_order(payer, payer, 7)
        await db.move_card_order(gone.id, "new", "expired")
        assert await db.add_paid_diamonds(payer, payer, 15, 83, f"ch{payer}")

        async def ids(**kw):
            d = await (await c.get("/api/payments", params={"user": str(payer), **kw})).json()
            assert d["total"] == len(d["items"])
            return [(x["kind"], x["id"]) for x in d["items"]], d["items"]
        assert set((await ids(kind="all"))[0]) >= {("card", a.id), ("card", b.id), ("card", w.id)} and len((await ids(kind="all"))[0]) == 4
        assert (await ids(kind="approved"))[0] == [("card", a.id)] and (await ids(kind="rejected"))[0] == [("card", b.id)]
        assert (await ids(kind="unpaid"))[0] == [("card", gone.id)]
        keys, items = await ids(kind="wait")
        assert keys == [("card", w.id)] and items[0]["dup"] == a.id  # bitta skrinshot ikki marta
        stars = (await ids(kind="stars"))[1]
        assert len(stars) == 1 and (stars[0]["diamonds"], stars[0]["amount"]) == (15, 83)
        assert (await ids(kind="nonsense"))[0] == (await ids(kind="all"))[0]
        assert (await c.get("/api/payments", params={"user": "x"})).status == 400
        c.session.cookie_jar.clear()
        await login(c, MOD)
        assert (await c.get("/api/payments")).status == 403
    run(s)


def test_income_counts_real_money_only():
    async def s(c):
        await _cashier(c)
        get = lambda: c.get("/api/income")
        old = await (await get()).json()
        today = db.now()
        async with db.Session.begin() as ss:
            for i, (method, amount, at) in enumerate([
                    ("diamonds_card", 7850, today), ("pro_card", 10_100, today - timedelta(days=2)), ("diamonds_card", 1000, today - timedelta(days=400)),
                    ("stars", 50, today), ("diamonds_stars", 39, today - timedelta(days=2)),
                    ("diamonds", 9, today), ("admin", 0, today), ("gift", 0, today)]):  # olmosga Pro, admin bergani, sovg'a - tushum emas
                ss.add(db.Payment(user_id=USER, method=method, days=7, amount=amount, charge_id=f"inc{i}", created_at=at))
        new = await (await get()).json()
        diff = lambda cur, k: new[cur][k] - old[cur][k]
        assert (diff("som", "today"), diff("som", "week"), diff("som", "total")) == (7850, 17_950, 18_950)
        assert (diff("stars", "today"), diff("stars", "week"), diff("stars", "total")) == (50, 89, 89)
        assert len(new["days"]) == 30 and new["days"][-1]["som"] - old["days"][-1]["som"] == 7850
        assert new["days"][-3]["stars"] - old["days"][-3]["stars"] == 39
        assert new["months"][-1]["som"] >= 7850 and len(new["months"]) <= 12
    run(s)


def test_bot_button_uses_the_same_decision():
    """Panelda hal qilingan buyurtma botdagi tugmada «allaqachon» deydi va pul ikkinchi marta tushmaydi."""
    async def s(c):
        hdr = await _cashier(c)
        o = await _order()
        assert (await c.post(f"/api/payments/{o.id}", json={"decision": "1"}, headers=hdr)).status == 200
        before, said = (await db.get_user(USER)).diamonds, []

        async def answer(text=None, **kw):
            said.append(text)
        cq = SimpleNamespace(data=f"oa:{o.id}:1", from_user=SimpleNamespace(id=OWNER, full_name="Ega"), answer=answer, bot=panel.BOT,
                             message=SimpleNamespace(chat=SimpleNamespace(type="private"), html_text="x"))
        await handlers.cb_order_admin(cq)
        assert said == [texts.ORDER_DONE_ALREADY] and (await db.get_user(USER)).diamonds == before
    run(s)
