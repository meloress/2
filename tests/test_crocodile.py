"""🐊 Krokodil: so'zlar, solishtirish, o'zak, raund (bitta g'olib, 5 soniya ustunlik, vaqt, /stop), almashish, reyting."""
import asyncio
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

from mafia_zone import crocodile as cr, db, moderation, runner, texts
from tests.test_bot import assert_telegram_html

runner.GLOBAL_INTERVAL = 0
runner.GROUP_PER_MIN = 10_000  # testda guruh limiti kutilmasin
BASE = 8_700_000


class Bot:
    id = 1

    def __init__(self):
        self.sent, self.menus, self._id = [], [], 0

    async def send_message(self, chat_id, text, **kw):
        self._id += 1
        if kw.get("ephemeral_message_parameters"):
            return NS(message_id=0, ephemeral_message_id=self._id)
        assert_telegram_html(text)
        self.sent.append((chat_id, text, kw.get("reply_markup")))
        return NS(message_id=self._id)

    async def edit_message_text(self, text, chat_id, message_id, **kw):
        assert_telegram_html(text)
        self.sent.append((chat_id, text, kw.get("reply_markup")))
        return True

    async def set_my_commands(self, commands, scope=None, **kw):
        self.menus.append(("set", scope.chat_id, [c.command for c in commands]))
        return True

    async def delete_my_commands(self, scope=None, **kw):
        self.menus.append(("del", scope.chat_id))
        return True

    async def get_chat_member(self, chat_id, uid):
        return NS(status="member")

    async def set_message_reaction(self, chat_id, message_id, reaction=None, **kw):
        self.menus.append(("react", chat_id, message_id, reaction[0].emoji) + (("big",) if kw.get("is_big") else ()))
        return True


def user(uid, name=None):
    return NS(id=uid, full_name=f"U{uid}" if name is None else name, username=None, is_bot=False)


def chat(cid):
    return NS(id=cid, type="supergroup", title="Krokodil guruh", username=None)


def gmsg(cid, uid, text, bot=None):
    async def answer(t, **kw):
        return await bot.send_message(cid, t)
    return NS(chat=chat(cid), from_user=user(uid), sender_chat=None, text=text, forward_origin=None, via_bot=None,
              bot=bot, answer=answer, reply=answer, message_id=77)


class CQ:
    def __init__(self, cid, uid, data, mid=5):
        self.from_user, self.data, self.answers, self.id = user(uid), data, [], "cq1"
        self.edits = []

        async def edit_text(text, **kw):
            self.edits.append(text)
            return True
        self.message = NS(chat=chat(cid), message_id=mid, edit_text=edit_text)

    async def answer(self, text=None, show_alert=False, **kw):
        self.answers.append((text, show_alert))


def run(coro):
    async def go():
        await db.init()
        await cr.load_words()
        try:
            await coro()
        finally:
            for r in list(cr.ROUNDS.values()):
                if r.task:
                    r.task.cancel()
            cr.ROUNDS.clear()
            cr.AFTER.clear()
    asyncio.run(go())


async def settle(cond=lambda: False, secs=3.0):
    """Fon vazifalari (e'lon, taymer) ishlasin: shart bajarilguncha yoki secs o'tguncha."""
    end = time.monotonic() + secs
    while not cond() and time.monotonic() < end:
        await asyncio.sleep(0.02)
    await asyncio.sleep(0.02)


# ---------- so'zlar va solishtirish ----------
def test_words_file():
    words = cr.file_words()
    assert len(words) >= 1000 and len(set(words)) == len(words)
    assert all(cr.valid_word(w) for w in words), [w for w in words if not cr.valid_word(w)]
    assert not [w for w in words if moderation.is_swear(w)]
    exacts = [cr.exact(w) for w in words]
    assert len(set(exacts)) == len(exacts)  # apostrof bilan ham bir xil bo'lgan ikki so'z yo'q


def test_pick_no_repeat_until_all_used():
    """Hamma so'z bir marta chiqmaguncha takror yo'q; keyin aylana yangidan. Bazadagi tarixdan ham shu holat."""
    old, cr.WORDS = cr.WORDS, ["olma", "anor", "uzum", "behi"]
    try:
        cr.RECENT.pop(-5, None)
        first = [cr.pick(-5) for _ in range(4)]
        assert sorted(first) == sorted(cr.WORDS)
        second = [cr.pick(-5) for _ in range(4)]
        assert sorted(second) == sorted(cr.WORDS)
        assert cr.pick(-5, avoid=cr.WORDS[:3]) == "behi" and cr.RECENT[-5] == {"behi"}
        assert cr.cycle(["olma", "anor", "uzum", "behi", "anor"]) == {"anor"}
        assert cr.cycle(["olma", "anor"]) == {"olma", "anor"}
    finally:
        cr.WORDS = old
        cr.RECENT.pop(-5, None)


def test_matching():
    cr.set_words(["o'rik", "to'y", "toy", "tish yuvmoq", "olma"])
    for g in ["o'rik", "oʻrik", "o’rik", "o‘rik", "O'RIK", " o'rik! ", "orik", "ўрик", "«O`rik»"]:
        assert cr.matches(g, "o'rik"), g
    for g in ["rik", "", "!!!", "o'rik bu meva", "o'rikzor", "o'rikk"]:
        assert not cr.matches(g, "o'rik"), g
    # qo'shimcha, -mi, bitta ortiqcha so'z, fe'l shakli (egasining talabi 2026-12-23)
    for g, w in [("o'riklar", "o'rik"), ("o'rikmi?", "o'rik"), ("bu o'rik", "o'rik"), ("o'rik mi", "o'rik"),
                 ("oriklarni", "o'rik"), ("tish yuvish", "tish yuvmoq"), ("tish yuvmoqmi", "tish yuvmoq"),
                 ("tish cho'tkasini", "tish cho'tkasi"), ("o'qimoq", "o'qish"), ("yugurish", "yugurmoq")]:
        assert cr.matches(g, w), (g, w)
    for g, w in [("tish", "tish yuvmoq"), ("yuvmoq", "tish yuvmoq"), ("o'q", "o'qish"), ("otlar", "ot"),
                 ("bu yerda tish yuvish", "tish yuvmoq"), ("toylar", "to'y"), ("o'lma", "olma"), ("o'lmalar", "olma")]:
        assert not cr.matches(g, w), (g, w)
    assert cr.near("mushk", "mushuk") and cr.near("mushuq", "mushuk") and cr.near("bu mushuk", "mushuk") is False
    assert not cr.near("ot", "it") and not cr.near("kuchuk", "mushuk")
    assert cr.matches("тўй", "to'y") and cr.matches("To'y", "to'y")
    assert not cr.matches("toy", "to'y") and cr.matches("toy", "toy")  # apostrofsiz boshqa so'z: o'tmaydi
    assert not cr.matches("to'y", "toy")
    assert cr.matches("Tish yuvmoq", "tish yuvmoq") and cr.matches("tishyuvmoq", "tish yuvmoq")
    assert cr.matches("ОЛМА", "olma") and not cr.matches("olma olma olma", "olma")
    assert cr.latin("ер елка") == "yer yelka" and cr.latin("телефон") == "telefon"


def test_leaks():
    yes = [("bu olma", "olma"), ("olmalar", "olma"), ("o l m a", "olma"), ("yugurdi", "yugurmoq"),
           ("burni katta", "burun"), ("yuragi", "yurak"), ("kitoblarni", "kitob"), ("otlar chopadi", "ot"),
           ("tishimni", "tish yuvmoq"), ("yuvdim", "tish yuvmoq"), ("O'RIK", "o'rik"), ("ўрикзор", "o'rik")]
    no = [("qizil meva", "olma"), ("ota", "ot"), ("bolalar", "olma"), ("u yugurish emas", "suzmoq"),
          ("yaxshi", "yurak"), ("labirint", "lab")]
    for text, word in yes:
        assert cr.leaks(text, word), (text, word)
    for text, word in no:
        assert not cr.leaks(text, word), (text, word)


def test_since_periods():
    t = datetime(2026, 12, 23, 10, tzinfo=timezone.utc)  # Toshkent: chorshanba 15:00
    assert db.croc_since("d", t) == datetime(2026, 12, 22, 19, tzinfo=timezone.utc)
    assert db.croc_since("w", t) == datetime(2026, 12, 20, 19, tzinfo=timezone.utc)  # dushanba 00:00
    assert db.croc_since("m", t) == datetime(2026, 11, 30, 19, tzinfo=timezone.utc)
    assert db.croc_since("a", t) is None
    late = datetime(2026, 12, 31, 20, tzinfo=timezone.utc)  # Toshkentda allaqachon 1-yanvar
    assert db.croc_since("m", late) == db.croc_since("d", late) == datetime(2026, 12, 31, 19, tzinfo=timezone.utc)


# ---------- raund ----------
def test_round_one_winner_priority_and_rating():
    async def t():
        bot, cid, host, a, b, c = Bot(), -870_001, BASE + 1, BASE + 2, BASE + 3, BASE + 4
        cr.CROC.add(cid)
        cr.set_words(["olma"])
        assert await cr.start(bot, chat(cid), user(host)) is None
        await settle(lambda: bot.sent)
        r = cr.ROUNDS[cid]
        assert r.word == "olma" and "so'zni tushuntiradi" in bot.sent[-1][1]
        assert texts.croc_busy(1).split("!")[0] in await cr.start(bot, chat(cid), user(a))  # ikkinchi raund yo'q
        # boshlovchi tugmalari: begona ko'rmaydi, boshlovchi ko'radi
        q = CQ(cid, a, f"cr:see:{r.id}")
        await cr.cb_croc(q, bot)
        assert q.answers == [(texts.CROC_NOT_YOURS, True)]
        q = CQ(cid, host, f"cr:see:{r.id}")
        await cr.cb_croc(q, bot)
        assert q.answers == [("olma", True)]  # faqat so'zning o'zi
        kb = [x for x in bot.sent if "tushuntiradi" in x[1]][-1][2]
        assert [[b.callback_data for b in row] for row in kb.inline_keyboard] == [[f"cr:see:{r.id}"], [f"cr:new:{r.id}"]]
        assert not await cr.on_text(gmsg(cid, a, "olma"), bot) and cid in cr.ROUNDS  # boshlovchi hali yozmagan
        assert not await cr.on_text(gmsg(cid, host, "qizil meva"), bot) and cr.ROUNDS[cid].talked
        assert not await cr.on_text(gmsg(cid, a, "nok"), bot)  # noto'g'ri
        assert not await cr.on_text(gmsg(cid, a, "olmq"), bot) and cid in cr.ROUNDS  # yaqin: 🔥, bir marta
        assert not await cr.on_text(gmsg(cid, a, "olmw"), bot)
        await asyncio.sleep(0.05)
        assert [m for m in bot.menus if m[0] == "react"] == [("react", cid, 77, "🔥")]
        n = len(bot.sent)
        got = await asyncio.gather(cr.on_text(gmsg(cid, a, "Olma!"), bot), cr.on_text(gmsg(cid, b, "olma"), bot))
        assert got == [True, False] and cid not in cr.ROUNDS  # bir vaqtda ikki to'g'ri javob - bitta g'olib
        await asyncio.sleep(0.05)  # g'olib xabariga bitta katta 🎉 reaksiya
        assert [m for m in bot.menus if m[0] == "react"][1:] == [("react", cid, 77, "🎉", "big")]
        won = [x for x in bot.sent[n:] if "taxmin qildi" in x[1]]
        assert len(won) == 1 and "U" + str(a) in won[0][1]
        assert won[0][2].inline_keyboard[0][0].callback_data == "cr:host"
        # 5 soniya: faqat g'olib; boshqasi kutadi
        q = CQ(cid, c, "cr:host")
        await cr.cb_croc(q, bot)
        assert "5 soniya" in q.answers[0][0] or "soniya bor" in q.answers[0][0]
        assert cid not in cr.ROUNDS
        q = CQ(cid, a, "cr:host")
        await cr.cb_croc(q, bot)
        assert cr.ROUNDS[cid].host == a and "Siz boshlovchisiz" in q.answers[0][0]
        # g'olib boshlovchi: o'zi so'zni yozsa raund bekor, ball yo'q
        assert await cr.on_text(gmsg(cid, a, "olmalarni yaxshi ko'raman"), bot)
        assert cid not in cr.ROUNDS and "aytib yubordi" in bot.sent[-1][1]
        # bekor bo'lgach ustunlik yo'q: istalgan odam boshlaydi
        assert await cr.start(bot, chat(cid), user(c)) is None
        rows = await db.croc_board("g", cid)
        assert rows == [(a, f"U{a}", 1)]
        assert await db.croc_board("h", cid) == [(host, f"U{host}", 1)]
        st = await db.croc_stats(a, cid)
        assert st["chat"] == (1, 0, 1) and st["place"] == 1  # boshlovchi bo'ldi (bekor), topdi 1
        text, kb = await cr.rating("c", "g", "a", cid)
        assert f"U{a}" in text and "Guruh reytingi" in text
        assert [b.text for b in kb.inline_keyboard[1]][-1] == "✅ Hammasi"
        q = CQ(cid, b, "cr:r:c:h:w")
        await cr.cb_croc(q, bot)
        assert "Boshlovchilar" in bot.sent[-1][1] and f"U{host}" in bot.sent[-1][1]
        text, _ = await cr.rating("h", "g", "d", cid)
        assert "Krokodil guruh" in text and "<b>2</b>" in text
    run(t)


def test_new_word_unlimited_stop_and_timeout():
    async def t():
        bot, cid, host, a = Bot(), -870_002, BASE + 11, BASE + 12
        cr.CROC.add(cid)
        cr.set_words(["olma", "nok", "behi", "anor", "uzum", "gilos"])
        await cr.start(bot, chat(cid), user(host))
        r = cr.ROUNDS[cid]
        seen = {r.word}
        for _ in range(5):  # cheklovsiz; ro'yxatdagi hamma so'z ko'rsatilguncha takrorlanmaydi
            q = CQ(cid, host, f"cr:new:{r.id}")
            await cr.cb_croc(q, bot)
            assert r.word not in seen and q.answers == [(r.word, True)]
            seen.add(r.word)
        for _ in range(20):  # so'zlar tugagach ham ishlayveradi
            q = CQ(cid, host, f"cr:new:{r.id}")
            await cr.cb_croc(q, bot)
            assert q.answers[0][0] in seen and r.changes >= 5
        assert not await cr.on_text(gmsg(cid, a, sorted(seen - {r.word})[0]), bot)  # eski so'z endi to'g'ri emas
        # /stop: boshlovchi ham, admin ham emas - yo'q
        await cr.cmd_stop(gmsg(cid, a, "/stop", bot), bot)
        assert cid in cr.ROUNDS
        await cr.cmd_stop(gmsg(cid, host, "/stop", bot), bot)
        assert cid not in cr.ROUNDS and "to'xtatildi" in bot.sent[-1][1] and bot.sent[-1][2] is None
        # vaqt tugadi
        await cr.start(bot, chat(cid), user(host))
        r = cr.ROUNDS[cid]
        await cr.end(bot, r, "expired")
        assert "Vaqt tugadi" in bot.sent[-1][1] and cid not in cr.ROUNDS
        # boshlovchi IDLE_SEC jim - raund tugaydi, guruh reytingida hisoblanmaydi
        old_idle, cr.IDLE_SEC = cr.IDLE_SEC, 0.3
        try:
            await cr.start(bot, chat(cid), user(host))
            await asyncio.sleep(0.2)
            await cr.on_text(gmsg(cid, host, "salom"), bot)  # yozdi - hisob qaytadan
            await asyncio.sleep(0.2)
            assert cid in cr.ROUNDS
            await settle(lambda: any("hech narsa yozmadi" in x[1] for x in bot.sent))
            idle = [x for x in bot.sent if "hech narsa yozmadi" in x[1]]
            assert cid not in cr.ROUNDS and idle[-1][2].inline_keyboard[0][0].callback_data == "cr:host"
        finally:
            cr.IDLE_SEC = old_idle
        # "Yangi so'z" jimlik hisobini qaytadan boshlaydi, "So'zni ko'rish" - yo'q; taxminlar baribir yopiq
        await cr.start(bot, chat(cid), user(host))
        r2 = cr.ROUNDS[cid]
        r2.last = old = time.time() - 50
        await cr.cb_croc(CQ(cid, host, f"cr:see:{r2.id}"), bot)
        await cr.cb_croc(CQ(cid, a, f"cr:new:{r2.id}"), bot)  # begona bosdi
        assert r2.last == old
        await cr.cb_croc(CQ(cid, host, f"cr:new:{r2.id}"), bot)
        assert time.time() - r2.last < 5 and not r2.talked
        await cr.end(bot, r2, "stopped")
        q = CQ(cid, host, f"cr:see:{r.id}")  # tugagan raund tugmasi
        await cr.cb_croc(q, bot)
        assert q.answers == [(texts.CROC_ENDED, True)]
        rows = {x.id: x.status for x in await db.croc_active()}
        assert r.id not in rows
    run(t)


def test_restore_continues_and_expires():
    async def t():
        bot, cid, old_cid, host = Bot(), -870_003, -870_004, BASE + 21
        for c in (cid, old_cid):
            await db.group_settings(c, "g")
            await db.save_group_settings(c, {**await db.group_settings(c), "game_mode": "croc"})
        await db.upsert_user(host, "", None)  # ismsiz - «O'yinchi»
        fresh = await db.croc_start(cid, host, "olma")
        stale = await db.croc_start(old_cid, host, "nok")
        await db.croc_set(stale, started_at=db.now() - timedelta(seconds=cr.ROUND_SEC + 5))
        cr.CROC.clear()
        await cr.restore(bot)
        await settle(lambda: any("nok" in x[1] for x in bot.sent) and any(m[1] == cid for m in bot.menus))
        assert {cid, old_cid} <= cr.CROC and cr.ROUNDS[cid].id == fresh and old_cid not in cr.ROUNDS
        assert any("Vaqt tugadi" in x[1] and "nok" in x[1] for x in bot.sent)
        assert ("set", cid, [c.command for c in cr.COMMANDS]) in bot.menus
        assert await cr.on_text(gmsg(cid, BASE + 22, "olma"), bot)
        last = bot.sent[-1][1]  # faqat bosiladigan ism + "so'zini taxmin qildi", boshlovchi yozilmaydi
        assert last.startswith(f'🎉 <a href="tg://user?id={BASE + 22}">') and last.endswith("so'zini taxmin qildi!")
        assert str(host) not in last
        assert "@ali_uz" in cr._mention(1, "\u200b", "ali_uz") and "O&#x27;yinchi" in cr._mention(1, "", None)
        assert "Vali" in cr._mention(1, "Vali", "ali_uz")
    run(t)


def test_switch_modes_and_menus():
    async def t():
        bot, cid = Bot(), -870_005
        s = await db.group_settings(cid, "g")
        cr.CROC.discard(cid)
        runner.RUNNERS[cid] = object()  # mafiya ro'yxati ochiq
        try:
            assert await cr.switch(bot, cid, s) == texts.CROC_BUSY_MAFIA and cid not in cr.CROC
        finally:
            runner.RUNNERS.pop(cid)
        assert await cr.switch(bot, cid, s) is None
        assert cid in cr.CROC and (await db.group_settings(cid))["game_mode"] == "croc"
        assert bot.menus[-1] == ("set", cid, [c.command for c in cr.COMMANDS]) and "Sirli so'z yoqildi" in bot.sent[-1][1]
        await cr.start(bot, chat(cid), user(BASE + 31))
        assert await cr.switch(bot, cid, s) == texts.CROC_BUSY_CROC and cid in cr.CROC
        await cr.end(bot, cr.ROUNDS[cid], "stopped")
        assert await cr.switch(bot, cid, s) is None
        assert cid not in cr.CROC and (await db.group_settings(cid))["game_mode"] == "mafia"
        assert bot.menus[-1] == ("del", cid) and "Mafiya qaytdi" in bot.sent[-1][1]
        assert await cr.start(bot, chat(cid), user(BASE + 31)) == texts.CROC_NOT_HERE
        assert cid not in await db.croc_mode_chats()
    run(t)


def test_migrate_moves_rounds_and_rating():
    async def t():
        bot, old, new, host, a = Bot(), -870_006, -1_000_870_006, BASE + 41, BASE + 42
        cr.CROC.add(old)
        cr.set_words(["olma"])
        await cr.start(bot, chat(old), user(host))
        await cr.on_text(gmsg(old, host, "qizil meva"), bot)
        await db.move_chat(old, new)
        await cr.move(bot, old, new)
        assert new in cr.CROC and old not in cr.CROC and cr.ROUNDS[new].chat == new
        assert await cr.on_text(gmsg(new, a, "olma"), bot)
        assert await db.croc_board("g", new) == [(a, f"U{a}", 1)]
    run(t)


def test_all_texts_are_valid_html():
    for t in [texts.CROC_ON, texts.CROC_OFF, texts.CROC_RULES, texts.CROC_HELP, texts.croc_round("<b>A</b>"),
              texts.croc_guessed("A", "<x&y>"), texts.croc_timeout("a<b"), texts.croc_leak("A", "b>c"),
              texts.croc_stopped("&"), texts.croc_board("T", "s", []), texts.croc_board("T", "s", ["a — <b>1</b>"]),
              texts.croc_stats("A", {"chat": (1, 2, 3), "all": (4, 5, 6), "place": 2})]:
        assert_telegram_html(t)
    for t in [texts.croc_word("mikroto'lqinli pech", True), texts.CROC_NOT_YOURS,
              texts.croc_first(5), texts.croc_busy(299), texts.CROC_ENDED]:
        assert len(t) <= 200  # alert chegarasi


def test_dispatcher_croc_group_blocks_mafia_and_plays():
    """Haqiqiy aiogram Dispatcher (routerlar __main__ dagi tartibda): krokodil guruhida /game ishlamaydi va o'chiriladi,
    /start raund ochadi, to'g'ri javob g'olib; mafiya guruhida krokodil buyrug'i - «yoqilmagan»."""
    from datetime import datetime as dt
    from aiogram import Bot as ABot, Dispatcher
    from aiogram.client.session.base import BaseSession
    from aiogram.types import Chat, Message, MessageEntity, Update, User
    from mafia_zone import handlers

    class Session(BaseSession):
        def __init__(self):
            super().__init__()
            self.calls = []

        async def make_request(self, bot, method, timeout=None):
            self.calls.append(method)
            name = type(method).__name__
            if name == "GetMe":
                return User(id=1, is_bot=True, first_name="Bot", username="TestBot")
            if name == "SendMessage":
                return Message(message_id=len(self.calls), date=dt.now(), text=method.text,
                               chat=Chat(id=method.chat_id, type="supergroup"))
            return True

        async def stream_content(self, *a, **kw):
            raise NotImplementedError

        async def close(self):
            pass

    def upd(cid, uid, text, n):
        ent = [MessageEntity(type="bot_command", offset=0, length=len(text.split()[0]))] if text.startswith("/") else None
        return Update(update_id=n, message=Message(
            message_id=100 + n, date=dt.now(), text=text, entities=ent,
            chat=Chat(id=cid, type="supergroup", title="Krokodil guruh"),
            from_user=User(id=uid, is_bot=False, first_name=f"Ali{uid}")))

    async def t():
        sess = Session()
        bot = ABot("42:TEST", session=sess)
        dp = Dispatcher()
        dp.include_router(moderation.router)
        cr.router.message.middleware(handlers.need_rights)
        dp.include_router(cr.router)
        dp.include_router(handlers.router)
        cid, mafia, host, a = -870_010, -870_011, BASE + 51, BASE + 52
        handlers._RIGHTS_OK.update({cid, mafia})
        cr.CROC.add(cid)
        cr.set_words(["olma"])
        sent = lambda: [m for m in sess.calls if type(m).__name__ == "SendMessage"]
        deleted = lambda: [m.message_id for m in sess.calls if type(m).__name__ == "DeleteMessage"]

        await dp.feed_update(bot, upd(cid, host, "/game", 1))
        assert cid not in runner.RUNNERS  # mafiya ro'yxati ochilmadi
        eph = [m for m in sent() if m.ephemeral_message_parameters]
        assert eph and eph[-1].text == texts.CROC_MAFIA_HERE and 101 in deleted()

        await dp.feed_update(bot, upd(cid, host, "/start", 2))
        await settle(lambda: any("tushuntiradi" in m.text for m in sent()))
        assert cr.ROUNDS[cid].host == host and 102 in deleted()
        await dp.feed_update(bot, upd(cid, host, "qizil meva", 9))  # boshlovchi tushuntiradi
        await dp.feed_update(bot, upd(cid, a, "O'lma", 3))  # noto'g'ri - jim
        assert cid in cr.ROUNDS
        await dp.feed_update(bot, upd(cid, a, "olma", 4))
        assert cid not in cr.ROUNDS and "taxmin qildi" in sent()[-1].text and 104 not in deleted()

        await dp.feed_update(bot, upd(mafia, a, "/rating", 5))
        assert sent()[-1].text == texts.CROC_NOT_HERE and 105 in deleted()
        await dp.feed_update(bot, upd(mafia, a, "olma", 6))  # mafiya guruhida oddiy xabar - hech narsa
        assert sent()[-1].text == texts.CROC_NOT_HERE

        # birinchi yozgan g'olib: birinchisining moderatsiya sozlamalari bazadan sekin kelsa ham (kesh eskirgan payt)
        cid2, b = -870_012, BASE + 53
        cr.CROC.add(cid2)
        handlers._RIGHTS_OK.add(cid2)
        await dp.feed_update(bot, upd(cid2, host, "/start", 20))
        await settle(lambda: cid2 in cr.ROUNDS)
        await dp.feed_update(bot, upd(cid2, host, "qizil meva", 21))
        rid, real, delays = cr.ROUNDS[cid2].id, db.group_settings, [0.3]

        async def slow(*args, **kw):
            await asyncio.sleep(delays.pop() if delays else 0)
            return await real(*args, **kw)
        moderation.forget(cid2)
        db.group_settings = slow
        try:
            await asyncio.gather(dp.feed_update(bot, upd(cid2, a, "olma", 22)), dp.feed_update(bot, upd(cid2, b, "olma", 23)))
        finally:
            db.group_settings = real
        assert not delays and cid2 not in cr.ROUNDS
        won = [m.text for m in sent() if m.chat_id == cid2 and "taxmin qildi" in m.text]
        assert len(won) == 1 and str(a) in won[0] and str(b) not in won[0]
    run(t)


def test_settings_button_switches_mode():
    """/settings → «🎮 O'yin» tugmasi: admin almashtiradi; mafiya o'yini ochiq bo'lsa - rad."""
    from mafia_zone import config, handlers

    class SBot(Bot):
        async def get_chat_member(self, chat_id, uid):
            return NS(status="administrator")

        async def edit_ephemeral_message_text(self, **kw):
            return True

    async def t():
        bot, cid, admin = SBot(), -870_020, BASE + 61
        await db.group_settings(cid, "g")
        assert "O'yin" in handlers.settings_kb(await db.group_settings(cid)).inline_keyboard[0][0].text
        q = CQ(cid, admin, "s:mode")
        q.bot = bot
        await handlers.cb_settings(q, bot)
        assert cid in cr.CROC and (await db.group_settings(cid))["game_mode"] == "croc"
        assert "Sirli so'z" in handlers.settings_text(await db.group_settings(cid)) and "Sirli so'z" in q.edits[-1]
        q = CQ(cid, admin, "s:mode")
        q.bot = bot
        cr.ROUNDS[cid] = NS(task=None)  # raund ketyapti
        try:
            await handlers.cb_settings(q, bot)
        finally:
            cr.ROUNDS.pop(cid)
        assert cid in cr.CROC
        await handlers.cb_settings(q, bot)
        assert cid not in cr.CROC and (await db.group_settings(cid))["game_mode"] == "mafia"
        assert config.DEFAULT_SETTINGS["game_mode"] == "mafia"
    run(t)
