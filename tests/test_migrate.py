"""Eski baza yangi kod bilan ochilganda: yetishmagan ustun va jadvallar qo'shiladi, mavjud qatorlar o'zgarmaydi."""
import asyncio

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine

from mafia_zone import db

# 2027-01-01 dan oldingi bazada yo'q edi
NEW_COLUMNS = [("users", "ban_until"), ("panel_admins", "perms"), ("broadcasts", "media"), ("broadcasts", "send_at"),
               ("broadcasts", "recalled")]
NEW_TABLES = ["broadcast_msgs"]
OLD_INSERTS = ["INSERT INTO users (telegram_id, full_name, dollars, diamonds, games, wins, banned, created_at, leave_count,"
               " ref_paid, pro_reminded) VALUES (7, 'Ali', -369, 3, 10, 4, 1, '2026-10-01', 0, 0, 0)",
               "INSERT INTO panel_admins (user_id, role, added_by, created_at) VALUES (7, 'moderator', 1, '2026-10-01')",
               "INSERT INTO broadcasts (admin_id, audience, text, buttons, photo, total, sent, blocked, failed, status,"
               " created_at) VALUES (1, 'users', 'Salom', '[]', 0, 5, 4, 1, 0, 'done', '2026-10-01')"]


def test_old_database_gets_new_columns_and_keeps_rows(tmp_path):
    async def go():
        engine = create_async_engine(f"sqlite+aiosqlite:///{(tmp_path / 'eski.db').as_posix()}")
        async with engine.begin() as c:
            await c.run_sync(db.Base.metadata.create_all)
            for t, col in NEW_COLUMNS:
                await c.execute(text(f"ALTER TABLE {t} DROP COLUMN {col}"))
            for t in NEW_TABLES:
                await c.execute(text(f"DROP TABLE {t}"))
            for q in OLD_INSERTS:
                await c.execute(text(q))
        for _ in range(2):  # ikkinchi ishga tushishda ham xatosiz
            async with engine.begin() as c:
                await c.run_sync(db.Base.metadata.create_all)
                await c.run_sync(db._migrate)
        async with engine.connect() as c:
            have = await c.run_sync(lambda conn: {t: {x["name"] for x in inspect(conn).get_columns(t)}
                                                  for t in inspect(conn).get_table_names()})
            # har bir jadval modeldagi hamma ustunga ega: COLUMNS ga yozilmay qolgan yangi ustun shu yerda yiqiladi
            assert have == {t.name: {x.name for x in t.columns} for t in db.Base.metadata.sorted_tables}
            row = (await c.execute(text("SELECT dollars, banned, ban_until FROM users WHERE telegram_id = 7"))).one()
            assert tuple(row) == (-369, 1, None)
            assert (await c.execute(text("SELECT role, perms FROM panel_admins"))).one() == ("moderator", None)
            assert (await c.execute(text("SELECT sent, media, send_at, recalled FROM broadcasts"))).one() == (4, None, None, None)
        await engine.dispose()
    asyncio.run(go())


def test_old_version_can_write_to_the_new_database(tmp_path):
    """Eski versiyaga qaytilsa (yoki eski va yangi bir payt ishlab tursa) ham yozuvlar o'tadi: yangi ustunlar majburiy emas."""
    async def go():
        engine = create_async_engine(f"sqlite+aiosqlite:///{(tmp_path / 'yangi.db').as_posix()}")
        async with engine.begin() as c:
            await c.run_sync(db.Base.metadata.create_all)
            for q in OLD_INSERTS:
                await c.execute(text(q))
        await engine.dispose()
    asyncio.run(go())
