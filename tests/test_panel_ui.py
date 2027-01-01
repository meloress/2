"""Panelning ko'rinadigan qismi: rasmlar, shriftlar, sarlavhalar va JS fayllarining statik tekshiruvi."""
import json
import re
import shutil
import subprocess

import pytest

from mafia_zone import panel
from mafia_zone.engine.roles import ROLES
from tests.test_panel import run

UI = panel.STATIC / "panel"
JS = {p.name: p.read_text("utf-8") for p in (panel.STATIC / "app.js", *sorted(UI.glob("*.js")))}
ALL = "\n".join(JS.values())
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


def test_js_never_writes_raw_html():
    """Ism va matnlarga ishonib bo'lmaydi: hamma narsa core.h() orqali textContent bo'lib chiqadi.
    append() ham faqat core.js da: u massivni yoyadi, null'ni tashlaydi (aks holda sahifada "null", "[object ...]" chiqardi)."""
    assert not re.findall(r"\.(?:inner|outer)HTML|insertAdjacentHTML|document\.write|\beval\(|new Function", ALL)
    assert {n for n, src in JS.items() if ".append(" in src} == {"core.js"}


def test_js_and_server_know_the_same_addresses():
    """Har so'rov manzili serverda bor va serverdagi har bir manzil panelda ishlatiladi: birorta funksiya yo'qolib qolmaydi."""
    used = {re.sub(r"\$\{[^}]*\}", "{}", p) for p in re.findall(r"/api/(?:\$\{[^}]*\}|[\w/-])+", ALL)}
    served = {re.sub(r"\{\w+\}", "{}", r.resource.canonical) for r in panel.make_app().router.routes() if r.resource.canonical.startswith("/api/")}
    assert used == served - {"/api/gift"}  # u - sovg'a sahifasiniki


def test_js_lists_cover_the_server():
    """Qo'lda yozilgan ro'yxatlar: yangi sozlama, ruxsat yoki jurnal amali panelda nomsiz qolmasin."""
    parts = re.search(r"const PARTS = (\[.*\]);", JS["groups.js"])[1]
    assert sorted(k for _, keys in json.loads(parts) for k in keys) == sorted(panel.SETTINGS)
    perm = re.search(r"const PERM = \{(.*?)\n?\};", JS["system.js"], re.S)[1]
    assert set(re.findall(r"(\w+): \[", perm)) == set(panel.PERMS)
    did = set(re.findall(r"(\w+): \"", re.search(r"const DID = \{(.*?)\};", JS["system.js"], re.S)[1]))
    py = "\n".join((panel.STATIC.parent / f"{m}.py").read_text("utf-8") for m in ("panel", "handlers", "broadcast"))
    acts = set(re.findall(r"(?:audit\(req|log_action\([^\n,]+), \"(\w+)\"", py)) | {"unban", "broadcast_cancel", "broadcast_resume", "broadcast_recall"}
    assert {"login", "ban", "payment", "broadcast", "backup"} <= acts and acts <= did, acts - did


def test_js_modules_import_what_exists():
    """Yo'q narsani import qilgan modul butun panelni oq sahifaga aylantiradi, node --check esa buni ko'rmaydi."""
    gives = {n: set(re.findall(r"export (?:async )?(?:function|const|class|let) (\w+)", src)) for n, src in JS.items()}
    for name, src in JS.items():
        for names, file in re.findall(r'import \{([^}]+)\} from "\./(?:panel/)?([\w.]+)"', src):
            assert {x.strip() for x in names.split(",")} <= gives[file], (name, file)


def test_dialog_has_no_two_buttons_with_one_name():
    """Oynadan chiqish tugmasi amalning nomi bilan adashmasin: [Bekor qilish] [Bekor qilish] bo'lib qolgan edi."""
    leave = re.search(r'text: "([^"]+)", onclick: \(\) => d\.close\(\)', JS["ui.js"])[1].lower()
    said = [x.lower() for part in re.findall(r"\b(?:ok|title): ([^,}]*)", ALL) for x in re.findall(r'"([^"]+)"', part)]
    assert len(said) > 40 and not [x for x in said if leave in x]


def test_names_are_cleaned_before_a_sentence():
    """Ism gapga faqat who() yoki clean() orqali kiradi: undagi yashirin belgi (U+202E) gapning qolganini teskari qilib qo'yardi."""
    raw = re.findall(r"\$\{[^{}]*\b(?:u|g|a|x|l|o|ban|host|admin|payer|target|other)\.(?:full_name|name|title|nickname|admin)\b[^{}]*\}", ALL)
    assert not [x for x in raw if "clean(" not in x]
    assert not re.findall(r"text: (?:\w+ \? )?(?:u|g|a|x|S\.me)\.(?:name|title|nickname)\b", ALL)


def test_link_is_never_cut_silently():
    """Maydon havolani server chegarasidan (500) oldin kesib qo'ysa, hammaga buzuq havola ketardi."""
    limits = [int(x) for x in re.findall(r'ask: \["Manzil", "[^"]*", (\d+)\]|maxlength: (\d+), inputmode: "url"', JS["messages.js"]) for x in x if x]
    assert len(limits) == 2 and min(limits) > len("https://") + 500


@pytest.mark.skipif(not shutil.which("node"), reason="node yo'q")
def test_js_syntax():
    for name, src in JS.items():
        r = subprocess.run(["node", "--input-type=module", "--check"], input=src, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, (name, r.stderr[:400])
