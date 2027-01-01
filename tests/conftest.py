import asyncio
import os
import re
import tempfile
import time
from pathlib import Path

# Testlar hech qachon haqiqiy mafia.db ga tegmasin
TEST_DB = Path(tempfile.mkdtemp(), "test.db")
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB}"

import pytest  # noqa: E402
from sqlalchemy import event  # noqa: E402
from sqlalchemy.dialects.postgresql import asyncpg  # noqa: E402
from sqlalchemy.engine import Engine  # noqa: E402


@event.listens_for(Engine, "before_execute")
def server_is_postgres(conn, stmt, *_):
    """SQLite songa True qo'shaveradi, serverdagi Postgres esa rad etadi: bunday so'rov shu yerda yiqilsin."""
    if getattr(stmt, "is_dml", False):
        assert not re.search(r"[-+*/] \$\d+::BOOLEAN", str(stmt.compile(dialect=asyncpg.dialect()))), stmt


_run = asyncio.run


def run(main, **kw):
    """Hamma testga bitta engine, har testga esa yangi event loop. Loop fon ishi bazani o'qiyotganda yopilsa, ulanishi
    o'qish qulfi bilan qolardi (keyingi testlar: "database is locked"), ulanish kutgan navbat esa eski loop'ga bog'lanib
    qolardi. Shuning uchun bazadagi ish tugashi kutiladi, keyin fon ishlari to'xtatiladi va ulanishlar yopiladi."""
    async def go():
        from mafia_zone import db
        try:
            return await main
        finally:
            end = time.monotonic() + 30
            while db.engine.pool.checkedout() and time.monotonic() < end:
                await asyncio.sleep(0.01)
            rest = asyncio.all_tasks() - {asyncio.current_task()}
            for t in rest:
                t.cancel()
            await asyncio.gather(*rest, return_exceptions=True)
            await db.engine.dispose()
    return _run(go(), **kw)


asyncio.run = run


@pytest.fixture(autouse=True, scope="module")
def empty_database():
    """Har test fayli bo'sh bazadan boshlaydi: fayllar bir-birining odamlari, guruhlari va cheklariga aralashmaydi.
    Jadvallar emas, shu yerda yaratilgan faylning o'zi o'chiriladi: .env dagi haqiqiy bazaga yo'l yo'q."""
    TEST_DB.unlink(missing_ok=True)


@pytest.fixture(autouse=True)
def diamonds_on():
    """Prod'da olmos xaridlari hozircha yopiq (config.DIAMONDS_OFF); testlar ularni ochiq holda tekshiradi."""
    from mafia_zone import config
    old, config.DIAMONDS_OFF = getattr(config, "DIAMONDS_OFF", False), False
    yield
    config.DIAMONDS_OFF = old
