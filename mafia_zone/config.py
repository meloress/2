import os
from datetime import datetime, timezone
from pathlib import Path

# Lokal .env (Railwayda Variables ishlatiladi; mavjud env ustun turadi)
_env = Path(__file__).resolve().parent.parent / ".env"
if _env.exists():
    for line in _env.read_text(encoding="utf-8-sig").splitlines():
        key, sep, val = line.partition("=")
        if sep and not key.strip().startswith("#"):
            os.environ.setdefault(key.strip(), val.strip().strip("\"'"))

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip().strip("'\"")  # Railway'da qo'shtirnoq/bo'shliq bilan kiritilsa ham
ADMIN_IDS = {int(x) for x in os.environ.get("ADMIN_IDS", "").replace(" ", "").split(",") if x}

# Railway "postgresql://..." beradi, SQLAlchemy async uchun drayverni qo'shamiz.
# Lokal sinov uchun DATABASE_URL bo'lmasa SQLite ishlatiladi.
_url = os.environ.get("DATABASE_URL") or "sqlite+aiosqlite:///mafia.db"
DATABASE_URL = _url.replace("postgres://", "postgresql://", 1).replace("postgresql://", "postgresql+asyncpg://", 1)

# guruh vaqtlari (soniya): eng kam/ko'p qiymat va /settings dagi ➖/➕ qadami
TIMER_RANGES = {"lobby": (30, 86400, 30), "night": (15, 3600, 15), "day": (15, 10800, 15), "vote": (15, 3600, 15)}
DEFAULT_SETTINGS = {"lobby": 120, "night": 60, "day": 60, "vote": 45, "items": True, "afk": True, "confirm": True, "disabled": [],
                    # 🛡 moderatsiya: avtomatik tozalash standart o'chiq (guruh admini /settings dan yoqadi)
                    "mod_ads": False, "mod_swear": False, "mod_swear_min": 30, "mod_warn_max": 3, "mod_report": True,
                    "mod_ads_act": "warn", "mod_swear_act": "mute",  # jazo: warn (N tasi -> ban) / mute / ban
                    "mod_bots": True,  # mod_bots: oddiy a'zo qo'shgan bot darhol chiqariladi
                    "rank_tag": True,  # rank_tag: o'yin tugagach o'yinchilarning guruhdagi tegi = "Unvon G'alabalar"
                    "role_emoji": True,  # role_emoji: rol portretlari (premium); o'chiq - rollar oddiy emoji
                    "admins_owner": False,  # admins_owner: .admins faqat guruh egasida (boshqalarga jim); faqat panelda
                    "game_mode": "mafia"}  # game_mode: "mafia" / "croc" (🐊 Krokodil, crocodile.py); bir vaqtda bittasi

# Iqtisod (spec, 7-bo'lim)
REWARD_PLAY, REWARD_WIN, REF_BONUS = 0, 40, 50  # yutsa 40$, yutqazsa 0
# Ko'p profil bilan pul yig'ishga qarshi: tarqatmadan olish uchun oxirgi CLAIM_DAYS kunda SHU guruhda shuncha tugagan
# o'yin kerak (egasining talabi 2027-01-01; db.week_games). Kun o'zgarsa - texts.giveaway_games dagi "1 hafta" ham
CLAIM_GAMES, CLAIM_DAYS = 5, 7
CLAIM_DELAY = 1.0  # tarqatma chiqqandan keyin shuncha soniya ichida bosgan (avto-bosuvchi bot) shu tarqatmadan ololmaydi
# /start menyusidagi guruh tugmalari: (nomi, havola). Avtomatik "eng faol guruhlar" o'rniga - qo'lda tanlangan
FEATURED_GROUPS = [("𝐒𝐊𝐀𝐑𝐅𝐀𝐂𝐄 𝐌𝐀𝐅𝐈𝐀 🥷🏻", "https://t.me/+OVoKusV3WqphZWUy")]
# 🎁 Quti ochgan, lekin birorta guruhda yo'q odam o'yinga shu guruhlarga chaqiriladi (egasining talabi 2026-12-31).
# Havolasi "" - bot nomida shu so'z bor guruhlarning eng ko'p ballisini o'zi topadi, havola doim yangi (handlers.return_groups)
RETURN_GROUPS = [*FEATURED_GROUPS, ("Admiral Mafia", ""), ("Frozen Mafia", "")]
# Guruh egasi toifasi (cheksiz Pro 3): guruhda kamida shuncha a'zo, tugagan o'yin, oxirgi o'yin shuncha kun ichida
TITLE_MEMBERS, TITLE_GAMES, TITLE_DAYS = 500, 20, 14
CARD_ADMIN = "jumayeevou"  # karta orqali to'lov: Stars ekranlarida shu adminga havola
# 🎁 Yangi yil qutisi (egasining talabi 2026-12-17): GIFT_AT dan oldin botda bo'lgan har kimga bitta quti,
# GIFT_UNTIL gacha ochiladi. Chiptalar soni 1500 kishiga; haqiqiy son - xabar yetib borganlar, foiz saqlanadi
GIFT_AT = datetime(2026, 12, 31, 8, 30, tzinfo=timezone.utc)  # 2026-12-31 13:30 Toshkent (00:00 edi, egasi oldinga surdi)
GIFT_UNTIL = datetime(2027, 1, 7, 19, tzinfo=timezone.utc)  # 2027-01-08 00:00 Toshkent (7-yanvar oxirigacha)
GIFT_PRIZES = {"d300": 500, "d600": 225, "d2027": 10, "g1": 225, "g3": 90, "g5": 23, "prot": 150, "maskv": 90,
               "role": 75, "pro1": 60, "pro2": 30, "pro3": 22}
# 🎮 O'yinsiz guruhga eslatma (egasining talabi 2026-12-20): shuncha soniya o'yin bo'lmasa, shu soatdan (Toshkent)
# yarim tungacha; keyingisi yana shuncha vaqtdan keyin va oradan kamida shuncha odam xabari o'tsa
NUDGE_GAP, NUDGE_FROM, NUDGE_MSGS = 7200, 7, 20
NUDGE: dict[int, list] = {}  # guruh -> [oxirgi eslatma vaqti, undan keyingi xabarlar soni]; settings "nudge" da saqlanadi
BACKUP_HOUR = 5  # 🗄 baza zaxirasi har kuni shu soatda (Toshkent) egasining shaxsiy chatiga (backup.py)
BACKUP_DAY = ""  # oxirgi yetib borgan zaxira kuni; settings "backup_day"
SEASON_PRIZES = [10, 5, 3]  # oylik reyting: 1-, 2-, 3-o'ringa olmos (oy tugagach db.pay_season)
# /leave faqat Pro uchun (cheksiz, bepul). Oddiy o'yinchida bepul chiqish 0: o'yin paytida guruhdan chiqib
# ketsa darhol jarima. -1000 da o'yinga kirolmaydi
LEAVE_FREE, LEAVE_FINE, DEBT_LIMIT = 0, 200, -1000
DIAMOND_RATE = 300  # Exchange: 1 olmos -> 300 dollar
DIAMONDS_OFF = False  # True = olmos bilan xarid (PRO, Xarid, olmosli buyumlar, Stars->olmos) yopiq: "hali ishlamayapti"
DOLLAR_PACKS = {1: 300, 2: 600, 3: 800, 4: 1500, 15: 5000, 30: 10000}  # Xarid: olmos -> dollar
# Olmos paketlari: karta orqali (so'm) va Stars. Ikkalasida paketlar bir xil
DIAMOND_SUM = {1: 1150, 7: 7850, 15: 16500, 30: 32000, 55: 57000, 100: 100000, 250: 240000, 500: 462500, 1000: 890000}
DIAMOND_STARS = {1: 6, 7: 39, 15: 83, 30: 160, 55: 285, 100: 500, 250: 1200, 500: 2313, 1000: 4450}
# Olmos uchun karta raqami: Railway Variables'da CARD_NUMBER (gitga yozilmaydi). Bo'sh - karta to'lovi yopiq
CARD_NUMBER = "".join(c for c in os.environ.get("CARD_NUMBER", "") if c.isdigit())
CARD_ORDER_MIN = 7  # karta buyurtmasi shuncha daqiqa amal qiladi ("To'ladim" shu vaqt ichida)
# To'lov kartalari — paneldan (settings "cards", db._apply): "uz" - O'zbekistondan, "xorij" - chet eldan
# (Rossiya va b.: Uzum Visa'ga karta raqami + bankka ulangan telefon). Har biri: n raqam, o egasi (ism
# familiya), t telefon, b bank, k turi. Raqamlar faqat bazada (repo ochiq). "uz" bo'sh - CARD_NUMBER env.
CARDS: dict = {}
GIF_IDS: dict = {}  # kun.mp4/tun.mp4 -> Telegram file_id; bazada (settings gif_ids): redeploydan keyin qayta yuklanmaydi
CARD_TYPES = ("Humo", "Uzcard", "Visa", "Mastercard", "UnionPay", "Mir")


def cards() -> dict:
    """Faol to'lov kartalari {"uz": {...}, "xorij": {...}}; bo'sh - karta to'lovi yopiq."""
    c = {k: v for k, v in CARDS.items() if v.get("n")}
    if "uz" not in c and CARD_NUMBER:
        c["uz"] = {"n": CARD_NUMBER}
    return c
NEWS_URL = os.environ.get("NEWS_URL", "").strip()  # yangiliklar kanali, bo'sh bo'lsa tugma chiqmaydi
TEST_CHATS: set[int] = set()  # 🧪 sinov guruhlari (panel, settings "test_chats"): bot egasiga 1 s qoidasi yo'q
BAD_WORDS: list[str] = []  # panelda qo'shilgan so'kinish so'zlari (settings "bad_words"); asosiylari moderation.py da
ORDERS_CHAT: int | None = None  # karta cheklari shu guruhga (bot egasi u yerda /cheklar yozadi); None - egalarga shaxsiy
SHOP = {"shield": 140, "verbena": 145, "vest": 150, "doc": 190}  # dollar; vest - Qotil/Yollanma qotildan
SHOP_GEMS = {"mask": 1, "votesave": 2, "ironshield": 1, "rifle": 2}  # olmos (Pro chegirmasi yo'q); ironshield - Konchi,
# rifle - Komissar uchun
# Rolni tanlab olish, olmos (Tinchdan boshqa hamma rol). Narx - vazifaga qarab:
# 1 - tungi harakati yo'q yoki oddiy; 2 - foydali harakat/maxsus g'alaba; 3 - kuchli (o'ldiradi yoki hal qiladi);
# 4 - yakka g'olib qotillar va Konchi (o'yinda o'rtacha ~2 💎 qiymatida pul/olmos qazadi: narx undan yuqori)
ROLE_PICKS = {
    "komissar": 3, "serjant": 1, "doktor": 2, "daydi": 1, "kezuvchi": 2, "afsungar": 2, "voris": 1, "janob": 1,
    "ovchi": 2, "donishmand": 1, "suitsid": 2, "qorovul": 2, "podshoh": 1,
    "mafiya": 1, "don": 3, "jurnalist": 2, "yollanma": 3, "advokat": 2, "aka": 2, "uka": 2,
    "sotqin": 1, "qotil": 4, "gazabkor": 3, "sehrgar": 4, "vampir": 3, "qaroqchi": 3, "konchi": 4, "tulki": 2,
    "aferist": 2,
}
SHOP_OFF: set[str] = set()  # paneldan sotuvdan olingan buyumlar
# Bular paneldan o'zgaradi (db.load_settings): kodda doim config.X deb o'qing, "from config import X" emas.

# Admin panel: Railway "Generate Domain" qilinganda RAILWAY_PUBLIC_DOMAIN o'zi beriladi
_domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip()
PANEL_URL = (os.environ.get("PANEL_URL", "").strip() or (f"https://{_domain}" if _domain else "")).rstrip("/")
PANEL_SECRET = os.environ.get("PANEL_SECRET", "").strip()  # bo'sh bo'lsa BOT_TOKEN dan hosil qilinadi
PORT = int(os.environ.get("PORT", "8080") or 8080)
# Oddiy emoji -> animatsion almashtirish to'plami. 2026-11: o'chirilgan - o'yin matnlarida oddiy emoji (env e'tiborsiz).
# PRO belgisi (pro.badge/tail, tugma ikonkasi) bunga kirmaydi - u premium bo'lib qoladi
EMOJI_PACK = ""
# Rol portretlari (premium emoji; to'plam: t.me/addemoji/admiral_roles_by_AdmiralMafiabot): rol kodi -> custom_emoji_id.
# Matnda rol emojisi (Role.name boshidagi) shu portretga almashadi. To'plamdan emas, shu yerdan: Telegram to'plamda
# teri rangini olib tashlaydi (🤵🏻 Don va 🤵🏼 Mafiya ikkalasi 🤵 bo'lib qoladi).
ROLE_EMOJI = {
    "tinch": "5440476919709614472", "komissar": "5442666077425281968", "serjant": "5442701386351422873",
    "doktor": "5443069735631630389", "daydi": "5443051202847751070", "kezuvchi": "5442822611803351913",
    "afsungar": "5442650800226611382", "voris": "5442899203955143365", "janob": "5442864869986579422",
    "ovchi": "5440899535901602436", "donishmand": "5442633139321088632", "suitsid": "5442632383406844556",
    "qorovul": "5440656857364474035", "podshoh": "5443081740065226197", "mafiya": "5442925227161987216",
    "don": "5443134087126625851", "jurnalist": "5440791023552868226", "yollanma": "5440753309445042704",
    "advokat": "5442648261900938537", "aka": "5442625979610608414", "uka": "5442632271737697753",
    "sotqin": "5440364743753772617", "qotil": "5442712746539918130", "gazabkor": "5443088624897799959",
    "sehrgar": "5442868774111851721", "vampir": "5442753600268841336", "qaroqchi": "5442939632482300722",
    "konchi": "5442847260620664377", "tulki": "5440720349866011565", "aferist": "5442738881415916709",
}
# Shu to'plamdagi boshqa belgilar: oddiy emoji -> custom_emoji_id (pul, himoyalar, jamoa sarlavhalari, tun/kun).
# Bu emojilar matnlarda faqat shu ma'noda ishlatilsin (masalan, 👤 profilda - shuning uchun Yakka rollar 🪙).
ICON_EMOJI = {
    "💵": "5442637241014858291", "💎": "5442882797180075258", "🛡": "5440600382839497928",
    "🌿": "5443036312196133718", "📄": "5442731223489230355", "⚖️": "5440412164487687138",
    "🏘": "5442988479145357411", "🪙": "5442994732617738992",
    "🌙": "5440750582140807946", "🌃": "5440750582140807946", "☀️": "5442831111543636163", "🌄": "5442831111543636163",
    "🤵": ROLE_EMOJI["don"],  # "🤵 Mafiya" jamoa nomi (teri rangisiz) - Don portreti
}
