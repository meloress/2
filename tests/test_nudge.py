"""🎮 O'yinsiz guruhga eslatma: 2 soat, 07:00-24:00 (Toshkent), ketma-ket emas (oradan 20 ta xabar)."""
import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from mafia_zone import config, db, handlers, runner, texts


class Bot:
    id = 1

    def __init__(self, ok=True):
        self.sent, self.ok, self.asked = [], ok, 0

    async def get_chat_member(self, chat, uid):
        self.asked += 1
        return SimpleNamespace(status="administrator", **dict.fromkeys(texts.BOT_RIGHTS, self.ok))

    async def send_message(self, chat_id, text, **kw):
        self.sent.append((chat_id, text))
        return SimpleNamespace(message_id=1)


def test_nudge_idle_groups(monkeypatch):
    A, PLAYED, NORIGHTS, GONE = -88001, -88002, -88003, -88004
    clock = [datetime(2026, 12, 21, 1, 59, tzinfo=timezone.utc)]  # 06:59 Toshkent
    real_now = db.now
    monkeypatch.setattr(config, "NUDGE", {})
    monkeypatch.setattr(handlers, "_BUSY", {})
    monkeypatch.setattr(handlers, "_RIGHTS_OK", set())

    async def nothing(*a, **k):
        pass

    async def write(chat, n, text="salom"):
        for _ in range(n):
            await handlers.drop_commands(nothing, SimpleNamespace(
                chat=SimpleNamespace(id=chat, type="supergroup"), text=text, sender_chat=None, message_id=1,
                delete=nothing), {"bot": bot})

    async def tick(b=None):
        b = b or bot
        b.sent.clear()
        await handlers.nudge_idle(b)
        return sorted((c for c, t in b.sent if t == texts.NUDGE and c in (A, PLAYED, NORIGHTS, GONE)), reverse=True)

    async def go():
        await db.init()
        async with db.Session.begin() as s:
            s.add_all([db.Group(chat_id=c, title="g", settings={}) for c in (A, PLAYED, NORIGHTS)]
                      + [db.Group(chat_id=GONE, title="g", settings={}, bot_ok=False)])
            s.add(db.GameRow(chat_id=PLAYED, status="finished", state={}, started_at=clock[0] - timedelta(hours=3),
                             finished_at=clock[0] - timedelta(hours=1)))
        monkeypatch.setattr(db, "now", lambda: clock[0])
        handlers._RIGHTS_OK.update({A, PLAYED})
        assert await tick() == []  # 06:59
        clock[0] += timedelta(minutes=1)
        bad = Bot(ok=False)
        assert await tick(bad) == [A]  # 07:00; PLAYED da 1 soat oldin o'yin tugagan, huquqsizga yo'q
        asked = bad.asked
        await tick(bad)
        assert bad.asked == asked  # huquqsiz guruh har daqiqa so'ralmaydi

        clock[0] += timedelta(hours=1)
        assert await tick() == [PLAYED]  # 08:00: o'yin tugaganiga 2 soat
        await write(A, 19)
        await write(A, 5, "/top")  # buyruq yozishma emas
        clock[0] += timedelta(hours=1)
        assert await tick() == []  # 09:00: A da 19 ta xabar - ketma-ket bormaydi
        await write(A, 1)
        assert await tick() == [A]
        await write(A, 50)
        clock[0] += timedelta(minutes=119)
        assert await tick() == []  # 2 soat o'tmadi
        r = runner.Runner(bot, A, {})  # ro'yxat ochiq
        clock[0] += timedelta(minutes=1)
        assert await tick() == []
        r.close()
        assert await tick() == []  # ro'yxat hozirgina yopildi
        clock[0] += timedelta(hours=2)
        assert await tick() == [A]

        # redeploy: holat bazadan qaytadi
        await db.save_settings({"nudge": {str(k): v for k, v in config.NUDGE.items()}})
        state = dict(config.NUDGE)
        monkeypatch.setattr(config, "NUDGE", {})
        await db.load_settings()
        assert {k: config.NUDGE[k] for k in (A, PLAYED)} == {k: state[k] for k in (A, PLAYED)}

        await write(A, 20)
        clock[0] = datetime(2026, 12, 21, 19, 0, tzinfo=timezone.utc)  # 00:00 Toshkent
        assert await tick() == []
        clock[0] -= timedelta(minutes=1)
        assert await tick() == [A]  # 23:59

        monkeypatch.setattr(db, "now", real_now)
        async with db.Session.begin() as s:  # umumiy test bazasi
            await s.execute(db.delete(db.Group).where(db.Group.chat_id.in_([A, PLAYED, NORIGHTS, GONE])))
            await s.execute(db.delete(db.GameRow).where(db.GameRow.chat_id == PLAYED))
            await s.execute(db.delete(db.Setting).where(db.Setting.key == "nudge"))

    bot = Bot()
    asyncio.run(go())
