"""E'lonlar: jadval, davom ettirish (hech kimga ikki marta bormaydi), qaytarib olish, bitta odam / guruhga xabar,
botdagi /broadcast (tasdiqsiz hech narsa ketmaydi)."""
import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import BufferedInputFile
from aiohttp import FormData
from sqlalchemy import delete, select, update

from mafia_zone import broadcast, db, handlers, panel
from tests.test_panel import OTHER, OWNER, USER, VIEWER, FakeBot, login, run


class Bot(FakeBot):
    """Xabar raqamlari har xil; blocked dagilar botni bloklagan; gate - yuborish shu yerda kutadi (uzilish sinovi)."""
    def __init__(self, blocked=()):
        super().__init__()
        self.blocked, self.n, self.deleted, self.photos, self.gate, self.gone = set(blocked), 0, [], [], None, set()

    async def _out(self, chat, what):
        if self.gate and self.n >= self.gate[0]:
            await self.gate[1].wait()
        if chat in self.blocked:
            raise TelegramForbiddenError(SimpleNamespace(), "bot was blocked by the user")
        self.n += 1
        self.sent.append((chat, what, None))
        return 1000 + self.n

    async def send_message(self, chat_id, text, **kw):
        return SimpleNamespace(message_id=await self._out(chat_id, text))

    async def send_photo(self, chat_id, photo, caption=None, **kw):
        self.photos.append((chat_id, photo))
        return SimpleNamespace(message_id=await self._out(chat_id, caption), photo=[SimpleNamespace(file_id="FILE")])

    async def copy_message(self, chat_id, from_chat_id, message_id, **kw):
        return SimpleNamespace(message_id=await self._out(chat_id, ("copy", from_chat_id, message_id)))

    async def delete_message(self, chat_id, message_id):
        if chat_id in self.gone:
            raise TelegramBadRequest(SimpleNamespace(), "message to delete not found")
        self.deleted.append((chat_id, message_id))
        return True

    def got(self) -> list[int]:
        return [x[0] for x in self.sent]


def form(**kw) -> FormData:
    f = FormData()
    photo = kw.pop("photo", None)
    for k, v in {"audience": "users", "text": "Salom", "buttons": "[]", **kw}.items():
        f.add_field(k, v)
    if photo:
        f.add_field("photo", photo, filename="a.jpg", content_type="image/jpeg")
    return f


def at(**kw) -> str:
    return (datetime.now(panel.TZ) + timedelta(**kw)).strftime("%Y-%m-%dT%H:%M")


async def idle():
    for _ in range(300):
        if broadcast.RUNNING["id"] is None:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("e'lon tugamadi")


async def row(bid: int) -> db.Broadcast:
    async with db.Session() as s:
        return await s.get(db.Broadcast, bid)


async def change(bid: int, **values):
    async with db.Session.begin() as s:
        await s.execute(update(db.Broadcast).where(db.Broadcast.id == bid).values(**values))


@pytest.fixture(autouse=True)
def fresh():
    broadcast.RUNNING.update(id=None, cancel=False, job="")
    yield


def test_schedule():
    async def s(c):
        bot = panel.BOT = Bot()
        hdr = {"X-CSRF": await login(c, OWNER)}
        for bad in ("2020-01-01T10:00", at(minutes=-1), at(days=31), "ertaga", "2027-13-01T10:00", at(hours=2) + "Z"):
            r = await c.post("/api/broadcast", data=form(send_at=bad), headers=hdr)
            assert r.status == 400, bad
        ids = [(await (await c.post("/api/broadcast", data=form(send_at=at(hours=2), text=t), headers=hdr)).json())["id"] for t in "ab"]
        a, b = ids
        assert not bot.sent and (await row(a)).status == "scheduled"
        assert abs(db._aware((await row(a)).send_at) - db.now() - timedelta(hours=2)) < timedelta(minutes=2)  # Toshkent -> UTC
        await broadcast.tick(bot)
        assert not bot.sent  # vaqti kelmagan
        await change(a, send_at=db.now() - timedelta(minutes=5))
        await change(b, send_at=db.now() - timedelta(minutes=61))  # bot bir soatdan ko'p o'chiq turgan
        await broadcast.tick(bot)
        await idle()
        users = await db.all_user_ids()
        assert sorted(bot.got()) == sorted(users) and {x[1] for x in bot.sent} == {"a"}
        done = await row(a)
        assert (done.status, done.sent, done.total) == ("done", len(users), len(users))
        late = await row(b)
        assert (late.status, late.sent) == ("interrupted", 0) and late.finished_at
        await broadcast.tick(bot)
        await idle()
        assert len(bot.sent) == len(users)  # ikkinchi marta ketmaydi
        # kutayotganini bekor qilish
        r = await c.post("/api/broadcast", data=form(send_at=at(hours=2)), headers=hdr)
        x = (await r.json())["id"]
        assert (await c.post(f"/api/broadcast/{x}/cancel", json={}, headers=hdr)).status == 200
        assert (await row(x)).status == "cancelled"
        assert (await c.post(f"/api/broadcast/{x}/cancel", json={}, headers=hdr)).status == 400
    run(s)


def test_interrupted_is_resumed_without_repeats():
    async def s(c):
        bot = panel.BOT = Bot(blocked={VIEWER})
        hdr = {"X-CSRF": await login(c, OWNER)}
        bot.gate = (2, asyncio.Event())  # ikkitasi ketgach to'xtaydi
        bid = (await (await c.post("/api/broadcast", data=form(), headers=hdr)).json())["id"]
        for _ in range(200):
            if len(bot.sent) == 2:
                break
            await asyncio.sleep(0.01)
        other = await c.post("/api/broadcast", data=form(), headers=hdr)
        assert other.status == 400 and "hali" in (await other.json())["error"]  # bir vaqtda bitta
        broadcast.RUNNING["task"].cancel()  # deploy: jarayon o'chirildi
        await asyncio.sleep(0.05)
        assert (await row(bid)).status == "interrupted"  # "done" emas
        bot.gate = None
        r = await c.post(f"/api/broadcast/{bid}/resume", json={}, headers=hdr)
        assert r.status == 200, await r.text()
        await idle()
        users = await db.all_user_ids()
        assert sorted(bot.got()) == sorted(set(users) - {VIEWER})  # har biriga aniq bitta
        b = await row(bid)
        assert (b.status, b.sent, b.blocked, b.failed, b.total) == ("done", len(users) - 1, 1, 0, len(users))
        assert (await c.post(f"/api/broadcast/{bid}/resume", json={}, headers=hdr)).status == 400  # tugagan
        old = (await (await c.post("/api/broadcast", data=form(send_at=at(hours=2)), headers=hdr)).json())["id"]
        await change(old, status="interrupted", finished_at=db.now() - timedelta(hours=49))
        assert (await c.post(f"/api/broadcast/{old}/resume", json={}, headers=hdr)).status == 400  # eskirgan
    run(s)


def test_restart_marks_running_as_interrupted():
    async def s(c):
        async with db.Session.begin() as ss:
            b = db.Broadcast(admin_id=OWNER, audience="users", text="x", status="running")
            ss.add(b)
        await broadcast.restore()
        assert (await row(b.id)).status == "interrupted"
    run(s)


def test_strange_letters_are_refused():
    async def s(c):
        bot = panel.BOT = Bot()
        hdr = {"X-CSRF": await login(c, OWNER)}
        for bad in ({"text": "a\0b"}, {"buttons": '[{"text": "a\\u0000", "url": "https://t.me/x"}]'}):
            assert (await c.post("/api/broadcast", data=form(audience=str(USER), **bad), headers=hdr)).status == 400, bad
        assert not bot.sent
    run(s)


def test_recall_within_48_hours():
    async def s(c):
        bot = panel.BOT = Bot(blocked={VIEWER})
        hdr = {"X-CSRF": await login(c, OWNER)}
        bid = (await (await c.post("/api/broadcast", data=form(), headers=hdr)).json())["id"]
        await idle()
        await change(bid, created_at=db.now() - timedelta(hours=48, minutes=1))
        r = await c.post(f"/api/broadcast/{bid}/recall", json={}, headers=hdr)
        assert r.status == 400 and "48 soat" in (await r.json())["error"] and not bot.deleted
        await change(bid, created_at=db.now() - timedelta(hours=47))
        bot.gone = {OTHER}  # o'zi o'chirib yuborgan
        h = (await (await c.get("/api/broadcast")).json())["items"][0]
        assert h["id"] == bid and h["can_recall"] and not h["can_resume"]
        assert (await c.post(f"/api/broadcast/{bid}/recall", json={}, headers=hdr)).status == 200
        await idle()
        users = set(await db.all_user_ids())
        assert {x[0] for x in bot.deleted} == users - {VIEWER, OTHER}
        b = await row(bid)
        assert (b.status, b.recalled, b.sent) == ("recalled", len(users) - 2, len(users) - 1)
        assert (await c.post(f"/api/broadcast/{bid}/recall", json={}, headers=hdr)).status == 400
        actions = {e["action"] for e in (await db.get_log(0, target=bid))[0]}
        assert {"broadcast", "broadcast_recall"} <= actions
    run(s)


def test_photo_is_uploaded_once():
    async def s(c):
        bot = panel.BOT = Bot()
        hdr = {"X-CSRF": await login(c, OWNER)}
        r = await c.post("/api/broadcast", data=form(photo=b"\xff\xd8\xff rasm"), headers=hdr)
        bid = (await r.json())["id"]
        await idle()
        uploads = [p for p in bot.photos if isinstance(p[1], BufferedInputFile)]
        assert len(uploads) == 1 and uploads[0][0] == OWNER and (await row(bid)).media == "photo:FILE"
        assert sorted(bot.got()) == sorted([*await db.all_user_ids(), OWNER]) and bot.deleted == [(OWNER, 1001)]  # yuklash nusxasi o'chirildi
        # jadvalga qo'yilgan rasm bot qayta ishga tushsa ham yo'qolmaydi
        r = await c.post("/api/broadcast", data=form(photo=b"\xff\xd8\xff rasm", send_at=at(hours=1)), headers=hdr)
        assert (await row((await r.json())["id"])).media == "photo:FILE" and len(bot.deleted) == 1  # nusxasi adminda qoladi
        bot.blocked = {OWNER}
        r = await c.post("/api/broadcast", data=form(photo=b"\xff\xd8\xff rasm"), headers=hdr)
        assert r.status == 400 and "/start" in (await r.json())["error"]
    run(s)


def test_message_to_one_person_or_group():
    async def s(c):
        bot = panel.BOT = Bot(blocked={OTHER})
        await db.group_settings(-100888, "Bitta guruh")
        hdr = {"X-CSRF": await login(c, OWNER)}
        assert (await c.post("/api/broadcast", data=form(audience=str(USER), text="<b>Salom</b>"), headers=hdr)).status == 200
        assert (await c.post("/api/broadcast", data=form(audience="-100888"), headers=hdr)).status == 200
        assert bot.sent == [(USER, "<b>Salom</b>", None), (-100888, "Salom", None)]
        r = await c.post("/api/broadcast", data=form(audience=str(OTHER)), headers=hdr)
        assert r.status == 400 and "bloklagan" in (await r.json())["error"]
        for bad in ("999", "-5", "0", "hamma", "1" * 30):
            assert (await c.post("/api/broadcast", data=form(audience=bad), headers=hdr)).status == 400, bad
        h = (await (await c.get("/api/broadcast")).json())["items"][:3]
        assert [(x["to"]["id"], x["sent"], x["blocked"], x["status"]) for x in h] == [(OTHER, 0, 1, "done"), (-100888, 1, 0, "done"), (USER, 1, 0, "done")]
        assert h[1]["to"]["name"] == "Bitta guruh" and h[2]["to"]["name"] == "Ali 100%_" and h[0]["admin"]["name"] == "Ega"
        e = (await db.get_log(0, action="message", target=USER))[0][0]
        assert "Salom" in e["details"] and "<b>" not in e["details"] and e["target_name"] == "Ali 100%_"
    run(s)


def test_cancel_running():
    async def s(c):
        bot = panel.BOT = Bot()
        hdr = {"X-CSRF": await login(c, OWNER)}
        bot.gate = (1, asyncio.Event())
        bid = (await (await c.post("/api/broadcast", data=form(), headers=hdr)).json())["id"]
        d = await (await c.get("/api/broadcast")).json()
        assert d["running"] == bid and d["counts"]["users"] >= 5
        assert (await c.post(f"/api/broadcast/{bid}/cancel", json={}, headers=hdr)).status == 200
        bot.gate[1].set()
        await idle()
        b = await row(bid)
        assert b.status == "cancelled" and b.sent == len(bot.sent) < b.total
    run(s)


def test_old_delivery_rows_are_cleaned():
    async def s(c):
        bot = panel.BOT = Bot()
        hdr = {"X-CSRF": await login(c, OWNER)}
        ids = []
        for _ in range(2):
            ids.append((await (await c.post("/api/broadcast", data=form(), headers=hdr)).json())["id"])
            await idle()
        await change(ids[0], created_at=db.now() - timedelta(days=4), finished_at=db.now() - timedelta(days=4))
        await broadcast.tick(bot)
        async with db.Session() as ss:
            left = set((await ss.scalars(select(db.BroadcastMsg.bid))).all())
        assert ids[0] not in left and ids[1] in left and (await row(ids[0])).sent > 0  # hisob qoladi
    run(s)


# ---------- botdagi /broadcast ----------
def _msg(text=None, reply=None):
    said = []

    async def answer(t, reply_markup=None, **kw):
        said.append((t, reply_markup))
    return SimpleNamespace(from_user=SimpleNamespace(id=OWNER, full_name="Ega"), chat=SimpleNamespace(id=OWNER, type="private"),
                           reply_to_message=reply, answer=answer, said=said)


def _press(data, source):
    said = []

    async def answer(text=None, show_alert=False):
        said.append(text)

    async def edit_text(text, **kw):
        said.append(text)
    return SimpleNamespace(data=data, from_user=SimpleNamespace(id=OWNER, full_name="Ega"), answer=answer, said=said, bot=panel.BOT,
                           message=SimpleNamespace(chat=SimpleNamespace(id=OWNER, type="private"), message_id=5, reply_to_message=source,
                                                   edit_text=edit_text))


def test_bot_broadcast_asks_first():
    async def s(c):
        async with db.Session.begin() as ss:
            for t in (db.Broadcast, db.BroadcastMsg):
                await ss.execute(delete(t))
        bot = panel.BOT = Bot()
        users = await db.all_user_ids()
        m = _msg()
        await handlers.cmd_broadcast(m, bot, SimpleNamespace(args="Yangi <b>o'yin</b> & sovg'a"))
        assert bot.got() == [OWNER, OWNER] and bot.sent[0][1] == "Yangi <b>o'yin</b> &amp; sovg'a"  # faqat o'ziga: ko'rinishi va savol
        assert str(len(users)) in bot.sent[1][1]
        m = _msg()
        await handlers.cmd_broadcast(m, bot, SimpleNamespace(args="<b>yopilmagan"))
        assert len(bot.sent) == 2 and "yopilmagan" in m.said[0][0]
        bot.sent.clear()
        src = SimpleNamespace(message_id=77, chat=SimpleNamespace(id=OWNER), html_text="Rasm <b>izohi</b>", photo=[1])
        await handlers.cmd_broadcast(_msg(reply=src), bot, SimpleNamespace(args=None))
        assert [x[1] for x in bot.sent][0] == ("copy", OWNER, 77) and bot.got() == [OWNER, OWNER]
        bot.sent.clear()
        await handlers.cb_broadcast(_press("bc:0", src))
        assert not bot.sent and await broadcast.history(0) == ([], 0)
        gone = _press("bc:1", None)  # ko'rinish xabari o'chirilgan
        await handlers.cb_broadcast(gone)
        assert not bot.sent and gone.said[0]
        await handlers.cb_broadcast(_press("bc:1", src))
        await idle()
        for _ in range(100):  # natija bazadan o'qilgach alohida keladi
            if bot.sent[-1][0] == OWNER:
                break
            await asyncio.sleep(0.02)
        assert sorted(x[0] for x in bot.sent if x[1] == ("copy", OWNER, 77)) == sorted(users)
        assert bot.sent[-1][0] == OWNER and f"{len(users)}/{len(users)}" in bot.sent[-1][1]  # natija
        items, total = await broadcast.history(0)
        assert total == 1 and (items[0].media, items[0].text, items[0].status) == (f"copy:{OWNER}:77", "Rasm <b>izohi</b>", "done")
        e = (await db.get_log(0, action="broadcast"))[0][0]
        assert e["admin_id"] == OWNER and "Rasm izohi" in e["details"] and f"{len(users)} ta" in e["details"]
    run(s)
