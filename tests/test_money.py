"""/send: o'tkazish va tarqatish. Pul hech qachon yo'qolmasin, ikki marta berilmasin."""
import asyncio
import sqlite3
from datetime import timedelta
from types import SimpleNamespace

import pytest

from mafia_zone import config, db, handlers, pro, runner, texts

runner.GLOBAL_INTERVAL = 0
runner.GROUP_PER_MIN = 10 ** 9
BASE = 7_000_000


async def mkuser(uid: int, dollars: int) -> None:
    await db.upsert_user(uid, f"u{uid}", None)
    u = await db.get_user(uid)
    await db.add_balance(uid, dollars - u.dollars)


async def set_games(uid: int, games: int) -> None:
    from sqlalchemy import update
    async with db.Session.begin() as s:
        await s.execute(update(db.User).where(db.User.telegram_id == uid).values(games=games))


async def played(uid: int, n: int = 1, chat: int = -5, days_ago: float = 0, status: str = "finished",
                 state: dict | None = None) -> None:
    """uid shu guruhda n ta o'yin o'ynagan, ular days_ago kun oldin tugagan (db.finish_game yozadigan qatorlar)."""
    async with db.Session.begin() as s:
        rows = [db.GameRow(chat_id=chat, status=status, state=state or {}, finished_at=db.now() - timedelta(days=days_ago))
                for _ in range(n)]
        s.add_all(rows)
        await s.flush()
        s.add_all([db.GamePlayer(game_id=g.id, user_id=uid, chat_id=chat, role="tinch", team="town", alive=True, won=False)
                   for g in rows])


async def bal(uid: int) -> int:
    return (await db.get_user(uid)).dollars


def run(coro):
    async def go():
        await db.init()
        return await coro
    return asyncio.run(go())


def test_transfer():
    async def t():
        a, b = BASE + 1, BASE + 2
        await mkuser(a, 150)
        await mkuser(b, 0)
        assert await db.transfer(a, b, 100)
        assert (await bal(a), await bal(b)) == (50, 100)
        assert not await db.transfer(a, b, 51)  # yetmaydi
        assert not await db.transfer(a, a, 10)  # o'ziga
        assert not await db.transfer(a, BASE + 999, 10)  # qabul qiluvchi yo'q
        assert await bal(a) == 50  # hech narsa yo'qolmadi
    run(t())


def test_giveaway_claims_and_concurrency():
    async def t():
        s = BASE + 10
        await mkuser(s, 100)
        assert await db.create_giveaway(-1, s, 10, 11) is None  # 110 > 100
        gid = await db.create_giveaway(-1, s, 10, 10)
        assert await bal(s) == 0
        assert await db.claim(gid, s) is None  # o'zi ololmaydi
        users = [BASE + 100 + i for i in range(50)]
        for u in users:
            await mkuser(u, 0)
        res = await asyncio.gather(*(db.claim(gid, u) for u in users + users))  # har biri 2 marta
        assert sum(r is not None for r in res) == 10
        assert sum([await bal(u) for u in users]) == 100  # jami taqsimlangan = yechilgan
        assert all(b in (0, 10) for b in [await bal(u) for u in users])
        assert (await db.get_giveaway(gid)).left == 0
        takers = await db.giveaway_takers(gid)
        got = [u for u, r in zip(users + users, res) if r is not None]
        assert len(takers) == 10 and {u for u, _ in takers} == set(got)
        text = texts.giveaway("Ali", s, 10, 10, takers)
        assert "100</b> 💵 ulashmoqda" in text and "10. " in text and "- 10💵" in text
    run(t())


def test_group_commands_deleted():
    async def t():
        me = SimpleNamespace(username="MafiaZoneBot")
        bot = SimpleNamespace(me=lambda: asyncio.sleep(0, me))
        async def handler(m, d):
            return "ok"
        for text, chat, gone in [("/game", "group", True), ("/game@mafiazonebot x", "supergroup", True),
                                 ("/start@OtherBot", "group", False), ("salom", "group", False),
                                 ("/profile", "private", False)]:
            deleted = []
            async def delete():
                deleted.append(1)
            m = SimpleNamespace(text=text, chat=SimpleNamespace(type=chat), delete=delete)
            assert await handlers.drop_commands(handler, m, {"bot": bot}) == "ok"
            assert bool(deleted) == gone, text
    run(t())


def test_channel_commands_ignored():
    """Guruhda kanal nomidan yozib bo'lmaydi (o'chiriladi, ogohlantirish 30 s da 1 marta);
    yashirin admin (guruh nomidan) va ulangan kanalning avtomatik posti o'tadi."""
    async def t():
        handlers._CHANNEL_WARN.clear()
        bot = FakeBot()
        bot.me = lambda: asyncio.sleep(0, SimpleNamespace(username="MafiaZoneBot"))
        async def handler(m, d):
            return "ok"
        for text, sc, auto, ok in [("/couple @x", -100777, None, False), ("salom", -100777, None, False),
                                   ("/game", -5, None, True), ("post", -100888, True, True)]:
            deleted = []
            async def delete():
                deleted.append(1)
            m = SimpleNamespace(text=text, chat=SimpleNamespace(id=-5, type="supergroup"),
                                sender_chat=SimpleNamespace(id=sc), is_automatic_forward=auto, delete=delete)
            assert (await handlers.drop_commands(handler, m, {"bot": bot}) == "ok") == ok, text
            assert bool(deleted) == (not ok or text.startswith("/")), text
            assert await handlers._user(m) is None  # soxta umumiy foydalanuvchi profil bo'lmaydi
        assert bot.sent == [texts.AS_CHANNEL]  # ikkinchi kanal xabariga qayta yozilmadi
    run(t())


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kw):
        self.sent.append(text)
        return SimpleNamespace(message_id=1)

    async def pin_chat_message(self, chat_id, message_id, **kw):
        self.pinned = getattr(self, "pinned", []) + [message_id]

    async def unpin_chat_message(self, chat_id, message_id=None):
        self.unpinned = getattr(self, "unpinned", []) + [message_id]


def fake_msg(uid, reply_uid=None):
    deleted = []

    async def delete():
        deleted.append(True)

    user = lambda i: SimpleNamespace(id=i, full_name=f"u{i}", username=None, is_bot=False)
    reply = SimpleNamespace(from_user=user(reply_uid)) if reply_uid else None
    answered = []

    async def answer(text, **kw):
        answered.append(text)
    return SimpleNamespace(from_user=user(uid), chat=SimpleNamespace(id=-5), reply_to_message=reply,
                           delete=delete, answer=answer, answered=answered), deleted


def test_send_command():
    async def t():
        a, b = BASE + 500, BASE + 501
        await mkuser(a, 100)
        await set_games(a, 0)
        bot = FakeBot()
        cmd = lambda args: SimpleNamespace(args=args)

        m, deleted = fake_msg(a, reply_uid=b)  # reply + /send 30
        await handlers.cmd_send(m, bot, cmd("30"))
        assert not deleted and await bal(a) == 70 and await bal(b) == 30

        n = len(bot.sent)
        for args in ("500", "abc", "0", "-5", "", "1 2 3"):  # yetmaydi yoki noto'g'ri: guruhga hech narsa chiqmaydi
            m, _ = fake_msg(a, reply_uid=b)
            await handlers.cmd_send(m, bot, cmd(args))
            assert len(bot.sent) == n and await bal(a) == 70, args
            # yetmasa - faqat yozganga aytiladi (avval jim qolardi: "ishlamayapti" deb o'ylashardi)
            assert m.answered == ([texts.NO_MONEY] if args == "500" else []), args
        m, _ = fake_msg(a, reply_uid=b)
        await handlers.cmd_send(m, bot, cmd("500 10"))  # tarqatmaga ham yetmaydi
        assert m.answered == [texts.NO_MONEY] and await bal(a) == 70
        m, _ = fake_msg(a)
        m.reply_to_message = SimpleNamespace(from_user=SimpleNamespace(id=b, full_name="t", username=None, is_bot=False),
                                             forum_topic_created=SimpleNamespace(name="Mafia"))
        await handlers.cmd_send(m, bot, cmd("5"))  # mavzuli guruh: mavzu sarlavhasi reply emas -> tarqatma, b ga o'tkazma emas
        assert await bal(a) == 65 and await bal(b) == 30 and "ulashmoqda" in bot.sent[-1]
        n = len(bot.sent)
        m, deleted = fake_msg(a)  # reply'siz bitta son: bitta kishi hammasini oladi
        await handlers.cmd_send(m, bot, cmd("5"))
        assert not deleted and await bal(a) == 60 and "5</b> 💵 ulashmoqda" in bot.sent[-1]
        assert bot.pinned  # tarqatma qadaldi

        n = len(bot.sent)
        m, deleted = fake_msg(a)  # /send 60 6 -> 10 ulush
        await handlers.cmd_send(m, bot, cmd("60 6"))
        assert not deleted and await bal(a) == 0 and len(bot.sent) == n + 1 and "60</b>" in bot.sent[-1]

        m, deleted = fake_msg(a)  # endi pul yo'q
        await handlers.cmd_send(m, bot, cmd("10 1"))
        assert len(bot.sent) == n + 1 and m.answered == [texts.NO_MONEY]
    run(t())


def test_couple_flow():
    async def t():
        a, b, c = BASE + 700, BASE + 701, BASE + 702
        for u in (a, b, c):
            await mkuser(u, 0)
        await db.upsert_user(b, "Bek", "BekUZ")
        bot = FakeBot()
        bot.edited = []

        async def edit_message_text(text, chat_id, message_id, **kw):
            bot.edited.append(text)
        bot.edit_message_text = edit_message_text
        cmd = lambda args=None: SimpleNamespace(args=args)

        m, _ = fake_msg(a)
        replies = []

        async def reply(text, **kw):
            replies.append(text)
        m.reply, m.entities = reply, None
        await handlers.cmd_couple(m, bot, cmd())  # nishonsiz
        assert replies[-1] == texts.COUPLE_HOW
        await handlers.cmd_couple(m, bot, cmd("@bekuz"))  # username bo'yicha
        assert "para bo'lish so'rovini" in bot.sent[-1]

        def cq(uid, yes):
            answers = []

            async def answer(text=None, **kw):
                answers.append(text)
            return SimpleNamespace(data=f"cp:{a}:{b}:{yes}", from_user=SimpleNamespace(
                id=uid, full_name=f"u{uid}", username=None), message=SimpleNamespace(
                chat=SimpleNamespace(id=-5), message_id=1), answer=answer), answers

        q, ans = cq(c, 1)  # begona bosa olmaydi
        await handlers.cb_couple(q, bot)
        assert ans == [texts.COUPLE_NOT_YOU] and await db.partner(a) is None
        q, _ = cq(b, 0)
        await handlers.cb_couple(q, bot)
        assert "rad etdi" in bot.edited[-1] and await db.partner(a) is None
        q, _ = cq(b, 1)
        await handlers.cb_couple(q, bot)
        assert "endi para" in bot.edited[-1] and await db.partner(a) == b and await db.partner(b) == a
        assert not await db.make_couple(c, b)  # b band
        await handlers.cmd_mycouple(m)
        assert replies[-1].count("❤️") == 2
        await handlers.cmd_uncouple(m)
        assert "bekor qilindi" in replies[-1] and await db.partner(b) is None
        await handlers.cmd_uncouple(m)
        assert replies[-1] == texts.COUPLE_NONE
    run(t())


def test_game_reward_win_40_lose_0():
    async def t():
        w, l = BASE + 950, BASE + 951
        await mkuser(w, 0)
        await mkuser(l, 0)
        gid = await db.create_game(-950, {})
        await db.finish_game(gid, -950, "finished", "town", [(w, "tinch", "town", True, True),
                                                               (l, "don", "mafia", False, False)])
        assert await bal(w) == 40 and await bal(l) == 0
    run(t())


def test_concurrent_buys_and_new_users():
    async def t():
        u = BASE + 800
        await mkuser(u, 10 * config.SHOP["shield"])
        res = await asyncio.gather(*(db.buy(u, "shield") for _ in range(15)))
        inv = {i.item: i.qty for i in await db.inventory(u)}
        assert sum(res) == 10 and inv["shield"] == 10 and await bal(u) == 0  # 10 ta narxi
        await db.change_item(u, "shield", -50)  # manfiyga tushmaydi
        assert {i.item: i.qty for i in await db.inventory(u)}["shield"] == 10
        await asyncio.gather(*(db.upsert_user(BASE + 900, "yangi", None) for _ in range(10)))  # xatosiz
        assert await db.get_user(BASE + 900)
        await asyncio.gather(*(db.group_settings(-424242, "g") for _ in range(10)))
    run(t())


def test_one_test_leaves_nothing_in_the_database_for_the_next():
    """Test tugab event loop yopilganda fon ishi bazani o'qiyotgan bo'lsa ham baza qulfda qolmaydi, ulanish kutgan
    navbat esa keyingi testning loop'ida ham ishlaydi (conftest.run)."""
    from sqlalchemy import text
    slow = text("SELECT name, (WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n LIMIT 400000)"
                " SELECT count(*) FROM n) FROM sqlite_master")

    async def read(q):
        async with db.Session() as s:
            await s.execute(q)

    async def cut():
        await db.init()
        asyncio.create_task(read(slow))
        await asyncio.sleep(0.03)  # o'qish boshlandi, birinchi qator hali kelmadi

    async def crowd():
        await asyncio.gather(*(read(text("SELECT 1")) for _ in range(40)))  # ulanishlar yetmaydi: navbat kutiladi
    asyncio.run(cut())
    con = sqlite3.connect(db.engine.url.database, timeout=0)
    con.execute("BEGIN EXCLUSIVE")  # kimdir hali o'qiyotgan bo'lsa: database is locked
    con.close()
    for _ in range(2):
        asyncio.run(crowd())


def test_begin_allowed_for_admins_and_opener():
    async def t():
        started, said = [], []
        r = SimpleNamespace(game=None, opener=BASE + 900, force_start=lambda: started.append(1))
        bot = SimpleNamespace(get_chat_member=lambda c, u: asyncio.sleep(0, SimpleNamespace(
            status="administrator" if u == BASE + 901 else "member")))
        handlers.RUNNERS[-77] = r
        try:
            for uid, ok in ((BASE + 900, True), (BASE + 901, True), (BASE + 902, False)):
                async def answer(text):
                    said.append(text)
                m = SimpleNamespace(chat=SimpleNamespace(id=-77), from_user=SimpleNamespace(id=uid), answer=answer)
                n = len(started)
                await handlers.cmd_begin(m, bot)
                assert (len(started) > n) == ok, uid
            assert said == [texts.ONLY_STARTER]
        finally:
            handlers.RUNNERS.pop(-77, None)
    run(t())


def test_roles_menu_buttons():
    """🎭 Rollar: 3 rangli jamoa sarlavhasi, har rol tugma (3 tadan), bosilsa vazifasi va Orqaga (m:rules)."""
    from mafia_zone.engine.roles import ROLES
    kb = handlers.role_menu_kb()
    heads = [row[0] for row in kb.inline_keyboard if row[0].callback_data == "rl:-"]
    assert [b.style for b in heads] == ["primary", "danger", "success"]
    codes = [b.callback_data[3:] for row in kb.inline_keyboard for b in row if b.callback_data.startswith("rl:")
             and b.callback_data != "rl:-"]
    assert sorted(codes) == sorted(ROLES) and all(len(row) <= 3 for row in kb.inline_keyboard)
    assert kb.inline_keyboard[-1][0].callback_data == "m:home"

    async def t():
        edits = []

        async def edit_text(text, reply_markup=None, **kw):
            edits.append((text, reply_markup))

        async def answer(*a, **kw):
            pass
        await handlers.cb_role_info(SimpleNamespace(data="rl:doktor", message=SimpleNamespace(edit_text=edit_text),
                                                    answer=answer))
        text, kb2 = edits[-1]
        assert ROLES["doktor"].about in text and kb2.inline_keyboard[0][0].callback_data == "m:rules"
    asyncio.run(t())


def test_menu_sections_have_back_button():
    async def t():
        edits = []
        async def edit_text(text, reply_markup=None, **kw):
            edits.append((text, reply_markup))
        async def answer(*a, **kw):
            pass
        runner.BOT_USERNAME = "AdmiralMafiaBot"
        for what in ("rules", "top", "shop", "profile", "home"):
            u = SimpleNamespace(id=BASE + 950, full_name="Ali", username=None, is_bot=False)
            cq = SimpleNamespace(data=f"m:{what}", from_user=u, message=SimpleNamespace(edit_text=edit_text), answer=answer)
            await handlers.cb_menu(cq)
            rows = edits[-1][1].inline_keyboard
            cbs = [b.callback_data for row in rows for b in row]
            back = "m:back" if what == "shop" else "m:home"  # do'kon: kelgan joyiga qaytadi
            assert (back in cbs) == (what != "home"), what
        # profil -> Do'kon -> Orqaga = profil; bosh menyu -> Do'kon -> Orqaga = bosh menyu
        for start in ("profile", "home"):
            for d in (f"m:{start}", "m:shop", "m:back"):
                await handlers.cb_menu(SimpleNamespace(data=d, from_user=u, message=SimpleNamespace(edit_text=edit_text),
                                                       answer=answer))
            cbs = [b.callback_data for row in edits[-1][1].inline_keyboard for b in row]
            assert ("m:profile" in cbs) == (start == "home") and ("m:pay" in cbs) == (start == "profile"), start
    run(t())


def test_extend_default_custom_cap_and_rights():
    import time as _t

    async def t():
        said = []

        async def answer(text):
            said.append(text)
        base = _t.time()
        r = SimpleNamespace(game=None, lobby_deadline=base, lobby_dirty=False, opener=BASE + 1200)
        r.extend = lambda secs=60: setattr(r, "lobby_deadline", r.lobby_deadline + secs)
        bot = SimpleNamespace(get_chat_member=lambda c, u: asyncio.sleep(0, SimpleNamespace(status="member")))
        handlers.RUNNERS[-78] = r
        msg = lambda uid: SimpleNamespace(chat=SimpleNamespace(id=-78), from_user=SimpleNamespace(id=uid),
                                          sender_chat=None, answer=answer)
        try:
            await handlers.cmd_extend(msg(BASE + 1201), bot, SimpleNamespace(args="5"))  # begona: ruxsat yo'q
            assert r.lobby_deadline == base and said[-1] == texts.ONLY_STARTER_EXTEND
            # son - daqiqa: /extend = 1, /extend 5 = 5, noto'g'ri son = 1; jami 10 daqiqa cheklovi yo'q
            for args, added in ((None, 60), ("5", 360), ("abc", 420), ("20", 1620)):
                await handlers.cmd_extend(msg(BASE + 1200), bot, SimpleNamespace(args=args))
                assert r.lobby_deadline - base == added, args
            await handlers.cmd_extend(msg(BASE + 1200), bot, SimpleNamespace(args="99999"))
            assert r.lobby_deadline - base == 1620 + handlers.EXTEND_MAX_MIN * 60  # bitta buyruq ko'pi bilan 60 daq
        finally:
            handlers.RUNNERS.pop(-78, None)
        assert "5 daqiqa" in said[2] and "1 daqiqa" in said[1]
    run(t())


def test_call_survives_network_errors():
    from aiogram.exceptions import TelegramNetworkError
    calls = []

    async def flaky():
        calls.append(1)
        if len(calls) < 2:
            raise TelegramNetworkError(method=None, message="timeout")
        return "ok"

    async def always():
        raise TelegramNetworkError(method=None, message="down")

    async def t():
        assert await runner._call(flaky) == "ok" and len(calls) == 2
        assert await runner._call(always) is None  # o'yinni yiqitmaydi
    run(t())


def test_leaving_group_mid_game_fines_only_non_pro():
    from mafia_zone.engine.game import Game, Player

    async def t():
        plain, vip = BASE + 1010, BASE + 1011
        for u in (plain, vip):
            await mkuser(u, 300)
        pro.set_user(vip, db.now() + timedelta(days=1), None, 1)
        sent = []

        async def fake_send(bot, chat_id, text, kb=None, **kw):
            sent.append(text)

        async def leave(uid):
            g.get(uid).alive = False
        g = Game(-78, 1, [Player(plain, "Ali", "tinch"), Player(vip, "Vali", "tinch")], phase="day")
        r = SimpleNamespace(game=g, game_id=600, chat_id=-78, leave=leave)
        orig_send, handlers.send = handlers.send, fake_send
        try:
            for u in (plain, vip):
                handlers.PLAYING[u] = r
            handlers.RUNNERS[-78] = r
            for u in (plain, vip):
                await handlers.on_left(SimpleNamespace(chat=SimpleNamespace(id=-78), bot=None,
                                                       left_chat_member=SimpleNamespace(id=u, full_name="X")))
        finally:
            handlers.send = orig_send
            handlers.RUNNERS.pop(-78, None)
            for u in (plain, vip):
                handlers.PLAYING.pop(u, None)
            pro.set_user(vip, None, None)
        assert await bal(plain) == 300 - config.LEAVE_FINE and await bal(vip) == 300 and len(sent) == 1
    run(t())


def test_leave_pro_only_unlimited_and_debt_block():
    from mafia_zone.engine.game import Game, Player

    async def t():
        a, other = BASE + 1000, BASE + 1001
        await mkuser(a, 100)
        await mkuser(other, 0)
        answers = []
        try:
            # -3: ro'yxat - Pro emas ham chiqa oladi; -2..-1: o'yin - Pro emas, chiqa olmaydi; keyin Pro 1: bepul, cheksiz
            for round_ in range(-3, 8):
                if round_ == 0:
                    pro.set_user(a, db.now() + timedelta(days=1), None, 1)
                g = Game(-79, 1, [Player(a, "Ali", "don"), Player(other, "Vali", "tinch")], phase="day")
                left = []

                async def leave(uid):
                    left.append(uid)
                    g.get(uid).alive = False
                r = SimpleNamespace(game=g if round_ not in (-3, 0) else None, game_id=500 + round_, chat_id=-79, leave=leave)
                handlers.RUNNERS[-79] = r
                handlers.PLAYING[a] = r

                async def answer(text, reply_markup=None):
                    answers.append((text, reply_markup))
                m = SimpleNamespace(chat=SimpleNamespace(id=-79), from_user=SimpleNamespace(id=a, full_name="Ali"),
                                    answer=answer)
                await handlers.cmd_leave(m)
                if round_ == -3:  # ro'yxatda hamma chiqa oladi
                    assert left == [a] and "chiqdi" in answers[-1][0]
                    continue
                if round_ < 0:
                    assert not left and "faqat" in answers[-1][0] and "Pro" in answers[-1][0]
                    continue
                assert left == [a] and "chiqdi" in answers[-1][0] and answers[-1][1] is None and await bal(a) == 100
        finally:
            handlers.RUNNERS.pop(-79, None)
            handlers.PLAYING.pop(a, None)
            pro.set_user(a, None, None)
        assert await db.leaves_today(a) == 0  # Pro chiqishi sanalmaydi
        await db.count_leave(a, 1100)  # -1000: o'yinga qo'shila olmaydi
        said = []

        async def answer2(text, reply_markup=None):
            said.append(text)
        m = SimpleNamespace(from_user=SimpleNamespace(id=a, full_name="Ali", username=None), answer=answer2)
        await handlers.cmd_start(m, None, SimpleNamespace(args="join-79"))
        assert "-1000" in said[-1] and "qo'shila olmaydi" in said[-1]
    run(t())


def test_rob_negative_balance_steals_nothing():
    async def t():
        v, th = BASE + 1010, BASE + 1011
        await mkuser(v, -300)
        await mkuser(th, 0)
        assert await db.rob_dollars(v, th) == 0 and await bal(v) == -300 and await bal(th) == 0
    run(t())


def test_new_account_sends_repeat_claim_alert_ref_paid_at_once():
    """Yuborishga o'yin talabi yo'q: yangi profil ham tarqatadi; olgan odam qayta bossa - oyna; taklif bonusi darhol."""
    async def t():
        a, b, inviter, friend = BASE + 1100, BASE + 1101, BASE + 1102, BASE + 1103
        await mkuser(a, 100)
        await mkuser(inviter, 0)
        await set_games(a, 0)

        class Members(FakeBot):
            async def get_chat_member(self, chat_id, uid):
                return SimpleNamespace(status="member")
        bot = Members()
        m, _ = fake_msg(a)
        await handlers.cmd_send(m, bot, SimpleNamespace(args="10"))
        assert await bal(a) == 90
        gid = max(g.id for g in [await db.get_giveaway(i) for i in range(1, 500)] if g)
        handlers._shown[gid] = 0.0  # avto-bosish tekshiruvi o'tsin
        await mkuser(b, 0)
        await played(b, 5)
        said = []

        async def answer(text=None, show_alert=False):
            said.append((text, show_alert))
        cq = SimpleNamespace(data=f"g:{gid}", from_user=SimpleNamespace(id=b, full_name="b", username=None),
                             answer=answer, message=SimpleNamespace(chat=SimpleNamespace(id=-5), message_id=1))
        await handlers.cb_giveaway(cq, bot)
        assert await bal(b) == 10
        await handlers.cb_giveaway(cq, bot)  # ikkinchi bosish: "allaqachon olgansiz" - oynada
        assert said[-1] == (texts.GIVEAWAY_TAKEN, True) and await bal(b) == 10
        if task := handlers._refresh.pop(gid, None):  # 3 s keyingi tahrir test uchun kerak emas
            task.cancel()
        # taklif: bonus darhol (o'yin kutilmaydi), bir marta
        await mkuser(friend, 0)
        await db.set_referrer(friend, inviter)
        assert await db.pay_referrals([friend]) == [(inviter, f"u{friend}")]
        assert await db.pay_referrals([friend]) == [] and await bal(inviter) == config.REF_BONUS
    run(t())


def test_fast_clicker_locked_out_of_giveaway():
    """Avto-bosuvchi bot: CLAIM_DELAY ichida bosgan shu tarqatmadan umuman ololmaydi, odam tezligi o'tadi."""
    async def t():
        a, bot_user, human, outsider = BASE + 1200, BASE + 1201, BASE + 1202, BASE + 1203
        await mkuser(a, 100)
        await set_games(a, 0)

        class Members(FakeBot):
            async def get_chat_member(self, chat_id, uid):
                return SimpleNamespace(status="left" if uid == outsider else "member")
        tg = Members()
        for u in (bot_user, human, outsider):
            await mkuser(u, 0)
            await set_games(u, 0)
        await played(human, 5)
        m, _ = fake_msg(a)
        await handlers.cmd_send(m, FakeBot(), SimpleNamespace(args="20 10"))
        gid = max(handlers._shown)
        said = []

        async def click(uid):
            async def answer(text=None, show_alert=False):
                said.append(text)
            await handlers.cb_giveaway(SimpleNamespace(
                data=f"g:{gid}", from_user=SimpleNamespace(id=uid, full_name="x", username=None), answer=answer,
                message=SimpleNamespace(chat=SimpleNamespace(id=-5), message_id=1)), tg)
        await click(bot_user)  # darhol
        assert said[-1] == texts.GIVEAWAY_EARLY and await bal(bot_user) == 0
        handlers._shown[gid] -= config.CLAIM_DELAY  # vaqt o'tdi
        await click(bot_user)  # kutib qayta bossa ham yo'q
        assert said[-1] == texts.GIVEAWAY_EARLY and await bal(bot_user) == 0
        await click(outsider)  # ochiq guruhni tashqaridan ko'rgan, a'zo emas
        assert said[-1] == texts.GIVEAWAY_MEMBERS and await bal(outsider) == 0
        await click(human)
        assert await bal(human) == 10
        handlers._refresh.pop(gid).cancel()
    run(t())


def test_owner_fast_click_only_in_test_chat(monkeypatch):
    """🧪 Sinov guruhida bot egasi 1 s dan tez ham oladi; boshqa guruhda u ham, sinov guruhida boshqalar ham ololmaydi."""
    async def t():
        a, owner, other = BASE + 1210, BASE + 1211, BASE + 1212
        monkeypatch.setattr(config, "ADMIN_IDS", [owner])
        for u, money in ((a, 100), (owner, 0), (other, 0)):
            await mkuser(u, money)
        await played(owner, 5)  # o'yinlar sharti egaga ham, sinov guruhida ham amal qiladi
        said = []

        class Members(FakeBot):
            async def get_chat_member(self, chat_id, uid):
                return SimpleNamespace(status="member")

        async def click(gid, uid, chat):
            async def answer(text=None, show_alert=False):
                said.append(text)
            await handlers.cb_giveaway(SimpleNamespace(
                data=f"g:{gid}", from_user=SimpleNamespace(id=uid, full_name="x", username=None), answer=answer,
                message=SimpleNamespace(chat=SimpleNamespace(id=chat), message_id=1)), Members())
        for chat, owner_gets in ((-77, False), (-78, True)):
            monkeypatch.setattr(config, "TEST_CHATS", {-78})
            m, _ = fake_msg(a)
            await handlers.cmd_send(m, FakeBot(), SimpleNamespace(args="20 10"))
            gid = max(handlers._shown)
            before = await bal(owner)
            await click(gid, owner, chat)  # darhol
            assert (await bal(owner) == before + 10) is owner_gets
            await click(gid, other, chat)  # sinov guruhida ham boshqalarga qoida ishlaydi
            assert said[-1] == texts.GIVEAWAY_EARLY and await bal(other) == 0
            if gid in handlers._refresh:
                handlers._refresh.pop(gid).cancel()
    run(t())


class Members(FakeBot):
    """Hamma guruh a'zosi."""
    async def get_chat_member(self, chat_id, uid):
        return SimpleNamespace(status="member")


async def press(gid: int, uid: int, chat: int) -> list:
    """Haqiqiy guruhda «Olish» bosildi: [(oyna matni, show_alert)]. Ogohlantirish oyna emas, guruhga (ephemeral)
    ketgan bo'lsa - matn bu yerda bo'lmaydi."""
    said, bot = [], Members()

    async def answer(text=None, show_alert=False):
        said.append((text, show_alert))
    await handlers.cb_giveaway(SimpleNamespace(
        id="1", data=f"g:{gid}", from_user=SimpleNamespace(id=uid, full_name=f"u{uid}", username=None), answer=answer, bot=bot,
        message=SimpleNamespace(chat=SimpleNamespace(id=chat, type="supergroup"), message_id=1)), bot)
    if task := handlers._refresh.pop(gid, None):  # 3 s keyingi tahrir test uchun kerak emas
        task.cancel()
    return said


async def check_claim(uid: int, chat: int, have: int) -> None:
    """have < 5: aynan shu matnli popup, ulush ham, pul/olmos ham berilmaydi; aks holda bitta ulush oladi."""
    sender = uid + 500_000
    await mkuser(sender, 30)
    await db.add_balance(sender, 0, 30)
    for cur in ("dollars", "diamonds"):
        before = getattr(await db.get_user(uid), cur)
        gid = await db.create_giveaway(chat, sender, 10, 3, cur)
        said = await press(gid, uid, chat)
        got = getattr(await db.get_user(uid), cur) - before
        left, takers = (await db.get_giveaway(gid)).left, [u for u, _ in await db.giveaway_takers(gid)]
        if have < 5:
            assert (got, left, takers) == (0, 3, []), cur
            assert said == [("❌ 1 hafta davomida guruhda o'ynagan o'yinlaringiz 5 ta bo'lishi kerak\n"
                             f"Sizda: {have} ta", True)]
        else:
            assert (got, left, takers) == (10, 2, [uid]), cur


CLAIM_CASES = {  # nomi: (o'yinlar, nechtasi sanaladi)
    "o'ynamagan": ([], 0),
    "4 ta o'yin": ([{"n": 4}], 4),
    "5 ta o'yin": ([{"n": 5}], 5),
    "beshinchisi 8 kun oldin": ([{"n": 4}, {"days_ago": 8}], 4),
    "beshinchisi 7 kun to'lmasdan": ([{"n": 4}, {"days_ago": 6.99}], 5),
    "beshinchisi 7 kundan sal oldin": ([{"n": 4}, {"days_ago": 7.01}], 4),
    "boshqa guruhda 5 ta": ([{"n": 4}, {"n": 5, "chat": -4_000}], 4),
    "beshinchisi bekor bo'lgan": ([{"n": 4}, {"status": "aborted"}], 4),
}


@pytest.mark.parametrize("case", CLAIM_CASES)
def test_giveaway_needs_five_games_in_this_group_this_week(case):
    async def t():
        games, have = CLAIM_CASES[case]
        u = BASE + 1300 + list(CLAIM_CASES).index(case)
        await mkuser(u, 0)
        for g in games:
            await played(u, **{"chat": -u, **g})
        await check_claim(u, -u, have)
    run(t())


def test_rejected_player_claims_after_the_fifth_game():
    """Rad etilgani tarqatmani yopib qo'ymaydi: beshinchi o'yin tugagach shu tarqatmaning o'zidan oladi."""
    async def t():
        s, u = BASE + 1320, BASE + 1321
        await mkuser(s, 30)
        await mkuser(u, 0)
        gid = await db.create_giveaway(-u, s, 10, 3)
        await played(u, 4, -u)
        await press(gid, u, -u)
        assert await bal(u) == 0
        await played(u, 1, -u)
        await press(gid, u, -u)
        assert await bal(u) == 10 and (await db.get_giveaway(gid)).left == 2
    run(t())


def test_afk_kicked_game_does_not_count_for_giveaway():
    """Haqiqiy o'yin (Runner): hech kim harakat qilmaydi - Don va Doktor 3-tunda AFK uchun chiqariladi, tinchlar yutadi.
    O'yin tugagan, lekin faqat chiqarilmaganlarga sanaladi."""
    from mafia_zone.engine.game import Game, Player
    from tests.test_bot import FakeBot as GameBot

    async def t():
        don, doc, *town = range(BASE + 1330, BASE + 1335)
        chat = -don
        for u in (don, doc, town[0]):
            await mkuser(u, 0)
            await played(u, 4, chat)
        r = runner.Runner(GameBot(), chat, {"lobby": 0, "night": 0, "day": 0, "vote": 0, "items": False, "disabled": []})
        r.game = Game(chat, 1, [Player(don, "d", "don"), Player(doc, "x", "doktor")] + [Player(u, "t", "tinch") for u in town])
        r.game_id = await db.create_game(chat, r.state())
        await r._loop()
        assert r.game.winner == "town" and [p.uid for p in r.game.players if not p.alive] == [don, doc]
        await check_claim(don, chat, 4)
        await check_claim(doc, chat, 4)
        await check_claim(town[0], chat, 5)
    run(t())


def test_only_a_real_afk_kick_is_dropped():
    """3-marta harakat qilmagan tunida o'ldirilgan odam AFK uchun chiqarilmagan - o'yini sanaladi.
    Belgi qo'shilishidan oldin tugagan o'yinda (holatda "afk" yo'q) chiqarilgani o'tkazib yuborgan tunlaridan bilinadi."""
    from mafia_zone.engine.game import Game, Player

    def game(last_target: int) -> dict:
        """1 - Don, 2 - Doktor (3 tun jim), 3..9 - tinch; Don 3-tunda last_target ni o'ldiradi."""
        g = Game(1, 7, [Player(1, "d", "don"), Player(2, "x", "doktor")] + [Player(i, "t", "tinch") for i in range(3, 10)])
        for t in (9, 8, last_target):
            g.submit(1, "mafia_kill", t)
            g.resolve_night()
            g.start_voting()
            g.resolve_vote()
        assert not g.get(2).alive and g.get(2).idle == 3
        return g.to_dict()

    async def t():
        for i, (last, old, have) in enumerate(((2, False, 5), (7, False, 4), (7, True, 4))):
            u = BASE + 1340 + i
            st = game(last)
            st["players"][1]["uid"] = u
            if old:
                for p in st["players"]:
                    p.pop("afk", None)
            await mkuser(u, 0)
            await played(u, 4, -u)
            await played(u, 1, -u, state={"game": st, "meta": {}})
            await check_claim(u, -u, have)
    run(t())


def test_diamond_giveaway():
    """/give: olmos tarqatma - pul tarqatma bilan bir xil, faqat olmosda."""
    async def t():
        s, a, b = BASE + 900, BASE + 901, BASE + 902
        for u in (s, a, b):
            await mkuser(u, 0)
        await db.add_balance(s, 0, 5)
        assert await db.create_giveaway(-1, s, 2, 3, "diamonds") is None  # 6 > 5
        gid = await db.create_giveaway(-1, s, 2, 2, "diamonds")
        assert (await db.get_user(s)).diamonds == 1 and await bal(s) == 0
        assert (await db.claim(gid, a)).currency == "diamonds"
        assert (await db.get_user(a)).diamonds == 2 and await bal(a) == 0
        g, refund = await db.close_giveaway(gid)
        assert refund == 2 and (await db.get_user(s)).diamonds == 1 and await bal(s) == 0  # yo'qoldi
        text = texts.giveaway("Ali", s, 2, 2, await db.giveaway_takers(gid), "diamonds")
        assert "4</b> 💎 ulashmoqda" in text and "- 2💎" in text
        assert await db.transfer(a, b, 2, "diamonds")
    run(t())


def test_give_command_diamonds():
    """Guruhda /give - /send bilan bir xil, faqat olmos; dollar tegilmaydi."""
    async def t():
        a, b = BASE + 950, BASE + 951
        await mkuser(a, 100)
        await mkuser(b, 0)
        await db.add_balance(a, 0, 10)
        await set_games(a, 0)
        bot = FakeBot()
        cmd = lambda args: SimpleNamespace(args=args, command="give")
        m, _ = fake_msg(a, reply_uid=b)  # reply + /give 3
        await handlers.cmd_send(m, bot, cmd("3"))
        assert (await db.get_user(b)).diamonds == 3 and "3 💎" in bot.sent[-1]
        m, _ = fake_msg(a)  # /give 6 2 -> 3 ulush
        await handlers.cmd_send(m, bot, cmd("6 2"))
        u = await db.get_user(a)
        assert u.diamonds == 1 and u.dollars == 100 and "6</b> 💎 ulashmoqda" in bot.sent[-1]
    run(t())


def test_transfers_are_logged_with_giveaway_claims():
    """Har o'tkazma yoziladi (panelda: kim kimga qachon qancha); tarqatmadan olish ham ko'rinadi."""
    async def t():
        a, b, c = BASE + 960, BASE + 961, BASE + 962
        for u in (a, b, c):
            await mkuser(u, 0)
        await db.add_balance(a, 500, 3)
        assert await db.transfer(a, b, 300)
        assert await db.transfer(a, b, 2, "diamonds")
        assert not await db.transfer(a, b, 10_000)  # yetmadi - yozilmaydi
        await asyncio.sleep(0.05)  # Windows soati ~16 ms qadamda: tarqatma vaqti o'tkazmanikiga teng bo'lib qolmasin
        gid = await db.create_giveaway(-1, b, 50, 2)
        await db.claim(gid, c)
        log_b = await db.user_transfers(b)
        assert [(x["src"]["id"], x["dst"]["id"], x["amount"], x["currency"], x["kind"]) for x in log_b] == [
            (b, c, 50, "dollars", "giveaway"), (a, b, 2, "diamonds", "send"), (a, b, 300, "dollars", "send")]
        assert log_b[0]["at"] and log_b[1]["src"]["name"] == f"u{a}"
        assert len(await db.user_transfers(a)) == 2 and len(await db.user_transfers(c)) == 1
    run(t())


def test_couple_lock_prank():
    """settings "couple_lock": shu juft /uncouple qila olmaydi; qator o'chirilsa - odatdagidek uziladi."""
    from sqlalchemy import delete
    async def t():
        a, b = BASE + 3000, BASE + 3001
        await mkuser(a, 0), await mkuser(b, 0)
        assert await db.make_couple(a, b)
        replies = []

        async def reply(text, **kw):
            replies.append(text)
        m = SimpleNamespace(from_user=SimpleNamespace(id=b, full_name="Vali", username=None), reply=reply)
        async with db.Session.begin() as s:
            s.add(db.Setting(key="couple_lock", value={"v": [a, b]}))
        try:
            await handlers.cmd_uncouple(m)
            assert replies[-1] == texts.COUPLE_LOCKED and await db.partner(b) == a
        finally:
            async with db.Session.begin() as s:
                await s.execute(delete(db.Setting).where(db.Setting.key == "couple_lock"))
        assert await db.couple_lock() == set()
        await handlers.cmd_uncouple(m)
        assert replies[-1] != texts.COUPLE_LOCKED and await db.partner(b) is None
    run(t())
