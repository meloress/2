"""Panelning ko'rinadigan qismi: rasmlar, shriftlar, sarlavhalar va JS fayllarining statik tekshiruvi."""
import re

from mafia_zone import panel
from mafia_zone.engine.roles import ROLES
from tests.test_panel import run

UI = panel.STATIC / "panel"
BANDS = ("kun", "tun", "town", "komissar", "jurnalist", "konchi", "aferist", "donishmand", "qorovul")


def test_art_every_role_and_section():
    for code in ROLES:
        f = UI / "art" / f"r-{code}.webp"
        assert f.exists() and f.stat().st_size < 12_000, code
    for name in BANDS:
        f = UI / "art" / f"{name}.webp"
        assert f.exists() and f.stat().st_size < 90_000, name
    assert not {p.stem for p in (UI / "art").iterdir()} - {f"r-{c}" for c in ROLES} - set(BANDS)  # ortiqcha rasm yo'q


def test_fonts_are_ours_and_files_revalidate():
    for f in ("big", "text"):
        assert (UI / "fonts" / f"{f}.woff2").exists() and "SIL OPEN FONT LICENSE" in (UI / "fonts" / f"{f}.LICENSE.txt").read_text("utf-8")

    async def s(c):
        csp = (await c.get("/")).headers["Content-Security-Policy"]
        assert "http" not in csp and "font-src 'self'" in csp and "style-src 'self';" in csp, csp
        # modullar manzilida ?v= yo'q: brauzer har ochilishda yangisini so'raydi (o'zgarmagan bo'lsa 304)
        r = await c.get("/static/panel/fonts/big.woff2")
        assert r.status == 200 and "Cache-Control" not in r.headers
        r = await c.get("/static/app.js")
        assert r.headers["Cache-Control"] == "no-cache"
        assert (await c.get("/static/app.js", headers={"If-None-Match": r.headers["ETag"]})).status == 304
        r = await c.get("/gift")
        assert "font-src 'self'" in r.headers["Content-Security-Policy"] and "http" in r.headers["Content-Security-Policy"]
        assert "Cache-Control" not in (await c.get("/static/gift.js")).headers  # u o'zining ?v= bilan keladi
    run(s)
