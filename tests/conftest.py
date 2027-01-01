import os
import re
import tempfile

# Testlar hech qachon haqiqiy mafia.db ga tegmasin
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///" + os.path.join(tempfile.mkdtemp(), "test.db")

import pytest  # noqa: E402
from sqlalchemy import event  # noqa: E402
from sqlalchemy.dialects.postgresql import asyncpg  # noqa: E402
from sqlalchemy.engine import Engine  # noqa: E402


@event.listens_for(Engine, "before_execute")
def server_is_postgres(conn, stmt, *_):
    """SQLite songa True qo'shaveradi, serverdagi Postgres esa rad etadi: bunday so'rov shu yerda yiqilsin."""
    if getattr(stmt, "is_dml", False):
        assert not re.search(r"[-+*/] \$\d+::BOOLEAN", str(stmt.compile(dialect=asyncpg.dialect()))), stmt


@pytest.fixture(autouse=True)
def diamonds_on():
    """Prod'da olmos xaridlari hozircha yopiq (config.DIAMONDS_OFF); testlar ularni ochiq holda tekshiradi."""
    from mafia_zone import config
    old, config.DIAMONDS_OFF = getattr(config, "DIAMONDS_OFF", False), False
    yield
    config.DIAMONDS_OFF = old
