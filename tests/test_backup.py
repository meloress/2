"""🗄 Zaxira: faylga olish va bo'sh bazaga tiklash, yuborish va bo'laklash, kuniga bir marta."""
import asyncio
import gzip
import os
import subprocess
import sys
from datetime import timedelta
from types import SimpleNamespace

import pytest

from mafia_zone import backup, config, db


class Bot:
    def __init__(self, ok=True):
        self.files, self.texts, self.ok = [], [], ok

    async def send_document(self, uid, file, caption=None, **kw):
        self.files.append((uid, file.filename, file.data, caption))
        return SimpleNamespace(message_id=1) if self.ok else None

    async def send_message(self, uid, text, **kw):
        self.texts.append((uid, text))
        return SimpleNamespace(message_id=1)


async def seed():
    await db.init()
    await db.upsert_user(8_290_001, "Zaxira <Ali> ✅ 'q'", None)
    await db.change_balance(8_290_001, "diamonds", 77)
    await db.group_settings(-82001, "Guruh 🎭")
    async with db.Session.begin() as s:
        # ismda qator ajratgich (U+2028, U+0085) bo'lishi mumkin: fayl faqat \n bo'yicha bo'linadi
        s.add(db.GameRow(chat_id=-82001, status="finished", state={"a": [1, "o'", "Ali\u2028Vali\x85"]}, winner="town", finished_at=db.now()))


def test_dump_and_restore_into_empty_db(tmp_path):
    f = tmp_path / "z.jsonl.gz"

    async def go():
        await seed()
        return await backup.dump(f)
    count = asyncio.run(go())
    assert set(count) == set(db.Base.metadata.tables) and count["users"] >= 1
    new = tmp_path / "new.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite+aiosqlite:///{new.as_posix()}", "PYTHONIOENCODING": "utf-8"}
    run = lambda *a: subprocess.run([sys.executable, *a], env=env, capture_output=True, text=True, encoding="utf-8")
    data = f.read_bytes()  # bo'laklangan fayl ham tiklanadi
    (tmp_path / "1").write_bytes(data[:100]), (tmp_path / "2").write_bytes(data[100:])
    r = run("-m", "mafia_zone.backup", str(tmp_path / "1"), str(tmp_path / "2"))
    assert r.returncode == 0, r.stderr
    again = tmp_path / "again.gz"  # tiklangan bazaning zaxirasi asl fayl bilan bir xil
    r = run("-c", "import asyncio,sys,pathlib; from mafia_zone import backup; asyncio.run(backup.dump(pathlib.Path(sys.argv[1])))",
            str(again))
    assert r.returncode == 0, r.stderr
    lines = lambda p: sorted(gzip.decompress(p.read_bytes()).decode().replace("+00:00", "").split("\n"))
    assert lines(again) == lines(f)
    r = run("-m", "mafia_zone.backup", str(f))  # bo'sh bo'lmagan bazaga - yo'q
    assert r.returncode != 0 and "bo'sh emas" in r.stderr


def test_send_parts_and_failure(monkeypatch):
    async def go():
        await seed()
        bot = Bot()
        assert await backup.send_backup(bot, [5])
        (uid, name, data, cap), = bot.files
        assert uid == 5 and name.endswith(".jsonl.gz") and "Foydalanuvchilar" in cap
        monkeypatch.setattr(backup, "PART", len(data) // 2 + 1)
        bot = Bot()
        assert await backup.send_backup(bot, [5])
        assert [n[-2:] for _, n, _, _ in bot.files] == [".1", ".2"]
        assert b"Zaxira" in gzip.decompress(b"".join(d for _, _, d, _ in bot.files))
        assert not await backup.send_backup(Bot(ok=False), [5])
    asyncio.run(go())


def test_loop_once_a_day(monkeypatch):
    t = [db.now().replace(hour=23, minute=50)]  # 04:50 Toshkent
    sent, results = [], [False, False, True]

    async def fake(bot, uids):
        sent.append(t[0])
        return results.pop(0)

    async def sleep(secs):
        assert secs == 600
        t[0] += timedelta(minutes=10)
        if t[0] - start > timedelta(hours=5):
            raise asyncio.CancelledError

    start = t[0]
    monkeypatch.setattr(config, "ADMIN_IDS", {5})
    monkeypatch.setattr(config, "BACKUP_DAY", "")
    monkeypatch.setattr(backup, "send_backup", fake)
    monkeypatch.setattr(backup, "db", SimpleNamespace(now=lambda: t[0], TASHKENT=db.TASHKENT, save_settings=db.save_settings))
    monkeypatch.setattr(backup, "asyncio", SimpleNamespace(sleep=sleep))
    bot = Bot()

    async def go():
        await db.init()
        with pytest.raises(asyncio.CancelledError):
            await backup.backup_loop(bot)
        async with db.Session.begin() as s:
            await s.execute(db.delete(db.Setting).where(db.Setting.key == "backup_day"))
    asyncio.run(go())
    assert [(x - start).seconds // 60 for x in sent] == [10, 20, 30]  # 05:00, 05:10, 05:20 - keyin boshqa yo'q
    assert len(bot.texts) == 1  # ogohlantirish kuniga bitta
