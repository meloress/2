"""Barcha o'zbekcha matnlar. Dvijok hodisalarini xabarlarga aylantiradi."""
from datetime import timedelta
from html import escape
from random import choice

from . import config, pro
from .engine.game import DRAW, Event, Game
from .engine.roles import MAFIA, NEUTRAL, ROLES, TOWN

PRO_TZ = timedelta(hours=5)  # sanalar Toshkent vaqtida
TEAM = {TOWN: "👨 Tinch aholi", MAFIA: "🤵 Mafiya", NEUTRAL: "🪙 Neytral"}
ITEMS = {"shield": "🛡 Qalqon", "verbena": "🌿 Verbena", "vest": "🦺 Bronejilet", "doc": "📄 Hujjat", "mask": "🎭 Maska",
         "votesave": "⚖️ Ovoz himoyasi", "ticket": "🎟 Faol rol", "ironshield": "🪖 Temir qalqon",
         "rifle": "🔫 Miltiq"}
ITEM_ABOUT = {
    "shield": "tunda hujumdan 1 marta saqlaydi",
    "verbena": "Vampir tishlashidan 1 marta saqlaydi",
    "vest": "Qotil va Yollanma qotil hujumidan 1 marta saqlaydi",
    "doc": "tekshiruvda 1 marta \"Tinch\" ko'rsatadi (mafiya va yakka rollar uchun, Ovchiga ishlamaydi)",
    "mask": "osilsangiz, rolingiz guruhga ochilmaydi",
    "votesave": "osilishdan 1 marta saqlaydi",
    "ticket": "keyingi o'yinda oddiy Tinch o'rniga maxsus rol kafolatlanadi",
    "ironshield": "Konchi uchun: tunnel qulaganda 1 marta saqlaydi",
    "rifle": "Komissar uchun: 1 marta otganda nishonni hech qanday himoya (Doktor, qalqon) qutqarmaydi",
}
ITEM_USED = {  # o'yinda ishlaganda shaxsiy xabar: "🛡 Qalqon sizni qutqardi: ..."
    "shield": "tunda sizga qilingan hujum qaytarildi",
    "verbena": "Vampir tishlay olmadi",
    "vest": "qotilning hujumi qaytarildi",
    "doc": "tekshiruvda «Tinch aholi» bo'lib ko'rindingiz",
    "votesave": "dordan omon qoldingiz",
    "ironshield": "tunnel qulab tushdi, lekin siz kondan omon chiqdingiz",
}
for _c in config.ROLE_PICKS:  # "r_komissar": "🕵️‍♂️ Komissar Katani roli"
    ITEMS[f"r_{_c}"] = f"{ROLES[_c].name} roli"
    ITEM_ABOUT[f"r_{_c}"] = "keyingi o'yinda shu rol sizga tushadi"
ALWAYS_SHOWN = ("shield", "verbena", "vest", "doc", "mask", "votesave")  # profilda 0 ta bo'lsa ham
MASKED = "🎭 Maskali"


def shown_role(g: Game, uid: int, code: str | None = None, masked: bool = False) -> str:
    """Guruhga ko'rinadigan rol. 🎭 Maska faqat osilganda ishlaydi (hanged.masked): o'sha e'londa rol yashirin."""
    p = g.get(uid)
    if (masked or (p and "mask" in p.used)) and g.phase != "finished":  # maska ishlatilgan = osilgan: /players da ham
        return f"<b>{MASKED}</b>"
    return role(code or (p.role if p else "tinch"))
RANKS = [(0, "🔰 Yangi boshlovchi"), (3, "🔫 Ko'cha bezori"), (10, "🕶 Gangster"), (25, "💼 Kapo"),
         (50, "🎩 Konsilyere"), (100, "🤵‍♂️ Don"), (250, "👑 Krestniy ota")]


def rank(wins: int) -> str:
    return [title for need, title in RANKS if wins >= need][-1]


def rank_tag(wins: int) -> str:
    """Guruhdagi a'zo tegi: "Gangster 14". Telegram: 16 belgigacha, emojisiz."""
    t = rank(wins).split(" ", 1)[1].replace("Yangi boshlovchi", "Boshlovchi")
    s = f"{t} {wins}"
    return s if len(s) <= 16 else f"{t}{wins}"[-16:]
WINNER = {TOWN: "👨 Tinch aholi g'alaba qildi!", MAFIA: "🤵 Mafiya g'alaba qildi!",
          "qotil": "🔪 Qotil yakka g'alaba qildi!", "vampir": "🧛 Vampir yakka g'alaba qildi!",
          "gazabkor": "🧟 G'azabkor yakka g'alaba qildi!",
          DRAW: "🤝 Durang!", "couple": "💞 Sevishganlar g'alaba qildi!",
          "oq": "⚪ Oq jamoa g'alaba qildi!", "qora": "⚫ Qora jamoa g'alaba qildi!"}


def mention(uid: int, name: str) -> str:
    """Bosilsa profil ochiladigan ism + Pro ko'rinishi (pro_look)."""
    link = f'<a href="tg://user?id={uid}">{escape(pro.name(uid, name))}</a>'
    if pro.is_owner(uid):  # bot egasi: Pro o'rniga Creator
        return f"{pro.owner_badge()} {pro.CREATOR_TAG} {link} {pro.owner_tail()}"
    return pro_look(link, pro.tier(uid), pro.title(uid))


def pro_look(link: str, tier: int, title: str | None = None) -> str:
    """Pro 1: qalin kursiv ism (pro.name); Pro 2: + pro boshi oldida, qizil galochka keyin; Pro 3: + "Pro";
    toifa (guruh egasi): pro boshi + "Vip" + ism + qora galochka."""
    if title:
        return f"{pro.badge()} {pro.VIP_TAG} {link} {pro.vip_tail()}"
    if tier >= 3:
        return f"{pro.badge()} {pro.PRO_TAG} {link} {pro.tail()}"
    return f"{pro.badge()} {link} {pro.tail()}" if tier == 2 else link


def pm(g: Game, uid: int) -> str:
    """Bosilsa Telegram profili ochiladigan ism."""
    p = g.get(uid) if uid is not None else None
    return mention(p.uid, p.name) if p else "?"


def role(code: str) -> str:
    emoji, name = ROLES[code].name.split(" ", 1)
    return f"{emoji} {bold(name)}"


def team_label(team: str) -> str:
    """"🤵 𝐌𝐚𝐟𝐢𝐲𝐚": jamoa nomi ham rollardek matematik qalin (boshqa yozuvlar - oddiy <b>)."""
    emoji, name = TEAM[team].split(" ", 1)
    return f"{emoji} {bold(name)}"


def dur(secs: int) -> str:
    """Vaqt: 45 soniya / 2 daqiqa / 1 daqiqa 30 soniya."""
    h, rest = divmod(int(secs), 3600)
    m, s = divmod(rest, 60)
    if not h and not m:
        return f"{s} soniya"
    return " ".join(x for x in (h and f"{h} soat", m and f"{m} daqiqa", s and f"{s} soniya") if x)


def left_str(secs: int) -> str:
    """Qolgan vaqt: 1 daqiqadan ko'p bo'lsa - daqiqada (yuqoriga yaxlitlab), kam bo'lsa - soniyada."""
    return f"{-(-secs // 60)} daqiqa" if secs >= 60 else f"{secs} soniya"  # soatsiz: 283 daqiqa


# ---------- lobby ----------
def lobby(members: list[tuple[int, str]], left: int) -> str:
    body = ", ".join(mention(u, n) for u, n in members)  # chapdan o'ngga, raqamsiz; bo'sh bo'lsa qator yo'q
    return (f"🎮 <b>ADMIRAL MAFIA</b> — ro'yxatdan o'tish boshlandi!\n\n"
            f"{body + chr(10) + chr(10) if body else ''}Jami: <b>{len(members)} ta</b> | Kutish vaqti: <b>{left_str(left)}</b>")


# ---------- ⚪⚫ Oq-Qora o'yini (/groupgame) ----------
SIDE = {"oq": "⚪", "qora": "⚫"}
SIDE_NAME = {"oq": "⚪ Oq", "qora": "⚫ Qora"}
TEAM_BTN = {"oq": "⚪ Oqqa qo'shilish", "qora": "⚫ Qoraga qo'shilish"}
TEAM_PICK = "⚪⚫ Bu Oq-Qora o'yini: guruhdagi ro'yxatda jamoa tugmasini bosing."


def side_mark(g: Game, uid: int) -> str:
    """Ism oldidagi ⚪/⚫ (faqat Oq-Qora o'yinida)."""
    s = g.side(uid)
    return f"{SIDE[s]} " if s else ""


def team_joined(side: str) -> str:
    return f"✅ 𝐒𝐢𝐳 {SIDE[side]} {bold(SIDE_NAME[side].split()[1])} 𝐣𝐚𝐦𝐨𝐚𝐬𝐢𝐝𝐚𝐬𝐢𝐳!"


def teams_lobby(members: list[tuple[int, str]], sides: dict[int, str], left: int) -> str:
    """⚪⚫ Ro'yxat (oddiy o'yindagidek toza): har o'yinchi alohida qatorda, avval Oq, keyin Qora (egasining talabi
    2026-12-15; oldin jamoa bir qatorda vergul bilan edi)."""
    rows, n = [], {}
    for s in ("oq", "qora"):
        ps = [mention(u, x) for u, x in members if sides.get(u) == s]
        n[s] = len(ps)
        rows += [f"{SIDE[s]} {p}" for p in ps] or [f"{SIDE[s]} —"]
    return (f"⚪⚫ 𝐎𝐪-𝐐𝐨𝐫𝐚 𝐨'𝐲𝐢𝐧𝐢 — 𝐫𝐨'𝐲𝐱𝐚𝐭𝐝𝐚𝐧 𝐨'𝐭𝐢𝐬𝐡 𝐛𝐨𝐬𝐡𝐥𝐚𝐧𝐝𝐢!\n\n" + "\n".join(rows)
            + f"\n\n𝐉𝐚𝐦𝐢: <b>{len(members)}</b> 𝐭𝐚 (⚪ {n['oq']} : ⚫ {n['qora']})"
            f" | 𝐊𝐮𝐭𝐢𝐬𝐡 𝐯𝐚𝐪𝐭𝐢: <b>{left_str(left)}</b>")


def teams_unequal(oq: int, qora: int) -> str:
    why = "𝐉𝐚𝐦𝐨𝐚𝐥𝐚𝐫 𝐭𝐞𝐧𝐠 𝐞𝐦𝐚𝐬" if oq != qora else "𝐇𝐚𝐫 𝐣𝐚𝐦𝐨𝐚𝐝𝐚 𝐤𝐚𝐦𝐢𝐝𝐚 2 𝐤𝐢𝐬𝐡𝐢 𝐤𝐞𝐫𝐚𝐤"
    return f"⚖️ {why} (⚪ {oq} : ⚫ {qora})\n𝐎'𝐲𝐢𝐧 𝐛𝐞𝐤𝐨𝐫 𝐪𝐢𝐥𝐢𝐧𝐝𝐢."


JOIN_BTN = "🤝 Qo'shilish"
COUPLE_JOIN_BTN = "❤️ Qo'shilish ❤️"
COUPLE_DROPPED = "💔 " + "𝐒𝐢𝐳𝐠𝐚 𝐣𝐮𝐟𝐭 𝐭𝐨𝐩𝐢𝐥𝐦𝐚𝐝𝐢. 𝐊𝐞𝐲𝐢𝐧𝐠𝐢 𝐨'𝐲𝐢𝐧𝐝𝐚 𝐨𝐦𝐚𝐝!"
NEED_COUPLES = "💔 " + "𝐏𝐚𝐫𝐚𝐥𝐚𝐫 𝐲𝐞𝐭𝐚𝐫𝐥𝐢 𝐞𝐦𝐚𝐬, 𝐤𝐚𝐦𝐢𝐝𝐚" + " <b>2</b> " + "𝐩𝐚𝐫𝐚 𝐤𝐞𝐫𝐚𝐤." + "\n" + "𝐎'𝐲𝐢𝐧 𝐛𝐞𝐤𝐨𝐫 𝐪𝐢𝐥𝐢𝐧𝐝𝐢."
OTHER_LOBBY = "⚠️ Hozir boshqa o'yin ro'yxati ochiq. Avval u tugasin yoki admin /stop qilsin."


def couple_lobby(members: list[tuple[int, str]], partners: dict[int, int], left: int) -> str:
    """❤️ Ro'yxat (oddiy o'yindagidek toza): har para yangi qatorda; parasizlar (o'yinda tasodifiy juft) - 🤍 bilan."""
    names = dict(members)
    done, rows, single = set(), [], []
    for u, n in members:
        if u in done:
            continue
        p = partners.get(u)
        if p in names and partners.get(p) == u:
            done |= {u, p}
            rows.append(f"❤️ {mention(u, n)} + {mention(p, names[p])}")
        else:
            single.append(mention(u, n))
    if single:
        rows.append("🤍 " + ", ".join(single))
    body = "\n".join(rows)
    return (f"❤️ 𝐏𝐚𝐫𝐚𝐥𝐚𝐫 𝐨'𝐲𝐢𝐧𝐢 — 𝐫𝐨'𝐲𝐱𝐚𝐭𝐝𝐚𝐧 𝐨'𝐭𝐢𝐬𝐡 𝐛𝐨𝐬𝐡𝐥𝐚𝐧𝐝𝐢!\n\n"
            f"{body + chr(10) + chr(10) if body else ''}"
            f"{bold('Jami:')} <b>{len(members)}</b> {bold('ta')} | {bold('Kutish vaqti:')} <b>{left_str(left)}</b>")


def couple_dropped(dropped: list[tuple[int, str]]) -> str:
    return f"💔 {bold('Juft topilmadi:')} " + ", ".join(mention(u, n) for u, n in dropped)


NEED_PLAYERS = "😔 O'yinchilar yetarli emas (kamida <b>4</b> kishi kerak).\n<b>O'yin bekor qilindi.</b>"
GAME_EXISTS = "⚠️ Bu guruhda o'yin allaqachon ketmoqda."
JOINED = "✅ " + "𝐌𝐮𝐯𝐚𝐟𝐟𝐚𝐪𝐢𝐲𝐚𝐭𝐥𝐢 𝐫𝐨'𝐲𝐱𝐚𝐭𝐝𝐚𝐧 𝐨'𝐭𝐝𝐢𝐧𝐠𝐢𝐳!"
ALREADY_IN_GAME = "⚠️ Siz allaqachon boshqa o'yindasiz."
ALREADY_JOINED = "☑️ " + "𝐒𝐢𝐳 𝐚𝐥𝐥𝐚𝐪𝐚𝐜𝐡𝐨𝐧 𝐨'𝐲𝐢𝐧𝐠𝐚 𝐪𝐨'𝐬𝐡𝐢𝐥𝐠𝐚𝐧𝐬𝐢𝐳!"
NO_LOBBY = "⚠️ Bu guruhda ro'yxatdan o'tish ketmayapti."
NO_LOBBY_START = "⚠️ Ro'yxat ochiq emas. Avval /game bilan ro'yxatni oching."
NO_GAME_HERE = "🎮 Hozir bu guruhda o'yin yo'q. /game bilan boshlang!"
PM_ONLY = "🤖 Bu buyruq botning shaxsiy chatida ishlaydi — botga o'ting."
LOBBY_FULL = ("⚠️ O'yin to'lgan (60 kishi). Sizni keyingi o'yin navbatiga yozdim — "
              "ro'yxat ochilishi bilan xabar beraman 🔔")
BANNED = "⛔️ Siz botdan foydalanishdan chetlatilgansiz."
LOBBY_LOST = "🙏 Bot yangilandi, ro'yxat bekor qilindi.\n⏳ <b>2 daqiqadan</b> so'ng /game yozing."
GIVEAWAY_TTL_MIN = 60  # tarqatma shuncha daqiqadan keyin yopiladi


CUR = {"dollars": "💵", "diamonds": "💎"}


def giveaway_closed(text: str, currency: str = "dollars") -> str:
    what = "olmos" if currency == "diamonds" else "pul"
    return text + f"\n\n⌛️ <b>Vaqt tugadi.</b> Olinmagan {what} yo'qoldi."


STOPPED = "🛑 <b>O'yin to'xtatildi.</b>"
ONLY_ADMIN = "⚠️ Bu buyruq faqat guruh adminlari uchun."
def leave_only_pro(uid: int, name: str) -> str:
    return f"🔒 {mention(uid, name)}, o'yindan chiqish faqat {pro.badge()} <b>Pro</b> uchun (/pro)."


def left_fined(uid: int, name: str) -> str:
    return f"🚪 {mention(uid, name)} o'yindan chiqdi va <b>{config.LEAVE_FINE} 💵</b> jarima to'ladi."


def debt_block(dollars: int) -> str:
    return (f"⛔️ Hisobingiz: <b>{dollars} 💵</b>\n"
            f"Hisobi <b>{config.DEBT_LIMIT} 💵</b> yoki undan kam bo'lgan o'yinchilar o'yinga qo'shila olmaydi.\n\n"
            "Balansni to'ldirish uchun 🤝 do'stlaringizni taklif qiling.")


KICK_HOW = "❌ O'yinchining xabariga reply qilib /kick yozing yoki raqamini bering: <code>/kick 5</code>"


def left_game(uid: int, name: str) -> str:
    """/leave va egasining /kick i - guruhda bir xil ko'rinadi."""
    return f"🚪 {mention(uid, name)} o'yindan chiqdi."


NOT_YOUR_BTN = "❌ Bu tugma siz uchun emas"
ONLY_STARTER = "⚠️ O'yinni faqat guruh adminlari yoki /game bosgan odam boshlay oladi."
ONLY_STARTER_EXTEND = "⚠️ Ro'yxatni faqat guruh adminlari yoki /game bosgan odam uzaytira oladi."
GROUP_ONLY = "Bu buyruq guruhda ishlaydi."


NIGHT_CHAT_HINT = "💬 <i>Tunda shu yerga yozgan xabaringiz sheriklaringizga yetkaziladi.</i>"
DONISHMAND_NIGHT = "👂 Devorga qulog'ingizni tuting... Mafiya yoki Komissar shivirlashsa, bu yerda eshitasiz."


TEAM_DOT = {TOWN: "🔵", MAFIA: "🔴", NEUTRAL: "⚪️"}
RULE = {  # rol kartasida tavsifdan keyin: tavsifda yozilmagan cheklovlar
    "kezuvchi": "Bir odamni ketma-ket 2 tun uxlata olmaysiz.",
    "qorovul": "Bir odamni ketma-ket 2 tun himoyalay olmaysiz.",
    "advokat": "Bir mijozni ketma-ket 2 tun tanlay olmaysiz.",
    "aka": "Don bo'la olmaysiz.",
    "uka": "Don bo'la olmaysiz.",
}


def role_card(g: Game, uid: int) -> str:
    """Faqat rol va qisqa tavsif (buyumlar, jamoa nomi yo'q - egasining talabi). Sheriklar - mates_card, alohida."""
    p = g.get(uid)
    text = f"Siz - {role(p.role)} siz!\n{ROLES[p.role].about}"
    if p.role in RULE:
        text += f" {RULE[p.role]}"
    if side := g.side(uid):  # Oq-Qora: rolning tomoni emas, o'yinchining jamoasi
        text += f"\n\nJamoangiz: <b>{SIDE_NAME[side]}</b>"
    return text


def mates_card(g: Game, uid: int) -> str | None:
    """Sheriklar (va paralar o'yinida jufti) - rol kartasidan keyin alohida toza xabar."""
    parts = []
    if mates := g.teammates(uid):
        parts.append("🤝 <b>Sheriklaringizni eslab qoling!</b>\n" + "\n".join(
            f"{mention(m.uid, m.name)} - {role(m.role)}" + ("" if m.alive else " 💀") for m in mates))
    if q := g.partner(uid):
        parts.append(f"💞 <b>Juftingiz:</b> {mention(q.uid, q.name)} - {role(q.role)}" + ("" if q.alive else " 💀")
                     + "\n<i>Unga yozish: shu yerga yozing - xabaringiz faqat juftingizga boradi.</i>")
    return "\n\n".join(parts) or None


def role_msgs(g: Game, uid: int) -> list[str]:
    """Rol kartasi + (bo'lsa) sheriklar alohida xabar."""
    return [role_card(g, uid)] + ([m] if (m := mates_card(g, uid)) else [])


ROLE_BTN = "🎭 Sizning rolingiz"
BACK_TO_GROUP = "Guruhga qaytish"
GAME_STARTED = "🎮 <b>O'YIN BOSHLANDI!</b>"
NOT_IN_GAME = "Siz bu o'yinda ishtirok etmayapsiz."


def role_alert(g: Game, uid: int) -> str:
    """Guruhdagi tugma uchun qalqib chiquvchi oyna: faqat roli (vazifasi va sheriklar - botda). Oddiy matn."""
    return f"Sizning rolingiz: {ROLES[g.get(uid).role].name}"


# ---------- tun ----------
ROLE_PROMPT = {
    "don": "🤵🏻 Don, oila sizning buyrug'ingizni kutyapti. Bu tun kim yo'qoladi?",
    "mafiya": "🤵 Oila yig'ildi. Kimni nishonga olamiz?",
    "komissar": "🕵️‍♂️ Komissar, shahar sizga umid bog'lagan. Tekshiramizmi yoki otamizmi?",
    "doktor": "👨‍⚕️ Doktor, chamadoningiz tayyor. Bu tun kimning hayotini saqlaysiz?",
    "kezuvchi": "💃 Kezuvchi, kimga uyqu dori berasiz?",
    "daydi": "🍾 Daydi, bu tun qaysi uy oldida tunaysiz?",
    "qorovul": "👨‍🦳 Qorovul, ertaga kimni dordan himoya qilasiz?",
    "ovchi": "🏹 Ovchi, bu tun kimni kuzatamiz?",
    "jurnalist": "👩‍💻 Jurnalist, bu tun kimdan intervyu olamiz?",
    "yollanma": "🕴 Yollanma qotil, buyurtma bor. Kim?",
    "advokat": "👨‍💼 Advokat, ertaga kimni dordan oqlab olasiz?",
    "aka": "🧔 Aka, ukangiz bilan bir nishonni tanlang — shundagina zarba o'tadi.",
    "uka": "👦 Uka, akangiz bilan bir nishonni tanlang — shundagina zarba o'tadi.",
    "qotil": "🔪 Qotil, pichoq o'tkir. Bu tun kimning navbati?",
    "gazabkor": "🧟 G'azabkor, g'azab ichingizni yondiryapti. Kim qurbon bo'ladi?",
    "sehrgar": "🧙 Sehrgar, qaysi uyni la'natlaysiz?",
    "vampir": "🧛 Vampir, chanqoq kuchaydi. Kimning qonini ichamiz?",
    "qaroqchi": "🦹‍♂️ Qaroqchi, kimning cho'ntagini yengillatamiz?",
    "konchi": "👷‍♂️ Konchi, kirka tayyor. Qazishni boshlaymizmi?",
    "aferist": "🤹 Aferist, bu tun kimning harakatini o'g'irlaymiz?",
    "afsungar": "💣 Sizni osishdi, lekin yolg'iz ketmaysiz! Kimni o'zingiz bilan olib ketasiz? Tanlaganingiz shu zahoti o'ladi.",
}


# Guruhdagi jonli lenta: kim harakat qilgani anonim, nishon ochilmaydi
ACT_FEED = {
    ("komissar", "check"): "{r} hujjatlarni tekshirishga ketdi...",
    ("komissar", "shoot"): "{r} pistoletini o'qladi...",
    "ovchi": "{r} shahar himoyasi uchun ketdi...",
    ("gazabkor", "sacrifice"): "{r} o'zini olovga tashlashga tayyorlanmoqda...",
    "don": "{r} navbatdagi o'ljasini tanladi...",
    "mafiya": "{r} nishonga ishora qildi...",
    "doktor": "{r} tungi navbatchilikka chiqdi...",
    "daydi": "{r} kimningdir eshigi oldida tunab qoldi...",
    "kezuvchi": "{r} kimningdir uyiga mehmonga ketdi...",
    "qorovul": "{r} tungi xizmatda...",
    "jurnalist": "{r} intervyu olishga ketdi...",
    "yollanma": "{r} buyurtmani qabul qildi...",
    "advokat": "{r} kimnidir himoya qilishga ketdi...",
    "aka": "{r} nishonni belgiladi...",
    "uka": "{r} nishonni belgiladi...",
    "qotil": "{r} navbatdagi qurbonini tanladi...",
    "gazabkor": "{r} qurbon izlab ketdi...",
    "sehrgar": "{r} kimningdir uyiga la'nat soldi...",
    "vampir": "{r} qorong'ilikka uchib ketdi...",
    "qaroqchi": "{r} o'g'irlikka chiqdi...",
    "konchi": "{r} yer ostiga tushdi...",
    "aferist": "{r} yangi firibgarlik o'ylab topdi...",
}


SKIP_FEED = {
    "doktor": "{r} bu tun dam olishga qaror qildi...",
    "komissar": "{r} bu tun ishdan dam oldi...",
    "ovchi": "{r} bu tun ovga chiqmadi...",
    "kezuvchi": "{r} bu tun hech kimning oldiga bormadi...",
    "qorovul": "{r} bu tun postini tashlab, uxlab qoldi...",
    "daydi": "{r} bu tun ko'chaga chiqmadi...",
    "mafiya": "{r} bu tun ovoz bermadi...",
    "konchi": "{r} bu tun qazishga chiqmadi...",
    "gazabkor": "{r} bu tun g'azabini bosdi...",
}
SKIP_FEED_DEFAULT = "{r} bu tun dam olishga qaror qildi..."


def skip_feed(role_code: str) -> str | None:
    """"Hech narsa qilmayman" - guruhga. Don uchun yo'q: ertalab "Don hech kimni tanlamadi" chiqadi."""
    if role_code == "don":
        return None
    return SKIP_FEED.get(role_code, SKIP_FEED_DEFAULT).format(r=role(role_code))


RESULT = {  # (harakat, muvaffaqiyat) -> shaxsiy xabar; {t} - nishon
    ("heal", True): "💉 {t}ni o'limdan qutqardingiz!",
    ("heal", False): "💉 Siz {t}ni davoladingiz. Bu tun unga hech kim hujum qilmadi.",
    ("heal_died", False): "💉 Siz {t}ni davoladingiz, lekin uni 🔫 miltiq o'qidan qutqarib bo'lmadi.",
    ("guard", True): "🛡 {t} sizning himoyangizda: ertaga uni osib bo'lmaydi.",
    ("defend", True): "👨‍💼 {t} endi sizning mijozingiz: ertaga uni osib bo'lmaydi.",
    ("block", True): "💤 {t}ga uyqu dori berdingiz.",
    ("visit", False): "🍾 {t}ning uyi oldida tun tinch o'tdi — qotillik bo'lmadi.",
    ("pair", False): "👊 Sherigingiz boshqa nishonni tanladi — {t}ga hujum bo'lmadi.",
    ("blast", True): "💥 Siz {t}ni o'zingiz bilan olib ketdingiz!",
    ("vendetta_auto", True): "⌛️ Vaqt tugadi — qotilingiz {t} baribir siz bilan ketdi!",
    ("curse", True): "🔮 La'natingiz ishladi: {t} la'natlangan uyga kirib, halok bo'ldi.",  # {t} - kelgan odam
    ("curse_empty", False): "🔮 Bu tun {t}ning oldiga hech kim kelmadi.",
}
CHECKED_YOU = "🔍 Tunda kimdir sizni tekshirdi..."
ATTACK_OK = "🎯 Nishoningiz {t} halok bo'ldi."
ATTACK_FAIL = "😤 {t} omon qoldi — kimdir uni himoya qildi yoki unga kuchingiz yetmadi."
WHY = {  # hujum nega o'tmadi (Event data "why"): hujumchiga va mafiyaga aytiladi
    "heal": "👨‍⚕️ uni Doktor davolab qo'ydi",
    "shield": "🛡 uning Qalqoni bor ekan",
    "verbena": "🌿 uning Verbenasi bor ekan",
    "vest": "🦺 uning Bronejileti bor ekan",
    "immune": "💪 unga sizning kuchingiz yetmaydi",
    "transformed": "🧬 u Voris ekan — taqdiri o'zgarib, boshqa rolga aylandi",
    "gone": "🔥 u shu tun o'zini qurbon qilib bo'lgan edi",
    "blocked": "💤 Donga uyqu dori berishdi — mafiya bu tun hujum qila olmadi",
    "stolen": "🤹 Aferist mafiyaning hujumini o'g'irlab ketdi",
}
RIFLE_FEED = "🔫 Kimdir miltiqdan o'q uzdi..."
PIERCED = {"shield": "🛡 Qalqoningiz", "heal": "👨‍⚕️ Doktorning davosi", "immune": "💪 Immunitetingiz"}


def pierced(by: list) -> str:
    """Miltiq o'qi bilan o'ldirilganga: qaysi himoyasi yordam bera olmadi (qalqon sarflandi)."""
    return f"🔫 Tunda sizni miltiq bilan otishdi — {', '.join(PIERCED[w] for w in by)} yordam bera olmadi."


IMMUNE_YOU = "💪 Tunda sizga hujum qilishdi, lekin bu hujum sizga ta'sir qilmadi!"
VISIT_ATTACKED = "🍾 {t}ning uyiga tunda kimdir hujum qildi, lekin u omon qoldi — qotillik bo'lmadi."


def attack_fail(why: str | None) -> str:
    """Hujumchiga: nishon omon qoldi + sababi (bilinsa)."""
    return f"😤 {{t}} omon qoldi: {WHY[why]}." if why in WHY else ATTACK_FAIL
ATTACKED_SAVED = "🩹 Tunda sizga hujum qilishdi, lekin omon qoldingiz!"
PATIENT = {True: "👨‍⚕️ Tunda sizga hujum qilishdi, lekin <b>Doktor</b> sizni qutqarib qoldi!",
           False: "👨‍⚕️ Tunda <b>Doktor</b> sizni ko'rgani keldi. Bu tun sizga hech kim hujum qilmadi."}


def act_feed(role_code: str, kind: str = "") -> str:
    t = ACT_FEED.get((role_code, kind)) or ACT_FEED.get(role_code) or "🌑 Kimdir tunda harakatga keldi..."
    return t.format(r=role(role_code))


def vote_feed(g: Game, voter: int, target: int | None) -> str:
    if target is None:
        return f"{pm(g, voter)} hech kimga ovoz bermadi"
    return f"{pm(g, voter)} → {pm(g, target)} ga ovoz berdi"


NIGHT_CAPTION = ("🌃 <b>Tun</b>\nKo'chaga faqat jasur va qo'rqmas odamlar chiqdi.\n"
                 "Ertalab tirik qolganlarni sanaymiz...")
DAY_CAPTION = "🌄 <b>Xayrli tong!</b>\nShamollar tundagi mish-mishlarni butun shaharga yetkazmoqda..."


def night_prompt(g: Game, uid: int) -> str:
    r = g.get(uid).role
    hint = "\n\n" + NIGHT_CHAT_HINT if any(m.alive for m in g.teammates(uid)) else ""
    return f"🌙 <b>{g.day}-tun</b>\n\n" + ROLE_PROMPT.get(r, f"{role(r)}, harakatingizni tanlang:") + hint


SKIP_NIGHT_BTN = "🚫 Hech narsa qilmayman"
SKIPPED_NIGHT = "😶 Siz bu tun hech narsa qilmaslikka qaror qildingiz"
DON_SKIPPED = "🤵🏻 Don bu tun hech kimga tegmaslikka qaror qildi."


CHOSEN = {"dig": "👷‍♂️ Tunnel qazilmoqda...", "sacrifice": "🔥 Siz o'zingizni olovga tashlashga qaror qildingiz..."}


RIFLE_YES = "✅ Ha"
RIFLE_NO = "❌ Yo'q"

RIFLE_ASK = "🔫 <b>Miltiqdan foydalanasizmi?</b>"


def chosen(name: str | None) -> str:
    return f"✅ Siz <b>{name}</b>ni tanladingiz" if name else "✅ Tanlovingiz qabul qilindi"


def mafia_voted(voter: str, target: str) -> str:
    return f"🤵 {voter} → <b>{target}</b> ga ovoz berdi"


def pair_picked(code: str, voter: str, target: str) -> str:
    """Aka/Uka tanlovi sherigiga: bir nishonni tanlasalar - nishon o'ladi."""
    return f"{role(code)} {voter} → <b>{target}</b>ni tanladi"


USER_MARK = "\u2063"  # = emoji.USER: o'yinchi yozgan qism animatsion emoji'ga almashtirilmaydi
MAX_SAID = 500


KEEP_FORMAT = {"custom_emoji", "bold", "italic", "underline", "strikethrough", "spoiler", "code", "pre",
               "blockquote", "expandable_blockquote"}  # havolalar (text_link/text_mention) o'tmaydi


def said(text: str, entities=None, skip: int = 0) -> str:
    """O'yinchi yozgan matn guruhga/boshqalarga: HTML-xavfsiz, o'zi qanday yozgan bo'lsa shunday - premium emoji,
    qalin/qiya/chiziq/spoiler/kod/iqtibos saqlanadi (havolalar emas). skip - boshidan tashlanadigan belgilar ("+")."""
    from aiogram.utils.text_decorations import html_decoration
    u16 = lambda s: len(s.encode("utf-16-le")) // 2  # Telegram ofsetlari UTF-16 birliklarida
    shift = u16(text[:skip])
    text = text[skip:]
    if len(text) > MAX_SAID:
        text = text[:MAX_SAID]
    end = u16(text)  # kesilgan joydan oshib ketgan formatlash tashlanadi
    ents = [e.model_copy(update={"offset": e.offset - shift}) for e in entities or ()
            if e.type in KEEP_FORMAT and e.offset >= shift and e.offset - shift + e.length <= end]
    return USER_MARK + (html_decoration.unparse(text, ents) if ents else escape(text)) + USER_MARK


def relay(name: str, text: str) -> str:
    """text - said() natijasi."""
    return f"<b>{name}</b>:\n{text}"


def overheard(text: str) -> str:
    return f"👂 <i>Devor ortidan pichirlash eshitildi:</i> {text}"


LAST_WORDS_SECS = 60


LAST_WORDS_LATE = "⌛️ Kechikdingiz: so'nggi so'z vaqti tugadi."
LAST_WORDS_SENT = "✅ <b>So'nggi so'zingiz guruhga yetkazildi.</b>"
LAST_WORDS_TIMEOUT = "⌛️ So'nggi so'z vaqti tugadi."


def victims(ev: list[Event]) -> list[int]:
    """Hodisalardan halok bo'lganlar (so'nggi so'z uchun). AFK va chiqib ketganlar kirmaydi."""
    out = []
    for e in ev:
        uid = {"killed": e.target, "hanged": e.target, "revenge": e.target, "linked": e.target,
               "tulki": e.target, "heartbreak": e.target, "hunted": e.target, "collapsed": e.target}.get(e.kind)
        if uid is not None and uid not in out:
            out.append(uid)
    return out


def last_words(g: Game, uid: int, text: str) -> str:
    return f"🕯 {pm(g, uid)}ning so'nggi so'zlari:\n«{text}»"  # ism - Pro/Vip/Creator ko'rinishida; matn - o'zi yozgandek


SAVED = ["💉 Kimdir bu tun o'lim yoqasidan qaytdi! Ajal bu safar quruq ketdi.",
         "💉 Tunda kimgadir hujum bo'ldi... lekin u omon qoldi! Shaharda qahramonlar bor.",
         "💉 Hujumchi bu tun omadsiz chiqdi — qurboni tirik qoldi!"]  # "Qotil" emas: u alohida rol
SAVED_BY = {  # buyum qutqarsa - guruhga aniq (kim ekani aytilmaydi); Doktor qutqarsa - SAVED
    "shield": f"{ITEMS['shield'].split()[0]} Tunda kimgadir hujum bo'ldi, lekin u <b>{ITEMS['shield'].split(' ', 1)[1]}</b>dan "
              "foydalandi va omon qoldi!",
    "verbena": f"{ITEMS['verbena'].split()[0]} Tunda Vampir kimnidir tishlamoqchi bo'ldi, lekin u "
               f"<b>{ITEMS['verbena'].split(' ', 1)[1]}</b>dan foydalandi va omon qoldi!",
    "vest": f"{ITEMS['vest'].split()[0]} Tunda qotil kimnidir o'ldirmoqchi bo'ldi, lekin u "
            f"<b>{ITEMS['vest'].split(' ', 1)[1]}</b>dan foydalandi va omon qoldi!",
}
QUIET = ["🌤 Mo'jiza! Bu tun hech kim halok bo'lmadi. Lekin bu uzoq davom etmaydi...",
         "🌤 Tinch tun. Hamma tirik... hozircha.",
         "🌤 Hech kim o'lmadi. Mafiya nimanidir rejalashtiryaptimi?"]


def morning(g: Game, ev: list[Event]) -> tuple[list[str], list[tuple[int, str]]]:
    """([guruhga alohida xabarlar], [(uid, shaxsiy matn)])"""
    pub, priv = [], []
    n = lambda uid: pm(g, uid)  # ismlar bosilsa Telegram profili ochiladi
    healed = {e.target for e in ev if e.kind == "result" and e.data["kind"] == "heal" and e.data["ok"]}
    immune: set[int] = set()  # hujum ta'sir qilmagan nishonlar (Sehrgar, Qotil) - o'ziga bir marta aytiladi
    w = lambda uid: who(g, uid)
    for e in ev:
        k = e.kind
        if k == "killed":
            # rollar tun boshidagi holatda (masalan, jarimadan oldingi Ovchi)
            victim = f"{shown_role(g, e.target, e.data.get('role'))} — <b>{n(e.target)}</b>"
            if e.data["by"] == ["curse"]:
                pub.append(f"🔮 Tunda {victim} la'natlangan uyga kirib qoldi va shafqatsiz o'lim topdi.\n"
                           f"Aytishlaricha, u uyga {role('sehrgar')} la'nat solgan.")
            else:
                codes = e.data.get("killer_roles") or [g.get(u).role for u in e.data.get("killers", [])]
                killers = ", ".join(role(c) for c in dict.fromkeys(codes)) or "noma'lum kimdir"
                pub.append(f"☠️ Tunda {victim} {choice(VERBS)}\nAytishlaricha, unikiga {killers} kelgan.")
        elif k == "saved":
            pub.append(SAVED_BY.get(e.data.get("by")) or choice(SAVED))
            if e.target not in healed:  # Doktor qutqargan bo'lsa - unga alohida (PATIENT)
                priv.append((e.target, ATTACKED_SAVED))
        elif k == "result":
            if e.data["kind"] == "visit" and e.data.get("attacked"):
                t = VISIT_ATTACKED
            elif e.data["kind"] == "heal" and e.data.get("died"):
                t = RESULT[("heal_died", False)]
            else:
                t = RESULT.get((e.data["kind"], e.data["ok"])) or (ATTACK_OK if e.data["ok"] else attack_fail(e.data.get("why")))
            priv.append((e.uid, t.format(t=f"<b>{n(e.target)}</b>")))
            if e.data.get("why") == "immune":
                immune.add(e.target)
            if e.data["kind"] == "heal" and e.target != e.uid and not e.data.get("died"):  # bemorga ham (tirik bo'lsa)
                priv.append((e.target, PATIENT[e.data["ok"]]))
        elif k == "mafia_idle":
            pub.append(f"🤵 Bu tun mafiya hech kimga tegmadi: {role('don')} nishon tanlamadi.")
        elif k == "mafia_result":
            if e.data.get("why") == "immune":
                immune.add(e.target)
            why = WHY.get(e.data.get("why"))
            text = (f"🎯 Mafiyaning nishoni <b>{n(e.target)}</b> o'ldirildi." if e.data["killed"]
                    else f"🤹 Mafiyaning nishoni <b>{n(e.target)}</b> o'ldirildi, lekin hujumni Aferist o'g'irlab, "
                         "o'zi bajardi." if e.data.get("stolen_killed")
                    else f"😤 Mafiyaning nishoni <b>{n(e.target)}</b> bu tun omon qoldi" + (f": {why}." if why else "."))
            priv += [(p.uid, text) for p in g.players if p.alive and p.team == MAFIA]
        elif k == "revenge":
            pub.append(f"💥 {w(e.uid)} yolg'iz ketmadi — {w(e.target)} ham u bilan birga halok bo'ldi!")
        elif k == "heartbreak":
            pub.append(f"💔 {w(e.target)} juftidan — <b>{n(e.uid)}</b>dan ayrilib, u bilan birga o'yinni tark etdi...")
        elif k == "linked":
            pub.append(f"💔 {w(e.target)} jigaridan ayrilib, qayg'udan jon berdi...")
        elif k == "sacrificed":
            pub.append(f"🔥 {w(e.uid)} o'zini olovga tashladi va o'z g'alabasiga erishdi!")
        elif k == "afk":
            pub.append(f"😴 {w(e.target)} bir necha tun harakat qilmadi va o'yindan chiqarildi.")
        elif k == "left":
            pub.append(f"🚪 {w(e.target)} shaharni tashlab qochdi...")
        elif k == "hanged":
            score = (f"📊 <b>Tasdiqlash natijalari:</b>\n{e.data['yes']} 👍 | {e.data['no']} 👎\n\n"
                     if "yes" in e.data else "")
            pub.append(score + f"🪢 <b>{pm(g, e.target)}</b> kunduzgi yig'ilish qarori bilan osildi.\n"
                               f"U {shown_role(g, e.target, e.data['role'], e.data.get('masked'))} edi.")
        elif k == "vote_saved":
            pub.append(f"⚖️ Arqon tortilay deganda <b>{pm(g, e.target)}</b> {ITEMS['votesave']}ni ko'rsatdi "
                       "va dordan omon qoldi!")
        elif k == "spared":
            pub.append(f"📊 <b>Tasdiqlash natijalari:</b>\n{e.data['yes']} 👍 | {e.data['no']} 👎\n\n"
                       f"Aholi <b>{pm(g, e.target)}</b>ni osishga rozi bo'lmadi — bu safar u omon qoldi.")
        elif k == "no_hang":
            pub.append(choice(["⚖️ <b>Ovoz berish yakunlandi</b>\nAholi bir qarorga kela olmadi — bugun hech kim osilmadi.",
                               "⚖️ <b>Ovoz berish yakunlandi</b>\nFikrlar ikkiga bo'lindi — dor bugun bo'sh qoldi."]))
        elif k == "guard_saved":
            score = (f"📊 <b>Tasdiqlash natijalari:</b>\n{e.data['yes']} 👍 | {e.data['no']} 👎\n\n"
                     if "yes" in e.data else "")  # tasdiqdan keyin - osilgandagidek natija bilan
            hero = f"<b>{pm(g, e.target)}</b>"
            by = {kind for _, kind in e.data["by"]}  # kim qutqargani aniq aytiladi (egasining talabi 2026-12-18)
            pub.append(score + (
                f"🪢 Arqon tortilay deganda {role('qorovul')} va {role('advokat')} birga yetib kelib, {hero}ni dordan qutqarib qoldi!"
                if len(by) == 2 else
                f"👨‍💼 Arqon tortilay deganda {role('advokat')} yetib keldi va {hero}ni dordan qutqarib qoldi!"
                if "defend" in by else
                f"👨‍🦳 Arqon tortilay deganda {role('qorovul')} yetib keldi va {hero}ni dordan qutqarib qoldi!"))
            priv += [(u, f"👨‍💼 Mijozingiz <b>{n(e.target)}</b>ni oqlab, dordan qutqardingiz!" if kind == "defend" else
                      f"👨‍🦳 Siz himoyalagan <b>{n(e.target)}</b>ni dordan qutqardingiz!")
                     for u, kind in e.data["by"]]  # himoyachining o'ziga ham
        elif k == "tulki":
            pub.append(f"{w(e.uid)} ayyorlik qildi: unga birinchi ovoz bergan {w(e.target)} ham u bilan ketdi!")
        elif k == "suitsid_won":
            pub.append(f"{role('suitsid')} aynan shuni istagan edi — <b>{pm(g, e.target)}</b> g'olib bo'ldi!")
        elif k == "blocked":
            priv.append((e.uid, "💤 Kimdir sizga uyqu dori berdi: bu tun hech narsa qila olmadingiz, "
                                "ertaga <b>guruhga yoza olmaysiz va ovoz bera olmaysiz</b>."))
        elif k == "stolen":
            priv.append((e.target, "🤹 Kimdir sizning tungi rejangizni o'g'irlab ketdi!"))
            priv.append((e.uid, f"🤹 Ajoyib fokus! {n(e.target)}ning harakatini o'zlashtirdingiz."))
        elif k == "steal_empty":
            priv.append((e.uid, f"🤹 {n(e.target)}da bu tun o'g'irlaydigan harakat yo'q edi."))
        elif k == "checked":
            text = f"🔍 Tekshiruv natijasi: {n(e.target)} — {role(e.data['result'])}"
            if [e.uid, e.target] not in g.hunt:  # Ovchiga - "💀 O'ldirish" tugmali alohida xabar (runner, hunt_pm)
                priv.append((e.uid, text))
            priv.append((e.target, CHECKED_YOU))  # kim tekshirgani aytilmaydi
            if g.get(e.uid).role == "komissar":  # sherigi (Serjant yoki shu tun Komissar bo'lgan Serjant) ham biladi
                priv += [(m.uid, f"🕵️‍♂️ Komissardan xabar: {text}") for m in g.teammates(e.uid) if m.alive]
        elif k == "interview":
            vis = ", ".join(n(v) for v in e.data["visitors"]) or "hech kim"
            priv.append((e.uid, f"🎤 Intervyu tayyor! Bu tun {n(e.target)}ning oldiga kelganlar: {vis}"))
        elif k == "witness":
            priv.append((e.uid, f"👀 Siz {n(e.target)}ning uyi oldida qotillikni o'z ko'zingiz bilan ko'rdingiz!\n"
                                "Hujum qilgan(lar): " + ", ".join(  # ism va roli (eski saqlangan o'yinlarda "roles" yo'q)
                                    f"<b>{n(x)}</b> — {role(r)}" if r else f"<b>{n(x)}</b>"
                                    for x, r in zip(e.data["killers"], e.data.get("roles") or [None] * len(e.data["killers"])))))
        elif k == "dug":
            d, gems = e.data["dollars"], e.data["diamonds"]
            extra = f" va <b>{gems} 💎</b> olmos" if gems else ""
            head = ("💎 <b>Olmos koni!</b> " if gems >= 2 else "") + ("💰 <b>Oltin tomir!</b> " if d > 500 else "")
            priv.append((e.uid, f"{head}👷‍♂️ <b>Tabriklaymiz!</b>\nTunneldan <b>{d} 💵</b> dollar{extra} topdingiz!"))
            pub.append(f"{role('konchi')} bugun tunda <b>{d} 💵</b> dollar{extra} topdi!")
        elif k == "collapsed":  # Konchi qazishda halok bo'ldi
            pub.append(f"🪦 Bugun tunda {shown_role(g, e.target, e.data['role'])} — <b>{n(e.target)}</b>ning jasadi "
                       f"{e.data['tunnel']}-tunneldan topildi.")
        elif k == "dig_saved":
            pub.append(f"{role('konchi')} {ITEMS['ironshield'].split(' ', 1)[1].lower()}dan foydalandi va kondan "
                       "omon chiqdi!")
        elif k == "item_used" and e.data["item"] == "mask":
            priv.append((e.uid, f"{ITEMS['mask']} ishladi: osilganingizda rolingiz guruhga ochilmadi."))
        elif k == "item_used" and e.data.get("pierced"):  # miltiq o'qida sarflangan qalqon - "pierced" xabari bor
            pass
        elif k == "pierced":
            priv.append((e.target, pierced(e.data["by"])))
        elif k == "item_used" and e.data["item"] == "rifle":
            priv.append((e.uid, f"{ITEMS['rifle']}dan o'q uzdingiz: nishoningizni hech qanday himoya to'xtata olmaydi."))
        elif k == "item_used":
            used = ITEM_USED.get(e.data["item"]) or ITEM_ABOUT[e.data["item"]]
            priv.append((e.uid, f"{ITEMS[e.data['item']]} sizni qutqardi: {used}."))
        elif k == "robbed":
            what = {"dollars": f"💵 {e.data.get('amount', 0)} dollar", "vote": "🗳 ertangi ovoz huquqi",
                    "item": ITEMS.get(e.data.get("item"), "")}[e.data["what"]]
            priv.append((e.target, f"🦹‍♂️ Ertalab cho'ntagingiz yengil tuyuldi... Qaroqchi o'g'irladi: {what}"))
            priv.append((e.uid, f"🦹‍♂️ Muvaffaqiyatli o'lja! {n(e.target)}dan: {what}"))
        elif k == "transformed":
            new = e.data["role"]
            done = "serjantga aylandi" if new == "serjant" else "mafiyaga qo'shildi"
            pub.append(f"{ROLES['voris'].name.split(' ')[0]}➡️{ROLES[new].name.split(' ')[0]} {bold('Voris')} {done}")
            priv.append((e.uid, f"🧬 O'lim yoqasida taqdiringiz o'zgardi!\n\n" + role_card(g, e.uid)))
            if m := mates_card(g, e.uid):
                priv.append((e.uid, m))
            for m in g.teammates(e.uid):
                if m.alive:
                    priv.append((m.uid, f"👥 {n(e.uid)} sizning safingizga qo'shildi!"))
        elif k == "promoted":
            priv.append((e.uid, "⭐️ Yuksalish!\n\n" + role_card(g, e.uid)))
            if m := mates_card(g, e.uid):
                priv.append((e.uid, m))
            for m in g.teammates(e.uid):  # jamoa yangi Don/Komissarni bilsin
                if m.alive:
                    priv.append((m.uid, f"⭐️ {n(e.uid)} endi {role(e.data['role'])}!"))
        elif k == "hunted":  # Ovchi kunduzi o'ldirdi (Game.hunter_kill)
            victim = f"{shown_role(g, e.target, e.data['role'])} — <b>{n(e.target)}</b>"
            pub.append(f"🏹 Bugun noxush hodisa yuz berdi: aholidan {victim}ning murdasi topildi.\n"
                       f"Aytishlaricha, bu {role('ovchi')}ning ishi.")
            if fine := e.data["fine"]:
                pub.append(f"💸 {role('ovchi')} tinch fuqaroni o'ldirgani uchun <b>{fine} 💵</b> jarima to'ladi.")
                priv.append((e.uid, f"💸 Siz tinch fuqaroni o'ldirdingiz: <b>{fine} 💵</b> jarima — pul "
                                    f"<b>{n(e.target)}</b>ga o'tdi."))
                priv.append((e.target, f"💵 Ovchi jarimasi: <b>{fine} 💵</b> hisobingizga tushdi."))
            else:
                priv.append((e.uid, f"🎯 Siz <b>{n(e.target)}</b>ni o'ldirdingiz."))
    priv += [(uid, IMMUNE_YOU) for uid in sorted(immune)]
    return pub, priv


VENDETTA_PM = ("💣 <b>Sizni o'ldirishdi, lekin qasos sizning qo'lingizda!</b>\n\n"
               "Qotilingizni o'zingiz bilan olib ketasizmi yoki kechirasizmi? Osish boshlanguncha tanlang — "
               "tanlamasangiz, bittasi baribir siz bilan ketadi.")
VENDETTA_FORGIVE_BTN = "🕊 Kechirish"
VENDETTA_FORGAVE = "🕊 Siz qotilingizni kechirdingiz."
VENDETTA_LATE = "⌛️ Kech qoldingiz: osish boshlandi."
VENDETTA_NO = "❌ Bu tanlov endi mumkin emas"
HUNT_BTN = "💀 O'ldirish"
HUNT_LATE = "⌛️ Kech qoldingiz: osish boshlandi, endi o'ldira olmaysiz."
HUNT_NO = "❌ Endi o'ldira olmaysiz"


def hunt_pm(g: Game, target: int, shown: str) -> str:
    """Ovchiga tongda: tanlagan odamining roli (tekshiruvdagidek ko'rinadi) va tanlov - o'ldirish yoki rahm."""
    from .engine.game import HUNT_FINE
    return (f"🏹 <b>{pm(g, target)}</b> — {role(shown)}\n\n"
            f"Osish boshlanguncha uni o'ldirishingiz mumkin.\n"
            f"⚠️ Tinchni o'ldirsangiz — <b>{HUNT_FINE[0]}–{HUNT_FINE[1]} 💵</b> jarima.")


def day_start(g: Game, secs: int) -> str:
    """Kunduzgi GIF'dan keyingi xabar: tiriklar, tarkib, muhokama vaqti."""
    return (f"☀️ <b>{g.day}-kun</b>\n\n{alive_list(g)}\n\n{alive_composition(g)}\n\n"
            f"🗣 Muhokama uchun <b>{dur(secs)}</b>")


def vote_prompt(g: Game, secs: int) -> str:
    return f"⚖️ <b>Aybdorni aniqlash vaqti keldi!</b>\n⏳ Vaqt: <b>{dur(secs)}</b>"


SKIP_BTN = "🤐 Hech kimga ovoz bermayman"


def confirm_prompt(g: Game, secs: int) -> str:
    return (f"🪢 Rostdan ham <b>{pm(g, g.candidate)}</b> ni osishni xohlaysizmi?\n\n"
            f"⏳ Tasdiqlash uchun vaqt: <b>{dur(secs)}</b>")


def confirm_pm(g: Game) -> str:
    return f"🪢 <b>{pm(g, g.candidate)}</b> ni osamizmi?\nTanlang:"


def confirm_result(g: Game) -> str:
    yes, no = g.confirm_tally()
    return f"🪢 Rostdan ham <b>{pm(g, g.candidate)}</b> ni osishni xohlaysizmi?\n\n<b>{yes} 👍 | {no} 👎</b> — vaqt tugadi"


def partner_msg(name: str, text: str) -> str:
    return f"💞 <b>{name}</b> (juftingiz): {text}"


PARTNER_SENT = "💞 Juftingizga yuborildi."
NO_PARTNER = "💔 Sizda tirik juft yo'q."



def ghost(name: str, text: str) -> str:
    return f"👻 <b>{name}</b> (narigi dunyodan): {text}"


def players(g: Game) -> str:
    dead = "\n".join(f"💀 {side_mark(g, p.uid)}{who(g, p.uid)}" for p in g.players if not p.alive)
    return (f"{alive_list(g)}\n\n{alive_composition(g)}"
            + (f"\n\n☠️ <b>Halok bo'lganlar:</b>\n{dead}" if dead else ""))


def transfer_done(sender: str, sender_id: int, target: str, target_id: int, amount: int,
                  currency: str = "dollars") -> str:
    return f"💸 {mention(sender_id, sender)} → {mention(target_id, target)}: <b>{amount} {CUR[currency]}</b>"


GIVEAWAY_SHOW = 60  # ro'yxatda ko'rsatiladigan olganlar (xabar 4096 belgidan oshmasin)


def giveaway(sender: str, sender_id: int, per: int, parts: int, takers: list[tuple[int, str]] = (),
             currency: str = "dollars") -> str:
    """takers: [(uid, ism)] olish tartibida."""
    c = CUR[currency]
    text = f"{mention(sender_id, sender)} <b>{per * parts}</b> {c} ulashmoqda!"
    if takers:
        lines = [f"{i}. {mention(uid, name)} - {per}{c}" for i, (uid, name) in enumerate(takers[:GIVEAWAY_SHOW], 1)]
        if len(takers) > GIVEAWAY_SHOW:
            lines.append(f"... va yana {len(takers) - GIVEAWAY_SHOW} kishi")
        text += "\n\n<b>Sovg'a olganlar:</b>\n\n" + "\n".join(lines)
    return text


GIVEAWAY_BTN = "💰 Olish"
GIVEAWAY_GOT = "🎉 +{} {} oldingiz!"
GIVEAWAY_NO = "😔 Bu tarqatma tugagan"
GIVEAWAY_TAKEN = "✅ Siz bu tarqatmadan allaqachon olgansiz"
GIVEAWAY_MEMBERS = "👥 Tarqatmadan faqat shu guruh a'zolari oladi. Avval guruhga qo'shiling."
LATE_VOTE = "⌛️ Kechikdingiz: ovoz berish vaqti tugagan"
LATE_NIGHT = "⌛️ Kechikdingiz: tun tugagan, harakat qabul qilinmadi"
GIVEAWAY_EARLY = "🤖 Juda tez bosdingiz - bu avtomatik bosishga o'xshaydi. Bu tarqatmadan ololmaysiz."


def giveaway_games(n: int) -> str:
    """Tarqatmadan olish sharti yetmadi; n - sanalgan o'yinlari (db.week_games)."""
    return f"❌ 1 hafta davomida guruhda o'ynagan o'yinlaringiz {config.CLAIM_GAMES} ta bo'lishi kerak\nSizda: {n} ta"


# ---------- para ----------
COUPLE_HOW = "❌ Reply qilib yoki /couple @username yozing."
COUPLE_LOCKED = "💍 Siz parani uzolmaysiz! Bu juftlik abadiy 😏"
BACKUP_FAIL = ("⚠️ <b>Baza zaxirasi olinmadi</b>\n\nBot har 10 daqiqada qayta urinadi. "
               "Ertagacha ham kelmasa, loglarni tekshirish kerak.")
BACKUP_WAIT = "🗄 Zaxira tayyorlanmoqda..."


def backup(t, count: dict[str, int], size: int) -> str:
    n = lambda k: f"{count.get(k, 0):,}".replace(",", " ")
    return (f"🗄 <b>Baza zaxirasi</b> · {t:%d.%m.%Y %H:%M}\n\n"
            f"Foydalanuvchilar: {n('users')}\nGuruhlar: {n('groups')}\nO'yinlar: {n('games')}\n"
            f"Hajmi: {size / 1024 / 1024:.1f} MB\n\n"
            "Bu fayldan butun bazani tiklab bo'ladi. Ichida hamma foydalanuvchi ma'lumoti bor, hech kimga yubormang.")


NUDGE = "🎮 Anchadan beri o'yin bo'lmadi!\n\nYangi o'yinni boshlash uchun /game bosing"
AS_CHANNEL = "❌ Guruhda kanal nomidan yozib bo'lmaydi — o'z profilingizdan yozing."
COUPLE_NOT_FOUND = "❌ Bu foydalanuvchi topilmadi. U avval botga /start yozgan bo'lishi kerak yoki reply qiling."
COUPLE_SELF = "❌ O'zingizga para bo'lolmaysiz 🙂"
COUPLE_YOU_TAKEN = "❌ Sizda allaqachon para bor. Avval /uncouple qiling."
COUPLE_THEY_TAKEN = "❌ Bu foydalanuvchining allaqachon parasi bor."
COUPLE_NOT_YOU = "❌ Bu so'rov siz uchun emas"
def pair_offer(uid: int, name: str) -> str:
    """Paralar o'yinidan keyin: bot tasodifan juft qilgan ikkalasiga (ikkalasi rozi bo'lsa - haqiqiy para)."""
    head = bold("O'yin tugadi!")
    return f"💞 {head} Bu o'yinda {mention(uid, name)} bilan juft bo'ldingiz.\nU bilan haqiqiy para bo'lasizmi?"


PAIR_YES_BTN, PAIR_NO_BTN = "✅ Ha", "❌ Yo'q"
PAIR_OFFER_WAIT = "✅ Javobingiz qabul qilindi. Juftingiz ham rozi bo'lsa - para bo'lasiz."
PAIR_OFFER_NO = "❌ Taklif rad etildi."
PAIR_OFFER_GONE = "⌛ Bu taklif endi amal qilmaydi."
GENDER_ASK = "💞 Jinsingizni tanlang - bot juftingizni shunga qarab tanlaydi:"
GENDER_BTN = {"m": "♂️ O'g'il bola", "f": "♀️ Qiz bola"}  # jins belgilari (egasining talabi)
GENDER_SAVED = "✅ Saqlandi"
COUPLE_FAILED = "❌ Bo'lmadi: kimdir allaqachon para bo'lib ulgurdi."
COUPLE_NONE = "💔 Sizda para yo'q. /couple bilan taklif qiling."


def couple_request(a: int, a_name: str, b: int, b_name: str) -> str:
    return (f"💌 {mention(b, b_name)}, diqqat qiling!\n"
            f"{mention(a, a_name)} sizga para bo'lish so'rovini yubormoqda")


def couple_rejected(b: int, b_name: str) -> str:
    return f"❌ {mention(b, b_name)} taklifni rad etdi."


def couple_made(a: int, a_name: str, b: int, b_name: str) -> str:
    return f"❤️ {mention(a, a_name)} va {mention(b, b_name)} endi para!"


def couple_broken(a: int, a_name: str, b: int, b_name: str) -> str:
    return f"💔 {mention(a, a_name)} va {mention(b, b_name)} parasi bekor qilindi."


def couple_show(a: int, a_name: str, b: int, b_name: str) -> str:
    return f"❤️ {mention(a, a_name)} ❤️ {mention(b, b_name)}"


NO_GAME ="🎮 Hozir o'yinda emassiz. Guruhda /game bilan boshlang!"


WINNER_STORY = {
    TOWN: "Shahar ozod! Oxirgi mafiyachi ham qo'lga olindi. Ko'chalarda bayram! 🎊",
    MAFIA: "Shahar endi Mafiya qo'lida. Don sigarasini tutatib, jilmaydi... 🚬",
    "qotil": "Shahar huvullab qoldi. Faqat Qotil qon izlarini artib, yo'lida davom etdi... 🔪",
    "vampir": "Tun abadiy bo'ldi. Vampir taxtga o'tirdi... 🦇",
    "gazabkor": "G'azab shaharni yutib yubordi. Kul ustida faqat G'azabkor qoldi... 🔥",
    DRAW: "Hech kim g'olib bo'lmadi. Shahar xarobaga aylandi... 🌫",
    "couple": "Shaharda faqat ikki yurak qoldi. Ular qo'l ushlashib, tongni birga kutib olishdi... 💞",
    "oq": "Qora jamoadan hech kim qolmadi. Oqlar g'alabani birga nishonlamoqda! ⚪",
    "qora": "Oq jamoadan hech kim qolmadi. Qoralar shaharni egalladi! ⚫",
}


def game_over(g: Game, minutes: int | None = None) -> str:
    # yashirin hissa balli bo'yicha (ko'rsatilmaydi); teng bo'lsa tirik, keyin ko'p kun yashagan
    order = sorted(g.players, key=lambda p: (-p.score, not p.alive, -p.days))
    won = [p for p in order if p.won]
    rest = [p for p in order if not p.won]
    lines = ["🏁 <b>O'yin tugadi!</b>"]
    if g.winner in WINNER:  # qaysi tomon yutgani
        lines += [f"<b>{WINNER[g.winner]}</b>", f"<i>{WINNER_STORY[g.winner]}</i>"]
    lines += ["", "🏆 <b>G'oliblar:</b>"]
    lines += [f"    {i}. {side_mark(g, p.uid)}{pm(g, p.uid)} — {role(p.role)}" for i, p in enumerate(won, 1)] or ["    —"]
    if rest:
        lines += ["", "<b>Qolgan o'yinchilar:</b>"]
        lines += [f"    {i}. {side_mark(g, p.uid)}{pm(g, p.uid)} — {role(p.role)}"
                  for i, p in enumerate(rest, len(won) + 1)]
    if minutes is not None:
        lines += ["", f"⏱ O'yin <b>{minutes}</b> daqiqa davom etdi"]
    return "\n".join(lines)


def result_pm(won: bool, reward: int, u=None, inv=()) -> str:
    head = (f"🎉 <b>Siz g'alaba qozondingiz!</b> +<b>{reward} 💵</b>" if won
            else "😔 <b>Bu safar yutqazdingiz.</b>" + (f" +<b>{reward} 💵</b>" if reward else ""))
    return head + ("\n\n" + profile_card(u, inv) if u else "")


NEXT_OK = "🔔 Bu guruhda keyingi o'yin boshlanganda sizga xabar beraman."


def join_greet(uid: int, name: str) -> str:
    """Guruhga yangi kelgan odamga shaxsiy salom (rasm izohi)."""
    return f"𝘼𝙨𝙨𝙖𝙡𝙤𝙢𝙪 𝙖𝙡𝙖𝙮𝙠𝙪𝙢 𝙝𝙪𝙧𝙢𝙖𝙩𝙡𝙞 {mention(uid, name)} 𝙗𝙞𝙯𝙣𝙞𝙣𝙜 𝙧𝙖𝙨𝙢𝙞𝙮 𝙜𝙪𝙧𝙪𝙝𝙞𝙢𝙞𝙯𝙜𝙖 𝙭𝙪𝙨𝙝 𝙠𝙚𝙡𝙞𝙗𝙨𝙞𝙯!"


def next_game(title: str) -> str:
    return f"🎮 <b>{escape(title)}</b> guruhida yangi o'yin boshlandi! Qo'shilish uchun tugmani bosing 👇"


# ---------- PM: profil, do'kon ----------
def welcome() -> str:
    return ("👋 <b>Mafiya olamiga xush kelibsiz!</b>\n"
            "Men — 🤵 <b>Admiral Mafia</b> o'yinining rasmiy botiman.\n\n"
            "Botni guruhga qo'shing va o'ynang! 🎯")


def start_pm() -> str:
    return ("🎮 <b>ADMIRAL MAFIA</b> ga xush kelibsiz!\n\n"
            "<b>Qanday boshlash kerak:</b>\n"
            "1️⃣ Meni guruhingizga qo'shing\n"
            "2️⃣ Admin qiling (xabarlarni o'chirish huquqi bilan)\n"
            "3️⃣ Guruhda /game yozing\n\n"
            "<b>Buyruqlar:</b>\n"
            "👤 /profile — profil va buyumlar\n"
            "🛒 /shop — do'kon\n"
            "🏆 /top — reyting\n"
            "🎭 /rules — rollar")


# ---------- PRO ----------
def pay_support() -> str:
    admins = ", ".join(mention(a, "admin") for a in sorted(config.ADMIN_IDS)) or "bot adminiga"
    return ("💳 <b>To'lov bo'yicha yordam</b>\n\n"
            "Pro to'lovi bilan muammo bo'lsa (pul yechildi, lekin Pro yoqilmadi va hokazo), "
            f"to'lov chekining skrinshoti bilan yozing: {admins}.\n"
            "Hal qilinmasa, ⭐ Stars to'liq qaytariladi.")


PAY_REFUNDED = ("⚠️ Texnik xato tufayli xarid amalga oshmadi — <b>⭐ Stars to'liq qaytarildi</b>.\n"
                "Birozdan keyin qaytadan urinib ko'ring.")
PAY_FAILED = "⚠️ To'lovda texnik xato bo'ldi. /paysupport orqali adminga yozing — muammo hal qilinadi."

PRO_BTN = "Pro akkaunt"  # tugmada Pro belgisi ikonka bo'lib turadi
PRO_NO_DIAMONDS = "😔 Olmos yetarli emas. Olmos Konchi qazishidan chiqadi — yoki ⭐ Stars bilan oling."
GHOST_MEDIA_PRO = "🔒 Narigi dunyoga stiker, GIF va ovozli xabar yuborish faqat Pro uchun. Batafsil: /pro"
NICK_ONLY_PRO = "🏷 Laqab faqat 3-daraja Pro foydalanuvchilar uchun. Batafsil: /pro"
NICK_LOCKED = "🔒 Sizning ismingiz qulflangan — uni o'zgartirib bo'lmaydi 😏"
NICK_CLEARED = "✅ Laqab o'chirildi."
NICK_HOW = "🏷 Laqab qo'yish: <code>/nickname Laqabingiz</code>\nO'chirish: <code>/nickname</code>"
PRO_EXPIRING = "⏳ Pro muddatingiz <b>24 soat ichida</b> tugaydi. Uzaytirish: /pro"
TIER_ICON = {1: "⭐", 2: "🌟", 3: "💫"}
TITLE_BTN = "👑 Vip toifa"
TITLE_ADD_BTN = "➕ Guruhga qo'shish"
TITLE_CHECK_BTN = "✅ Tekshirish"
TITLE_HAVE = "👑 Sizda Vip toifasi bor — cheksiz Pro 3."


def _pro_date(t) -> str:
    return f"{t + PRO_TZ:%d.%m.%Y}"


BOT_RIGHTS = {"can_delete_messages": "Xabarlarni o'chirish", "can_restrict_members": "O'yinchilarni bloklash",
              "can_pin_messages": "Xabarlarni pin qilish"}
READY_BTN = "Tayyor ✅"
READY_NOT_YET = "Hali hamma huquqlar berilmagan. Botni admin qilib, belgilangan huquqlarni yoqing."


def bot_added(rights: dict[str, bool], hello: bool = False) -> str:
    """Kerakli admin huquqlari: berilgani ✅ (yashil), berilmagani ☑️ (kulrang); hammasi bo'lsa - "tayyor".
    hello - bot guruhga endi qo'shildi."""
    lines = "\n".join(f"{'✅' if rights.get(k) else '☑️'} {v}" for k, v in BOT_RIGHTS.items())
    end = ("🎉 Hammasi tayyor! O'yinni boshlash uchun: /game" if all(rights.get(k) for k in BOT_RIGHTS)
           else "O'yin o'ynash uchun menga <b>admin huquqlarini</b> bering, so'ng «Tayyor ✅» ni bosing.")
    head = "👋 Salom! Men <b>Admiral Mafia</b> o'yinining rasmiy botiman." if hello else "<b>Admiral Mafia: admin huquqlari</b>"
    return f"{head}\n\n{lines}\n\n{end}"


BOT_BACK_BTN = "➕ Guruhga qaytarish"


def bot_removed(title: str) -> str:
    """Botni guruhdan chiqargan odamga shaxsiy xabar (ballar va sozlamalar bazada qoladi)."""
    return (f"🚪 <b>Meni guruhdan chiqardingiz</b>\n\n👥 Guruh: <b>{escape(pro.short(title))}</b>\n\n"
            "Balki biror narsa yoqmagandir yoki o'yinda xato chiqqandir? Yozib yuboring, tuzatib beramiz.\n\n"
            f"💬 Yordam: @{config.CARD_ADMIN}\n\n"
            "Guruhning ballari va sozlamalari saqlanib turadi: qaytarsangiz, hammasi joyida bo'ladi.")


MEPRO_BTN = "Pro olish"


def mepro(uid: int, name: str, games: int, wins: int, diamonds: int) -> str:
    """/mepro: Pro kartochkasi (toifa, daraja, o'yinlar, olmos); Pro bo'lmasa - "Pro emas" + /pro."""
    who, end, title = mention(uid, name), pro.until(uid), pro.title(uid)
    # yozuvlar JOINED kabi matematik qalin (bold); raqamlar oddiy
    if not end and not pro.is_owner(uid):
        return f"❌ {who} — {bold('Pro emas!')}\n\n{bold('Pro olish uchun:')} /pro"
    if pro.is_owner(uid):
        kind = f"{pro.owner_badge()} {pro.CREATOR_TAG}"
    elif title:
        kind = f"{pro.badge()} {pro.VIP_TAG} {bold('(guruh egasi)')}"
    else:
        kind = pro.badge() + " " + bold("Pro a'zo")
    rows = [who, f"{bold('Toifa:')} {kind}"]
    if end:
        t = pro.tier(uid)
        rows.append(f"{bold('Daraja:')} {TIER_ICON[t]} {bold('Pro')} {t}")
    rate = round(100 * wins / games) if games else 0
    stats = f"🎮 {games} " + bold("o'yin") + f" | {rate}% " + bold("g'alaba") + f"\n💎 {diamonds} " + bold("olmos")
    return "\n".join(rows) + "\n\n" + stats


def _pro_have(uid: int) -> str:
    end, t = pro.until(uid), pro.title(uid)
    if not end:
        return ""
    if t:
        return f"\n\n{pro.badge()} Sizda <b>Vip</b> toifasi bor: cheksiz <b>Pro 3</b>."
    return f"\n\n{pro.badge()} Sizda <b>Pro {pro.tier(uid)}</b> bor: <b>{_pro_date(end)}</b> gacha."


def pro_info(uid: int) -> str:
    return f"{pro.badge()} <b>Pro AKKAUNT</b>\n\n<b>Pro</b> olish uchun darajani tanlang{_pro_have(uid)}"


def pro_tier(uid: int, tier: int, name: str) -> str:
    """Bitta daraja: ro'yxatda qanday ko'rinadi va nimalar beradi."""
    look = pro_look(escape(pro.short(pro.fancy(name))), tier)
    win = pro.WIN[tier]
    rows = ["☀️ O'lgan bo'lsangiz ham kunduzi guruhda yozish",
            "🚪 /leave — o'yindan chiqish"]
    if tier >= 3:
        rows.append("🏷 /nickname — laqab")
    rows.append(f"🛒 Do'kon chegirmasi {pro.DISCOUNT[tier]}%")
    if win > 100:
        rows.append(f"💵 G'alaba puli x{win / 100:g} ({config.REWARD_WIN} o'rniga {config.REWARD_WIN * win // 100} 💵)")
    switch = ("\n\n<i>Boshqa darajaga o'tsangiz, qolgan kunlar qayta hisoblanadi.</i>"
              if pro.until(uid) and not pro.title(uid) else "")
    return (f"{TIER_ICON[tier]} <b>Pro {tier}</b>\n\n👁 Ro'yxatda ko'rinishi:\n{look}\n\n"
            + "\n".join(f"✅ {r}" for r in rows) + _pro_have(uid) + switch + card_note(tier))


def pro_done(end, tier: int = 3) -> str:
    nick = "\n\n🏷 Laqab qo'yish: /nickname" if tier >= 3 else ""
    return f"🎉 {pro.badge()} <b>Pro {tier} faollashdi!</b>\nMuddat: <b>{_pro_date(end)}</b> gacha.{nick}"


def title_info() -> str:
    look = f"{pro.badge()} {pro.VIP_TAG} {escape(pro.short(pro.fancy('Ism')))} {pro.vip_tail()}"
    return ("👑 <b>Vip toifa — guruh egalari uchun</b>\n\n"
            "Admiral Mafia o'ynaladigan katta guruhingiz bormi? Unda Pro'ni <b>tekin</b> oling!\n\n"
            "📋 <b>Talablar:</b>\n"
            f"👥 {config.TITLE_MEMBERS} va undan ko'p a'zo\n"
            f"🎮 Kamida {config.TITLE_GAMES} ta o'yin o'ynalgan, oxirgisi {config.TITLE_DAYS} kun ichida\n"
            "👑 Guruhni aynan siz ochgan bo'lishingiz (egasi), bot esa guruhda turishi kerak\n\n"
            "🎁 <b>Mukofot:</b> muddatsiz <b>Pro 3</b> va ismingiz oldida <b>Vip</b> belgisi:\n"
            f"{look}\n\n"
            f"Bot guruhingizda bo'lmasa, avval «{TITLE_ADD_BTN}» orqali qo'shing, so'ng «{TITLE_CHECK_BTN}» ni bosing.")


def title_done(title: str) -> str:
    return (f"🎉 {pro.badge()} <b>Vip</b> toifasi berildi! ({escape(title)})\nEndi sizda cheksiz <b>Pro 3</b> bor.\n\n"
            "🏷 Laqab qo'yish: /nickname")


def title_none() -> str:
    return ("😔 Shartlarga mos guruh topilmadi.\nBot o'sha guruhda bo'lishi, siz guruh egasi bo'lishingiz, "
            f"guruhda kamida {config.TITLE_MEMBERS}+ a'zo va {config.TITLE_GAMES} ta o'yin, oxirgisi "
            f"{config.TITLE_DAYS} kun ichida bo'lishi kerak.")


def nick_set(nick: str) -> str:
    return f"✅ Laqabingiz: <b>{escape(nick)}</b>"


INVITE_BTN = "🤝 Do'stni taklif qilish"
BACK_BTN = "⬅️ Orqaga"
INVITE_TEXT = "🎭 Shahar uxlaydi, mafiya uyg'onadi. Admiral Mafia'da men bilan o'yna 👇"
INVITE_PLAY, INVITE_ADD = "🎮 O'yinga kirish", "➕ Guruhga qo'shish"
INVITE_TITLE, INVITE_ABOUT = "🎭 O'yinga chaqirish", "Bosing - rasmli taklif yuboriladi"


def invite_card(uid: int, name: str) -> str:
    """Do'stga boradigan taklif (rasm izohi). Inline xabar PremiumEmoji dan o'tmaydi - USER belgisi shu yerda olinadi."""
    return (f"🎭 <b>{bold('Admiral Mafia')}</b>\n\n"
            f"<b>{escape(pro.name(uid, name))}</b> sizni o'yinga chaqiryapti!\n\n"
            "🌙 Shahar uxlaydi, mafiya uyg'onadi.\n"
            "☀️ Tong otadi, bir kishi yo'q. Aybdor esa orangizda.\n\n"
            "<blockquote>Kimdir yolg'on gapiryapti. Uni fosh qilasizmi yoki hammani o'zingiz aldaysizmi?</blockquote>\n"
            f"<b>{len(ROLES)} xil rol, bepul, Telegramning o'zida.</b>\n"
            "Rolingiz sizni kutyapti 👇").replace(USER_MARK, "")


def profile(u, inv) -> str:
    return profile_card(u, inv) + f"\n\n🤝 Har bir taklif qilingan do'st uchun <b>+{config.REF_BONUS} 💵</b>"


def ref_bonus(name: str) -> str:
    return (f"🎉 <b>{escape(pro.short(name))}</b> sizning taklifingiz bilan qo'shildi!\n"
            f"Taklif uchun hisobingizga <b>+{config.REF_BONUS} 💵</b> tushdi.")


def shop(dollars: int, uid: int | None = None, diamonds: int | None = None) -> str:
    """Do'kon: balans iqtibosda, buyumlar haqida - yig'ilib turadigan iqtibosda (bosilsa ochiladi; egasining talabi
    2026-12-17); narxlar tugmalarda (handlers.shop_kb)."""
    on = uid is not None and pro.is_pro(uid)
    about = lambda s: s[:1].upper() + s[1:] + "."
    codes = [i for i in config.SHOP if i not in config.SHOP_OFF] + list(config.SHOP_GEMS)
    rows = [f"<b>{ITEMS[i]}</b>\n{about(ITEM_ABOUT[i])}" for i in codes]
    rows.append(f"<b>{ROLE_SHOP_BTN}</b>\nKeyingi o'yindagi rolingizni tanlang.")
    sale = (f"\n{pro.badge()} <b>Pro chegirmasi: -{pro.DISCOUNT[pro._raw(uid)]}%</b> <i>(dollarli buyumlarga)</i>"
            if on else "")
    gems = f"\n💎 Olmos: <b>{diamonds}</b>" if diamonds is not None else ""
    return (f"🛒 <b>DO'KON</b>\n\n<blockquote>💵 Dollar: <b>{dollars}</b>{gems}</blockquote>{sale}\n"
            "Buyumlar haqida — ochish uchun bosing 👇\n"
            "<blockquote expandable><b>Nima sotib olamiz?</b>\n\n" + "\n\n".join(rows) + "</blockquote>")


ROLE_SHOP_BTN = "🃏 Rolni tanlab olish"


def roles_shop(diamonds: int) -> str:
    blocks = []
    for team in (TOWN, MAFIA, NEUTRAL):
        rows = [f"{role(c)} — <b>{p} 💎</b>" for c, p in config.ROLE_PICKS.items() if ROLES[c].team == team]
        if rows:
            blocks.append(f"<b>{team_label(team)}</b>\n" + "\n".join(rows))
    return (f"🃏 <b>Rolni tanlab olish</b>\n\n💎 Balans: <b>{diamonds}</b>\n\n" + "\n\n".join(blocks) + "\n\n"
            f"<i>{ITEM_ABOUT['r_don'].capitalize()}.</i>")


BOUGHT = "✅ Sotib olindi!"
NO_MONEY = "😔 Pul yetarli emas."


# ---------- hamyon (profil menyusi) ----------
BUY_BTN, GEM_BTN, PAY_BTN, GIFT_BTN = "💵 Xarid", "💎 Olmos", "💵 Pul yuborish", "💎 Olmos yuborish"
GROUPS_BTN, NEWS_BTN, SHOP_BTN = "🏆 Top guruhlar", "📰 Yangiliklar", "🛒 Do'kon"
SELF_BTN, OTHER_BTN = "🙋 O'zim uchun", "🎁 Birov uchun"
BUY_DOLLARS = "💵 <b>Dollar sotib olish uchun variantni tanlang:</b>"
GEM_WHO = "💎 <b>Olmos sotib olish</b>\n\nKimga sotib olmoqchisiz?"
ASK_TO = ("🎁 <b>Kimga olmos sovg'a qilasiz?</b>\n\n<b>@username</b> yoki <b>Telegram ID</b> yuboring.\n"
          "<i>U botga kamida bir marta /start bosgan bo'lishi kerak.</i>")
NO_DIAMONDS = "😔 Olmos yetarli emas."
DIAMONDS_OFF = "🚧 Bu tizim hali ishlamayapti. Tez orada ishga tushadi!"
WALLET_NO_USER = "😔 Bunday foydalanuvchi topilmadi. U botga /start bosgan bo'lishi kerak."
WALLET_FORMAT = "❌ Format: <code>@username 100</code> yoki <code>123456789 100</code>"
WALLET_SELF = "❌ O'zingizga yuborib bo'lmaydi."


CARD_BTN = "💳 Karta orqali sotib olish"
CARD_NOTE = "💳 <b>Karta orqali</b>:"


def card_note(tier: int) -> str:
    """Pro daraja ekrani oxirida: karta narxi (tugmasi: handlers.card_btn -> olmosdagi kabi to'lov kartasi)."""
    return f"\n\n{CARD_NOTE} {som(pro.card_sum(tier))} so'm · {pro.DAYS} kun"


def stars_menu(target: str | None = None) -> str:
    return "⭐ <b>STARS ORQALI TO'LOV</b>" + (f"\n\n🎁 Sovg'a: {target}" if target else "")


# ---------- olmos: karta orqali (admin tasdiqlaydi) ----------
def som(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def gem_shop(target: str | None = None) -> str:
    return ("💎 <b>OLMOS DO'KONI</b>" + (f"\n🎁 Sovg'a: {target}" if target else "")
            + "\n\nKerakli paketni tanlang:")


STARS_PAY_BTN = "⭐ Stars orqali to'lash"
COPY_CARD_BTN = "📋 Kartani nusxalash"
COPY_CARD_ABROAD_BTN = "📋 Chet el kartasini nusxalash"
CANCEL_ORDER_BTN = "❌ Bekor qilish"
CHECK_NEED_PHOTO = "📸 Iltimos, to'lov chekini <b>rasm (skrinshot)</b> qilib yuboring."
APPROVE_BTN = "✅ Tasdiqlash — pul keldi"
REJECT_WHY = {"n": "❌ Pul kelmadi", "s": "❌ Summa boshqa", "c": "❌ Chek emas"}  # admin tugmalari
REJECT_TELL = {"n": "pul kartaga kelmadi", "s": "kelgan summa buyurtmadagidan boshqa",
               "c": "yuborilgan rasm to'lov cheki emas"}  # foydalanuvchiga sabab
ORDER_CANCELLED = "❌ <b>Buyurtma bekor qilindi.</b>"
ORDER_CANCELLED_SHORT = "❌ Buyurtma bekor qilindi"
ORDER_DONE_ALREADY = "Bu buyurtma allaqachon ko'rib chiqilgan"


def card_off() -> str:
    return f"💳 Karta orqali to'lov hozircha sozlanmagan. Stars orqali to'lang yoki @{config.CARD_ADMIN} ga yozing."


def order_no(oid: int) -> str:
    return f"TOP-{oid}"


def _num(card: str) -> str:
    return " ".join(card[i:i + 4] for i in range(0, len(card), 4))


def _card_lines(c: dict) -> str:
    """Karta raqami, bank/turi va egasi (paneldan - escape), telefon (chet el kartasida)."""
    about = " · ".join(escape(x) for x in (c.get("b", ""), c.get("k", ""), c.get("o", "")) if x)
    return (f"<code>{_num(c['n'])}</code>" + (f"\n     {about}" if about else "")
            + (f"\n     📱 Bankka ulangan raqam: <code>{escape(c['t'])}</code>" if c.get("t") else ""))


def order_what(o) -> str:
    """Buyurtmada nima: olmos yoki Pro (pro_tier)."""
    t = getattr(o, "pro_tier", None)
    return f"{TIER_ICON[t]} <b>Pro {t}</b> · {pro.DAYS} kun" if t else f"💎 {o.diamonds} <b>olmos</b>"


def _gets(o) -> str:
    """Admin tasdiqlagach nima bo'ladi."""
    return "Pro yoqiladi" if getattr(o, "pro_tier", None) else "olmos hisobga tushadi"


def card_pay(o, cards: dict, target: str | None = None) -> str:
    """To'lov ekrani (vidjet chiqmasa - shu matn). cards - config.cards(); target - sovg'a oluvchi (mention)."""
    where = f"do'stingizga: {target}" if target else "hisobingizga"
    if set(cards) == {"uz"}:
        lines = f"💳 <b>Karta</b>: {_card_lines(cards['uz'])}\n"
    else:
        lines = "".join(f"{label}: {_card_lines(cards[k])}\n" for k, label in
                        (("uz", "🇺🇿 <b>O'zbekistondan</b>"), ("xorij", "🌍 <b>Chet eldan</b> (Rossiya va b.)"))
                        if k in cards)
    return ("💳 <b>To'lovni amalga oshiring</b>\n\n"
            f"📦 {order_what(o)} → {where}\n\n"
            + lines +
            f"💰 <b>To'lov summasi</b>: {som(o.amount)} so'm\n"
            f"🆔 <b>ID</b>: <code>{order_no(o.id)}</code>\n\n"
            "⚠️ <b>Muhim</b>: aynan shu summani yuboring (ko'p ham, kam ham emas).\n"
            f"📸 To'lagach, <b>chekni (skrinshot)</b> shu yerga yuboring — admin tekshirgach, {_gets(o)}.\n\n"
            f"⏱ To'lov <b>{config.CARD_ORDER_MIN}</b> daqiqa amal qiladi.")


# To'lov kartasi (vidjet) ostidagi matn: karta raqami va summa kartaning o'zida - bu yerda takrorlanmaydi
# (egasining istagi, 2026-11-11). Vidjet chiqmasa - to'liq matnli ekran (card_pay) yuboriladi.
CARD_CAPTION = "📸 To'lagach, <b>chekni (skrinshot)</b> shu chatga yuboring — admin tekshirib, olmosni hisobga tushiradi."
PRO_CARD_CAPTION = "📸 To'lagach, <b>chekni (skrinshot)</b> shu chatga yuboring — admin tekshirib, Pro'ni yoqadi."


def order_wait(o) -> str:
    return (f"⏳ <b>Chek qabul qilindi, to'lovingiz tekshirilmoqda</b> ({order_no(o.id)}).\n"
            f"{order_what(o)} · {som(o.amount)} so'm\n\n"
            f"Admin tasdiqlagach, {_gets(o)} va sizga xabar keladi.")


def order_expired() -> str:
    return (f"⌛️ <b>Buyurtma vaqti tugadi</b> ({config.CARD_ORDER_MIN} daqiqa). Yangi buyurtma bering.\n"
            f"To'lab qo'ygan bo'lsangiz, chek bilan @{config.CARD_ADMIN} ga yozing.")


def order_admin(o, payer: str, username: str | None, target: str | None, dup: int | None = None) -> str:
    """Bot egasiga chek rasmi ostida: tekshirib, tasdiqlaydi yoki sabab bilan rad etadi.
    dup - shu chek avval yuborilgan buyurtma (bitta skrinshot bilan ikki marta olmos olishga urinish)."""
    at = f" (@{escape(username)})" if username else ""
    warn = f"⚠️ <b>Diqqat: bu chek avval #{order_no(dup)} da yuborilgan!</b>\n\n" if dup else ""
    return (f"{warn}💳 <b>Karta to'lovi #{order_no(o.id)}</b>\n\n"
            f"👤 {payer}{at} · <code>{o.payer}</code>\n"
            f"{order_what(o)}" + (f" → 🎁 {target}" if target else "") + "\n"
            f"💰 Kutilgan summa: <b>{som(o.amount)} so'm</b>\n"
            "💳 Karta: " + " / ".join(("🌍 " if k == "xorij" else "") + "···· " + c["n"][-4:]
                                    for k, c in config.cards().items()) + "\n\n"
            "Bank ilovangizda <b>aynan shu summa</b> kelganini tekshiring.")


def check_not_delivered(o) -> str:
    return (f"⚠️ Chekingiz adminga yetib bormadi ({order_no(o.id)}). Iltimos, chek va shu ID bilan "
            f"@{config.CARD_ADMIN} ga yozing.")


def order_admin_done(text: str, why: str | None, admin: str) -> str:
    """why: None - tasdiqlandi, aks holda REJECT_WHY kaliti."""
    return text + (f"\n\n✅ Tasdiqlandi — {admin}" if why is None else f"\n\n{REJECT_WHY[why]} — {admin}")


def order_rejected(o, why: str) -> str:
    return (f"❌ <b>To'lov tasdiqlanmadi</b> ({order_no(o.id)}): {REJECT_TELL[why]}.\n"
            f"Xato bo'lsa, chek bilan @{config.CARD_ADMIN} ga yozing.")


def ask_send(currency: str) -> str:
    what = "💵 Pul" if currency == "dollars" else "💎 Olmos"
    return (f"{what} <b>yuborish</b>\n\nKimga va qancha? Masalan:\n"
            "<code>@username 100</code> yoki <code>123456789 100</code>")


def sent_ok(target: str, n: int, currency: str) -> str:
    return f"✅ {target} ga <b>{n} {CUR[currency]}</b> yuborildi."


def got_money(sender: str, n: int, currency: str) -> str:
    return f"🎁 {sender} sizga <b>{n} {CUR[currency]}</b> yubordi!"


def dollars_bought(diamonds: int, dollars: int) -> str:
    return f"✅ <b>{diamonds} 💎</b> → <b>{dollars} 💵</b> ga almashtirildi."


def diamonds_paid(n: int, target: str | None = None) -> str:
    return f"🎉 {target} ga <b>{n} 💎</b> sovg'a qilindi!" if target else f"🎉 Hisobingizga <b>{n} 💎</b> qo'shildi!"


PLACES = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]


def _place(i: int) -> str:
    return PLACES[i] if i < len(PLACES) else f"{i + 1}."


def _top(title: str, entries: list[str]) -> str:
    """Har o'rin 2 qator (ism · unvon, ostida └ raqamlar so'z bilan), o'rinlar orasida bo'sh qator: telefonda o'qishga oson."""
    head = f"🏆 <b>{title}</b>"
    return f"{head}\n\n" + ("\n\n".join(entries) if entries else "— hali o'yinlar yo'q —")


def top(rows, title: str, me: tuple[int, int, int] | None = None, show_me: bool = False, head: str = "") -> str:
    """me: (o'rin, g'alaba, o'yin) - so'ragan odamning o'rni (show_me: botdagi reytingda, guruhda emas)."""
    entries = []
    for i, (uid, name, w, gm) in enumerate(rows):
        w, gm = w or 0, gm or 0
        rate = round(100 * w / gm) if gm else 0
        entries.append(f"{_place(i)} {mention(uid, name or '?')} · {rank(w)}\n"
                       f"└ <b>{w}</b> g'alaba · {gm} o'yin · {rate}%")
    text = _top(title, entries)
    if head:
        text = text.replace("\n\n", f"\n{head}\n\n", 1)
    if me:
        text += f"\n\n📍 Siz: <b>{me[0]}</b>-o'rin · {me[1]} g'alaba · {me[2]} o'yin"
    elif show_me:
        text += "\n\n📍 Siz hali reytingda yo'qsiz"
    return text


MONTHS = ["Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"]
TOP_MONTH_BTN, TOP_ALL_BTN = "📅 Oylik", "🏆 Umumiy"
TOP_GROUPS_BTN = "👥 Top guruhlar"
ORDERS_HERE = ("✅ <b>Karta to'lovi cheklari endi shu guruhga keladi.</b>\n"
               "Tasdiqlash/rad etish tugmalarini faqat bot egalari bosa oladi. Shaxsiy chatga qaytarish: botga /cheklar")
ORDERS_PM = "✅ Karta to'lovi cheklari endi yana shaxsiy chatingizga keladi."
DONATE_HOW = ("💎 <b>Guruhga olmos</b>: <code>/donate 5</code> — 5 olmosingiz guruh balliga o'tadi.\n"
              "1 💎 = <b>2 ball</b>, har 4 ta o'yin = <b>1 ball</b>. Reyting: /topgroups")
DONATE_PM = "💎 Olmosni guruhga berish uchun o'sha guruhda <code>/donate 5</code> yozing."


def group_url(r: dict) -> str:
    """Ochiq guruh - t.me/username, yopiq - taklif havolasi ("" - yo'q)."""
    return f"https://t.me/{r['username']}" if r.get("username") else r.get("invite") or ""


def group_link(r: dict) -> str:
    """Guruh nomi - bosilsa guruh ochiladi; havola yo'q - oddiy nom."""
    name, url = escape(pro.short(r["title"])), group_url(r)
    return f'<a href="{escape(url)}">{name}</a>' if url else f"<b>{name}</b>"


TOP_MEDAL = {1: "🥇", 2: "🥈", 3: "🥉", 4: "4️⃣", 5: "5️⃣", 6: "6️⃣", 7: "7️⃣", 8: "8️⃣", 9: "9️⃣", 10: "🔟"}


def top_groups(rows: list[dict]) -> str:
    """Faqat medal, nom (havola) va ball, guruhlar orasida bo'sh qator - boshqa hech narsa (egasining talabi)."""
    blocks = [f"{TOP_MEDAL.get(r['place'], str(r['place']) + '.')} {group_link(r)} — <b>{r['points']} ball</b>"
              + (f" · {r['gems']}💎" if r.get("gems") else "") for r in rows]  # donat qilingan olmos (bo'lsa)
    return "🏆 <b>TOP guruhlar</b>\n\n" + ("\n\n".join(blocks) or "Hali hech bir guruh ball to'plamagan.")


def donated(uid: int, name: str, n: int) -> str:
    return f"🎁 {mention(uid, name)} guruhga <b>{n} 💎</b> donat qildi!"


def month_name(key: str) -> str:
    y, m = key.split("-")
    return f"{MONTHS[int(m) - 1]} {y}"


def season_head(key: str, days_left: int) -> str:
    """Oylik reyting sarlavhasi ostida: qaysi oy, qancha qoldi, top-3 mukofoti."""
    prizes = " ".join(f"{p}{n}💎" for p, n in zip(PLACES, config.SEASON_PRIZES) if n)
    return f"📅 <i>{month_name(key)} mavsumi · tugashiga {days_left} kun</i>\n🎁 {prizes}"


# ---------- 🎁 Yangi yil qutisi ----------
GIFT_PM = ("🎄 <b>Yangi yil muborak!</b>\n\n"
           "🤵 <b>Admiral Mafia</b> sizga 🎁 <b>sovg'a qutisi</b> tayyorladi! Ichida dollar, olmos, himoya buyumlari "
           "yoki hatto 👑 <b>Pro</b> bo'lishi mumkin.\n\n"
           "⏳ Qutini <b>7-yanvar</b> oxirigacha oching.")
GIFT_BOX_BTN = "🎁 Qutini ochish"
GIFT_NAMES = {"d300": "💵 <b>300 dollar</b>", "d600": "💵 <b>600 dollar</b>", "d2027": "🎆 <b>2027 dollar</b>",
              "g1": "💎 <b>1 olmos</b>", "g3": "💎 <b>3 olmos</b>", "g5": "💎 <b>5 olmos</b>",
              "prot": "🛡 <b>Qalqon</b> + 🌿 <b>Verbena</b> + 📄 <b>Hujjat</b>",
              "maskv": "🎭 <b>Maska</b> + ⚖️ <b>Ovozdan himoya</b>",
              "pro1": "👑 <b>Pro 1-daraja</b> — 7 kun", "pro2": "👑 <b>Pro 2-daraja</b> — 7 kun",
              "pro3": "👑 <b>Pro 3-daraja</b> — 7 kun"}
GIFT_TAKEN = "🎁 Siz qutingizni allaqachon ochgansiz."
GIFT_NONE = "🎁 Sizga sovg'a qutisi yo'q."
GIFT_LATE = "⌛️ Qutini ochish muddati tugadi."
GIFT_WAIT = "⏳ Sovg'alar hammaga tarqatilmoqda — bir necha daqiqadan keyin qayta bosing."
GIFT_DONE = "🎁 Yangi yil qutisi <b>{}</b> kishiga yetib bordi. Endi hamma ochishi mumkin."  # bot egasiga


def gift_name(prize: str) -> str:
    if prize.startswith("r_"):
        return f"🎯 <b>{ITEMS.get(prize, prize)}</b>"
    return GIFT_NAMES.get(prize, prize)


def _gift_box(prize: str, swap: int) -> str:
    return "<blockquote>" + (f"💎 <b>{swap} olmos</b>" if swap else gift_name(prize).replace(" + ", "\n")) + "</blockquote>"


def gift_won(prize: str, swap: int = 0, group: bool = True, demo: bool = False) -> str:
    """Quti ochildi: botdagi plakat izohi. swap: cheksiz Pro (Toifa) egasiga Pro o'rniga olmos. group: guruhlariga yuborish
    tugmalari bor; yo'q (birorta guruhda emas) - o'yinga qaytish chaqirig'i. demo: sinov qutisi, hech narsa tushmaydi."""
    why = f"<i>Sizda cheksiz Pro bor, shuning uchun {gift_name(prize)} o'rniga olmos.</i>\n" if swap else ""
    return (f"🎉 <b>Tabriklaymiz!</b> Qutingizdan chiqdi:\n{_gift_box(prize, swap)}\n{why}"
            + ("<i>Sinov: sovg'a hisobga tushmaydi.</i>" if demo else "Sovg'a hisobingizga tushdi. Yangi yilingiz omadli o'tsin! 🎄")
            + "\n\n" + (GIFT_SHARE if group else GIFT_RETURN))


GIFT_SHARE = "📨 <b>Guruhdoshlaringiz ham ko'rsin!</b>\nSovg'angizni qaysi guruhga yuboramiz? 👇"
GIFT_RETURN = ("🎮 <b>O'yinga qayting!</b>\nGuruhlarimizda o'yin ham, yangi do'stlar ham sizni kutyapti. "
               "Birini tanlab kiring 👇")
GIFT_SHARING = "📨 Yuborilmoqda…"
GIFT_SHARED = "✅ Bu guruhga yuborilgan."
GIFT_SHARE_NO = "Bu guruhga yuborib bo'lmadi. Siz ham, bot ham o'sha guruhda bo'lishi kerak."
GIFT_POST_DEMO = "\n\n<i>Sinov: guruhga shunday boradi, hozir faqat sizga ko'rsatildi.</i>"


def gift_post(uid: int, name: str, prize: str, swap: int = 0) -> str:
    """Guruhga boradigan plakat izohi."""
    return (f"🎄 <b>Yangi yil muborak, do'stlar!</b>\n\n{mention(uid, name)} yangi yil qutisini ochdi. Ichidan chiqdi:\n"
            f"{_gift_box(prize, swap)}\n🎁 Siz ham qutingizni oching!")


def season_won(key: str, place: int, prize: int) -> str:
    return (f"🎉 <b>{month_name(key)} mavsumi yakunlandi!</b>\n"
            f"Siz oylik reytingda {_place(place - 1)} <b>{place}-o'rinni</b> egalladingiz va <b>{prize} 💎</b> oldingiz!")


ROLES_MENU = "🎭 <b>Rollar ro'yxati:</b>"
ROLE_GROUP = {NEUTRAL: "🪙 Neytrallar guruhi", MAFIA: "🤵 Mafiya guruhi", TOWN: "👨 Tinch aholi guruhi"}


def role_info(code: str) -> str:
    """Botdagi 🎭 Rollar: rol tugmasi bosilganda - jamoasi va vazifasi (rol kartasidagi qoidasi bilan)."""
    r = ROLES[code]
    return f"{role(code)}\n{team_label(r.team)}\n\n{r.about}" + (f" {RULE[code]}" if code in RULE else "")


def rules() -> str:
    out = ["📜 <b>ADMIRAL MAFIA rollari</b>"]
    for team in (TOWN, MAFIA, NEUTRAL):
        out.append(f"\n<b>{team_label(team)}</b>")
        out += [f"{role(c)} — {r.about}" for c, r in ROLES.items() if r.team == team]
    return "\n".join(out)


_BOLD = {**{chr(65 + i): chr(0x1D400 + i) for i in range(26)}, **{chr(97 + i): chr(0x1D41A + i) for i in range(26)}}


def bold(s: str) -> str:
    """𝐊𝐨𝐦𝐢𝐬𝐬𝐚𝐫 uslubidagi qalin harflar (matematik bold)."""
    return "".join(_BOLD.get(c, c) for c in s)


def nm(g: Game, uid: int) -> str:
    p = g.get(uid) if uid is not None else None
    return escape(dn(p)) if p else "?"  # o'yinchi chiqib ketgan bo'lsa ham xabar yiqilmasin


def dn(p) -> str:
    """O'yinchining ko'rsatiladigan ismi (oddiy matn): PRO nickname shu paytdagi holat bo'yicha."""
    return pro.name(p.uid, p.name)


def who(g: Game, uid: int) -> str:
    return f"{shown_role(g, uid)} — {pm(g, uid)}"


VERBS = ["vahshiylarcha o'ldirildi.", "shafqatsizlarcha o'ldirildi.", "tongni ko'ra olmadi."]


def alive_composition(g: Game) -> str:
    out = []
    # Ko'rinish: "🤵🏻 Mafiya - 8" sarlavha, ostida "🤵🏼 𝐌𝐚𝐟𝐢𝐲𝐚 - 6, 🤵🏻 𝐃𝐨𝐧" (bir xil rollar soni bilan)
    for team, label in ((MAFIA, "🤵🏻 Mafiya"), (NEUTRAL, "🪙 Yakka rollar"), (TOWN, "🏘 Tinch aholilar")):
        ps = [p for p in g.alive() if p.team == team]
        if not ps:
            continue
        counts: dict[str, int] = {}
        for p in ps:
            counts[p.role] = counts.get(p.role, 0) + 1
        roles = ", ".join(role(c) + (f" - {k}" if k > 1 else "") for c, k in counts.items())
        out.append(f"<b>{label} - {len(ps)}</b>\n{roles}")  # sarlavha - oddiy Telegram qalin, rollar - matematik
    return "\n\n".join(out) + f"\n\n<b>Jami: {len(g.alive())}</b>"


def alive_list(g: Game) -> str:
    row = lambda p: f"{g.num(p.uid)}. {side_mark(g, p.uid)}{mention(p.uid, p.name)}"  # noqa: E731  raqam saqlanadi
    rows, done = [], set()
    for p in g.alive():
        if p.uid in done:
            continue
        q = g.partner(p.uid) if g.pairs else None
        if q and q.alive:  # 💞 paralar o'yini: jufti bilan bir qatorda (egasining talabi)
            done.add(q.uid)
            rows.append(f"❤️ {row(p)} + {row(q)}")
        else:
            rows.append(row(p))
    return "<b>Tirik o'yinchilar:</b>\n" + "\n".join(rows)


def vote_pm(g: Game) -> str:
    return f"🗳 <b>{g.day}-kun · ovoz berish</b>\nKimni osamiz? Tanlang:"


def vote_chosen(name: str | None) -> str:
    return f"✅ Ovozingiz: <b>{name}</b>" if name else "✅ Siz hech kimga ovoz bermadingiz"


def death_pm(hanged: bool, hunted: bool = False, collapsed: bool = False) -> str:
    how = ("Tunnel ustingizga qulab tushdi — kondan chiqa olmadingiz." if collapsed
           else f"{role('ovchi')} sizga rahm-shafqat qilmasdan joningizni oldi." if hunted
           else "Sizni shafqatsizlarcha osib o'ldirishdi!" if hanged else "Siz vahshiylarcha o'ldirildingiz!")
    return f"<b>{how}</b>\n💀 So'nggi so'zingizni yozishingiz mumkin.\n⏳ Vaqt: <b>{LAST_WORDS_SECS}</b> soniya"


def _item_row(label: str, qty: int, off: bool) -> str:
    """"🛡 𝐐𝐚𝐥𝐪𝐨𝐧: 2 ta"; o'chirilgan (OFF) buyum ustidan chiziladi - o'yinga olinmaydi."""
    emo, name = label.split(" ", 1)
    row = f"{bold(name)}: {qty} ta"
    return f"{emo} " + (f"<s>{row}</s>" if off else row)


def profile_card(u, inv) -> str:
    have = {i.item: i for i in inv}
    items = "\n".join(_item_row(label, have[code].qty if code in have else 0, code in have and not have[code].enabled)
                      for code, label in ITEMS.items()
                      if not code.startswith("r_") and (code in ALWAYS_SHOWN or code in have and have[code].qty))
    picks = [(c, i) for c, i in have.items() if c.startswith("r_") and i.qty > 0 and c[2:] in ROLES]
    named = [(role(c[2:]) + (f" ×{i.qty}" if i.qty > 1 else ""), i.enabled) for c, i in picks]
    pick = ", ".join(t if on else f"<s>{t}</s>" for t, on in named) or "—"
    end = pro.until(u.telegram_id)
    # Profil yozuvlari matematik qalin (bold(), "𝐌𝐮𝐯𝐚𝐟𝐟𝐚𝐪𝐢𝐲𝐚𝐭𝐥𝐢 ro'yxatdan o'tdingiz" kabi - egasining talabi)
    uid, title = u.telegram_id, pro.title(u.telegram_id)
    head = f"{pro.badge()} {bold('Pro · Admiral Mafia')}" if end else bold("Admiral Mafia")
    status = ""
    if title:
        status = f"{pro.badge()} {bold('Vip')}: cheksiz Pro 3\n"
    elif end:
        days = max(1, -(-int((end - pro._now()).total_seconds()) // 86400))  # yuqoriga yaxlitlash
        tier = bold(f"Pro {pro.tier(uid)}")
        status = f"{pro.badge()} {tier}: <b>{end + PRO_TZ:%d.%m.%Y}</b> gacha ({days} kun)\n"
    # f-string ichida ' ishlatib bo'lmaydi (Python 3.11)
    games, wins, nxt = bold("Jami o'yinlar"), bold("G'alabalar"), bold("Keyingi o'yindagi rol")
    lab = {k: bold(k) for k in ("ID", "Ism", "Unvon", "Dollar", "Olmos")}
    return (f"{head}\n\n"
            f"{lab['ID']}: <code>{u.telegram_id}</code>\n"
            f"👤 {lab['Ism']}: <b><i>{escape(pro.name(u.telegram_id, u.full_name))}</i></b>\n"
            f"🏅 {lab['Unvon']}: {rank(u.wins)}\n{status}\n"
            f"💵 {lab['Dollar']}: {u.dollars}\n💎 {lab['Olmos']}: {u.diamonds}\n\n{items}\n\n"
            f"🃏 {nxt}: {pick}\n\n"
            f"🎲 {games}: {u.games}\n🏆 {wins}: {u.wins}")


# ---------- 🛡 moderatsiya (moderation.py) ----------
MOD_ONLY_ADMIN = "⚠️ Bu buyruq faqat a'zolarni cheklash huquqi bor adminlar uchun."
MOD_NOT_STAFF = "⚠️ Adminni (yoki botni) jazolab bo'lmaydi."
MOD_NO_RIGHTS = "⚠️ Botga guruhda admin huquqi kerak: «Xabarlarni o'chirish» va «A'zolarni cheklash/bloklash»."
MOD_HOW = {
    "mute": "Xabarga reply qilib yozing: <code>.mute 30m sabab</code> (10m, 2h, 1d; yozilmasa — 1 soat)",
    "unmute": "Xabarga reply qilib yozing: <code>.unmute</code>",
    "ban": "Xabarga reply qilib yozing: <code>.ban sabab</code>",
    "unban": "Xabarga reply qilib yozing: <code>.unban</code>",
    "kick": "Xabarga reply qilib yozing: <code>.kick sabab</code>",
    "warn": "Xabarga reply qilib yozing: <code>.warn sabab</code>",
    "unwarn": "Xabarga reply qilib yozing: <code>.unwarn</code>",
    "warns": "Xabarga reply qilib yozing: <code>.warns</code>",
}
MOD_WHY = {"link": "reklama (havola)", "mention": "reklama (kanal)", "forward": "reklama (forward)",
           "buttons": "reklama (tugmali xabar)"}


def mod_dur(secs: int) -> str:
    """Mute muddati: 30 daqiqa / 2 soat / 3 kun."""
    if secs % 86400 == 0:
        return f"{secs // 86400} kun"
    if secs % 3600 == 0:
        return f"{secs // 3600} soat"
    return f"{max(1, secs // 60)} daqiqa"


def _by(reason: str, admin: str | None) -> str:
    parts = ([f"Sabab: {escape(reason)}"] if reason else []) + ([f"Admin: {admin}"] if admin else [])
    return ("\n" + " · ".join(parts)) if parts else ""


def mod_muted(who: str, secs: int, reason: str, admin: str | None) -> str:
    return f"🔇 {who} <b>{mod_dur(secs)}</b>ga mute qilindi.{_by(reason, admin)}"


UNMUTE_BTN = "🔊 Mutedan chiqarish"


def mod_unmuted(who: str, admin: str | None) -> str:
    return f"🔊 {who} endi yoza oladi.{_by('', admin)}"


def mod_banned(who: str, reason: str, admin: str | None) -> str:
    return f"🚫 {who} guruhdan ban qilindi.{_by(reason, admin)}"


def mod_unbanned(who: str, admin: str | None) -> str:
    return f"✅ {who} bandan chiqarildi — guruhga qaytib kira oladi.{_by('', admin)}"


def mod_kicked(who: str, reason: str, admin: str | None) -> str:
    return f"👢 {who} guruhdan chiqarildi (qaytib kira oladi).{_by(reason, admin)}"


def mod_warned(who: str, n: int, mx: int, reason: str, admin: str | None) -> str:
    return f"⚠️ {who} ogohlantirildi: <b>{n}/{mx}</b>.{_by(reason, admin)}"


def mod_warn_ban(who: str, mx: int) -> str:
    return f"🚫 {who} <b>{mx}</b> ta ogohlantirish oldi va guruhdan ban qilindi."


def mod_unwarned(who: str, n: int, mx: int) -> str:
    return f"✅ {who}: bitta ogohlantirish olib tashlandi — <b>{n}/{mx}</b>."


def mod_no_warns(who: str) -> str:
    return f"✅ {who}da ogohlantirish yo'q."


def _ago(dt, now) -> str:
    days = (now - dt).days
    return "bugun" if days <= 0 else f"{days} kun oldin"


def mod_warn_list(who: str, items, mx: int, now) -> str:
    if not items:
        return mod_no_warns(who)
    rows = [f"{i}. {escape(w.reason or '—')} — {_ago(w.created_at, now)}" for i, w in enumerate(items, 1)]
    return f"⚠️ {who}: <b>{len(items)}/{mx}</b> ogohlantirish\n" + "\n".join(rows)


def mod_swear_muted(who: str, secs: int, why: str = "so'kingani") -> str:
    return f"🔇 {who} {why} uchun <b>{mod_dur(secs)}</b> mute qilindi."


def mod_auto_banned(who: str, why: str) -> str:
    return f"🚫 {who} {why} uchun guruhdan ban qilindi."


def mod_swear_warned(who: str, n: int, mx: int) -> str:
    return f"🧹 {who}, so'kinish mumkin emas — xabar o'chirildi. Ogohlantirish: <b>{n}/{mx}</b>"


MOD_ACTS = {"warn": "⚠️ Ogohlantirish", "mute": "🔇 Mute", "ban": "🚫 Ban"}  # /settings: bosilganda shu tartibda almashadi


def mod_act(s: dict, key: str) -> str:
    """Sozlamalar matnida jazo: "<b>30 daqiqa</b> mute" / "<b>ban</b>" / "ogohlantirish (3 tasi → ban)"."""
    act = s.get(key)
    if act == "mute":
        return f"<b>{mod_dur(s['mod_swear_min'] * 60)}</b> mute"
    if act == "ban":
        return "<b>ban</b>"
    return f"ogohlantirish (<b>{s['mod_warn_max']}</b> tasi → ban)"


def mod_ad_warned(who: str, n: int, mx: int) -> str:
    return f"🧹 {who}, reklama mumkin emas — xabar o'chirildi. Ogohlantirish: <b>{n}/{mx}</b>"


REPORT_HOW = "Qoidabuzar xabarga reply qilib yozing: <code>/report sabab</code>"
REPORT_OFF = "⚠️ Bu guruhda /report o'chirilgan."
REPORT_WAIT = "⏳ Yaqinda report yubordingiz — biroz kuting."
REPORT_SENT = "✅ Adminlarga yuborildi. Rahmat!"
REPORT_NOBODY = "⚠️ Hech bir adminga yetkazib bo'lmadi (adminlar botni ochmagan)."
REPORT_ACTS = {"m": "🔇 Mute 30m", "b": "🚫 Ban", "d": "🗑 O'chirish", "ok": "✅ Hammasi joyida"}
REPORT_DONE = {"m": "30 daqiqa mute qilindi", "b": "ban qilindi", "d": "xabar o'chirildi", "ok": "hammasi joyida deb topildi"}
REPORT_ALREADY = "Bu report allaqachon ko'rib chiqilgan."


def report_pm(group: str, who: str, target: str, reason: str, quote: str) -> str:
    q = escape(quote[:300] + ("…" if len(quote) > 300 else "")) if quote else "<i>(matnsiz xabar)</i>"
    return (f"🚨 <b>Report</b> — {escape(group)}\n👤 Yubordi: {who}\n🎯 Kimga: {target}"
            + (f"\n📝 Sabab: {escape(reason)}" if reason else "") + f"\n\n💬 {q}")


def report_done(text: str, admin: str, act: str) -> str:
    return f"{text}\n\n✅ <b>Ko'rib chiqildi</b>: {admin} — {REPORT_DONE[act]}"


ADMINS_WAIT = "⏳ Adminlar yaqinda chaqirilgan — biroz kuting."
ADMINS_NONE = "⚠️ Bu guruhda metka qilib bo'ladigan admin topilmadi."
GO_TO_MSG_BTN = "➡️ Xabarga o'tish"


def admins_called(caller: str, admins: list[str]) -> str:
    return f"📣 <b>Adminlar chaqirildi!</b> Chaqirgan: {caller}\n👮 " + ", ".join(admins)


def admins_called_pm(group: str, caller: str) -> str:
    return f"📣 <b>{escape(group)}</b> guruhida {caller} adminlarni chaqirdi."


def user_info(who: str, uid: int, username: str | None, status: str, warns: str, joined: str, games: int,
              wins: int) -> str:
    return (f"ℹ️ <b>Ma'lumot:</b> {who}\n🆔 ID: <code>{uid}</code>" + (f" · @{escape(username)}" if username else "")
            + f"\n👤 Holati: {status}\n⚠️ Ogohlantirish: {warns}\n{joined}\n🎮 Shu guruhda: <b>{games}</b> o'yin, "
            f"<b>{wins}</b> g'alaba")


MOD_SETTINGS_BTN = "🛡 Moderatsiya"
MOD_BOT_KICKED = "🤖 Guruhga botni faqat adminlar qo'sha oladi — bot chiqarildi."


def mod_settings_text(s: dict, rights_ok: bool | None) -> str:
    head = "🛡 <b>Moderatsiya</b> (darhol kuchga kiradi)\n\n"
    body = (f"🔗 Reklama tozalash: <b>{'✅' if s['mod_ads'] else '❌'}</b> — havola, kanal, forward → o'chiriladi + {mod_act(s, 'mod_ads_act')}\n"
            f"🤬 So'kinish: <b>{'✅' if s['mod_swear'] else '❌'}</b> — o'chiriladi + {mod_act(s, 'mod_swear_act')}\n"
            f"⏱ Mute vaqti: <b>{mod_dur(s['mod_swear_min'] * 60)}</b> · ⚠️ Ogohlantirish → ban: <b>{s['mod_warn_max']}</b> ta\n"
            f"📣 /report: <b>{'✅' if s['mod_report'] else '❌'}</b>\n"
            f"🤖 Bot qo'shish taqiqi: <b>{'✅' if s.get('mod_bots') else '❌'}</b> — botni faqat adminlar qo'sha oladi\n\n"
            "Buyruqlar (reply bilan): .mute .unmute .ban .unban .kick .warn .unwarn .warns .info · hamma uchun: .admins /report")
    tail = ("" if rights_ok is None else "\n\n✅ Botda kerakli huquqlar bor." if rights_ok
            else "\n\n⚠️ Botga huquq bering: «Xabarlarni o'chirish» va «A'zolarni cheklash».")
    return head + body + tail


SETTINGS_CLOSED = "⚙️ Sozlamalar yopildi."


# ---------- 🐊 Krokodil (crocodile.py) ----------
CROC_ON = ("🤫 <b>Sirli so'z yoqildi!</b>\n\n"
           "Bu guruhda endi so'z topish o'yini: boshlovchi so'zni aytmasdan tushuntiradi, qolganlar chatga yozib topadi.\n\n"
           "▶️ Boshlash: /start\n📜 Qoidalar: /rules\n🎭 Mafiyaga qaytish: /settings")
CROC_OFF = "🎭 <b>Mafiya qaytdi!</b>\n\n🎮 Yangi o'yin: /game"
CROC_BUSY_MAFIA = "Avval mafiya o'yini yoki ro'yxatini tugating (/stop)."
CROC_BUSY_CROC = "Avval raundni tugating (/stop)."
CROC_MAFIA_HERE = "🤫 Bu guruhda hozir Sirli so'z yoqilgan. Mafiya o'ynash uchun admin /settings → 🎮 O'yin dan almashtiradi."
CROC_NOT_HERE = "🤫 Bu guruhda Sirli so'z yoqilmagan. Admin /settings → 🎮 O'yin dan yoqadi."
CROC_SEE_BTN, CROC_NEXT_BTN, CROC_HOST_BTN = "👀 So'zni ko'rish", "⏭ Yangi so'z", "🖐 Boshlovchi bo'lishni xohlayman!"
CROC_NOT_YOURS = "🙈 Bu so'z siz uchun mo'ljallanmagan!"
CROC_ENDED = "⌛ Bu raund tugagan."
CROC_NO_WORDS = "🤫 So'zlar ro'yxati bo'sh — bot egasi paneldan so'z qo'shishi kerak."
CROC_ONLY_HOST = "🛑 Raundni faqat boshlovchi yoki guruh admini to'xtata oladi."
CROC_NO_ROUND = "🤫 Hozir raund yo'q. Boshlash: /start"
CROC_CHANNEL = "🤫 Kanal yoki guruh nomidan o'ynab bo'lmaydi — o'z nomingizdan yozing."
CROC_PERIODS = {"d": "Bugun", "w": "Shu hafta", "m": "Shu oy", "a": "Hamma vaqt"}
CROC_PERIOD_BTN = {"d": "Kun", "w": "Hafta", "m": "Oy", "a": "Hammasi"}
CROC_KINDS = {"g": "🎯 Topganlar", "h": "🗣 Boshlovchilar"}
CROC_RULES = (
    "🤫 <b>Sirli so'z — qoidalar</b>\n\n"
    "1. /start bosgan odam boshlovchi bo'ladi. So'zni «👀 So'zni ko'rish» tugmasida faqat o'zi ko'radi.\n"
    "2. Boshlovchi so'zni va uning o'zagidagi so'zlarni aytmasdan tushuntiradi. So'zni yoki o'zagini yozsa, "
    "raund bekor bo'ladi va ball berilmaydi.\n"
    "3. Qolganlar chatga taxminini yozadi — har xabarda bitta taxmin (qo'shimcha bilan ham bo'ladi: «olmami?»). "
    "Birinchi to'g'ri yozgan g'olib bo'ladi; bir harf xato bo'lsa, bot 🔥 qo'yadi — juda yaqin!\n"
    "4. Boshlovchi guruhga birinchi xabarini yozmaguncha taxminlar hisobga olinmaydi.\n"
    "5. G'olibda keyingi boshlovchi bo'lish uchun 5 soniya bor, keyin «🖐» tugmasini birinchi bosgan boshlovchi bo'ladi.\n"
    "6. Raund 5 daqiqa. Topilmasa, so'z e'lon qilinadi. Boshlovchi 1 daqiqa hech narsa yozmasa va so'zni almashtirmasa, raund tugaydi.\n"
    "7. «⏭ Yangi so'z» — boshlovchi so'zni xohlagancha almashtira oladi.\n\n"
    "🏆 Topganga 1 ball, so'zi topilgan boshlovchiga 1 ball (alohida hisob). Mukofot yo'q — o'yin zavq uchun.")
CROC_HELP = (
    "🤫 <b>Sirli so'z — buyruqlar</b>\n\n"
    "/start — yangi raund (siz boshlovchi)\n"
    "/stop — raundni to'xtatish (boshlovchi yoki admin)\n"
    "/rules — qoidalar\n"
    "/rating — guruh reytingi\n"
    "/globalrating — barcha guruhlar bo'yicha TOP-25\n"
    "/chatrating — o'yinlar soni bo'yicha TOP-25 guruh\n"
    "/mystats — mening statistikam\n"
    "/settings — o'yinni almashtirish (admin)")


def croc_round(host: str) -> str:
    """host - mention() HTML (bosiladigan ism). Boshqa yozuvsiz (egasining talabi 2026-12-23)."""
    return f"{host} so'zni tushuntiradi"


def croc_word(word: str, new_host: bool = False) -> str:
    """Faqat boshlovchiga alert (oddiy matn, 200 belgigacha). «👀 So'zni ko'rish» / «⏭ Yangi so'z» - faqat so'zning
    o'zi (egasining talabi 2026-12-23); «🖐» bilan boshlovchi bo'lganda - "Siz boshlovchisiz" bilan."""
    return f"🤫 Siz boshlovchisiz!\nSizning so'zingiz: {word}" if new_host else word


def croc_busy(secs: int) -> str:
    return f"⏳ O'yin allaqachon boshlangan! {left_str(max(1, secs))} kuting."


def croc_first(secs: int) -> str:
    return f"⏳ G'olibda {max(1, secs)} soniya bor — keyin istalgan odam bosa oladi."


def croc_guessed(winner: str, word: str) -> str:
    """winner - mention() (bosiladigan ism); boshlovchi yozilmaydi (egasining talabi 2026-12-23)."""
    return f"🎉 {winner} «<b>{escape(word)}</b>» so'zini taxmin qildi!"


def croc_timeout(word: str) -> str:
    return f"⌛ Vaqt tugadi — hech kim topmadi.\nSo'z: «<b>{escape(word)}</b>» edi."


def croc_leak(host: str, word: str) -> str:
    return f"🚫 Boshlovchi {host} so'zni aytib yubordi! Raund bekor qilindi, ball berilmaydi.\nSo'z: «<b>{escape(word)}</b>» edi."


def croc_idle(host: str, word: str) -> str:
    return (f"💤 Boshlovchi {host} bir daqiqa hech narsa yozmadi — raund tugadi.\n"
            f"So'z: «<b>{escape(word)}</b>» edi.")


def croc_stopped(word: str) -> str:
    return f"🛑 Raund to'xtatildi. So'z: «<b>{escape(word)}</b>» edi.\n▶️ Yangi raund: /start"


def croc_board(title: str, sub: str, rows: list[str]) -> str:
    """rows - tayyor qatorlar (o'rin belgisisiz)."""
    body = "\n".join(f"{_place(i)} {r}" for i, r in enumerate(rows)) if rows else "— hali hech kim yo'q —"
    return f"🏆 <b>Sirli so'z · {title}</b>\n{sub}\n\n{body}"


def croc_stats(name: str, st: dict) -> str:
    """name - mention() HTML; st - db.croc_stats."""
    (h1, e1, g1), (h2, e2, g2) = st["chat"], st["all"]
    place = f"\n🏅 Guruhdagi o'rni: <b>{st['place']}</b>" if st["place"] else ""
    return (f"📊 {name} — Sirli so'z statistikasi\n\n"
            f"<b>Shu guruhda</b>\n🗣 Boshlovchi bo'lgan: <b>{h1}</b>\n✅ Muvaffaqiyatli tushuntirgan: <b>{e1}</b>\n"
            f"🎯 Taxmin qilgan: <b>{g1}</b>{place}\n\n"
            f"<b>Barcha guruhlarda</b>\n🗣 Boshlovchi bo'lgan: <b>{h2}</b>\n✅ Muvaffaqiyatli tushuntirgan: <b>{e2}</b>\n"
            f"🎯 Taxmin qilgan: <b>{g2}</b>")
