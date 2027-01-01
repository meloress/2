"""🗄 Baza zaxirasi: har kecha hamma jadval bitta siqilgan faylda (JSON qatorlar) bot egasining shaxsiy chatiga boradi.

pg_dump emas: konteynerda yo'q va versiyasi server bilan mos kelishi kerak; bu SQLite'da ham ishlaydi.
Tiklash (faqat bo'sh bazaga, bot to'xtatilgan holda; DATABASE_URL - yangi baza):
    python -m mafia_zone.backup admiral-2026-12-21.jsonl.gz          (bo'lingan bo'lsa - hamma bo'lagini tartib bilan)
"""
import asyncio
import gzip
import json
import logging
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from aiogram import Bot
from aiogram.types import BufferedInputFile
from sqlalchemy import DateTime, func, insert, select, text

from . import config, db, texts
from .runner import _call, send

log = logging.getLogger(__name__)
PART = 45 * 1024 * 1024  # Telegram bot fayli ko'pi bilan 50 MB: kattasi bo'laklab yuboriladi
ROWS = 100  # bir yo'la shuncha qator (o'yin holati katta JSON): ketayotgan o'yinlar sezmasin
_lock = asyncio.Lock()


async def dump(path: Path) -> dict[str, int]:
    """Hamma jadval bitta tranzaksiyada (bir vaqtdagi holat) faylga. Jadval -> qatorlar soni."""
    count = {}
    with gzip.open(path, "wt", encoding="utf-8", compresslevel=6) as f:
        def write(name: str, rows: list[dict]) -> None:  # JSON va siqish alohida oqimda: bot to'xtab qolmaydi
            for r in rows:
                f.write(json.dumps([name, r], ensure_ascii=False, default=lambda d: d.isoformat()) + "\n")
        async with db.engine.connect() as c:
            if c.dialect.name == "postgresql":
                await c.execution_options(isolation_level="REPEATABLE READ")
            for t in db.Base.metadata.sorted_tables:
                count[t.name] = 0
                async with c.stream(select(t).execution_options(yield_per=ROWS)) as res:
                    async for part in res.mappings().partitions(ROWS):
                        rows = [dict(r) for r in part]
                        await asyncio.to_thread(write, t.name, rows)
                        count[t.name] += len(rows)
    return count


async def restore(paths: list[Path]) -> dict[str, int]:
    """Zaxiradan tiklash. Bazada foydalanuvchi bo'lsa - rad etadi (ishlayotgan bazani ezib yubormasin)."""
    await db.init()
    lines = gzip.decompress(b"".join(p.read_bytes() for p in paths)).decode().split("\n")  # splitlines ismdagi U+2028 da ham bo'ladi
    tables, count = db.Base.metadata.tables, {}
    async with db.engine.begin() as c:
        if await c.scalar(select(func.count()).select_from(db.User)):
            raise SystemExit("Baza bo'sh emas: tiklash faqat yangi, bo'sh bazaga")
        buf: dict[str, list[dict]] = {}
        for line in filter(str.strip, lines):
            name, row = json.loads(line)
            if name in tables:
                cols = tables[name].c
                buf.setdefault(name, []).append({
                    k: datetime.fromisoformat(v) if v and isinstance(cols[k].type, DateTime) else v
                    for k, v in row.items() if k in cols})
        for name, rows in buf.items():
            for i in range(0, len(rows), 500):
                await c.execute(insert(tables[name]), rows[i:i + 500])
            count[name] = len(rows)
            if c.dialect.name == "postgresql" and "id" in tables[name].c:  # keyingi yangi qator band id olmasin
                await c.execute(text(f"SELECT setval(pg_get_serial_sequence('{name}', 'id'), MAX(id)) FROM {name}"))
    return count


async def send_backup(bot: Bot, uids) -> bool:
    """Zaxira olib, har bir egaga yuboradi. True - kamida bittasiga to'liq yetdi."""
    async with _lock:
        with tempfile.TemporaryDirectory() as d:
            t = db.now() + db.TASHKENT
            path = Path(d) / f"admiral-{t:%Y-%m-%d}.jsonl.gz"
            count = await dump(path)
            size, ok = path.stat().st_size, False
            parts = -(-size // PART)
            for uid in uids:
                done = True
                with path.open("rb") as f:
                    for i in range(1, parts + 1):
                        file = BufferedInputFile(f.read(PART), path.name + (f".{i}" if parts > 1 else ""))
                        done &= await _call(bot.send_document, uid, file, request_timeout=300,
                                            caption=texts.backup(t, count, size) if i == 1 else None) is not None
                ok |= done
    log.info("zaxira: %s bayt, yetdi: %s", size, ok)
    return ok


async def now(bot: Bot, uid: int) -> None:
    """Hozir, faqat so'ragan egaga (/backup yoki panel). Yetmasa - ogohlantirish."""
    try:
        ok = await send_backup(bot, [uid])
    except Exception:
        log.exception("zaxira")
        ok = False
    if not ok:
        await send(bot, uid, texts.BACKUP_FAIL)


async def backup_loop(bot: Bot) -> None:
    """Har kuni BACKUP_HOUR (Toshkent) dan keyin bir marta; bo'lmasa 10 daqiqada qayta, egasiga kuniga bitta ogohlantirish."""
    warned = None
    while True:
        t = db.now() + db.TASHKENT
        day = f"{t:%Y-%m-%d}"
        if t.hour >= config.BACKUP_HOUR and config.BACKUP_DAY != day:
            try:
                ok = await send_backup(bot, config.ADMIN_IDS)
                if ok:
                    await db.save_settings({"backup_day": day})
            except Exception:
                log.exception("zaxira")
                ok = False
            if not ok and warned != day:
                warned = day
                for uid in config.ADMIN_IDS:
                    await send(bot, uid, texts.BACKUP_FAIL)
        await asyncio.sleep(600)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    print(asyncio.run(restore([Path(p) for p in sys.argv[1:]])))
