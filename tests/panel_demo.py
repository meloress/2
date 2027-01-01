"""Panel demosi: soxta odamlar, guruhlar va o'yinlar bilan to'liq panel. Haqiqiy token, baza va Telegramga tegmaydi.

    uv run --no-project --python 3.12 --with-requirements requirements.txt python tests/panel_demo.py

Brauzer o'zi ochiladi. Boshqa rol bilan ko'rish: /demo/manager, /demo/moderator, /demo/cashier, /demo/viewer.
To'xtatish: Ctrl+C. Har ishga tushganda ma'lumot yangidan to'ldiriladi (vaqtinchalik fayl)."""
import asyncio
import io
import os
import random
import sys
import tempfile
import time
import webbrowser
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

PORT = int(os.environ.get("DEMO_PORT", 8090))
ROOT = Path(__file__).resolve().parents[1]
# .env dagi haqiqiy qiymatlar ishlatilmaydi: config faqat bo'sh turganini o'sha fayldan oladi
os.environ.update(BOT_TOKEN="1:demo", ADMIN_IDS="1001", PANEL_URL=f"http://127.0.0.1:{PORT}", PANEL_SECRET="demo", CARD_NUMBER="", NEWS_URL="",
                  DATABASE_URL=f"sqlite+aiosqlite:///{Path(tempfile.mkdtemp(), 'demo.db').as_posix()}")
sys.path.insert(0, str(ROOT))

from aiohttp import web  # noqa: E402

from mafia_zone import config, crocodile, db, panel, runner  # noqa: E402
from mafia_zone.engine.game import DAY, NIGHT, VOTING, Game  # noqa: E402
from mafia_zone.engine.roles import ROLES  # noqa: E402

assert config.BOT_TOKEN == "1:demo" and "demo.db" in config.DATABASE_URL
R = random.Random(7)
ADMINS = {"owner": 1001, "manager": 1002, "moderator": 1003, "cashier": 1004, "viewer": 1005}
PEOPLE = list(range(1001, 1301))
CHATS = [-1001 - i for i in range(45)]
FIRST = ("Ali Vali Sardor Jasur Nilufar Madina Bekzod Shahzod Zilola Otabek Kamola Diyor Aziza Javohir Sevara Ulug'bek Malika Temur "
         "Feruza Islom Gulnoza Abror Laylo Doston").split()
LAST = ["Karimov", "Rahimova", "Toshmatov", "Yusupov", "Aliyeva", "Ergashev", "Nazarova", "Qodirov", "", ""]
# g'alati ismlar: sahifani buzmasligi kerak
ODD = {1009: "\u202eteskari\u200f", 1010: "<img src=x onerror=alert(1)>", 1011: "👩‍👩‍👧‍👦🔥 𝓟𝓻𝓲𝓷𝓬𝓮𝓼𝓼", 1012: "Juda uzun ism " * 9, 1013: "\u3164", 1014: "محمد علي"}


class Bot:
    """Har qanday chaqiruvga "yuborildi" deydi; guruhlarning bir qismida huquqi yetishmaydi yoki chiqarilgan."""
    id = 42

    def __getattr__(self, name):
        async def call(*a, **k):
            return SimpleNamespace(message_id=R.randint(1, 10 ** 6), photo=[SimpleNamespace(file_id="f")])
        return call

    async def download(self, file_id):
        return io.BytesIO(b"%PDF" if file_id == "pdf" else (panel.STATIC / "panel/art/konchi.webp").read_bytes())

    async def get_chat_member(self, chat, uid):
        return SimpleNamespace(status={3: "left", 5: "member"}.get(-chat % 11, "administrator"), can_delete_messages=True,
                               can_restrict_members=-chat % 11 != 7, can_pin_messages=True, can_invite_users=False)

    async def get_chat_member_count(self, chat):
        return 40 + -chat % 900

    async def get_chat_administrators(self, chat):
        return [SimpleNamespace(status="creator", user=SimpleNamespace(id=1006, full_name="Sardor Yusupov", username="sardor"))]


async def seed() -> None:
    await db.init()
    t, pick = db.now(), R.choice
    ago = lambda days: t - timedelta(days=R.random() ** 1.5 * days)
    async with db.Session.begin() as s:
        for u in PEOPLE:
            n = min(int(R.paretovariate(1.1) * 2), 240) if R.random() < .8 else 0
            s.add(db.User(telegram_id=u, full_name=ODD.get(u) or f"{pick(FIRST)} {pick(LAST)}".strip(), username=pick([None, f"user_{u}", f"user_{u}"]),
                          dollars=R.randint(-400, 9000), diamonds=pick([0, 0, 1, 3, 9, 40]), games=n, wins=int(n * R.uniform(.2, .6)),
                          banned=u > 1020 and R.random() < .03, created_at=(at := ago(85)), last_seen=at + (t - at) * R.random() ** .3, pro_tier=R.randint(1, 3),
                          pro_until=t + timedelta(days=R.randint(1, 20)) if R.random() < .1 else None))
        for i, c in enumerate(CHATS):
            s.add(db.Group(chat_id=c, title="Admiral Mafia" if not i else f"{pick(FIRST)} guruhi {i}", username="", invite="", settings={}, created_at=ago(85),
                           bot_ok=-c % 11 not in (3, 5)))
        for u in PEOPLE[:80]:
            s.add(db.Inventory(user_id=u, item=pick(["shield", "verbena", "doc", "mask"]), qty=R.randint(1, 6)))
        for g in range(1, 901):
            c, at = CHATS[min(int(R.paretovariate(.9)) - 1, 44)], ago(85)
            win = R.choices(["town", "mafia", "qotil", "draw", "couple", "oq"], [50, 34, 8, 2, 4, 2])[0]
            s.add(db.GameRow(id=g, chat_id=c, status="finished", state={}, winner=win, started_at=at, finished_at=at + timedelta(minutes=R.randint(6, 34))))
            for u in R.sample(PEOPLE[:140], R.randint(5, 18)):
                role = pick(list(ROLES))
                s.add(db.GamePlayer(game_id=g, user_id=u, chat_id=c, role=role, team=ROLES[role].team, alive=R.random() < .4, won=R.random() < .42))
        for i in range(160):
            a, b = R.sample(PEOPLE[:90], 2)
            s.add(db.Transfer(src=a, dst=b, amount=pick([50, 100, 500, 5000]), currency=pick(["dollars", "dollars", "diamonds"]), created_at=ago(30)))
            s.add(db.Donation(chat_id=pick(CHATS[:12]), user_id=a, gems=R.randint(1, 40), created_at=ago(30)))
            s.add(db.CrocRound(chat_id=pick(CHATS[:6]), host_id=a, winner_id=b, word="olma", status=pick(["guessed", "guessed", "expired"]), started_at=ago(9), ended_at=t))
        for i in range(7):  # shubhali: deyarli o'ynamaganlar bitta odamga
            s.add(db.Transfer(src=1290 + i, dst=1020, amount=900 + i, currency="dollars", created_at=t - timedelta(hours=i + 1)))
        for i in range(1, 71):
            st, gems, who = R.choices(["approved", "rejected", "expired", "paid"], [50, 8, 30, 8])[0], pick(list(config.DIAMOND_SUM)), pick(PEOPLE[:90])
            at = t - timedelta(minutes=R.randint(3, 300)) if st == "paid" else ago(40)
            seen = {"check_file": pick(["f", "f", "f", "pdf"]), "check_uid": pick(["u1", f"x{i}", f"y{i}"])} if st != "expired" else {}
            s.add(db.CardOrder(id=i, payer=who, target=pick([who, who, pick(PEOPLE[:90])]), diamonds=gems, amount=config.DIAMOND_SUM[gems], status=st, created_at=at,
                               pro_tier=pick([None, None, 1, 3]), admin_id=1001 if st in ("approved", "rejected") else None, reason="s" if st == "rejected" else None, **seen))
            if st == "approved":
                s.add(db.Payment(user_id=who, method="diamonds_card", days=gems, amount=config.DIAMOND_SUM[gems], charge_id=f"card:{i}", created_at=at))
            s.add(db.Payment(user_id=pick(PEOPLE[:90]), method=pick(["stars", "diamonds_stars"]), days=7, amount=pick([50, 100, 150]), created_at=ago(40)))
        acts = [("login", "", "Mozilla/5.0 (Linux; Android 14) Chrome/120.0"), ("balance", "1010", "+500 dollars · konkurs g'olibi"), ("ban", "1044", "7 kunga: spam"),
                ("view_roles", str(CHATS[0]), "Admiral Mafia"), ("group_settings", str(CHATS[2]), "Tun: 1 daqiqa → 45 soniya"), ("pro", "1021", "Pro 3 +7 kun")]
        for i in range(140):
            a, target, d = pick(acts)
            s.add(db.AdminLog(at=t - timedelta(hours=(140 - i) * 3.1), admin_id=pick([1001, 1001, 1002, 1003]), action=a, target=target, details=d))
        for i, (aud, n, st) in enumerate([("users", 291, "done"), ("groups", 46, "cancelled"), ("active", 140, "interrupted"), ("users", 300, "scheduled")]):
            s.add(db.Broadcast(admin_id=1001, audience=aud, text=pick(["🎉 <b>Yangi yil bilan!</b>", "Yangi rol: <b>Miltiq</b> do'konda"]), buttons=[], total=n, sent=n // 2 if i < 3 else 0,
                               blocked=i, status=st, created_at=t - timedelta(hours=40 - i * 12), finished_at=t - timedelta(hours=3) if i < 3 else None,
                               send_at=t + timedelta(days=1) if i == 3 else None))
    for role, uid in ADMINS.items():
        if role != "owner":
            await db.set_admin(uid, role, 1001)
    await db.croc_seed(["olma", "nok", "tish yuvish", "kitob", "samolyot"])
    await crocodile.load_words()
    await db.save_settings({"cards": {"uz": {"n": "8600000000000000", "o": "Ali Valiyev", "b": "Uzum Bank", "k": "Humo"}}})
    await db.load_pro()


async def tables() -> None:
    """Jonli stollar va bitta Sirli so'z raundi; taymerlari tugab qolmaydi."""
    async with db.Session() as s:
        names = {u.telegram_id: u.full_name for u in await s.scalars(db.select(db.User))}
    people = [(u, names[u]) for u in PEOPLE]
    for chat, a, b, phase, day, dead in ((0, 5, 21, NIGHT, 3, 5), (1, 30, 42, DAY, 2, 3), (2, 50, 59, VOTING, 4, 4), (3, 60, 66, None, 0, 0), (4, 70, 124, DAY, 1, 9)):
        r = runner.Runner(panel.BOT, CHATS[chat], dict(config.DEFAULT_SETTINGS), f"Stol {chat + 1}")
        if phase is None:
            r.members = people[a:b]
            continue
        r.game = Game.create(CHATS[chat], people[a:b], 3)
        r.game.phase, r.game.day = phase, day
        for p in r.game.players[:dead]:
            p.alive = False
        runner.PLAYING.update({u: r for u, _ in people[a:b]})
        r.meta["started"] = time.time() - day * 260
    crocodile.ROUNDS[CHATS[6]] = crocodile.Round(id=9999, chat=CHATS[6], host=1016, host_name=names[1016], word="olma", started=time.time() - 40)
    while True:
        for r in runner.RUNNERS.values():
            end = time.time() + R.randint(40, 90)
            if r.game and r.meta.get("deadline", 0) < time.time() + 5:
                r.meta["deadline"] = end
            elif not r.game and (r.lobby_deadline or 0) < time.time() + 5:
                r.lobby_deadline = end
        for c in crocodile.ROUNDS.values():
            c.started = max(c.started, time.time() - 250)
        await asyncio.sleep(3)


async def enter(req: web.Request):
    """Har bosilganda yangi bir martalik havola: eskirmaydi."""
    if req.match_info["role"] not in ADMINS:
        raise web.HTTPNotFound()
    raise web.HTTPSeeOther(f"/auth?t={panel.make_token('login', ADMINS[req.match_info['role']], 60)}")


async def main() -> None:
    panel.BOT, runner.BOT_USERNAME, runner.GLOBAL_INTERVAL = Bot(), "AdmiralMafiabot", 0
    await seed()
    live = asyncio.create_task(tables())
    app = panel.make_app()
    app.router.add_get("/demo/{role}", enter)
    site = web.AppRunner(app, access_log=None)
    await site.setup()
    await web.TCPSite(site, "127.0.0.1", PORT).start()
    url = f"http://127.0.0.1:{PORT}/demo/"
    print("Panel demosi tayyor:", *(f"  {url}{role}" for role in ADMINS), "To'xtatish: Ctrl+C", sep="\n", flush=True)
    if not os.environ.get("DEMO_QUIET"):
        webbrowser.open(url + "owner")
    await live


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
