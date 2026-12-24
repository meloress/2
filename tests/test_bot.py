"""Bot qatlami: soxta Bot + vaqtinchalik SQLite bilan to'liq o'yinlar."""
import asyncio
import os
import random
import tempfile
import time
from types import SimpleNamespace

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///" + os.path.join(tempfile.mkdtemp(), "t.db")

from mafia_zone import db, pro, runner, texts  # noqa: E402
from mafia_zone.engine.game import CONFIRM, FINISHED, NIGHT, VOTING  # noqa: E402
from mafia_zone.engine.roles import ROLES  # noqa: E402

from test_engine import play_random  # noqa: E402

runner.GLOBAL_INTERVAL = 0
runner.GROUP_PER_MIN = 10 ** 9


class FakeBot:
    id = 1
    can_tag = True  # botda "Teglarni boshqarish" huquqi

    def __init__(self):
        self.sent, self._id = [], 0

    async def get_chat_member(self, chat_id, uid):
        return SimpleNamespace(status="administrator", can_manage_tags=self.can_tag)

    async def set_chat_member_tag(self, chat_id, user_id, tag=None):
        self.tags = getattr(self, "tags", {}) | {(chat_id, user_id): tag}
        return True

    async def send_message(self, chat_id, text, **kw):
        self._id += 1
        if e := kw.get("ephemeral_message_parameters"):  # guruhda faqat bitta odamga ko'rinadi - alohida yoziladi
            self.eph = getattr(self, "eph", []) + [(chat_id, e.receiver_user_id, text)]
            return SimpleNamespace(message_id=0, ephemeral_message_id=self._id)
        self.sent.append((chat_id, text))
        return SimpleNamespace(message_id=self._id)

    async def delete_ephemeral_message(self, chat_id, receiver_user_id, ephemeral_message_id):
        self.eph_deleted = getattr(self, "eph_deleted", []) + [(chat_id, receiver_user_id, ephemeral_message_id)]
        return True

    async def edit_message_text(self, text, chat_id, message_id, **kw):
        self.sent.append((chat_id, text))
        return True

    async def delete_message(self, chat_id, message_id):
        self.deleted = getattr(self, "deleted", []) + [(chat_id, message_id)]
        return True

    async def send_animation(self, chat_id, animation, caption=None, **kw):
        self._id += 1
        self.sent.append((chat_id, caption))
        self.gifs = getattr(self, "gifs", []) + [animation]
        return SimpleNamespace(message_id=self._id, animation=SimpleNamespace(file_id="gif-id"), video=None,
                               document=None)


class AutoRunner(runner.Runner):
    """Har faza boshida o'yinchilar tasodifiy harakat qiladi."""
    rng = random.Random(1)

    async def _intro(self, ph, secs):
        await super()._intro(ph, secs)
        g = self.game
        for p in list(g.alive()):
            if ph == NIGHT:
                acts = g.available_actions(p.uid)
                if acts:
                    k = self.rng.choice(acts)
                    ts = g.targets(p.uid, k)
                    await self.on_action(p.uid, g.day, k, self.rng.choice(ts) if ts else 0)
            elif ph == VOTING and g.can_vote(p.uid):
                alive = [x.uid for x in g.alive() if x.uid != p.uid]
                await self.on_vote(p.uid, g.day, self.rng.choice(alive + [0]))
            elif ph == CONFIRM and g.can_confirm(p.uid):
                await self.on_confirm(p.uid, g.day, self.rng.random() < 0.6)


def test_game_over_texts():
    known = set()
    for seed in range(1500):
        g = play_random(seed)
        known.add(g.winner)
        assert texts.game_over(g)
    assert set(texts.WINNER) >= known


def test_full_games_through_runner():
    async def go():
        await db.init()
        bot = FakeBot()
        await db.upsert_user(2, "o'yinchi 2", None)
        u0 = await db.get_user(2)  # boshqa testlar ham shu bazani ishlatadi: farqni tekshiramiz
        settings = {"lobby": 0, "night": 0, "day": 0, "vote": 0, "items": True, "disabled": []}
        for chat in range(-1, -21, -1):
            n = 4 + (-chat) % 27
            for uid in range(1, n + 1):
                await db.upsert_user(uid, f"o'yinchi {uid}", None)
            await db.add_balance(1, 500)
            await db.buy(1, "shield")
            r = AutoRunner(bot, chat, settings)
            for uid in range(1, n + 1):
                runner.PLAYING.pop(uid, None)
                assert r.join(uid, f"o'yinchi {uid}") == texts.JOINED
            await r._start_game()
            assert r.game.phase == FINISHED, chat
            assert chat not in runner.RUNNERS
        rows = await db.running_games()
        assert rows == []
        for _, text in bot.sent:
            assert_telegram_html(text)
        assert any("Rostdan ham" in t for _, t in bot.sent)  # ikki bosqichli osish ishladi
        u = await db.get_user(2)
        assert u.games - u0.games == 20  # pul: Qaroqchi o'g'irlashi mumkin, shuning uchun mukofot test_money'da
        assert await db.top(-1)

    asyncio.run(go())


def test_morning_renders_every_event_kind():
    """Dvijok chiqaradigan har bir hodisa matnga aylanadi (xatosiz)."""
    import json
    from mafia_zone.engine.game import Game

    seen = set()
    for seed in range(3000):
        rng = random.Random(seed)
        n = rng.randint(4, 30)
        g = Game.create(1, [(i, f"p{i}") for i in range(1, n + 1)], seed,
                        items={i: {"shield": 1, "doc": 1, "verbena": 1} for i in range(1, n + 1)})
        while g.phase != FINISHED:
            for p in g.alive():
                acts = g.available_actions(p.uid)
                if acts:
                    k = rng.choice(acts)
                    ts = g.targets(p.uid, k)
                    g.submit(p.uid, k, rng.choice(ts) if ts else None)
            ev = g.resolve_night()
            texts.morning(g, ev)
            seen |= {e.kind for e in ev}
            for u, t in list(g.hunt):  # Ovchi kunduzi: ba'zan o'ldiradi, ba'zan rahm qiladi
                texts.hunt_pm(g, t, g.get(t).role)
                if rng.random() < 0.6 and (hev := g.hunter_kill(u)):
                    texts.morning(g, hev)
                    seen |= {e.kind for e in hev}
            if g.phase == FINISHED:
                break
            if g.vendetta and rng.random() < 0.6:  # Afsungar kunduzi: olib ketadi / kechiradi / kutadi
                pick = rng.choice([None] + list(range(len(g.vendetta[1]))))
                if aev := g.afsungar_take(g.vendetta[0], pick):
                    texts.morning(g, aev)
                    seen |= {e.kind for e in aev}
                if g.phase == FINISHED:
                    break
            vev = g.start_voting()
            texts.morning(g, vev)
            seen |= {e.kind for e in vev}
            if g.phase == FINISHED:
                break
            for p in g.alive():
                if g.can_vote(p.uid):
                    g.cast_vote(p.uid, rng.choice([None] + [x.uid for x in g.alive() if x.uid != p.uid]))
            ev = g.resolve_vote()
            texts.morning(g, ev)
            seen |= {e.kind for e in ev}
        json.dumps(g.to_dict())
    expected = {"blocked", "stolen", "steal_empty", "robbed", "checked", "interview", "dug", "saved", "item_used",
                "killed", "revenge", "linked", "transformed", "promoted", "hunted", "witness",
                "hanged", "no_hang", "guard_saved", "tulki", "suitsid_won", "forgave", "game_over"}
    assert expected <= seen, expected - seen


def assert_telegram_html(text):
    from html.parser import HTMLParser

    stack = []

    class P(HTMLParser):
        def handle_starttag(self, tag, attrs):
            assert tag in ("b", "i", "a", "code", "u", "s", "tg-spoiler", "pre", "blockquote"), (tag, text)
            stack.append(tag)

        def handle_endtag(self, tag):
            assert stack and stack.pop() == tag, text

    P().feed(text)
    assert not stack, text
    assert len(text) <= 4096


def test_sent_messages_are_valid_html_and_restore_works():
    async def go():
        await db.init()
        bot = FakeBot()
        chat = -999
        await db.group_settings(chat, "test")
        await db.save_group_settings(chat, {"lobby": 0, "night": 0, "day": 0, "vote": 0})
        r = AutoRunner(bot, chat, await db.group_settings(chat))
        for uid in range(101, 131):
            await db.upsert_user(uid, f"<Ali & {uid}>", None)
            runner.PLAYING.pop(uid, None)
            r.join(uid, f"<Ali & {uid}>")

        async def no_loop():  # "qulash": o'yin yaratildi, sikl boshlanmadi
            pass

        r._loop = no_loop
        await r._start_game()
        order = [p.uid for p in r.game.players]
        assert sorted(order) == list(range(101, 131)) and order != list(range(101, 131))  # raqamlar tasodifiy
        gid = r.game_id
        r.close()
        await runner.restore(bot)
        restored = runner.RUNNERS[chat]
        assert restored.game_id == gid
        await restored.task
        assert restored.game.phase == FINISHED
        assert (await db.running_games()) == []
        for _, text in bot.sent:
            assert_telegram_html(text)

    asyncio.run(go())


def test_group_rate_limit(monkeypatch):
    clock = [1000.0]
    slept = []

    async def fake_sleep(s):
        slept.append(s)
        clock[0] += s

    monkeypatch.setattr(runner.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(runner.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(runner, "GROUP_PER_MIN", 3)

    async def go():
        for _ in range(3):
            await runner._group_slot(-555)
        assert slept == []
        await runner._group_slot(-555)  # 4-xabar daqiqa o'tishini kutadi
        assert len(slept) == 1 and 60 <= slept[0] <= 61
        await runner._group_slot(42)  # shaxsiy chat cheklanmaydi
        assert len(slept) == 1

    asyncio.run(go())


def test_group_free_and_group_sends_skip_pm_queue(monkeypatch):
    """Ro'yxat/👍👎 tahrirlari limit zaxirasiga (LOW_RESERVE) tegmaydi; guruh xabari shaxsiy navbatni kutmaydi."""
    monkeypatch.setattr(runner, "GROUP_PER_MIN", 7)
    paced = []

    async def fake_pace():
        paced.append(1)
    monkeypatch.setattr(runner, "pace", fake_pace)

    async def go():
        assert runner.group_free(-558) == 7
        await runner._group_slot(-558)
        assert runner.group_free(-558) == 6

        async def fn(*a, **kw):
            return "ok"
        assert await runner._call(fn, -558, "x") == "ok" and not paced  # guruh
        assert await runner._call(fn, chat_id=-558) == "ok" and not paced
        assert await runner._call(fn, 42, "x") == "ok" and paced == [1]  # shaxsiy - global navbat
    asyncio.run(go())


def test_gif_id_saved_and_stale_id_reuploads(monkeypatch):
    """GIF file_id bazada saqlanadi (redeploydan keyin qayta yuklanmaydi); eskirgan id - fayl qayta yuklanadi."""
    monkeypatch.setattr(runner, "GIF_IDS", {})

    async def go():
        await db.init()
        bot = FakeBot()
        await runner.send_gif(bot, -559, "tun.mp4", "Tun")
        assert not isinstance(bot.gifs[0], str) and runner.GIF_IDS["tun.mp4"] == "gif-id"
        await asyncio.sleep(0.2)  # fonda saqlanadi
        async with db.Session() as s:
            assert (await s.get(db.Setting, "gif_ids")).value["v"]["tun.mp4"] == "gif-id"

        class Stale(FakeBot):
            async def send_animation(self, chat_id, animation, caption=None, **kw):
                if animation == "old-id":
                    raise TelegramBadRequest(method=None, message="wrong file identifier")
                return await super().send_animation(chat_id, animation, caption, **kw)
        runner.GIF_IDS["tun.mp4"] = "old-id"
        bot2 = Stale()
        m = await runner.send_gif(bot2, -559, "tun.mp4", "Tun")
        assert m.animation and runner.GIF_IDS["tun.mp4"] == "gif-id" and len(bot2.gifs) == 1
    asyncio.run(go())


def test_testgame_bots_play_to_the_end():
    async def go():
        await db.init()
        bot = FakeBot()
        r = runner.Runner(bot, -777, {"lobby": 0, "night": 0, "day": 0, "vote": 0, "items": False,
                                       "afk": True, "disabled": []})
        r.add_bots(12)
        await r._start_game()
        assert r.game.phase == FINISHED
        assert all(chat < runner.FAKE_BASE for chat, _ in bot.sent)  # botlarga xabar ketmaydi
        group = [t for c, t in bot.sent if c == -777]
        assert any(t.endswith("ga ovoz berdi") or t.endswith("ovoz bermadi") for t in group)  # har ovoz alohida
        assert any(t.endswith("...") and "\n" not in t for t in group)  # har tungi harakat alohida xabar
        merged = [t for t in group if "\n" in t and all(x.endswith("...") for x in t.split("\n"))]
        assert not merged  # lenta qatorlari hech qachon bitta xabarga birlashmaydi
        assert bot.gifs.count("gif-id") >= 1  # GIF bir marta yuklanib, keyin file_id bilan
        for t in group:
            assert_telegram_html(t)
        # o'yin boshi tartibi: O'YIN BOSHLANDI -> Tun GIF -> tirik o'yinchilar + tarkib
        start, night = group.index(texts.GAME_STARTED), group.index(texts.NIGHT_CAPTION)
        roster = group[night + 1]
        assert start < night and roster.startswith("<b>Tirik o'yinchilar:</b>\n1. ") and "Jami: 12" in roster
        assert sum(t.startswith("<b>Tirik o'yinchilar:</b>") for t in group[:night + 2]) == 1
        p = r.game.players[0]  # "🎭 Sizning rolingiz" - faqat rol nomi, vazifasiz
        assert texts.role_alert(r.game, p.uid) == f"Sizning rolingiz: {ROLES[p.role].name}"

    asyncio.run(go())


def test_split_text():
    text = "\n".join(f"<b>qator {i}</b> " + "x" * 50 for i in range(300))
    parts = runner.split_text(text)
    assert len(parts) > 1 and all(len(p) <= runner.MAX_TEXT for p in parts)
    assert "\n".join(parts) == text
    for p in parts:
        assert_telegram_html(p)
    assert runner.split_text("y" * 9000) == ["y" * 3800, "y" * 3800, "y" * 1400]


def test_sixty_players_game():
    class BigBot(FakeBot):
        async def send_message(self, chat_id, text, reply_markup=None, **kw):
            assert len(text) <= 4096
            if reply_markup:
                assert sum(len(r) for r in reply_markup.inline_keyboard) <= 100
            return await super().send_message(chat_id, text, **kw)

    async def go():
        await db.init()
        bot = BigBot()
        r = runner.Runner(bot, -6060, {"lobby": 0, "night": 0, "day": 0, "vote": 0, "items": False,
                                        "afk": True, "confirm": True, "disabled": []})
        r.add_bots(60)
        assert len(r.members) == 60
        assert r.join(123, "ortiqcha") == texts.LOBBY_FULL and 123 in runner.NEXT[-6060]
        await r._start_game()
        assert r.game.phase == FINISHED and r.game.max_days == 60

    asyncio.run(go())


def test_last_words_for_every_death_kind():
    from mafia_zone.engine.game import Event
    ev = [Event("killed", target=1), Event("hanged", target=2), Event("revenge", 5, 3), Event("linked", target=4),
          Event("tulki", 2, 6), Event("afk", target=7), Event("left", target=8), Event("killed", target=1)]
    assert texts.victims(ev) == [1, 2, 3, 4, 6]  # AFK/chiqib ketgan yo'q, takror yo'q
    assert "<b>60</b> soniya" in texts.death_pm(False) and "osib" in texts.death_pm(True)


def test_late_confirm_click_does_not_crash_next_phase():
    """Tasdiq tugashidan oldin bosilgan 👍 belgisi keyingi tunda eski xabarni tahrirlab o'yinni yiqitmasin."""
    from mafia_zone.engine.game import Game

    async def go():
        bot = FakeBot()
        r = runner.Runner(bot, -4343, {"vote": 10})
        r.game = Game.create(-4343, [(i, f"p{i}") for i in range(1, 7)], 3)
        g = r.game
        g.phase, g.candidate, r.meta["confirm_msg"] = CONFIRM, 1, 77
        r.confirm_dirty = True
        g.resolve_confirm()  # tasdiq tugadi, nomzod yo'q, faza o'zgardi
        n = len(bot.sent)
        await r._edit_confirm(final=False)
        assert not r.confirm_dirty and len(bot.sent) == n
        assert texts.nm(g, None) == "?" and texts.nm(g, 999) == "?"
        r.close()

    asyncio.run(go())


def test_last_words_late_goes_nowhere():
    from mafia_zone.engine.game import Game, Player
    import time as _t

    async def go():
        bot = FakeBot()
        r = runner.Runner(bot, -4242, {})
        r.game = Game(-4242, 1, [Player(1, "a", "tinch", alive=False), Player(2, "b", "tinch", alive=False),
                                 Player(3, "c", "don")], phase="day")
        r.last_words = {1: _t.time() + 60, 2: _t.time() - 1}
        assert await r.on_private_text(1, "vaqtida")
        assert bot.sent[-2][0] == -4242 and "vaqtida" in bot.sent[-2][1]  # guruhga
        assert bot.sent[-1] == (1, texts.LAST_WORDS_SENT)  # o'ziga: yetkazildi
        n = len(bot.sent)
        assert await r.on_private_text(2, "kech")
        assert bot.sent[n:] == [(2, texts.LAST_WORDS_LATE)]  # faqat o'ziga ogohlantirish
        assert await r.on_private_text(2, "keyingi")
        assert bot.sent[-1][0] == 1 and "keyingi" in bot.sent[-1][1]  # endi o'liklar chatiga
        r.close()

    asyncio.run(go())


def test_game_again_reposts_lobby_with_same_players():
    async def t():
        bot = FakeBot()
        deleted, pinned = [], []
        async def delete_message(chat_id, message_id):
            deleted.append(message_id)
        async def pin_chat_message(chat_id, message_id, **kw):
            pinned.append(message_id)
        bot.delete_message, bot.pin_chat_message = delete_message, pin_chat_message
        r = runner.Runner(bot, -991, dict(runner.config.DEFAULT_SETTINGS, lobby=600))
        r.members = [(1, "Ali"), (2, "Vali")]
        await r.open_lobby()
        first = r.lobby_msg
        await r.repost_lobby()
        assert r.lobby_msg != first and deleted == [first] and pinned[-1] == r.lobby_msg
        assert "Ali" in bot.sent[-1][1] and "Vali" in bot.sent[-1][1]
        r.task.cancel()
        r.close()
    asyncio.run(t())


def test_hanged_afsungar_gets_night_buttons():
    from mafia_zone.engine.game import Game, Player

    async def go():
        await db.init()
        bot = FakeBot()
        r = runner.Runner(bot, -4446, {"night": 10})
        r.game, r.game_id = Game(-4446, 1, [Player(1, "a", "don"), Player(2, "b", "afsungar", alive=False),
                                            Player(3, "c", "tinch"), Player(4, "d", "tinch")]), 57
        r.game.bomb = 2
        try:
            await r._intro(NIGHT, 10)
            pm = [t for c, t in bot.sent if c == 2]
            assert pm and texts.ROLE_PROMPT["afsungar"] in pm[0]
            assert r.night_kb(2).inline_keyboard[0][0].callback_data.startswith("a:57:1:blast:")
            assert await r.on_action(2, 1, "blast", 1) and r.live_lines == []  # guruhga yozilmaydi
            # darhol: Don shu zahoti o'ldi va guruhga e'lon qilindi (tong kutilmaydi)
            assert not r.game.get(1).alive and any("yolg'iz ketmadi" in t for c, t in bot.sent if c == -4446)
        finally:
            r.close()

    asyncio.run(go())


def test_last_words_written_while_death_pms_go_out():
    """Prod 2026-12-16: o'lgan o'yinchi o'lim xabarlari yuborilayotganda so'nggi so'zini yozib ulgurdi ->
    last_words[uid] KeyError -> "Texnik xato tufayli o'yin to'xtatildi". Endi o'yin davom etadi."""
    from mafia_zone.engine.game import Game, Player

    class FastBot(FakeBot):
        async def send_message(self, chat_id, text, **kw):
            m = await super().send_message(chat_id, text, **kw)
            if chat_id == 3 and "So'nggi so'z" in text:  # o'lim xabari ketishi bilan darhol yozadi
                await r.on_private_text(3, "xayr hammaga")
            return m

    async def go():
        nonlocal r
        await db.init()
        bot = FastBot()
        r = runner.Runner(bot, -4448, {"night": 10})
        r.game, r.game_id = Game(-4448, 1, [Player(1, "Ali", "don"), Player(2, "b", "mafiya"),
                                            *[Player(i, f"t{i}", "tinch") for i in range(3, 8)]]), 59
        try:
            ev = r.game.resolve_night() if r.game.submit(1, "mafia_kill", 3) else None
            await r._announce(NIGHT, ev)  # oldin shu yerda KeyError
            assert 3 not in r.last_words and any(c == -4448 and "xayr hammaga" in t for c, t in bot.sent)
            await asyncio.sleep(0)
        finally:
            r.close()

    r = None
    asyncio.run(go())


def test_night_killed_afsungar_picks_killer_by_role():
    """Tunda o'ldirilgan Afsungar: botda qotillarning faqat rollari, bittasini olib ketadi yoki kechiradi."""
    from mafia_zone.engine.game import Game, Player

    async def go():
        await db.init()
        bot = FakeBot()
        r = runner.Runner(bot, -4447, {"night": 10})
        r.game, r.game_id = Game(-4447, 1, [Player(1, "Ali", "don"), Player(2, "b", "mafiya"),
                                            Player(3, "c", "afsungar"), *[Player(i, f"t{i}", "tinch") for i in range(4, 8)]]), 58
        try:
            ev = r.game.resolve_night() if r.game.submit(1, "mafia_kill", 3) else None
            await r._announce(NIGHT, ev)
            assert texts.VENDETTA_PM in [t for c, t in bot.sent if c == 3]
            kb = r.vendetta_kb()
            labels = [b.text for row in kb.inline_keyboard for b in row]
            assert "Ali" not in " ".join(labels) and texts.role("don") in labels[0] and labels[-1] == texts.VENDETTA_FORGIVE_BTN
            assert [b.callback_data for row in kb.inline_keyboard for b in row] == ["av:58:1:0", "av:58:1:f"]
            assert await r.on_vendetta(3, 1, 0) and not r.game.get(1).alive
            assert await r.on_vendetta(3, 1, 0) is None  # bir marta
        finally:
            r.close()

    asyncio.run(go())


def test_back_to_group_button_on_game_pms():
    """O'yin paytida botdagi har xabar oxirida "Guruhga qaytish" (guruhdagi oxirgi bot xabariga)."""
    from aiogram.methods import EditMessageText, SendMessage
    from aiogram.types import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb
    from mafia_zone.engine.game import Game

    async def go():
        chat = -1001234567890
        r = runner.Runner(FakeBot(), chat, {})
        r.game = Game.create(chat, [(i, f"p{i}") for i in range(1, 5)], 3)
        runner.PLAYING[1] = r
        calls = []

        async def make_request(bot, method):
            calls.append(method)
            return SimpleNamespace(message_id=41)
        mw = runner.BackToGroup()
        try:
            await mw(make_request, None, SendMessage(chat_id=chat, text="guruhga"))  # guruh xabari: tugmasiz
            assert calls[-1].reply_markup is None
            url = "https://t.me/c/1234567890/41"
            await mw(make_request, None, SendMessage(chat_id=1, text="rol"))
            assert [[b.url for b in row] for row in calls[-1].reply_markup.inline_keyboard] == [[url]]
            assert calls[-1].reply_markup.inline_keyboard[0][0].text == texts.BACK_TO_GROUP
            kb = Kb(inline_keyboard=[[Btn(text="1. Ali", callback_data="a")]])
            await mw(make_request, None, EditMessageText(chat_id=1, message_id=3, text="x", reply_markup=kb))
            assert calls[-1].reply_markup.inline_keyboard == kb.inline_keyboard  # tanlov tugmalari: qaytish yo'q
            await mw(make_request, None, EditMessageText(chat_id=1, message_id=3, text="Siz Alini tanladingiz"))
            assert calls[-1].reply_markup.inline_keyboard[-1][0].url == url  # tanlovdan keyin chiqadi
            link = Kb(inline_keyboard=[[Btn(text="Kanal", url="https://t.me/x")]])
            await mw(make_request, None, SendMessage(chat_id=1, text="x", reply_markup=link))
            await mw(make_request, None, EditMessageText(chat_id=1, message_id=3, text="x",
                                                         reply_markup=calls[-1].reply_markup))
            assert len(calls[-1].reply_markup.inline_keyboard) == 2  # ikki marta qo'shilmaydi
            await mw(make_request, None, SendMessage(chat_id=2, text="o'yinda emas"))
            assert calls[-1].reply_markup is None
        finally:
            runner.PLAYING.pop(1, None)
            r.close()

    asyncio.run(go())


def test_double_game_press_leaves_one_lobby():
    """/game ni ikki kishi bir vaqtda bossa: guruhda bitta ro'yxat qoladi."""
    async def t():
        bot = FakeBot()
        deleted = []
        slow = bot.send_message

        async def send_message(chat_id, text, **kw):
            await asyncio.sleep(0.05)  # Telegram javobi kechikadi - shu orada ikkinchi /game keladi
            return await slow(chat_id, text, **kw)

        async def delete_message(chat_id, message_id):
            deleted.append(message_id)

        async def pin_chat_message(*a, **kw):
            pass
        bot.send_message, bot.delete_message, bot.pin_chat_message = send_message, delete_message, pin_chat_message
        await db.init()
        r = runner.Runner(bot, -992, dict(runner.config.DEFAULT_SETTINGS, lobby=600))
        try:
            await asyncio.gather(r.open_lobby(), r.repost_lobby(), r.repost_lobby())
            lobbies = [i + 1 for i, (c, _) in enumerate(bot.sent) if c == -992]
            assert [m for m in lobbies if m not in deleted] == [r.lobby_msg]
        finally:
            if r.task:
                r.task.cancel()
            r.close()
    asyncio.run(t())


def test_cancelled_lobby_is_unpinned_and_deleted():
    async def t():
        bot = FakeBot()
        log = []
        async def delete_message(chat_id, message_id):
            log.append(("del", message_id))
        async def unpin_chat_message(chat_id, message_id=None):
            log.append(("unpin", message_id))
        async def pin_chat_message(chat_id, message_id, **kw):
            pass
        bot.delete_message, bot.unpin_chat_message, bot.pin_chat_message = delete_message, unpin_chat_message, pin_chat_message
        for how in ("stop", "few"):
            log.clear()
            r = runner.Runner(bot, -992, dict(runner.config.DEFAULT_SETTINGS, lobby=600))
            r.members = [(1, "Ali")]
            await r.open_lobby()
            lobby = r.lobby_msg
            if how == "stop":
                await r.abort()
            else:
                r.task.cancel()
                await r._start_game()
            assert log == [("unpin", lobby), ("del", lobby)], how
            assert -992 not in runner.RUNNERS
    asyncio.run(t())


def test_role_button_shows_own_role_only():
    from mafia_zone import handlers
    from mafia_zone.engine.game import Game, Player
    async def t():
        g = Game(-993, 1, [Player(1, "A" * 60, "don"), Player(2, "B" * 60, "mafiya"), Player(3, "C" * 60, "yollanma"),
                           Player(4, "Vali", "tinch")])
        r = SimpleNamespace(game=g, game_id=77)
        said = []
        async def answer(text=None, show_alert=False):
            said.append((text, show_alert))
        handlers.PLAYING.update({1: r, 4: r})
        try:
            for uid, data in ((1, "r:77"), (4, "r:77"), (5, "r:77"), (4, "r:76")):
                await handlers.cb_role(SimpleNamespace(data=data, from_user=SimpleNamespace(id=uid), answer=answer))
        finally:
            handlers.PLAYING.pop(1, None); handlers.PLAYING.pop(4, None)
        assert "Don" in said[0][0] and "Sheriklar" not in said[0][0] and len(said[0][0]) <= 200  # sheriklar - faqat botda
        assert "Tinch aholi" in said[1][0]
        assert said[2][0] == said[3][0] == texts.NOT_IN_GAME and all(a for _, a in said)
    asyncio.run(t())


def test_last_words_timeout_notifies_and_vote_kb_marks_mates():
    from mafia_zone.engine.game import Game, Player
    import time as _t

    async def go():
        bot = FakeBot()
        r = runner.Runner(bot, -4243, {})
        r.game_id = 5
        r.game = Game(-4243, 1, [Player(1, "a", "don"), Player(2, "b", "mafiya"), Player(3, "c", "tinch"),
                                 Player(4, "d", "tinch", alive=False)], phase="voting")
        rows = r.vote_kb(1).inline_keyboard
        assert all(len(row) == 1 for row in rows)  # bir ustun
        assert [rows[0][0].text, rows[1][0].text] == ["2. 🤵🏼 " + pro.short("b"), "3. " + pro.short("c")]
        r.game = Game(-4243, 1, [Player(1, "a", "don"), Player(2, "b", "advokat"), Player(3, "c", "tinch")])
        btn = [x.text for row in r.night_kb(2).inline_keyboard for x in row]  # Advokat: hamma, sherigi emoji bilan
        assert btn[:3] == ["1. 🤵🏻 " + pro.short("a"), "2. " + pro.short("b"), "3. " + pro.short("c")]
        r.game.players.append(Player(4, "d", "tinch", alive=False))
        r.last_words = {4: _t.time() + 0.05}
        await r._last_words_timeout(4, r.last_words[4])
        assert bot.sent[-1] == (4, texts.LAST_WORDS_TIMEOUT) and 4 not in r.last_words
        r.close()
    asyncio.run(go())


class CleanBot(FakeBot):
    """FakeBot + pin/unpin/delete jurnali."""
    def __init__(self):
        super().__init__()
        self.log = []

    async def pin_chat_message(self, chat_id, message_id, **kw):
        self.log.append(("pin", chat_id, message_id))

    async def unpin_chat_message(self, chat_id, message_id=None):
        self.log.append(("unpin", chat_id, message_id))

    async def delete_message(self, chat_id, message_id):
        self.log.append(("del", chat_id, message_id))


def test_giveaway_expires_and_burns():
    from mafia_zone import handlers

    async def t():
        await db.init()
        a, b = 8_100_001, 8_100_002
        for u in (a, b):
            await db.upsert_user(u, f"u{u}", None)
        await db.add_balance(a, 100)
        gid = await db.create_giveaway(-994, a, 10, 10)
        await db.set_giveaway_msg(gid, 55)
        assert await db.claim(gid, b)
        bot = CleanBot()
        await handlers.expire_giveaway(bot, gid, 0)
        assert (await db.get_user(a)).dollars == 0  # 9 ulush yo'qoldi, egasiga qaytmaydi
        assert ("unpin", -994, 55) in bot.log and "yo'qoldi" in bot.sent[0][1]
        assert all(s[0] != a for s in bot.sent)  # egasiga xabar yo'q
        n = len(bot.sent)
        await handlers.expire_giveaway(bot, gid, 0)  # ikkinchi marta: hech narsa
        assert len(bot.sent) == n and (await db.get_user(a)).dollars == 0
    asyncio.run(t())


def test_aka_uka_see_each_others_pick():
    """Aka/Uka bir nishonni tanlashi kerak: biri tanlasa - ikkinchisiga ko'rinadi (boshqalarga emas)."""
    from mafia_zone.engine.game import Game, Player

    async def t():
        await db.init()
        bot = FakeBot()
        r = runner.Runner(bot, -994, dict(runner.config.DEFAULT_SETTINGS))
        r.game = Game(-994, 1, [Player(1, "Ali", "aka"), Player(2, "Vali", "uka"), Player(3, "Don", "don"),
                                Player(4, "Nishon", "tinch"), Player(5, "e", "tinch"), Player(6, "f", "komissar")])
        r.game_id = 8
        assert await r.on_action(1, 1, "pair", 4)
        got = [(u, t) for u, t, *_ in bot.sent if "Nishon" in t]
        assert len(got) == 1 and got[0][0] == 2 and "Ali" in got[0][1] and "tanladi" in got[0][1]
        assert await r.on_action(2, 1, "pair", 4)
        assert [u for u, t, *_ in bot.sent if "Nishon" in t and "Vali" in t] == [1]
        r.close()
    asyncio.run(t())


def test_leave_frees_player_and_repeat_action_is_quiet():
    from mafia_zone.engine.game import Game, Player

    async def t():
        await db.init()
        bot = FakeBot()
        r = runner.Runner(bot, -995, dict(runner.config.DEFAULT_SETTINGS))
        r.game = Game(-995, 1, [Player(1, "a", "komissar"), Player(2, "b", "tinch"), Player(3, "c", "don"),
                                Player(4, "d", "tinch")])
        r.game_id = 9
        for p in r.game.players:
            runner.PLAYING[p.uid] = r
        await r.on_action(1, 1, "check", 2)
        await r.on_action(1, 1, "check", 3)  # tanlovni almashtirdi
        assert len(r.live_lines) == 1
        await r.leave(2)
        assert 2 not in runner.PLAYING and not r.game.get(2).alive
        r.close()
    asyncio.run(t())


def test_restart_cleans_lost_lobbies_and_move_chat():
    async def t():
        await db.init()
        await db.save_lobby(-996, 77)
        bot = CleanBot()
        await runner.restore(bot)
        assert ("unpin", -996, 77) in bot.log and ("del", -996, 77) in bot.log
        assert bot.sent[-1] == (-996, texts.LOBBY_LOST) and not await db.lobbies()
        from mafia_zone import handlers
        await db.group_settings(-997, "Eski guruh")
        await db.save_group_settings(-997, {"night": 77})
        for _ in range(4):
            gid = await db.create_game(-997, {})
            await db.finish_game(gid, -997, "finished", "town", [])
        await db.upsert_user(9971, "Donor", None)
        await db.add_balance(9971, 0, 1)
        await db.donate(9971, -997, 1)
        await db.group_settings(-1000997, "Yangi")  # migratsiyadan oldin yangi ID uchun bo'sh yozuv paydo bo'lgan
        r = runner.Runner(bot, -997, dict(runner.config.DEFAULT_SETTINGS))
        await handlers.on_migrate(SimpleNamespace(chat=SimpleNamespace(id=-997), migrate_to_chat_id=-1000997))
        assert runner.RUNNERS.get(-1000997) is r and -997 not in runner.RUNNERS and r.chat_id == -1000997
        # guruhning ballari (o'yinlar + donat) va sozlamalari yangi ID ga o'tdi
        rows = {x["chat_id"]: x for x in await db.top_groups(None)}
        assert -997 not in rows and rows[-1000997]["games"] == 4 and rows[-1000997]["gems"] == 1
        assert rows[-1000997]["title"] == "Eski guruh" and (await db.group_settings(-1000997))["night"] == 77
        r.close()
    asyncio.run(t())


def test_bot_removed_aborts_game():
    from mafia_zone import handlers

    async def t():
        await db.init()
        bot = CleanBot()
        r = runner.Runner(bot, -998, dict(runner.config.DEFAULT_SETTINGS))
        upd = SimpleNamespace(chat=SimpleNamespace(id=-998, type="group"), new_chat_member=SimpleNamespace(status="kicked"),
                              old_chat_member=SimpleNamespace(status="member"))
        await handlers.on_bot_member(upd, bot)
        assert -998 not in runner.RUNNERS
    asyncio.run(t())


def test_no_group_command_works_without_rights():
    """Bot admin qilinmaguncha va 3 ta huquq berilmaguncha guruhda buyruqlar ishlamaydi (egasining talabi 2026-12-20).
    Haqiqiy routerlar orqali: filtr -> need_rights -> handler."""
    from aiogram import Bot
    from aiogram.client.session.base import BaseSession
    from aiogram.types import Message
    from mafia_zone import handlers, moderation, texts
    chat, calls, rights = -1009960001, [], {"status": "member"}
    full = {"status": "administrator", "can_delete_messages": True, "can_restrict_members": True, "can_pin_messages": True}

    class S(BaseSession):
        async def close(self): pass
        async def stream_content(self, *a, **k): yield b""

        async def make_request(self, bot, method, timeout=None):
            name = type(method).__name__
            calls.append((name, method))
            if name == "GetMe":
                return SimpleNamespace(id=999, username="testbot")
            if name == "GetChatMember":
                return SimpleNamespace(**(rights if method.user_id == 999 else {"status": "member"}))
            return SimpleNamespace(message_id=700 + len(calls)) if name == "SendMessage" else True

    async def t():
        nonlocal rights
        await db.init()
        bot = Bot("999:" + "A" * 35, session=S())

        async def say(text, router=handlers.router):
            calls.clear()
            m = Message.model_validate({"message_id": 5, "date": 0, "chat": {"id": chat, "type": "supergroup", "title": "G"},
                                        "from": {"id": 8860001, "is_bot": False, "first_name": "Ali"}, "text": text,
                                        "entities": [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]})
            await router.propagate_event("message", m.as_(bot), bot=bot)
            return [m.text for n, m in calls if n == "SendMessage"]
        for cmd in ("/game", "/couplegame", "/groupgame", "/settings", "/top", "/rules"):
            handlers._RIGHTS_MSG.pop(chat, None)
            out = await say(cmd)
            assert len(out) == 1 and out[0].count("☑️") == 3 and chat not in runner.RUNNERS, cmd
            assert any(n == "DeleteMessage" for n, _ in calls)  # buyruqning o'zi ham o'chiriladi
        assert await say("/game") == []  # ketma-ket bosilsa ro'yxat takrorlanmaydi
        handlers._RIGHTS_MSG.pop(chat, None)
        assert "☑️" in (await say(".warns", moderation.router))[0]
        mid = handlers._RIGHTS_MSG[chat][0]

        # bitta huquq kam: hali ham yopiq, berilganlari yashil; ro'yxat o'zi yangilanadi (tugma bosilmasdan)
        def upd(old, new, **kw):
            return SimpleNamespace(chat=SimpleNamespace(id=chat, type="supergroup", title="G <b>"),
                                   old_chat_member=SimpleNamespace(**old), new_chat_member=SimpleNamespace(**new), **kw)
        part = {**full, "can_pin_messages": False}
        rights = part
        calls.clear()
        await handlers.on_bot_member(upd({"status": "member"}, part), bot)
        e = next(m for n, m in calls if n == "EditMessageText")
        assert e.message_id == mid and e.text.count("☑️") == 1 and e.reply_markup
        handlers._RIGHTS_MSG[chat] = (mid, -100)
        assert (await say("/game"))[0].count("☑️") == 1 and chat not in runner.RUNNERS
        rights = full
        calls.clear()
        await handlers.on_bot_member(upd(part, full), bot)
        e = next(m for n, m in calls if n == "EditMessageText")
        assert "☑️" not in e.text and "Hammasi tayyor" in e.text and not e.reply_markup
        await say("/game")
        assert chat in runner.RUNNERS and not any(n == "GetChatMember" for n, _ in calls)
        # huquq olib qo'yildi: yangi buyruq yopiq, lekin ketayotganini to'xtatish mumkin
        rights = part
        await handlers.on_bot_member(upd(full, part), bot)
        assert "☑️" in (await say("/start"))[0]
        assert not any("☑️" in (x or "") for x in await say("/stop"))

        # guruhdan chiqarildi: chiqargan odamga shaxsiy xabar; bot chiqargan bo'lsa yoki shaxsiy chatda bloklasa - yo'q
        calls.clear()
        who = SimpleNamespace(id=8860001, is_bot=False)
        await handlers.on_bot_member(upd(part, {"status": "kicked"}, from_user=who), bot)
        (m,) = [m for n, m in calls if n == "SendMessage" and m.chat_id == 8860001]
        assert "chiqardingiz" in m.text and "G &lt;b&gt;" in m.text.replace("\u2063", "") and runner.config.CARD_ADMIN in m.text
        assert "startgroup" in m.reply_markup.inline_keyboard[0][0].url and chat not in runner.RUNNERS
        calls.clear()
        await handlers.on_bot_member(upd(part, {"status": "left"}, from_user=SimpleNamespace(id=999, is_bot=True)), bot)
        pm = upd({"status": "member"}, {"status": "kicked"}, from_user=who)
        pm.chat.type, pm.chat.id = "private", 8860001
        await handlers.on_bot_member(pm, bot)
        assert not [1 for n, _ in calls if n == "SendMessage"]
    asyncio.run(t())


def test_bot_added_asks_for_rights_and_ready_button():
    from mafia_zone import handlers, texts

    async def t():
        await db.init()
        bot = FakeBot()
        upd = SimpleNamespace(chat=SimpleNamespace(id=-996, type="supergroup"),
                              old_chat_member=SimpleNamespace(status="left"),
                              new_chat_member=SimpleNamespace(status="member"))
        await handlers.on_bot_member(upd, bot)
        text = bot.sent[-1][1]
        assert bot.sent[-1][0] == -996 and "Admiral Mafia" in text and text.count("☑️") == 3 and "✅" not in text.split("\n\n")[1] and "admin huquqlarini" in text
        # «Tayyor ✅»: huquq yo'q - ogohlantirish; hammasi berilgach - "tayyor", tugma yo'qoladi
        answers = []
        cq = SimpleNamespace(message=SimpleNamespace(chat=SimpleNamespace(id=-996), message_id=5),
                             answer=lambda t=None, **kw: asyncio.sleep(0, answers.append(t)))
        bot.get_chat_member = lambda c, u: asyncio.sleep(0, SimpleNamespace(status="member"))
        await handlers.cb_ready(cq, bot)
        assert answers[-1] == texts.READY_NOT_YET
        full = dict(status="administrator", can_delete_messages=True, can_restrict_members=True, can_pin_messages=True)
        bot.get_chat_member = lambda c, u: asyncio.sleep(0, SimpleNamespace(**full))
        await handlers.cb_ready(cq, bot)
        assert answers[-1] == "✅" and "Hammasi tayyor" in bot.sent[-1][1] and "/game" in bot.sent[-1][1]
        # admin qilib qo'shilsa - darhol "tayyor"; boshqa o'zgarish (a'zo -> admin) - xabarsiz
        n = len(bot.sent)
        await handlers.on_bot_member(SimpleNamespace(chat=upd.chat, old_chat_member=SimpleNamespace(status="member"),
                                                     new_chat_member=SimpleNamespace(**full)), bot)
        assert len(bot.sent) == n
        await handlers.on_bot_member(SimpleNamespace(chat=upd.chat, old_chat_member=SimpleNamespace(status="kicked"),
                                                     new_chat_member=SimpleNamespace(**full)), bot)
        assert "Hammasi tayyor" in bot.sent[-1][1] and bot.sent[-1][1].count("✅") == 3
    asyncio.run(t())


def test_mepro_card():
    from datetime import timedelta
    from mafia_zone import pro, texts
    uid = 7301
    pro.set_user(uid, None, None)
    t = texts.mepro(uid, "Ali", 417, 133, 9)
    assert texts.bold("Pro emas!") in t and "/pro" in t
    pro.set_user(uid, db.now() + timedelta(days=3), None, 2)
    t = texts.mepro(uid, "Ali", 417, 133, 9)
    assert texts.bold("Pro a'zo") in t and texts.bold("Daraja:") in t and "Muddat" not in t
    assert "417 " + texts.bold("o'yin") + " | 32% " + texts.bold("g'alaba") in t and "9 " + texts.bold("olmos") in t
    pro.set_user(uid, db.now() + timedelta(days=3), None, 3, "Guruh Owner")
    assert texts.bold("(guruh egasi)") in texts.mepro(uid, "Ali", 0, 0, 0)
    pro.set_user(uid, None, None)


def test_phase_timer_starts_after_buttons_are_sent():
    """Guruh limiti to'lib 👍/👎 xabari kechiksa ham, vaqt tugmalar chiqqandan keyin boshlanadi."""
    from mafia_zone.engine.game import Game

    async def go():
        await db.init()
        r = runner.Runner(FakeBot(), -4445, {"vote": 10})
        r.game, r.game_id = Game.create(-4445, [(i, f"p{i}") for i in range(1, 7)], 3), 56
        g = r.game
        g.phase, g.candidate = CONFIRM, 1
        seen = []

        async def slow_intro(ph, secs):  # guruh limiti: xabar navbatda kutdi
            seen.append("deadline" in r.meta)
            for p in g.alive():
                if g.can_confirm(p.uid):
                    g.cast_confirm(p.uid, False)
        r._intro = slow_intro
        try:
            await r._step()
            assert seen == [False]
        finally:
            r.close()

    asyncio.run(go())


def test_feed_lines_separate_and_phase_not_delayed_by_group_limit():
    """Guruh limiti to'lib yuborish kutib tursa ham: faza o'z vaqtida hal bo'ladi, har qator alohida xabar,
    tartib saqlanadi va natija (e'lon) hamma qatorlardan keyin chiqadi."""
    from mafia_zone.engine.game import Game

    async def go():
        await db.init()
        bot = FakeBot()
        r = runner.Runner(bot, -4848, {"vote": 10})
        r.game, r.game_id = Game.create(-4848, [(i, f"p{i}") for i in range(1, 7)], 3), 80
        r.game.phase = VOTING
        r.meta["deadline"] = time.time() + 1.5
        gate, out, orig = asyncio.Event(), [], runner.send

        async def slow_send(b, chat_id, text, kb=None, **kw):
            if chat_id < 0:
                await gate.wait()  # guruh limiti: Telegram ruxsat berguncha kutadi
                out.append(text)
            return SimpleNamespace(message_id=1)
        runner.send = slow_send
        try:
            for v in (1, 2, 3):
                assert await r.on_vote(v, r.game.day, 0)
            step = asyncio.create_task(r._step())
            await asyncio.sleep(3)
            assert r.game.phase != VOTING and "deadline" not in r.meta  # vaqtida hal bo'ldi
            assert not step.done() and not out  # e'lon lenta qatorlarini kutyapti
            gate.set()
            await step
        finally:
            runner.send = orig
            r.close()
        feed = [t for t in out if t.endswith("ovoz bermadi")]
        assert len(feed) == 3 and out[:3] == feed  # alohida, birinchi; natija keyin
    asyncio.run(go())


def test_ovchi_hunt_button_kills_by_day_and_pays_fine_to_victim():
    from mafia_zone import handlers
    from mafia_zone.engine.game import DAY, HUNT_FINE, Game, Player

    async def go():
        await db.init()
        ids = [9_100_000 + i for i in range(1, 8)]
        for u in ids:
            await db.upsert_user(u, f"p{u}", None)
        await db.add_balance(ids[1], 1000)  # Ovchi
        o0, v0 = (await db.get_user(ids[1])).dollars, (await db.get_user(ids[2])).dollars
        bot = FakeBot()
        r = runner.Runner(bot, -4949, {"night": 60, "day": 60, "vote": 60})
        roles = ["don", "ovchi", "tinch", "tinch", "tinch", "tinch", "tinch"]
        r.game, r.game_id = Game(-4949, 5, [Player(u, f"p{u}", x) for u, x in zip(ids, roles)], afk_limit=0), 81
        for u in ids:
            handlers.PLAYING[u] = r
        try:
            assert await r.on_action(ids[1], 1, "check", ids[2])
            r.meta["deadline"] = 0
            await r._step()  # tun hal bo'ldi, tong e'lon qilindi
            assert r.game.phase == DAY and r.game.hunt == [[ids[1], ids[2]]]
            assert any(c == ids[1] and "o'ldirishingiz mumkin" in t for c, t in bot.sent)  # rol + o'ldirish tugmasi
            said = []

            async def answer(text=None, **kw):
                said.append(text)

            async def edit_reply_markup(**kw):
                pass
            cq = lambda uid: SimpleNamespace(data=f"h:81:{r.game.day}", from_user=SimpleNamespace(id=uid),
                                             answer=answer, message=SimpleNamespace(edit_reply_markup=edit_reply_markup))
            await handlers.cb_hunt(cq(ids[3]))  # Ovchi emas
            assert r.game.get(ids[2]).alive and said[-1] == texts.HUNT_NO
            await handlers.cb_hunt(cq(ids[1]))
            assert not r.game.get(ids[2]).alive
            group = [t for c, t in bot.sent if c == -4949]
            assert any("murdasi topildi" in t for t in group) and any("jarima" in t for t in group)
            assert any(c == ids[2] and "joningizni oldi" in t for c, t in bot.sent)  # so'nggi so'z
            fine = (await db.get_user(ids[2])).dollars - v0  # jarima o'ldirilganga o'tdi
            assert HUNT_FINE[0] <= fine <= HUNT_FINE[1] and (await db.get_user(ids[1])).dollars == o0 - fine
            await handlers.cb_hunt(cq(ids[1]))  # ikkinchi marta - yo'q
            assert said[-1] == texts.HUNT_NO
            r.game.start_voting()
            await handlers.cb_hunt(cq(ids[1]))  # ovoz berish boshlandi - kech
            assert said[-1] == texts.HUNT_LATE
        finally:
            for u in ids:
                handlers.PLAYING.pop(u, None)
            r.close()
    asyncio.run(go())


def test_night_submenu_has_back_button():
    """Komissar "Otish"ni adashib bossa - ⬅️ Orqaga bilan harakat tanlashga qaytadi. Bitta harakatli rolda yo'q."""
    from mafia_zone.engine.game import Game, Player
    r = runner.Runner(FakeBot(), -4747, {})
    r.game = Game(-4747, 1, [Player(1, "a", "komissar"), Player(2, "b", "doktor"), Player(3, "c", "don"),
                             Player(4, "d", "tinch")], day=2)  # 1-tunda Komissar faqat tekshiradi
    r.game_id = 79
    cbs = lambda kb: [b.callback_data for row in kb.inline_keyboard for b in row]
    menu = cbs(r.night_kb(1))
    assert f"k:79:{r.game.day}:shoot" in menu and not any(c.endswith(":menu") for c in menu)
    assert len(r.night_kb(1).inline_keyboard[0]) == 2  # Tekshirish | Otish - bitta qatorda
    sub = r.night_kb(1, "shoot")
    assert cbs(sub)[-1] == f"k:79:{r.game.day}:menu" and sub.inline_keyboard[-1][0].text == texts.BACK_BTN
    assert cbs(r.night_kb(1, None)) == menu  # "menu" -> qayta harakat tanlash
    assert not any(c.endswith(":menu") for c in cbs(r.night_kb(2)))  # Doktor: bitta harakat
    r.game.day = 1  # 1-tun: Komissarga darhol o'yinchilar ro'yxati (tekshirish), otish/orqaga yo'q
    first = cbs(r.night_kb(1))
    assert all(c.startswith("a:79:1:check:") or ":skip:" in c.lower() or c.endswith(":0") for c in first), first
    assert any(c == "a:79:1:check:3" for c in first) and not any("shoot" in c or c.endswith(":menu") for c in first)
    r.close()


def test_unanswered_prompts_deleted_when_phase_ends():
    """Ovoz berish tugadi: javob bermaganlarning tugmali xabari o'chadi, ovoz berganniki ("Ovozingiz: ...") qoladi."""
    from mafia_zone.engine.game import Game

    async def go():
        await db.init()
        bot = FakeBot()
        r = runner.Runner(bot, -4646, {"vote": 10})
        r.game, r.game_id = Game.create(-4646, [(i, f"p{i}") for i in range(1, 7)], 3), 78
        r.game.phase = VOTING
        await r._intro(VOTING, 10)
        sent = dict(r.prompts)
        assert set(sent) == {p.uid for p in r.game.alive() if r.game.can_vote(p.uid)}
        assert await r.on_vote(1, r.game.day, 0)
        r.meta["deadline"] = 0  # vaqt tugadi
        await r._step()
        await asyncio.sleep(0.2)  # fondagi o'chirish
        assert sorted(bot.deleted) == sorted((u, m) for u, m in sent.items() if u != 1) and not r.prompts
        r.close()
    asyncio.run(go())


def test_game_prompts_only_in_private_chat():
    """Tungi harakat va ovoz tugmalari faqat botda (shaxsiy chat): guruhda ephemeral nusxa yo'q - o'yinga xalal berardi."""
    from mafia_zone.engine.game import Game

    async def go():
        await db.init()
        bot = FakeBot()
        r = runner.Runner(bot, -4647, {"vote": 10, "night": 10})
        r.game, r.game_id = Game.create(-4647, [(i, f"p{i}") for i in range(1, 7)], 3), 79
        for ph in (NIGHT, VOTING):
            r.game.phase = ph
            await r._intro(ph, 10)
        voters = {p.uid for p in r.game.alive() if r.game.can_vote(p.uid)}
        assert not getattr(bot, "eph", []) and not r.eph
        assert voters <= set(r.prompts)  # shaxsiy chatda bor
        r.close()
    asyncio.run(go())


def test_late_button_answers_and_deletes_private_prompt():
    """Vaqt o'tgan ovoz/tun tugmasi: tepada "kechikdingiz", shaxsiy chatdagi so'rov o'chadi, guruhdagisi qoladi."""
    from mafia_zone import handlers
    from mafia_zone.engine.game import Game

    async def go():
        r = runner.Runner(FakeBot(), -4545, {})
        r.game, r.game_id = Game.create(-4545, [(i, f"p{i}") for i in range(1, 7)], 3), 77
        handlers.PLAYING[1] = r
        try:
            for data, chat, late in [(f"v:77:{r.game.day}:2", 1, texts.LATE_VOTE),  # tun: ovoz eski
                                     (f"a:77:{r.game.day - 1}:kill:2", 1, texts.LATE_NIGHT),  # o'tgan tun
                                     (f"v:76:{r.game.day}:2", 1, texts.LATE_VOTE),  # eski o'yin
                                     (f"c:77:{r.game.day}:1", -4545, texts.LATE_VOTE)]:  # guruh: o'chirilmaydi
                said, deleted = [], []

                async def answer(text=None, **kw):
                    said.append(text)

                async def delete():
                    deleted.append(1)
                cq = SimpleNamespace(data=data, from_user=SimpleNamespace(id=1), answer=answer,
                                     message=SimpleNamespace(chat=SimpleNamespace(id=chat), delete=delete))
                cb = {"v": handlers.cb_vote, "a": handlers.cb_action, "c": handlers.cb_confirm}[data[0]]
                await cb(cq)
                assert said == [late] and deleted == ([1] if chat > 0 else []), data
        finally:
            handlers.PLAYING.pop(1, None)
            r.close()
    asyncio.run(go())


def test_confirm_cannot_be_killed_by_deleting_group_message():
    """Admin guruhdagi 👍/👎 xabarini o'chirsa ham: tugmalar botda ham bor, xabar qayta yuboriladi."""
    from aiogram.exceptions import TelegramBadRequest
    from aiogram.methods import EditMessageText
    from mafia_zone import handlers
    from mafia_zone.engine.game import Game

    class DeletedBot(FakeBot):
        async def edit_message_text(self, text, chat_id, message_id, **kw):
            raise TelegramBadRequest(EditMessageText(text=text), "Bad Request: message to edit not found")

    async def go():
        await db.init()
        bot, chat = DeletedBot(), -4444
        r = runner.Runner(bot, chat, {"vote": 10})
        r.game, r.game_id = Game.create(chat, [(i, f"p{i}") for i in range(1, 7)], 3), 55
        g = r.game
        g.phase, g.candidate = CONFIRM, 1
        handlers.RUNNERS[chat] = r
        for p in g.players:
            handlers.PLAYING[p.uid] = r
        try:
            await r._intro(CONFIRM, 10)
            pms = {c for c, _ in bot.sent if c > 0}
            assert pms == {p.uid for p in g.alive() if g.can_confirm(p.uid)}  # har kimga botda tugmalar
            said = []

            async def answer(text=None, **kw):
                said.append(text)

            async def edit_text(*a, **kw):
                pass
            cq = SimpleNamespace(data=f"c:55:{g.day}:1", from_user=SimpleNamespace(id=2), answer=answer,
                                 message=SimpleNamespace(chat=SimpleNamespace(id=2), edit_text=edit_text))
            await handlers.cb_confirm(cq)  # botning shaxsiy chatidan
            assert g.confirms.get(2) is True
            old, n = r.meta["confirm_msg"], len(bot.sent)
            await r._edit_confirm(final=False)  # guruh xabari o'chirilgan - qayta yuboriladi
            assert r.meta["confirm_msg"] != old and bot.sent[n][0] == chat
            n = len(bot.sent)
            await r._edit_confirm(final=True)
            assert bot.sent[n][0] == chat and "vaqt tugadi" in bot.sent[n][1]  # natija yangi xabar bo'lib chiqadi
        finally:
            handlers.RUNNERS.pop(chat, None)
            for p in g.players:
                handlers.PLAYING.pop(p.uid, None)
            r.close()

    asyncio.run(go())


def test_deleted_lobby_is_reposted():
    from aiogram.exceptions import TelegramBadRequest
    from aiogram.methods import EditMessageText

    class DeletedBot(FakeBot):
        async def edit_message_text(self, text, chat_id, message_id, **kw):
            raise TelegramBadRequest(EditMessageText(text=text), "Bad Request: message to edit not found")

        async def delete_message(self, *a, **kw):
            return True

        async def pin_chat_message(self, *a, **kw):
            return True

    async def go():
        await db.init()
        bot, chat = DeletedBot(), -4545
        r = runner.Runner(bot, chat, {"lobby": 60})
        runner.RUNNERS[chat] = r
        try:
            r.lobby_msg, r.lobby_deadline = 5, __import__("time").time() + 60
            await r._refresh_lobby()  # admin ro'yxatni o'chirgan - qayta chiqadi
            assert r.lobby_msg != 5 and bot.sent[-1][0] == chat
        finally:
            runner.RUNNERS.pop(chat, None)
            r.close()

    asyncio.run(go())


def test_lobby_bumps_down_after_ten_messages(monkeypatch):
    """Ro'yxatdan keyin odamlar 10 xabar yozsa - ro'yxat pastga qayta chiqadi; buyruqlar sanalmaydi."""
    import time
    from types import SimpleNamespace
    from mafia_zone import handlers, moderation

    class PinBot(FakeBot):
        async def delete_message(self, *a, **kw):
            return True

        async def pin_chat_message(self, *a, **kw):
            return True

    async def no_mod(*a):
        return False

    async def nothing(*a, **kw):
        return None

    monkeypatch.setattr(moderation, "auto", no_mod)

    async def go():
        await db.init()
        bot, chat = PinBot(), -4546
        r = runner.Runner(bot, chat, {"lobby": 60})
        r._start_game = nothing
        try:
            r.lobby_msg = 5
            msg = lambda t: SimpleNamespace(chat=SimpleNamespace(id=chat, type="supergroup"), text=t,
                                            sender_chat=None, message_id=1, delete=nothing)
            for t in ["/game"] * 3 + ["salom"] * 9:
                await handlers.drop_commands(nothing, msg(t), {"bot": bot})
            assert r.lobby_msgs == 9
            r.lobby_deadline = time.time() + 1.5
            await r._lobby_loop()
            assert r.lobby_msg == 5  # 9 ta - hali yo'q
            await handlers.drop_commands(nothing, msg("salom"), {"bot": bot})
            r.lobby_deadline = time.time() + 1.5
            await r._lobby_loop()
            assert r.lobby_msg != 5 and r.lobby_msgs == 0
        finally:
            r.close()

    asyncio.run(go())


def test_couple_game_through_runner():
    """/couplegame: juftlar birga; parasi yo'q / jufti kelmaganlar shu o'yin uchun tasodifiy juft bo'ladi (toq - bittasi
    chiqariladi, bazada para bo'lmaydi); oxirgi tirik juft yutadi."""
    from mafia_zone import handlers

    async def go():
        await db.init()
        bot, base = CleanBot(), 9_100_000
        runner.BOT_USERNAME = "AdmiralMafiaBot"
        for chat in range(-51, -59, -1):
            single = base + 99_000 - chat  # umuman parasi yo'q
            k = 2 + (-chat) % 5  # 2..6 para
            uids = [base + chat * -100 + i for i in range(1, 2 * k + 3)]
            for u in uids:
                await db.upsert_user(u, f"o'yinchi {u}", None)
            for a, b in zip(uids[:2 * k:2], uids[1:2 * k:2]):
                assert await db.make_couple(a, b)
            assert await db.make_couple(uids[-2], uids[-1])  # bu juftning faqat biri qo'shiladi
            settings = {"lobby": 0, "night": 0, "day": 0, "vote": 0, "items": True, "disabled": []}
            r = AutoRunner(bot, chat, settings, couple=True)
            said = []

            async def answer(text=None, **kw):
                said.append(text)
            odd = chat % 2  # toq chatlarda yolg'iz o'yinchi yo'q -> uids[-2] juftsiz qoladi
            for u in uids[:-1] + ([] if odd else [single]):
                runner.PLAYING.pop(u, None)
                await db.upsert_user(u, f"o'yinchi {u}", None)
                m = SimpleNamespace(from_user=SimpleNamespace(id=u, full_name=f"o'yinchi {u}", username=None),
                                    answer=answer)
                await handlers.cmd_start(m, bot, SimpleNamespace(args=f"join{chat}"))
            assert said[-1] == texts.JOINED and (odd or single in dict(r.members))
            lobby = r._lobby_text()
            assert lobby.startswith("❤️ 𝐏𝐚𝐫𝐚𝐥𝐚𝐫") and "💞" not in lobby and "🎲" not in lobby
            assert "\n🤍 " in lobby and lobby.count("\n❤️ ") == k  # har para yangi qatorda, parasizlar 🤍 qatorida
            assert r._lobby_kb().inline_keyboard[0][0].style == "danger"  # qizil qo'shilish tugmasi
            r.lobby_msg = 1
            n0 = len(bot.sent)
            await r._start_game()
            g = r.game
            assert g.couple_mode and g.phase == FINISHED
            if odd:  # juft topilmadi - chiqarildi
                assert uids[-2] not in g.pairs and len(g.players) == 2 * k
                assert (uids[-2], texts.COUPLE_DROPPED) in bot.sent[n0:]
            else:  # shu o'yin uchun tasodifiy juft, bazada para emas
                assert g.pairs[uids[-2]] == single and g.pairs[single] == uids[-2] and len(g.players) == 2 * k + 2
                assert await db.partner(single) is None and await db.partner(uids[-2]) == uids[-1]
                # boshlanishda alohida juftlar ro'yxati yo'q (oddiy o'yindek); juftlar tiriklar ro'yxatida
                group = [t or "" for c, t in bot.sent[n0:] if c == chat]
                assert not any("𝐏𝐚𝐫𝐚𝐥𝐚𝐫 𝐨'𝐲𝐢𝐧𝐢 𝐛𝐨𝐬𝐡𝐥𝐚𝐧𝐝𝐢" in t for t in group)
                assert any(sum(ln.startswith("❤️ ") and " + " in ln for ln in t.split("\n")) == k + 1 for t in group)
            won = {p.uid for p in g.players if p.won}
            assert g.winner == "draw" and not won or len(won) == 2 and g.pairs[min(won)] == max(won)
        for _, text in bot.sent:
            assert_telegram_html(text)
        assert not any((t or "").startswith("❤️ 𝐏𝐚𝐫𝐚𝐥𝐚𝐫") and "𝐛𝐨𝐬𝐡𝐥𝐚𝐧𝐝𝐢!" in t for _, t in bot.sent)
        assert any("Juftingiz" in t for _, t in bot.sent)

    asyncio.run(go())


def test_partner_chat_with_plus():
    from mafia_zone.engine.game import Game

    async def go():
        bot = FakeBot()
        r = runner.Runner(bot, -4646, {})
        r.game = Game.create(-4646, [(i, f"p{i}") for i in range(1, 7)], 3)
        r.game.pairs = {1: 2, 2: 1}
        assert await r.on_private_text(1, "+salom jonim")
        assert any(c == 2 and "salom jonim" in t for c, t in bot.sent) and any(c == 1 for c, _ in bot.sent)
        n = len(bot.sent)
        assert await r.on_private_text(3, "+salom")  # juft yo'q
        assert bot.sent[n:] == [(3, texts.NO_PARTNER)]
        n = len(bot.sent)
        assert await r.on_private_text(2, "oddiy xabar")  # + siz ham juftga boradi (faqat juft bilan gaplashadi)
        assert bot.sent[n:][0][0] == 1 and "oddiy xabar" in bot.sent[n:][0][1] and bot.sent[n:][1] == (2, texts.PARTNER_SENT)
        alive = texts.alive_list(r.game)
        assert alive.count("❤️") == 1 and " + " in alive and alive.count("\n") == len(r.game.players) - 1
        assert "+</b>" not in texts.mates_card(r.game, 1)
        r.close()

    asyncio.run(go())


def test_ghost_media_goes_to_the_dead():
    """O'lik Pro yuborgan stiker/GIF/ovozli xabar: boshqa o'liklarga sarlavha + nusxa; tiriklarga emas; tirik yuborsa - hech narsa."""
    from mafia_zone.engine.game import Game

    class CopyBot(FakeBot):
        copied = []

        async def copy_message(self, chat_id, from_chat_id, message_id, **kw):
            self.copied.append((chat_id, from_chat_id, message_id))
            return SimpleNamespace(message_id=1)

    async def go():
        bot = CopyBot()
        r = runner.Runner(bot, -4648, {})
        r.game = Game.create(-4648, [(i, f"p{i}") for i in range(1, 7)], 3)
        for u in (1, 2, 3):
            r.game.get(u).alive = False
        assert await r.on_private_media(1, 55)  # Pro emas - yuborilmaydi, Pro taklifi
        assert not bot.copied and bot.sent[-1] == (1, texts.GHOST_MEDIA_PRO)
        from datetime import timedelta
        pro.set_user(1, db.now() + timedelta(days=3), None, 1)
        try:
            assert await r.on_private_media(1, 55)
        finally:
            pro.set_user(1, None, None)
        assert sorted(bot.copied) == [(2, 1, 55), (3, 1, 55)]
        assert {c for c, t in bot.sent if "narigi dunyodan" in t} == {2, 3}
        bot.copied.clear()
        assert not await r.on_private_media(4, 56) and not bot.copied  # tirik
        r.close()

    asyncio.run(go())


class ReplyBot(FakeBot):
    def __init__(self):
        super().__init__()
        self._id, self.log = 1000, []

    async def send_message(self, chat_id, text, **kw):
        m = await super().send_message(chat_id, text, **kw)
        rp = kw.get("reply_parameters")
        self.log.append((chat_id, m.message_id, rp and rp.message_id))
        return m

    async def copy_message(self, chat_id, from_chat_id, message_id, **kw):
        self._id += 1
        self.log.append((chat_id, self._id, None))
        return SimpleNamespace(message_id=self._id)

    def take(self):
        out, self.log = self.log, []
        return out


def test_ghost_reply_points_to_each_ones_own_copy():
    """Narigi dunyoda reply: muallifda o'z xabariga, boshqalarda o'z nusxasiga; nusxasi yo'qda - oddiy xabar."""
    from datetime import timedelta
    from mafia_zone.engine.game import Game

    async def go():
        bot = ReplyBot()
        r = runner.Runner(bot, -4649, {})
        r.game = Game.create(-4649, [(i, f"p{i}") for i in range(1, 7)], 3)
        for u in (1, 2, 3):
            r.game.get(u).alive = False
        await r.on_private_text(1, "salom", None, 10)
        ids = {c: i for c, i, rep in bot.take() if rep is None}
        assert set(ids) == {2, 3}
        r.game.get(4).alive = False  # keyin o'lgan: eski xabar unda yo'q
        await r.on_private_text(2, "javob", None, 20, ids[2])
        got = bot.take()
        assert {c: rep for c, _, rep in got} == {1: 10, 3: ids[3], 4: None}
        await r.on_private_text(1, "javobga javob", None, 11, next(i for c, i, _ in got if c == 1))
        assert {c: rep for c, _, rep in bot.take()} == {2: 20, 3: got[1][1], 4: got[2][1]}
        await r.on_private_text(3, "begona xabarga reply", None, 30, 999)
        assert all(rep is None for *_, rep in bot.take())
        pro.set_user(1, db.now() + timedelta(days=3), None, 1)
        try:
            await r.on_private_media(1, 12, 11)  # o'z xabariga reply qilgan stiker
        finally:
            pro.set_user(1, None, None)
        media = [x for x in bot.take() if x[0] in (2, 3)]
        assert media[0][2] and media[1][2] is None  # sarlavha reply, keyin nusxa
        for head_or_copy in media[:2]:  # sarlavhaga ham, stikerga ham reply bo'ladi -> 3 da stiker nusxasiga
            await r.on_private_text(2, "zo'r", None, 21, head_or_copy[1])
            assert {c: rep for c, _, rep in bot.take()}[3] == media[3][1]
        r.close()

    asyncio.run(go())


def test_night_and_couple_chat_replies():
    """Mafiya tungi chati, Donishmand (ismsiz) va 💞 juftlar chatida ham reply har kimning o'z nusxasiga."""
    from mafia_zone.engine.game import Game

    async def go():
        bot = ReplyBot()
        r = runner.Runner(bot, -4650, {})
        g = r.game = Game.create(-4650, [(i, f"p{i}") for i in range(1, 7)], 3)
        for u, role in zip(range(1, 7), ("don", "mafiya", "donishmand", "komissar", "serjant", "tinch")):
            g.get(u).role = role
        assert g.phase == NIGHT
        for a, b, reader in ((1, 2, 3), (4, 5, 3)):  # mafiya; Komissar-Serjant
            assert await r.on_private_text(a, "kimni?", None, 10)
            ids = {c: i for c, i, rep in bot.take()}
            assert set(ids) == {b, reader}
            assert await r.on_private_text(b, "uni", None, 20, ids[b])
            assert {c: rep for c, _, rep in bot.take()} == {a: 10, reader: ids[reader]}
        assert not [t for c, t in bot.sent if c == 3 and "tg://user" in t]  # Donishmandga ism ochilmaydi
        g.pairs = {1: 6, 6: 1}
        await r.on_private_text(1, "+ salom", None, 11)
        mid = next(i for c, i, _ in bot.take() if c == 6)
        await r.on_private_text(6, "salom!", None, 60, mid)
        assert (1, 11) in {(c, rep) for c, _, rep in bot.take()}
        r.close()

    asyncio.run(go())


def test_couple_join_asks_gender_once():
    """Paralar ro'yxati: parasiz qo'shilganda guruhda faqat o'ziga jins tanlovi (bir marta); /couple juftiga yo'q."""
    from mafia_zone import handlers

    async def go():
        await db.init()
        bot, chat = FakeBot(), -4650
        a, b, c = range(9_300_001, 9_300_004)
        for u in (a, b, c):
            runner.PLAYING.pop(u, None)
            await db.upsert_user(u, f"p{u}", None)
            await db.break_couple(u)
            await db.set_gender(u, None)
        assert await db.make_couple(b, c)
        r = runner.Runner(bot, chat, {"lobby": 60}, couple=True)
        said = []

        async def answer(text=None, **kw):
            said.append(text)
        try:
            for u in (a, a, b):
                m = SimpleNamespace(from_user=SimpleNamespace(id=u, full_name=f"p{u}", username=None), answer=answer)
                await handlers.cmd_start(m, bot, SimpleNamespace(args=f"join{chat}"))
            asks = [x for x in getattr(bot, "eph", []) if x[2] == texts.GENDER_ASK]
            assert [(x[0], x[1]) for x in asks] == [(chat, a)]  # qayta bosganda ham, para b ga ham yo'q
            cq = SimpleNamespace(from_user=SimpleNamespace(id=a), data=f"gd:{chat}:f",
                                 message=SimpleNamespace(ephemeral_message_id=5), answer=lambda *x, **k: asyncio.sleep(0))
            await handlers.cb_gender(cq, bot)
            assert r.genders == {a: "f"} and (chat, a, 5) in bot.eph_deleted
            assert (await db.get_user(a)).gender == "f"
            r.close()  # keyingi para o'yini: tanlov eslab qolingan, qayta so'ralmaydi
            r = runner.Runner(bot, chat, {"lobby": 60}, couple=True)
            m = SimpleNamespace(from_user=SimpleNamespace(id=a, full_name=f"p{a}", username=None), answer=answer)
            await handlers.cmd_start(m, bot, SimpleNamespace(args=f"join{chat}"))
            assert r.genders == {a: "f"} and len([x for x in bot.eph if x[2] == texts.GENDER_ASK]) == 1
        finally:
            r.close()
            await db.break_couple(b)

    asyncio.run(go())


def test_random_pairs_get_couple_offer():
    """Paralar o'yinidan keyin tasodifiy juftga taklif: ikkalasi ✅ - para + guruhga xabar; ❌ - bekor; haqiqiy juftga yo'q."""
    from mafia_zone import handlers
    from mafia_zone.engine.game import Game

    async def go():
        await db.init()
        bot, chat = FakeBot(), -4649
        a, b, c, d, e, f = range(9_200_001, 9_200_007)
        for u in (a, b, c, d, e, f):
            await db.upsert_user(u, f"p{u}", None)
            await db.break_couple(u)
        assert await db.make_couple(e, f)  # haqiqiy para - taklif yo'q
        r = runner.Runner(bot, chat, {})
        g = Game.create(chat, [(u, f"p{u}") for u in (a, b, c, d, e, f)], 3)
        g.pairs = {a: b, b: a, c: d, d: c, e: f, f: e}
        await r.offer_pairs(g)
        r.close()
        got = {u for u, t in bot.sent if "haqiqiy para" in t}
        assert got == {a, b, c, d} and set(runner.OFFERS) == {(a, b), (c, d)}

        def cq(uid, data):
            return SimpleNamespace(from_user=SimpleNamespace(id=uid), data=data, message=SimpleNamespace(message_id=7),
                                   answer=lambda *x, **k: asyncio.sleep(0))
        await handlers.cb_pair_offer(cq(c, f"po:{a}:{b}:1"), bot)  # begona - hech narsa
        assert not runner.OFFERS[(a, b)]["yes"]
        await handlers.cb_pair_offer(cq(a, f"po:{a}:{b}:1"), bot)
        assert bot.sent[-1] == (a, texts.PAIR_OFFER_WAIT) and await db.partner(a) is None
        await handlers.cb_pair_offer(cq(b, f"po:{a}:{b}:1"), bot)
        assert await db.partner(a) == b and (a, b) not in runner.OFFERS
        made = texts.couple_made(a, f"p{a}", b, f"p{b}")
        assert {(u, t) for u, t in bot.sent[-3:]} == {(b, made), (a, made), (chat, made)}
        await handlers.cb_pair_offer(cq(c, f"po:{c}:{d}:0"), bot)
        await handlers.cb_pair_offer(cq(d, f"po:{c}:{d}:1"), bot)
        assert bot.sent[-1] == (d, texts.PAIR_OFFER_GONE) and await db.partner(c) is None
        for u in (a, e):
            await db.break_couple(u)

    asyncio.run(go())


def test_player_numbers_stay_the_same():
    """O'yin boshidagi raqam saqlanadi: 5-o'yinchi chiqsa, ro'yxatda 5 bo'lmaydi; tugmalarda ham shu raqam."""
    from mafia_zone.engine.game import Game

    g = Game.create(-4747, [(i, f"p{i}") for i in range(1, 8)], 3)
    g.get(2).alive = g.get(5).alive = False
    lines = texts.alive_list(g).split("\n")[1:]
    assert [ln.split(".")[0] for ln in lines] == ["1", "3", "4", "6", "7"]
    r = runner.Runner(FakeBot(), -4747, {})
    r.game, r.game_id = g, 1
    g.start_voting()
    texts_ = [b.text for row in r.vote_kb(1).inline_keyboard for b in row]
    assert [t.replace(texts.USER_MARK, "") for t in texts_[:4]] == ["3. p3", "4. p4", "6. p6", "7. p7"]
    r.close()


def test_items_not_spent_when_game_not_created():
    """Guruhda o'yin allaqachon bor (create_game -> None): maska yechilmasin."""
    async def go():
        await db.init()
        u = 8_800_001
        await db.upsert_user(u, "Ali", None)
        await db.change_item(u, "mask", 1)
        r = runner.Runner(FakeBot(), -8801, {"lobby": 0, "night": 0, "day": 0, "vote": 0, "items": True,
                                              "afk": True, "disabled": []})
        r.members = [(u, "Ali")]
        r.add_bots(5)
        orig, db.create_game = db.create_game, lambda *a: asyncio.sleep(0, None)
        try:
            await r._start_game()
        finally:
            db.create_game = orig
        assert {i.item: i.qty for i in await db.inventory(u)}["mask"] == 1
    asyncio.run(go())


def _night_runner(roles):
    from mafia_zone.engine.game import Game, Player
    bot = FakeBot()
    r = runner.Runner(bot, -8802, {"lobby": 0, "night": 60, "day": 0, "vote": 0, "items": False,
                                    "afk": True, "disabled": []})
    r.game = Game(-8802, 1, [Player(8_802_000 + i, f"p{i}", c) for i, c in enumerate(roles)], afk_limit=0)
    r.game_id = 1
    return r, bot, [p.uid for p in r.game.players]


def test_donishmand_overhears_mafia_and_komissar_at_night():
    async def go():
        r, bot, (don, maf, kom, ser, dsh, tin) = _night_runner(["don", "mafiya", "komissar", "serjant",
                                                                 "donishmand", "tinch"])
        assert await r.on_private_text(don, "3-ni olamiz")
        got = {c: t for c, t in bot.sent}
        assert "3-ni olamiz" in got[maf] and "3-ni olamiz" in got[dsh] and "p0" not in got[dsh]  # ismsiz
        bot.sent.clear()
        assert await r.on_private_text(kom, "2 shubhali")
        got = {c: t for c, t in bot.sent}
        assert "2 shubhali" in got[ser] and "2 shubhali" in got[dsh] and don not in got
        bot.sent.clear()
        assert not await r.on_private_text(tin, "salom")  # tinch aholi yozishmasi eshitilmaydi
        assert not bot.sent
        r.close()
    asyncio.run(go())


def test_night_chat_is_explained_and_donishmand_is_told_to_listen():
    """O'yinchilar tunda sheriklariga yozish mumkinligini bilmasa, Donishmand hech narsa eshitmaydi."""
    async def go():
        r, bot, (don, maf, kom, ser, dsh, tin) = _night_runner(["don", "mafiya", "komissar", "serjant",
                                                                 "donishmand", "tinch"])
        for uid in (don, maf, kom, ser):  # sheriklar - alohida toza xabar (rol kartasida emas)
            assert texts.mates_card(r.game, uid) and texts.mates_card(r.game, uid) not in texts.role_card(r.game, uid)
        assert texts.mates_card(r.game, tin) is None and texts.role_msgs(r.game, tin) == [texts.role_card(r.game, tin)]
        await r._intro(NIGHT, 60)
        got = [t for c, t in bot.sent if c == dsh]
        assert any(texts.DONISHMAND_NIGHT in t for t in got)
        assert any(texts.NIGHT_CHAT_HINT in t for c, t in bot.sent if c == don)  # tungi tanlovda ham eslatma
        r.close()
    asyncio.run(go())


def test_double_taps_do_nothing_twice():
    """Tugma ikki marta bosilsa: ikkinchisi e'tiborsiz (xarid, PRO, ovoz...); ovoz va mafiya xabari takrorlanmaydi."""
    from mafia_zone import handlers
    from mafia_zone.engine.game import Game

    async def go():
        calls, answered = [], []

        async def handler(cq, data):
            calls.append(cq.data)

        async def answer(*a, **kw):
            answered.append(a)
        cq = lambda d, u=1: SimpleNamespace(data=d, from_user=SimpleNamespace(id=u), answer=answer)
        await handlers.drop_double_taps(handler, cq("pro:d:30"), {})
        await handlers.drop_double_taps(handler, cq("pro:d:30"), {})  # darhol ikkinchi bosish
        await handlers.drop_double_taps(handler, cq("pro:d:30", u=2), {})  # boshqa odam - o'tadi
        await handlers.drop_double_taps(handler, cq("b:shield"), {})  # boshqa tugma - o'tadi
        assert calls == ["pro:d:30", "pro:d:30", "b:shield"] and len(answered) == 1

        await db.init()
        bot = FakeBot()
        r = runner.Runner(bot, -8811, {})
        r.game, r.game_id = Game.create(-8811, [(i, f"p{i}") for i in range(1, 9)], 3), 59
        g = r.game
        try:
            g.start_voting()
            assert await r.on_vote(1, g.day, 2)
            assert not await r.on_vote(1, g.day, 3)  # ovoz qabul qilingan - o'zgarmaydi, lenta takrorlanmaydi
            assert g.votes[1] == 2 and len(r.live_lines) == 1
            g.phase, r.live_lines = runner.NIGHT, []
            don = g.by_role("don")
            mates = [m.uid for m in g.teammates(don.uid) if m.alive]
            target = next(t for t in g.targets(don.uid, "mafia_kill"))
            n = len(bot.sent)
            assert await r.on_action(don.uid, g.day, "mafia_kill", target)
            assert await r.on_action(don.uid, g.day, "mafia_kill", target)
            assert len([c for c, _ in bot.sent[n:] if c in mates]) == len(mates)  # sheriklarga bir marta
        finally:
            r.close()
    asyncio.run(go())


def test_owner_kicks_player():
    """/kick - faqat bot egasi (ADMIN_IDS): reply yoki raqam bilan; guruh admini/oddiy o'yinchi chiqara olmaydi."""
    from mafia_zone import config, handlers
    from mafia_zone.engine.game import Game

    async def go():
        await db.init()
        owner, chat = 1, -8810
        old, config.ADMIN_IDS = config.ADMIN_IDS, {owner}
        bot = FakeBot()
        r = runner.Runner(bot, chat, {})
        r.game, r.game_id = Game.create(chat, [(i, f"p{i}") for i in range(2, 9)], 3), 58
        for p in r.game.players:
            runner.PLAYING[p.uid] = r
        said = []

        async def answer(text, **kw):
            said.append(text)

        def msg(uid, reply_to=None):
            rep = SimpleNamespace(from_user=SimpleNamespace(id=reply_to)) if reply_to else None
            return SimpleNamespace(chat=SimpleNamespace(id=chat), from_user=SimpleNamespace(id=uid),
                                   reply_to_message=rep, answer=answer, sender_chat=None)
        try:
            await handlers.cmd_kick(msg(2, reply_to=3), SimpleNamespace(args=None))  # o'yinchi - yo'q
            assert r.game.get(3).alive and not said
            await handlers.cmd_kick(msg(owner, reply_to=3), SimpleNamespace(args=None))
            assert not r.game.get(3).alive and 3 not in runner.PLAYING
            assert any("shaharni tashlab qochdi" in t for _, t in bot.sent if t) and "o'yindan chiqdi" in said[-1]
            assert not any("chiqarildi" in t for _, t in bot.sent if t)  # /leave dagidek, "chiqarildi" emas
            await handlers.cmd_kick(msg(owner), SimpleNamespace(args="5"))  # o'yin boshidagi raqam: 5 -> uid 6
            assert not r.game.get(6).alive
            lobby = runner.Runner(bot, chat - 1, {})
            lobby.members = [(20, "a"), (21, "b")]
            runner.PLAYING[21] = lobby
            m = msg(owner, reply_to=21)
            m.chat.id = chat - 1
            await handlers.cmd_kick(m, SimpleNamespace(args=None))
            assert lobby.members == [(20, "a")] and said[-1] == texts.left_game(21, "b")
            lobby.close()
        finally:
            config.ADMIN_IDS = old
            r.close()
    asyncio.run(go())


def test_stop_stops_couple_game():
    """💞 Paralar o'yini umumiy /stop bilan to'xtaydi; alohida /couplestart /couplestop buyruqlari yo'q."""
    from mafia_zone import config, handlers
    from mafia_zone.__main__ import GROUP_COMMANDS

    async def go():
        await db.init()
        owner = 1
        old, config.ADMIN_IDS = config.ADMIN_IDS, {owner}
        try:
            r = runner.Runner(FakeBot(), -8803, {}, couple=True)
            msg = SimpleNamespace(chat=SimpleNamespace(id=-8803), from_user=SimpleNamespace(id=owner),
                                  sender_chat=None)
            await handlers.cmd_stop(msg, FakeBot())
            assert -8803 not in runner.RUNNERS
        finally:
            config.ADMIN_IDS = old
    asyncio.run(go())
    menu = [c.command for c in GROUP_COMMANDS]
    assert "couplegame" in menu and "couplestart" not in menu and "couplestop" not in menu


def test_owner_couple_can_uncouple():
    """Bot egasining parasi endi qulflanmagan: /uncouple oddiy ishlaydi."""
    from mafia_zone import config, handlers

    async def go():
        await db.init()
        a, b = 2001717965, 7755486947
        for u in (a, b):
            await db.upsert_user(u, f"u{u}", None)
        await db.make_couple(a, b)
        assert not hasattr(config, "LOCKED_COUPLE")
        replies = []
        msg = SimpleNamespace(from_user=SimpleNamespace(id=a, full_name="x", username=None),
                              reply=lambda t, **k: asyncio.sleep(0, replies.append(t)))
        await handlers.cmd_uncouple(msg)
        assert await db.partner(a) is None and await db.partner(b) is None
    asyncio.run(go())


def test_settings_and_denials_only_for_caller():
    """/settings guruhda faqat yozgan adminga (ephemeral), ➕ shu xabarni tahrirlaydi; rad javoblari ham faqat yozganga."""
    from mafia_zone import config, handlers

    class Bot(FakeBot):
        async def edit_ephemeral_message_text(self, **kw):
            self.eph_kb = kw
            return True

    async def go():
        await db.init()
        bot, chat, admin = Bot(), -4648, 4_648_001
        config.ADMIN_IDS.add(admin)
        user = SimpleNamespace(id=admin, full_name="A", username=None)
        msg = SimpleNamespace(bot=bot, chat=SimpleNamespace(id=chat, type="supergroup", title="g"), from_user=user,
                              sender_chat=None, answer=None)
        await handlers.cmd_settings(msg, bot)
        assert bot.eph[-1][:2] == (chat, admin) and handlers.SET_EPH[admin][0] == chat
        eid = handlers.SET_EPH[admin][1]
        cq = SimpleNamespace(bot=bot, from_user=user, data="s:lobby:+", answer=lambda *a, **k: asyncio.sleep(0),
                             message=SimpleNamespace(chat=SimpleNamespace(id=chat), ephemeral_message_id=eid))
        before = (await db.group_settings(chat))["lobby"]
        await handlers.cb_settings(cq, bot)
        assert (await db.group_settings(chat))["lobby"] > before and bot.eph_kb["ephemeral_message_id"] == eid
        assert texts.dur(before + 30) in bot.eph_kb["text"]  # qiymat matnda (telefonda tugmaga sig'maydi)
        cq.data = "s:close"
        await handlers.cb_settings(cq, bot)  # ❌ Yopish - xabar o'chadi
        assert bot.eph_deleted[-1] == (chat, admin, eid) and admin not in handlers.SET_EPH
        # xabar raqamisiz kelgan callback (saqlangan raqam) va o'chmagan xabar - tugmasiz "yopildi", javob avval
        await handlers.cmd_settings(msg, bot)
        eid2, order = handlers.SET_EPH[admin][1], []
        cq2 = SimpleNamespace(bot=bot, from_user=user, data="s:close", message=SimpleNamespace(chat=SimpleNamespace(id=chat)),
                              answer=lambda *a, **k: order.append("answer") or asyncio.sleep(0))
        async def no_delete(**kw):
            order.append("delete")
        bot.delete_ephemeral_message = no_delete
        await handlers.cb_settings(cq2, bot)
        assert order == ["answer", "delete"] and bot.eph_kb["ephemeral_message_id"] == eid2
        assert bot.eph_kb["text"] == texts.SETTINGS_CLOSED and bot.eph_kb["reply_markup"] is None
        msg.from_user = SimpleNamespace(id=admin + 1, full_name="B", username=None)
        await handlers.cmd_stop(msg, bot)  # o'yin yo'q - faqat yozganga
        assert bot.eph[-1] == (chat, admin + 1, texts.NO_GAME_HERE)
    try:
        asyncio.run(go())
    finally:
        config.ADMIN_IDS.discard(4_648_001)


def test_bot_pin_notice_deleted():
    """Bot qadagan xabar haqidagi xizmat xabari o'chadi, odam qadagani qoladi."""
    from mafia_zone import handlers
    gone = []

    async def go():
        for who in (42, 7):
            async def delete(who=who):
                gone.append(who)
            msg = SimpleNamespace(bot=SimpleNamespace(id=42), from_user=SimpleNamespace(id=who), delete=delete)
            await handlers.on_pinned(msg)
    asyncio.run(go())
    assert gone == [42]


def test_groupgame_lobby_switch_and_unequal_cancel():
    """⚪⚫ Oq-Qora: jamoa tanlab qo'shiladi, almashtirsa o'tadi; teng bo'lmasa bekor, teng bo'lsa o'ynaladi."""
    settings = {"lobby": 0, "night": 0, "day": 0, "vote": 0, "items": False, "disabled": []}

    async def go():
        await db.init()
        bot = FakeBot()
        r = AutoRunner(bot, -9101, settings, teams=True)
        for uid in range(9101, 9107):
            runner.PLAYING.pop(uid, None)
            await db.upsert_user(uid, f"p{uid}", None)
        assert r.join(9101, "a") == texts.TEAM_PICK and not r.members  # jamoasiz qo'shilib bo'lmaydi
        for uid in range(9101, 9107):
            r.join(uid, f"p{uid}", "oq" if uid < 9104 else "qora")
        r.join(9101, "a", "qora")  # almashtirdi: 2 : 4
        assert len(r.members) == 6 and r.sides[9101] == "qora"
        lobby = r._lobby_text()
        assert lobby.startswith("⚪⚫ 𝐎𝐪-𝐐𝐨𝐫𝐚") and "(⚪ 2 : ⚫ 4)" in lobby and "\n⚪ " in lobby and "\n⚫ " in lobby
        rows = [ln for ln in lobby.split("\n") if ln[:1] in ("⚪", "⚫") and not ln.startswith("⚪⚫")]
        assert len(rows) == 6 and all(ln.count("tg://user") == 1 for ln in rows)  # har o'yinchi alohida qatorda
        await r._start_game()
        assert r.game is None and bot.sent[-1] == (-9101, texts.teams_unequal(2, 4)) and -9101 not in runner.RUNNERS
        r = AutoRunner(bot, -9102, settings, teams=True)
        for uid in range(9101, 9107):
            runner.PLAYING.pop(uid, None)
            r.join(uid, f"p{uid}", "oq" if uid % 2 else "qora")
        await r._start_game()
        g = r.game
        assert g.phase == FINISHED and set(g.sides.values()) == {"oq", "qora"}
        if g.winner in ("oq", "qora"):
            assert {p.uid for p in g.players if p.won} == {u for u, s in g.sides.items() if s == g.winner}
        for _, text in bot.sent:
            assert_telegram_html(text)
    asyncio.run(go())


def test_top_groups_and_donate():
    """TOP guruhlar: 4 o'yin = 1 ball, 1 💎 = 2 ball; /donate olmosni guruhga o'tkazadi (yetmasa - faqat yozganga);
    guruh nomi havola: ochiq - t.me/username, yopiq - bot yaratgan taklif havolasi (bazada saqlanadi, har LINK_TTL da
    Telegram'dan yangilanadi: admin havolani almashtirsa - yangisi, bot taklif huquqidan ayrilsa - havolasiz nom)."""
    from mafia_zone import handlers

    class Bot(FakeBot):
        made, invite, primary, status = 0, True, None, "administrator"

        async def get_chat_member(self, chat_id, uid):
            if Bot.status == "kicked":
                raise TelegramForbiddenError(method=None, message="Forbidden: bot was kicked from the group chat")
            return SimpleNamespace(status=Bot.status, can_invite_users=Bot.invite)

        async def get_chat(self, chat_id):
            return SimpleNamespace(invite_link=Bot.primary)

        async def create_chat_invite_link(self, chat_id, name=None, **kw):
            Bot.made += 1
            return SimpleNamespace(invite_link=f"https://t.me/+inv{-chat_id}")

    async def go():
        await db.init()
        bot, uid = Bot(), 7_771_001
        await db.upsert_user(uid, "Donor", None)
        await db.add_balance(uid, 0, 5 - (await db.get_user(uid)).diamonds)
        await db.group_settings(-7771, "Ochiq <guruh>", "ochiqguruh")
        await db.group_settings(-7772, "Yopiq guruh", "")
        user = SimpleNamespace(id=uid, full_name="Donor", username=None)
        msg = SimpleNamespace(bot=bot, chat=SimpleNamespace(id=-7772, type="supergroup", title="Yopiq guruh", username=None),
                              from_user=user, sender_chat=None, answer=None)
        replies = []
        msg.reply = lambda text, **kw: asyncio.sleep(0, replies.append(text))
        await handlers.cmd_donate(msg, bot, SimpleNamespace(args="3"))
        assert (await db.get_user(uid)).diamonds == 2 and "3 💎</b> donat qildi!" in bot.sent[-1][1]
        await handlers.cmd_donate(msg, bot, SimpleNamespace(args="3"))  # 2 ta qoldi - yetmaydi
        assert (await db.get_user(uid)).diamonds == 2 and replies[-1] == texts.NO_DIAMONDS  # hammaga ko'rinadi
        await handlers.cmd_donate(msg, bot, SimpleNamespace(args=""))
        assert replies[-1] == texts.DONATE_HOW
        await db.donate(uid, -7771, 1)
        rows = {r["chat_id"]: r for r in await db.top_groups(None)}
        assert rows[-7772]["points"] >= 6 and rows[-7771]["points"] >= 2
        mine = lambda: [r for r in rows.values() if r["chat_id"] in (-7771, -7772)]  # boshqa testlar guruhlari ham bor
        text = texts.top_groups(await handlers._link_groups(bot, mine()))
        rows = {r["chat_id"]: r for r in await db.top_groups(None)}
        await handlers._link_groups(bot, mine())
        assert 'href="https://t.me/ochiqguruh"' in text and "&lt;guruh&gt;" in text
        assert 'href="https://t.me/+inv7772"' in text and Bot.made == 1  # havola bir marta yaratiladi
        assert rows[-7772]["gems"] == 3 and "Donor" not in text and "· 3💎" in text  # nom, ball va donat olmos
        assert_telegram_html(text)

        async def link_now():  # LINK_TTL o'tdi
            handlers._LINK_AT.clear()
            return {r["chat_id"]: r["invite"] for r in await handlers._link_groups(bot, [
                r for r in await db.top_groups(None) if r["chat_id"] == -7772])}[-7772]
        Bot.primary = "https://t.me/+yangi"  # admin havolani almashtirdi
        assert await link_now() == "https://t.me/+yangi" and Bot.made == 1
        Bot.invite = False  # bot taklif huquqidan ayrildi - eski havola ishlamaydi
        assert await link_now() == "" and 'href' not in texts.group_link({"title": "x", "username": "", "invite": ""})

        # botni adminlikdan olishdi / guruhdan chiqarishdi - TOP guruhlarda chiqmaydi, qayta admin qilishsa - qaytadi
        async def shown():
            handlers._LINK_AT.clear()
            return {r["chat_id"] for r in await handlers._link_groups(bot, await db.top_groups(None), limit=10**6)}
        assert {-7771, -7772} <= await shown()
        Bot.status = "member"
        assert not {-7771, -7772} & await shown()
        assert not {-7771, -7772} & {r["chat_id"] for r in await db.top_groups(None)}  # bazada belgilandi
        Bot.status = "administrator"
        full = SimpleNamespace(status="administrator")
        for c in (-7771, -7772):
            await handlers.on_bot_member(SimpleNamespace(chat=SimpleNamespace(id=c, type="supergroup"),
                                                         old_chat_member=SimpleNamespace(status="member"),
                                                         new_chat_member=full), bot)
        assert {-7771, -7772} <= await shown()
        Bot.status = "kicked"
        assert not {-7771, -7772} & await shown()
        await handlers.on_bot_member(SimpleNamespace(chat=SimpleNamespace(id=-7771, type="supergroup"),
                                                     old_chat_member=SimpleNamespace(status="kicked"),
                                                     new_chat_member=full), bot)
        assert -7771 in {r["chat_id"] for r in await db.top_groups(None)}  # ballari saqlangan
    asyncio.run(go())


def test_rank_tags_after_game():
    from mafia_zone import texts
    assert texts.rank_tag(0) == "Boshlovchi 0" and texts.rank_tag(14) == "Gangster 14"
    assert texts.rank_tag(3) == "Ko'cha bezori 3" and texts.rank_tag(999) == "Krestniy ota 999"
    assert all(len(texts.rank_tag(w)) <= 16 for w in (0, 9, 99, 999, 1000, 99999))

    async def go():
        await db.init()
        for uid in (7001, 7002):
            await db.upsert_user(uid, f"o'yinchi {uid}", None)
        bot = FakeBot()
        await runner.set_rank_tags(bot, -700, [7001, 7002])
        assert bot.tags == {(-700, 7001): "Boshlovchi 0", (-700, 7002): "Boshlovchi 0"}
        bot = FakeBot()
        bot.can_tag = False  # huquq yo'q - teg qo'yilmaydi
        await runner.set_rank_tags(bot, -700, [7001])
        assert not hasattr(bot, "tags")
    asyncio.run(go())


def test_komissar_rifle_asks_before_shooting():
    """🔫 Miltiqli Komissar otishda nishonni tanlasa - "Miltiqdan foydalanasizmi?" (Ha/Yo'q); Ha - o'q himoyadan o'tadi."""
    from mafia_zone import handlers
    from mafia_zone.engine.game import NIGHT, Game

    async def go():
        await db.init()
        r = runner.Runner(FakeBot(), -4546, {})
        g = Game.create(-4546, [(i, f"p{i}") for i in range(1, 7)], 3)
        for p, role in zip(g.players, ("komissar", "don", "tinch", "tinch", "doktor", "tinch")):
            p.role = role
        g.players[0].items["rifle"] = 1
        g.phase, g.day = NIGHT, 2
        r.game, r.game_id = g, 78
        handlers.PLAYING[1] = r
        edits = []

        async def edit_text(text, reply_markup=None, **kw):
            edits.append((text, reply_markup))

        def cq(data):
            return SimpleNamespace(data=data, from_user=SimpleNamespace(id=1), answer=lambda *a, **k: asyncio.sleep(0),
                                   message=SimpleNamespace(chat=SimpleNamespace(id=1), message_id=9, edit_text=edit_text))
        try:
            await handlers.cb_action(cq("a:78:2:shoot:2"))
            text, kb = edits[-1]
            assert "Miltiqdan foydalanasizmi" in text and 1 not in g.actions
            assert [b.callback_data for row in kb.inline_keyboard for b in row] == ["a:78:2:shoot:2:1", "a:78:2:shoot:2:0"]
            await handlers.cb_action(cq("a:78:2:shoot:2:1"))
            assert g.actions[1] == ["shoot", 2] and g.rifle == [1] and "tanladingiz" in edits[-1][0]
            assert r.live_lines == ["🔫 Kimdir miltiqdan o'q uzdi..."]  # guruhga, tunda
            await handlers.cb_action(cq("a:78:2:shoot:2:0"))  # fikrini o'zgartirdi - oddiy o'q
            assert g.rifle == []
        finally:
            handlers.PLAYING.pop(1, None)
            r.close()
    asyncio.run(go())
