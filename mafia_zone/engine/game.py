"""O'yin holati va qoidalari. Telegramdan bexabar: faqat Event qaytaradi.

Tungi hisob-kitob tartibi (spec, 3-bo'lim):
  1a blok -> 1b Aferist, Qaroqchi -> 2 himoya -> 3 axborot -> 4 hujum -> 5 qasos/vorislik
"""
import random
from dataclasses import asdict, dataclass, field

from .roles import MAFIA, NEUTRAL, NO_TARGET, ROLES, TOWN
from .setup import assign, deal

NIGHT, DAY, VOTING, CONFIRM, FINISHED = "night", "day", "voting", "confirm", "finished"
MAX_DAYS = 20
GAZAB_KILLS = 3
AFK_LIMIT = 3  # ketma-ket o'tkazib yuborilgan tungi vazifalar (0 = o'chiq)
ATTACKS = {"mafia_kill", "hit", "kill", "bite", "shoot", "curse", "rage"}
SKIP = "skip"  # tunda "hech narsa qilmayman"
PICK = "r_"  # do'kondan olingan rol: "r_komissar" - keyingi o'yinda shu rol (o'yinda bo'lsa)
DRAW = "draw"
COUPLE = "couple"  # 💞 paralar rejimi: oxirgi ikki tirik - bir juft


def couple_pairs(uids: list[int], partners: dict[int, int]) -> dict[int, int]:
    """/couple juftlaridan ikkalasi ham o'yinda bo'lganlari: uid -> jufti."""
    inside = set(uids)
    return {u: p for u, p in partners.items() if u in inside and p in inside and partners.get(p) == u}

def random_pairs(uids: list[int], genders: dict[int, str], rng: random.Random) -> dict[int, int]:
    """Parasizlarni tasodifiy juftlash: iloji boricha o'g'il bola ("m") qiz bola ("f") bilan (egasining talabi
    2026-12-15); ortganlari va jinsini tanlamaganlar o'zaro. Toq bo'lsa - bittasi juftsiz qoladi."""
    m = [u for u in uids if genders.get(u) == "m"]
    f = [u for u in uids if genders.get(u) == "f"]
    rng.shuffle(m)
    rng.shuffle(f)
    k = min(len(m), len(f))
    pairs = {}
    for a, b in zip(m[:k], f[:k]):
        pairs[a], pairs[b] = b, a
    rest = m[k:] + f[k:] + [u for u in uids if genders.get(u) not in ("m", "f")]
    rng.shuffle(rest)
    for a, b in zip(rest[::2], rest[1::2]):
        pairs[a], pairs[b] = b, a
    return pairs


# Konchi o'ljasi: (ehtimol, dan, gacha). Foizlar o'yinchilarga ko'rsatilmaydi
# 2026-11-11 egasining talabi: 151-300 - 40%, qolganlari shunga moslab (avval 60/25/10/4/0.8/0.2)
DIG_DOLLARS = [(0.20, 10, 50), (0.25, 51, 150), (0.40, 151, 300), (0.10, 301, 500), (0.04, 501, 1000),
               (0.01, 1001, 2000)]
HUNT_FINE = (100, 200)  # Ovchi tinch aholini o'ldirsa: jarima oralig'i (💵), pul o'ldirilganga o'tadi
DIG_DEATH = 0.10  # Konchi har qazishda shu ehtimol bilan tunnel ostida qoladi (🪖 Temir qalqon bir marta saqlaydi)
TUNNELS = 9  # "jasadi N-tunneldan topildi": N shu oraliqdan
# Prod (2026-11-04..11): o'yin o'rtacha 3.45 tun, Konchi ~3 marta qazadi -> avvalgi 6% bilan o'yinda ~15% olmos
# chiqardi ("umuman tushmayapti"). Endi qazishda 23% -> Konchi o'yinlarining ~yarmida kamida 1 💎
DIG_DIAMONDS = [(0.77, 0), (0.18, 1), (0.04, 2), (0.01, 3)]


def dig_loot(rng: random.Random) -> tuple[int, int]:
    """(dollar, olmos). Oraliq ichida kichik summa ko'proq chiqadi."""
    x = rng.random()
    for p, lo, hi in DIG_DOLLARS:
        if x < p:
            break
        x -= p
    dollars = min(hi, int(rng.triangular(lo, hi + 1, lo)))
    y = rng.random()
    for p, gems in DIG_DIAMONDS:
        if y < p:
            break
        y -= p
    return dollars, gems


NO_AFSUNGAR = ("shield", "verbena", "vest", "votesave")  # Afsungarda ishlamaydigan himoyalar (buyum o'zida qoladi)

@dataclass
class Event:
    kind: str
    uid: int | None = None
    target: int | None = None
    data: dict = field(default_factory=dict)


@dataclass
class Player:
    uid: int
    name: str
    role: str = "tinch"
    alive: bool = True
    items: dict = field(default_factory=dict)  # shield / verbena / doc -> soni
    used: list = field(default_factory=list)  # shu o'yinda ishlagan himoyalar: har biri o'yinda 1 martadan ko'p emas
    last_target: int | None = None  # Doktor, Kezuvchi, Qorovul, Advokat: ketma-ket cheklovi
    self_heal_used: bool = False  # eski saqlangan o'yinlar uchun qoldi; endi ishlatilmaydi (cheklov: last_target)
    kills: int = 0  # G'azabkor
    won: bool = False
    avenged: bool = False  # Afsungar dushmanni o'zi bilan olib ketdi - tinch aholi yutsa, o'lgan bo'lsa ham yutadi
    mute_day: int = 0  # shu kuni ovoz bera olmaydi (Qaroqchi o'g'irladi yoki Kezuvchi uxlatdi)
    slept: int = 0  # Kezuvchi uxlatgan kun: shu kunduzi guruhga yoza olmaydi (Pro ham; raqam va admin "!" mumkin)
    idle: int = 0  # AFK hisoblagich
    afk: bool = False  # AFK uchun chiqarilgan: bu o'yin tarqatmadan olish shartida sanalmaydi (db.week_games)
    score: int = 0  # yashirin hissa balli: faqat o'yin oxirida g'oliblarni tartiblash uchun, hech qayerda ko'rsatilmaydi
    days: int = 0  # omon qolgan kunlar: ball teng bo'lsa ko'p yashagan yuqorida

    @property
    def team(self) -> str:
        return ROLES[self.role].team


@dataclass
class Game:
    chat_id: int
    seed: int
    players: list[Player]
    phase: str = NIGHT
    day: int = 1
    actions: dict = field(default_factory=dict)  # uid -> [kind, target]
    mafia_votes: dict = field(default_factory=dict)  # uid -> target
    votes: dict = field(default_factory=dict)  # voter -> target | None (o'tkazib yuborish)
    vote_log: list = field(default_factory=list)  # [voter, target] berilish tartibida
    guards: list = field(default_factory=list)  # [[himoyachi, nishon, "guard"/"defend"]]: Qorovul / Advokat - ertaga osilmaydi
    winner: str | None = None
    afk_limit: int = AFK_LIMIT
    max_days: int = MAX_DAYS  # katta o'yinda ko'proq kun kerak
    confirm: bool = False  # ikki bosqichli osish: nomzod -> 👍/👎
    candidate: int | None = None
    confirms: dict = field(default_factory=dict)  # uid -> True (osish) / False (rahm)
    pairs: dict = field(default_factory=dict)  # 💞 paralar o'yini: uid -> jufti (ikki tomonlama)
    couple_mode: bool = False  # 💞 tomonlar yo'q: oxirgi tirik juft yutadi
    bros: list = field(default_factory=list)  # Aka va Uka uid'lari: biri Don bo'lsa ham bog'lanish qoladi
    bomb: int | None = None  # kunduzi osilgan Afsungar: shu tun tanlagan 1 kishini darhol olib ketadi (blast_now)
    hunt: list = field(default_factory=list)  # [[Ovchi, nishon]]: tongda roli ochildi - kunduzi o'ldirishi mumkin
    vendetta: list = field(default_factory=list)  # [Afsungar, [qotillar]]: tunda o'ldirildi - kunduzi bittasini olib ketadi
    sides: dict = field(default_factory=dict)  # ⚪⚫ Oq-Qora o'yini: uid -> "oq"/"qora"; bo'sh - oddiy o'yin
    rifle: list = field(default_factory=list)  # 🔫 shu tun miltiq bilan otayotgan Komissar(lar): himoya/immunitet o'tmaydi

    # ---------- yaratish va saqlash ----------
    @classmethod
    def create(cls, chat_id: int, members: list[tuple[int, str]], seed: int,
               disabled: frozenset = frozenset(), items: dict | None = None,
               afk_limit: int = AFK_LIMIT, confirm: bool = False,
               history: dict[int, list[str]] | None = None) -> "Game":
        roles = deal(len(members), random.Random(seed), disabled)
        if history:  # rol aylanishi: oxirgi o'yinlardagi rollarga qarab (setup.assign)
            roles = assign(roles, [history.get(uid, []) for uid, _ in members], random.Random(f"{seed}:assign"))
        items = items or {}
        players = [Player(uid, name, role, items=dict(items.get(uid, {})))
                   for (uid, name), role in zip(members, roles)]
        return cls(chat_id, seed, players, afk_limit=afk_limit, confirm=confirm,
                   max_days=max(MAX_DAYS, len(players)))

    def use_role_picks(self) -> list[tuple[int, str]]:
        """Sotib olingan rollar: shu rol kimga tushgan bo'lsa, o'sha bilan almashtiriladi (tarkib o'zgarmaydi).
        Rol bu o'yinda yo'q yoki allaqachon o'zida bo'lsa - token sarflanmaydi. [(uid, item)] - sarflanganlar."""
        used, fixed = [], set()
        for p in self.players:  # qo'shilish tartibida: birinchi qo'shilgan oldin oladi
            for item in sorted(i for i, q in p.items.items() if i.startswith(PICK) and q > 0):
                want = item[len(PICK):]
                if p.role == want and p.uid not in fixed:
                    fixed.add(p.uid)
                    break
                x = next((x for x in self.players if x.role == want and x.uid not in fixed), None)
                if x and p.uid not in fixed:
                    p.role, x.role = x.role, p.role
                    fixed.add(p.uid)
                    used.append((p.uid, item))
                    break
        return used

    def bros_to_pair(self) -> None:
        """💞 Paralar o'yini: Aka va Uka bitta juftga (biri Aka, biri Uka) - Akaning (yoki Ukaning) jufti bilan
        ikkinchisining roli almashadi. Sotib olingan rol (r_<rol>) tortib olinmaydi; iloji bo'lmasa - o'zgarishsiz."""
        bro = {p.role: p for p in self.players if p.role in ("aka", "uka")}
        if not self.pairs or len(bro) < 2 or self.pairs.get(bro["aka"].uid) == bro["uka"].uid:
            return
        for mine, other in (("aka", "uka"), ("uka", "aka")):
            mate, moved = self.get(self.pairs.get(bro[mine].uid)), bro[other]
            if mate and not any(x.items.get(PICK + x.role) for x in (mate, moved)):
                mate.role, moved.role = moved.role, mate.role
                return

    def use_tickets(self) -> list[int]:
        """🎟 Faol rol: chipta egasi Tinch aholi bo'lsa, rolini tasodifiy maxsus rol bilan almashtiradi."""
        rng = random.Random(f"{self.seed}:tickets")
        used = []
        for p in self.players:
            if p.items.get("ticket", 0) > 0 and p.role == "tinch":
                pool = [x for x in self.players if x.role != "tinch" and not x.items.get("ticket")
                        and not x.items.get(PICK + x.role)]  # sotib olingan rol tortib olinmaydi
                if pool:
                    x = rng.choice(pool)
                    p.role, x.role = x.role, p.role
                    p.items["ticket"] -= 1
                    used.append(p.uid)
        return used

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Game":
        d = dict(d)
        d["players"] = [Player(**p) for p in d["players"]]
        if (old := d.pop("guarded", None)) is not None:  # 2026-12-18 gacha saqlangan o'yin: bitta nishon (Qorovulniki)
            d["guards"] = [[p.uid, old, "guard"] for p in d["players"] if p.role == "qorovul"][:1]
        for k in ("actions", "mafia_votes", "votes", "confirms", "pairs", "sides"):
            d[k] = {int(u): v for u, v in d.get(k, {}).items()}
        return cls(**d)

    # ---------- yordamchilar ----------
    def get(self, uid: int) -> Player | None:
        return next((p for p in self.players if p.uid == uid), None)

    def side(self, uid: int) -> str | None:
        """⚪⚫ Oq-Qora o'yinida o'yinchining jamoasi (oddiy o'yinda None)."""
        return self.sides.get(uid)

    @property
    def sideless(self) -> bool:
        """Rolning tomoni hisobga olinmaydi (paralar va Oq-Qora o'yini): nishon - o'zidan boshqa hamma."""
        return self.couple_mode or bool(self.sides)

    def num(self, uid: int) -> int:
        """O'yin boshidagi tartib raqami (1..n): o'yinchilar o'lsa ham o'zgarmaydi."""
        return next(i for i, p in enumerate(self.players, 1) if p.uid == uid)

    def alive(self) -> list[Player]:
        return [p for p in self.players if p.alive]

    def by_role(self, role: str) -> Player | None:
        return next((p for p in self.alive() if p.role == role), None)

    def teammates(self, uid: int) -> list[Player]:
        """Bir-birini taniydiganlar: mafiya jamoasi, Komissar+Serjant."""
        p = self.get(uid)
        if p.team == MAFIA:
            return [x for x in self.players if x.team == MAFIA and x.uid != uid]
        if p.role in ("komissar", "serjant"):
            return [x for x in self.players if x.role in ("komissar", "serjant") and x.uid != uid]
        return []

    # ---------- tun ----------
    def night_actors(self) -> list[Player]:
        """Tunda harakat qila oladiganlar: tiriklar + osilgan Afsungar (o'lgan bo'lsa ham)."""
        return self.alive() + ([self.get(self.bomb)] if self.bomb is not None and not self._alive(self.bomb) else [])

    def available_actions(self, uid: int) -> list[str]:
        p = self.get(uid)
        if p and not p.alive and uid == self.bomb and self.phase == NIGHT:
            return ["blast"]
        if not p or not p.alive or self.phase != NIGHT:
            return []
        if p.role == "gazabkor" and p.kills < GAZAB_KILLS:
            return ["rage"]
        # 1-tun faqat tekshiradi, otish 2-tundan (egasi talabi, 2026-11-25); 💞 paralar o'yinida 1-tundan otadi ham
        # (u yerda jamoa yo'q - ko'proq o'ldirish kerak, egasining talabi 2026-12-15)
        if p.role == "komissar" and self.day == 1 and not self.couple_mode:
            return ["check"]
        return list(ROLES[p.role].actions)

    def targets(self, uid: int, kind: str) -> list[int]:
        p = self.get(uid)
        alive = self.alive()
        if kind in NO_TARGET:
            return []
        if kind == "heal":
            return [x.uid for x in alive if x.uid != uid or p.last_target != uid]  # o'zini ketma-ket 2 tun - yo'q
        if kind in ("guard", "defend"):  # Qorovul / Advokat: istalgan odam (Advokatga sheriklari emoji bilan ajralib turadi)
            return [x.uid for x in alive if x.uid != p.last_target]
        if kind == "block":
            return [x.uid for x in alive if x.uid not in (uid, p.last_target)]
        if kind in ("mafia_kill", "hit", "pair"):
            if self.sideless:  # tomonlar yo'q: o'zi (va paralar o'yinida jufti) dan boshqa hamma
                return [x.uid for x in alive if x.uid not in (uid, self.pairs.get(uid) if self.couple_mode else None)]
            return [x.uid for x in alive if x.team != MAFIA]
        if kind == "shoot" and not self.sideless:  # Komissar o'z Serjantini (sherigi) otmaydi (egasining talabi 2026-12-15)
            return [x.uid for x in alive if x.uid != uid and x.role != "serjant"]
        return [x.uid for x in alive if x.uid != uid]

    def has_rifle(self, uid: int) -> bool:
        """🔫 Miltiq faqat Komissarda ishlaydi, bir o'yinda bir marta (Player.used)."""
        p = self.get(uid)
        return bool(p and p.role == "komissar" and p.items.get("rifle", 0) > 0 and "rifle" not in p.used)

    def submit(self, uid: int, kind: str, target: int | None = None, rifle: bool = False) -> bool:
        acts = self.available_actions(uid)
        if kind == SKIP and acts:  # "Hech narsa qilmayman": harakat qilgan hisoblanadi (AFK emas)
            if "mafia_kill" in acts:
                self.mafia_votes[uid] = None
            else:
                self.actions[uid] = [SKIP, None]
            return True
        if kind not in acts:
            return False
        if kind in NO_TARGET:
            target = None
        elif target not in self.targets(uid, kind):
            return False
        if kind == "mafia_kill":
            self.mafia_votes[uid] = target
        else:
            self.actions[uid] = [kind, target]
        if uid in self.rifle:  # tanlovni almashtirdi
            self.rifle.remove(uid)
        if rifle and kind == "shoot" and self.has_rifle(uid):
            self.rifle.append(uid)
        return True

    def all_acted(self) -> bool:
        for p in self.night_actors():
            acts = self.available_actions(p.uid)
            if not acts:
                continue
            done = self.mafia_votes if "mafia_kill" in acts else self.actions
            if p.uid not in done:
                return False
        return True

    def _mafia_target(self, rng: random.Random, blocked: frozenset = frozenset()) -> tuple[int, int] | None:
        don = self.by_role("don")
        if not don:
            return None
        # Donning so'zi yakuniy: "hech kim" desa, o'ldirilmaydi; tanlagani o'yindan chiqqan bo'lsa - jamoa ovozi
        if don.uid in self.mafia_votes and (self.mafia_votes[don.uid] is None or self._alive(self.mafia_votes[don.uid])):
            t = self.mafia_votes[don.uid]
            return (don.uid, t) if t is not None else None
        votes = [t for u, t in self.mafia_votes.items()
                 if t is not None and u != don.uid and u not in blocked and self.get(u).alive and self._alive(t)]
        if not votes:
            return None
        top = max(votes.count(t) for t in votes)
        return don.uid, rng.choice(sorted({t for t in votes if votes.count(t) == top}))

    def _alive(self, uid: int) -> bool:
        p = self.get(uid)
        return bool(p and p.alive)

    def _use(self, p: Player, item: str, ev: list, pierced: bool = False) -> bool:
        if p.items.get(item, 0) <= 0 or item in p.used:  # nechta bo'lsa ham, bir o'yinda bir marta
            return False
        if p.role == "afsungar" and item in NO_AFSUNGAR:  # o'lsa ham qotilini olib ketadi - himoya kerak emas, yechilmaydi
            return False
        p.items[item] -= 1
        p.used.append(item)
        ev.append(Event("item_used", p.uid, data={"item": item, "pierced": True} if pierced else {"item": item}))
        return True

    def _immune(self, v: Player, kind: str, src: str) -> bool:
        if v.role == "sehrgar":
            return kind in ("mafia_kill", "kill") or (kind == "shoot" and src == "komissar")
        if v.role == "qotil":
            return kind in ("mafia_kill", "hit", "pair")
        return False

    def resolve_night(self) -> list[Event]:
        rng = random.Random(f"{self.seed}:{self.day}:night")
        ev: list[Event] = []
        expected, acted = [p for p in self.alive() if self.available_actions(p.uid)], self.actions.keys() | self.mafia_votes.keys()
        self._track_idle(expected, acted)
        for p in expected:
            if p.uid not in acted:
                p.score -= 2  # tunda harakat qilmadi
        # Tun boshidagi rollar: matnlarda shu ko'rsatiladi (Ovchi jarimasi, Voris o'zgarishidan oldingi holat)
        roles0 = {p.uid: p.role for p in self.players}
        self.bomb = None  # osilgan Afsungar tanlovi faqat shu tun (tanlasa - darhol, blast_now)
        # acts: actor -> (kind, target, harakat egasining roli)
        acts = {u: (k, t, self.get(u).role) for u, (k, t) in self.actions.items()
                if self.get(u).alive and k != SKIP and (t is None or self._alive(t))}
        # uxlatilganlar oldindan: uxlagan mafiyadoshning ovozi ham hisoblanmaydi (Don uxlasa - o'ldirish yo'q, quyida)
        m = self._mafia_target(rng, frozenset(t for k, t, _ in acts.values() if k == "block"))
        if m:
            acts[m[0]] = ("mafia_kill", m[1], "don")

        # 1a. Kezuvchi
        for u, (k, t, _) in acts.items():
            if k == "block":
                ev.append(Event("result", u, t, {"kind": k, "ok": True}))
                if self.get(t).team != self.get(u).team:
                    self.get(u).score += 2
        blocked = {t for k, t, _ in acts.values() if k == "block"}
        don_blocked = bool(m) and m[0] in blocked  # mafiya natijasida sababi aytiladi
        for t in blocked:
            acts.pop(t, None)
            self.get(t).mute_day = self.get(t).slept = self.day  # ertangi kunduzi ovoz ham bermaydi, yozmaydi ham
            ev.append(Event("blocked", t))

        # 1b. Aferist
        mafia_stolen: int | None = None
        for u in [u for u, a in acts.items() if a[0] == "steal"]:
            _, t, _ = acts.pop(u)
            stolen = acts.get(t)
            if stolen and stolen[0] not in ("steal", "sacrifice", "block"):  # uxlatish 1a da bajarilib bo'lgan
                if m and t == m[0] and stolen[0] == "mafia_kill":
                    mafia_stolen = u  # o'g'irlagan Aferist (hujumni o'zi bajaradi)
                del acts[t]
                acts[u] = stolen
                ev.append(Event("stolen", u, t, {"kind": stolen[0]}))
            else:  # o'g'irlaydigan harakat yo'q: qo'li bo'sh (rol ko'rsatilmaydi - Aferist faqat harakat o'g'irlaydi)
                ev.append(Event("steal_empty", u, t))

        # 1b. Qaroqchi (himoyadan oldin: o'g'irlangan qalqon shu tun ishlamaydi)
        for u, (k, t, _) in acts.items():
            if k != "rob":
                continue
            v, thief = self.get(t), self.get(u)
            owned = sorted(i for i, q in v.items.items() if q > 0 and i != "mask" and not i.startswith(PICK))
            what = rng.choice(["dollars", "vote"] + (["item"] if owned else []))
            data = {"what": what}
            if what == "item":
                item = rng.choice(owned)
                v.items[item] -= 1
                thief.items[item] = thief.items.get(item, 0) + 1
                data["item"] = item
            elif what == "vote":
                v.mute_day = self.day
            ev.append(Event("robbed", u, t, data))

        # 2. Himoya
        healed = set()
        for u, (k, t, _) in acts.items():
            if k == "heal":
                healed.add(t)
            elif k in ("guard", "defend"):
                self.guards.append([u, t, k])
                ev.append(Event("result", u, t, {"kind": k, "ok": True}))
        for p in self.players:  # uxlatilgan/o'g'irlangan harakat bajarilmadi - ketma-ket cheklovga kirmaydi
            if p.role in ("doktor", "kezuvchi", "qorovul", "advokat"):
                a = acts.get(p.uid)
                p.last_target = a[1] if a and a[2] == p.role else None

        # 3. Axborot
        visitors: dict[int, list[int]] = {}
        for u, (k, t, _) in acts.items():
            if t is not None:
                visitors.setdefault(t, []).append(u)
        docced: set[int] = set()  # shu tun Hujjat ko'rsatganlar: boshqa tekshiruvda ham Tinch
        collapsed: dict[int, int] = {}  # Konchi -> tunnel raqami (qazishda halok bo'ldi)
        for u, (k, t, _) in acts.items():
            if k == "check":
                if self.get(t).team != self.get(u).team:  # haqiqiy jamoa bo'yicha (Hujjat ballga ta'sir qilmaydi)
                    self.get(u).score += 3
                ev.append(Event("checked", u, t, {"result": self._appear(t, docced, ev, roles0[u])}))
            elif k == "interview":
                ev.append(Event("interview", u, t, {"visitors": [x for x in visitors.get(t, []) if x != u]}))
            elif k == "dig":
                if rng.random() < DIG_DEATH:  # tunnel qulab tushdi
                    if not self._use(self.get(u), "ironshield", ev):
                        collapsed[u] = rng.randint(1, TUNNELS)  # hujumlardan keyin o'ladi (hujum bo'lsa - o'sha xabari)
                        continue
                    ev.append(Event("dig_saved", u))
                dollars, gems = dig_loot(rng)
                ev.append(Event("dug", u, data={"dollars": dollars, "diamonds": gems}))

        # 4. Hujumlar
        attacks: dict[int, list[tuple[int, str, str]]] = {}  # target -> [(actor, kind, src)]
        pairs: dict[int, list[int]] = {}
        for u, (k, t, src) in acts.items():
            if k == "curse":  # la'nat nishonga tegmaydi: shu tun uning oldiga kelganlar (harakati unga) halok bo'ladi
                came = [v for v in visitors.get(t, []) if v != u and acts[v][0] != "curse"]
                for v in came:
                    attacks.setdefault(v, []).append((u, k, src))
                if not came:
                    ev.append(Event("result", u, t, {"kind": "curse_empty", "ok": False}))
            elif k in ATTACKS:
                attacks.setdefault(t, []).append((u, k, src))
            elif k == "pair":
                pairs.setdefault(t, []).append(u)
        for t, us in pairs.items():
            if len(us) >= 2:
                attacks.setdefault(t, []).extend((u, "pair", "aka") for u in us)
            else:
                ev.append(Event("result", us[0], t, {"kind": "pair", "ok": False}))

        for u, (k, t, _) in acts.items():
            if k == "sacrifice":
                p = self.get(u)
                p.alive, p.won = False, True
                ev.append(Event("sacrificed", u))

        # 🔫 Miltiq: Komissarning o'qi (uxlatilmagan/o'g'irlanmagan bo'lsa) hech qanday himoyada to'xtamaydi
        gun = {u for u in self.rifle if acts.get(u, ("",))[0] == "shoot" and self._use(self.get(u), "rifle", ev)}
        self.rifle = []
        deaths: dict[int, list[tuple[int, str, str]]] = {}
        heal_saved: set[int] = set()
        why: dict[int, str] = {}  # nishon omon qolgani sababi: heal / shield / verbena / transformed / gone
        for t, alist in attacks.items():
            v = self.get(t)
            alist = [a for a in alist if a[0] in gun or not self._immune(v, a[1], a[2])]
            if not alist:
                continue
            if not v.alive:  # G'azabkor shu tun o'zini qurbon qildi
                why[t] = "gone"
                continue
            if any(a[0] in gun for a in alist):  # davolash, qalqon, Voris o'zgarishi - hech biri qutqarmaydi
                deaths[t] = alist
                broke = [w for w, on in (("immune", any(self._immune(v, a[1], a[2]) for a in alist)),
                                         ("heal", t in healed)) if on]
                if self._use(v, "shield", ev, pierced=True):  # qalqon ham ketadi (yordam bermagan bo'lsa ham)
                    broke.append("shield")
                if broke:  # o'lganga: himoyasi miltiqqa yordam bera olmadi
                    ev.append(Event("pierced", target=t, data={"by": broke}))
                continue
            if t in healed:
                why[t] = "heal"
                heal_saved.add(t)
                for u, (k, x, _) in acts.items():
                    if k == "heal" and x == t:
                        self.get(u).score += 3
                ev.append(Event("saved", target=t, data={"by": "heal"}))
                continue
            if v.role == "voris" and all(a[1] == "mafia_kill" or (a[1] == "shoot" and a[2] == "komissar") for a in alist):
                v.role = "mafiya" if any(a[1] == "mafia_kill" for a in alist) else "serjant"
                ev.append(Event("transformed", t, data={"role": v.role}))
                why[t] = "transformed"
                continue
            only_bites = all(a[1] == "bite" for a in alist)
            only_killers = all(a[1] in ("kill", "hit") for a in alist)  # 🦺 Qotil / Yollanma qotil
            if only_bites and self._use(v, "verbena", ev):
                why[t] = "verbena"
            elif only_killers and self._use(v, "vest", ev):
                why[t] = "vest"
            elif self._use(v, "shield", ev):
                why[t] = "shield"
            else:
                deaths[t] = alist
                continue
            ev.append(Event("saved", target=t, data={"by": why[t]}))  # guruhga: qaysi himoya qutqargani

        def reason(u: int, t: int) -> str | None:
            """u ning t ga hujumi nega o'tmadi (o'tgan bo'lsa None)."""
            if any(a[0] == u for a in deaths.get(t, ())):
                return None
            mine = [a for a in attacks.get(t, ()) if a[0] == u]
            if mine and all(self._immune(self.get(t), a[1], a[2]) for a in mine):
                return "immune"
            return why.get(t)

        def killer_roles(alist) -> list[str]:
            return list(dict.fromkeys(roles0[u] for u in sorted({a[0] for a in alist})))

        for u, (k, t, _) in acts.items():
            if k == "visit" and t in deaths and u not in deaths:  # o'zi shu tun o'lgan Daydiga xabar yo'q
                killers = sorted({a[0] for a in deaths[t]})
                ev.append(Event("witness", u, t, {"killers": killers, "killer_roles": killer_roles(deaths[t]),
                                                  "roles": [roles0[x] for x in killers]}))

        for t, alist in deaths.items():
            self.get(t).alive = False
            for u in {a[0] for a in alist}:  # dushmanni o'ldirish +3, o'z jamoadoshini -3
                self.get(u).score += 3 if ROLES[roles0[u]].team != ROLES[roles0[t]].team else -3
            ev.append(Event("killed", target=t, data={"by": sorted({a[1] for a in alist}),
                                                      "killers": sorted({a[0] for a in alist}),
                                                      "killer_roles": killer_roles(alist), "role": roles0[t]}))
            for a in alist:
                if a[1] == "rage":
                    self.get(a[0]).kills += 1
        for u, tunnel in collapsed.items():  # hujumdan o'lmagan bo'lsa - tunnel ostida qoldi
            if self.get(u).alive:
                self.get(u).alive = False
                ev.append(Event("collapsed", target=u, data={"tunnel": tunnel, "role": roles0[u]}))

        # 5. Qasos: tunda o'ldirilgan Afsungar kunduzi qotillaridan birini olib ketadi yoki kechiradi (afsungar_take);
        # tanlamasa - osish boshlanganda tasodifiy bittasi (start_voting)
        self.vendetta = []
        for t, alist in deaths.items():
            if self.get(t).role == "afsungar":
                killers = sorted(u for u in {a[0] for a in alist} if self.get(u).alive)
                if killers:
                    self.vendetta = [t, killers]

        # Shaxsiy natijalar: Doktor, Daydi (qotillik bo'lmasa), hujum qilganlar (mafiya ovozi - quyida, jamoaga)
        for u, (k, t, _) in acts.items():
            if k == "heal":  # died: davolanganni 🔫 miltiq o'qi baribir o'ldirdi
                ev.append(Event("result", u, t, {"kind": k, "ok": t in heal_saved, "died": t in deaths}))
            elif k == "visit" and t not in deaths and u not in deaths:  # hujum bo'lib, nishon omon qolgan bo'lsa - shuni ko'radi
                ev.append(Event("result", u, t, {"kind": k, "ok": False, "attacked": t in why}))
        for t, alist in attacks.items():  # ta'sir qilmagan (immunitet) hujum - nishon boshqa sababdan o'lsa ham "omon"
            for u, k, _ in alist:
                if k != "mafia_kill":
                    r = reason(u, t)
                    ev.append(Event("result", u, t, {"kind": k, "ok": r is None and t in deaths, "why": r}))

        # Mafiya ovozining natijasi (sheriklarga) yoki Don umuman tanlamagani (guruhga)
        if m:
            if not self.get(m[1]).alive:  # Don ballni o'ldirish uchun oladi, shu nishonga ovoz bergan sheriklar +2
                for u, x in self.mafia_votes.items():
                    if x == m[1] and u != m[0]:
                        self.get(u).score += 2
            # "killed" - aynan mafiya o'ldirgan bo'lsa (Don uxlab qolgan tunda boshqa birov o'ldirsa - mafiyaniki emas)
            r = "blocked" if don_blocked else "stolen" if mafia_stolen is not None else reason(m[0], m[1])
            killed = r is None and any(a[0] == m[0] for a in deaths.get(m[1], ()))
            data = {"killed": killed, "why": None if killed else r}
            if mafia_stolen is not None:  # nishon baribir o'lishi mumkin - Aferist qo'li bilan: mafiyaga haqiqat aytiladi
                data["stolen_killed"] = any(a[0] == mafia_stolen for a in deaths.get(m[1], ()))
            ev.append(Event("mafia_result", m[0], m[1], data))
        elif self.by_role("don"):
            ev.append(Event("mafia_idle"))

        self.actions, self.mafia_votes = {}, {}
        self.phase = DAY
        self._kick_afk(ev)
        self._after_deaths(ev)
        # Ovchi: o'z tekshiruvi bajarilgan bo'lsa (uxlatilmagan, Aferist olmagan) va ikkalasi tirik - kunduzi o'ldirishi mumkin
        self.hunt = [[u, t] for u, (k, t, src) in acts.items()
                     if k == "check" and src == "ovchi" and self.get(u).role == "ovchi" and self._alive(u) and self._alive(t)]
        self._check_win(ev)
        return ev

    def _revenge(self, afs: int, t: int, ev: list) -> None:
        """Afsungar t ni olib ketadi: himoya ishlamaydi; dushman bo'lsa - tinchlar yutganda o'lgan bo'lsa ham yutadi."""
        v = self.get(t)
        if v.team != TOWN:
            self.get(afs).avenged = True
        if v.alive:
            v.alive = False
            ev.append(Event("revenge", afs, t))
        self._after_deaths(ev)
        self._check_win(ev)

    def afsungar_take(self, uid: int, idx: int | None) -> list[Event] | None:
        """Tunda o'ldirilgan Afsungar kunduzi: idx - qotillar ro'yxatidan biri (olib ketadi), None - kechiradi.
        None qaytsa - mumkin emas (vaqt o'tdi yoki tanlangan qotil allaqachon o'lgan)."""
        if self.phase != DAY or not self.vendetta or self.vendetta[0] != uid:
            return None
        killers = self.vendetta[1]
        if idx is None:
            self.vendetta = []
            return [Event("forgave", uid)]
        if not 0 <= idx < len(killers) or not self._alive(killers[idx]):
            return None
        self.vendetta = []
        ev = [Event("result", uid, killers[idx], {"kind": "blast", "ok": True})]
        self._revenge(uid, killers[idx], ev)
        return ev

    def blast_now(self, uid: int, target: int) -> list[Event] | None:
        """Kunduzi osilgan Afsungar tanlagan odamni shu zahoti olib ketadi (tong kutilmaydi)."""
        if self.phase != NIGHT or self.bomb != uid or target not in self.targets(uid, "blast"):
            return None
        self.bomb = None
        self.actions.pop(uid, None)
        ev = [Event("result", uid, target, {"kind": "blast", "ok": True})]
        self._revenge(uid, target, ev)
        return ev

    def hunter_kill(self, uid: int) -> list[Event] | None:
        """Ovchi kunduzi (osish boshlanguncha) tongda roli ochilgan nishonni o'ldiradi; himoya ishlamaydi.
        Tinch aholi bo'lsa - HUNT_FINE oralig'ida tasodifiy jarima (pul o'sha o'yinchiga: runner/db). None - mumkin emas."""
        pair = next((x for x in self.hunt if x[0] == uid), None)
        if (self.phase != DAY or not pair or not self._alive(uid) or not self._alive(pair[1])
                or self.get(uid).role != "ovchi"):
            return None
        self.hunt.remove(pair)
        v = self.get(pair[1])
        v.alive = False
        town = v.team == TOWN and not self.sideless  # paralar va Oq-Qora o'yinida jarima yo'q
        fine = random.Random(f"{self.seed}:{self.day}:hunt").randint(*HUNT_FINE) if town else 0
        self.get(uid).score += -3 if town else 3
        ev = [Event("hunted", uid, v.uid, {"role": v.role, "fine": fine})]
        self._after_deaths(ev)
        self._check_win(ev)
        return ev

    def _appear(self, t: int, docced: set, ev: list, by: str = "") -> str:
        """Tekshiruvda ko'rinadigan rol: aniq rol; Hujjat va Sotqin - Tinch aholi.
        Hujjat faqat mafiya va yakka rollarda sarflanadi: tinch aholiga yashirinish kerak emas.
        Ovchiga Hujjat umuman ishlamaydi (sarflanmaydi ham); Sotqin unga ham ishlaydi."""
        v = self.get(t)
        if v.role == "sotqin":
            return "tinch"
        if by == "ovchi":
            return v.role
        if t in docced:
            return "tinch"
        if v.team != TOWN and self._use(v, "doc", ev):
            docced.add(t)
            return "tinch"
        return v.role

    def partner(self, uid: int) -> Player | None:
        return self.get(self.pairs[uid]) if uid in self.pairs else None

    def _after_deaths(self, ev: list) -> None:
        changed = True
        while changed:  # Aka/Uka va juftlar zanjiri: bittasining o'limi boshqasini ham olib ketishi mumkin
            changed = False
            if not self.bros:  # birinchi o'limdan oldin (rol tanlash/almashishdan keyin) eslab qolinadi
                self.bros = [p.uid for p in self.players if p.role in ("aka", "uka")]
            bros = [self.get(u) for u in self.bros]
            if len(bros) == 2 and bros[0].alive != bros[1].alive:
                b = bros[0] if bros[0].alive else bros[1]
                b.alive, changed = False, True
                ev.append(Event("linked", target=b.uid))
            for p in self.players:
                if not p.alive and (q := self.partner(p.uid)) and q.alive:
                    q.alive, changed = False, True  # 💔 jufti bilan birga o'yindan chiqadi
                    ev.append(Event("heartbreak", p.uid, q.uid))
        if not self.by_role("komissar") and (s := self.by_role("serjant")):
            s.role = "komissar"
            ev.append(Event("promoted", s.uid, data={"role": "komissar"}))
        if not self.by_role("don"):
            # o'zi o'ldira oladiganlar Don bo'lmaydi (2026-11-25, egasi talabi): Aka-Uka birgalikdagi hujumi, Yollanma
            # o'z hujumi bilan davom etadi - Don bo'lsa mafiya bir kechalik o'ldirishdan ayrilardi.
            # navbat: Mafiya -> Advokat -> Jurnalist -> boshqalar
            heir = {"mafiya": 0, "advokat": 1, "jurnalist": 2}
            mafia = sorted((p for p in self.alive() if p.team == MAFIA and p.role not in ("aka", "uka", "yollanma")),
                           key=lambda p: heir.get(p.role, 4))
            if mafia:
                mafia[0].role = "don"
                ev.append(Event("promoted", mafia[0].uid, data={"role": "don"}))

    # ---------- kun ----------
    def start_voting(self) -> list[Event]:
        ev: list[Event] = []
        if self.vendetta:  # Afsungar kun oxirigacha tanlamadi - qotillaridan biri baribir ketadi
            afs, killers = self.vendetta
            alive = [u for u in killers if self._alive(u)]
            self.vendetta = []
            if alive:
                t = random.Random(f"{self.seed}:{self.day}:vendetta").choice(alive)
                ev.append(Event("result", afs, t, {"kind": "vendetta_auto", "ok": True}))
                self._revenge(afs, t, ev)
        if self.phase == FINISHED:
            return ev
        self.phase, self.votes, self.vote_log = VOTING, {}, []
        self.hunt = []  # Ovchi faqat osish boshlanguncha o'ldira oladi
        return ev

    def can_vote(self, uid: int) -> bool:
        p = self.get(uid)
        return bool(p and p.alive and p.mute_day != self.day and self.phase == VOTING)

    def cast_vote(self, voter: int, target: int | None) -> bool:
        if not self.can_vote(voter):
            return False
        if target is not None and (target == voter or not (t := self.get(target)) or not t.alive):
            return False
        self.votes[voter] = target
        self.vote_log.append([voter, target])
        return True

    def resolve_vote(self) -> list[Event]:
        ev: list[Event] = []
        # AFK faqat tungi vazifasi bor rollarda sanaladi (resolve_night): ovoz bermaslik AFK emas
        # /leave yoki guruhdan chiqish: o'lgan ovoz beruvchi ham, o'lgan nomzod ham hisobga olinmaydi
        self.votes = {v: t for v, t in self.votes.items() if self._alive(v) and (t is None or self._alive(t))}
        tally: dict = {}
        for v, t in self.votes.items():
            if t is not None:  # "hech kimga" - ovoz bermagan bilan teng, nomzodlar bilan raqobat qilmaydi
                tally[t] = tally.get(t, 0) + (2 if self.get(v).role == "janob" else 1)
        top = max(tally.values(), default=0)
        leaders = [t for t, c in tally.items() if c == top]
        for p in self.alive():  # dushmanga ovoz +1 (osilsa _hang yana +1); ovoz bermaslik -1 ("hech kimga" - ovoz)
            if p.uid not in self.votes:
                p.score -= 1 if p.mute_day != self.day else 0
            elif (t := self.votes[p.uid]) is not None and self.get(t).team != p.team:
                p.score += 1
        if len(leaders) != 1:  # hech kimga ovoz yo'q yoki eng ko'p ovozda teng - osilmaydi
            ev.append(Event("no_hang"))
        elif self.confirm:  # Qorovul/Advokat himoyasi tasdiqdan keyin (resolve_confirm): avval 👍/👎 chiqadi (egasining talabi)
            self.candidate, self.confirms, self.phase = leaders[0], {}, CONFIRM
            ev.append(Event("candidate", target=leaders[0], data={"votes": top}))
            return ev
        elif self._guard_save(leaders[0], {}, ev):
            pass
        elif self._hang(leaders[0], {"votes": top}, ev):
            return ev
        return self._end_day(ev)

    def can_confirm(self, uid: int) -> bool:
        p = self.get(uid)
        return bool(p and p.alive and self.phase == CONFIRM and uid != self.candidate and p.mute_day != self.day)

    def cast_confirm(self, uid: int, yes: bool) -> bool:
        if not self.can_confirm(uid):
            return False
        self.confirms[uid] = bool(yes)
        return True

    def confirm_tally(self) -> tuple[int, int]:
        """(👍, 👎) - Janob ovozi 2 ta."""
        w = lambda u: 2 if self.get(u).role == "janob" else 1
        live = {u: c for u, c in self.confirms.items() if self._alive(u)}  # chiqib ketganning ovozi yo'q
        return (sum(w(u) for u, c in live.items() if c), sum(w(u) for u, c in live.items() if not c))

    def resolve_confirm(self) -> list[Event]:
        ev: list[Event] = []
        yes, no = self.confirm_tally()
        t, self.candidate = self.candidate, None
        if not self._alive(t):  # nomzod o'yindan chiqib ketgan: osish yo'q, chiqqani allaqachon e'lon qilingan
            return self._end_day(ev)
        if yes > no:  # faqat 👍 ko'p bo'lsa osiladi; teng (0:0 ham) yoki 👎 ko'p - rahm
            if self._guard_save(t, {"yes": yes, "no": no}, ev):  # rozi bo'lishdi, lekin himoyachisi qutqardi
                pass
            elif self._hang(t, {"votes": yes, "yes": yes, "no": no}, ev):
                return ev
        else:
            ev.append(Event("spared", target=t, data={"yes": yes, "no": no}))
        return self._end_day(ev)

    def _guard_save(self, t: int, data: dict, ev: list) -> bool:
        """Tunda himoyalangan odam osilmaydi (Qorovul, Advokat). Jamoadoshini qutqargan himoyachiga +3."""
        by = [[u, k] for u, x, k in self.guards if x == t]  # k: kimning himoyasi (Aferist o'g'irlagan bo'lsa ham)
        if not by:
            return False
        for p in (self.get(u) for u, _ in by):
            if p.role in ("qorovul", "advokat") and p.team == self.get(t).team:
                p.score += 3
        ev.append(Event("guard_saved", target=t, data={**data, "by": by}))
        return True

    def _hang(self, t: int, data: dict, ev: list) -> bool:
        """Osish. True qaytarsa, o'yin shu zahoti tugadi (Podshoh)."""
        v = self.get(t)
        if v.role != "tulki" and self._use(v, "votesave", ev):  # Tulki osilib yutadi; ⚖️ Ovoz himoyasi: bir marta osilishdan saqlaydi, guruhga e'lon qilinadi
            ev.append(Event("vote_saved", target=t))
            return False
        v.alive = False
        if self._use(v, "mask", ev):  # 🎭 Maska faqat osilganda: guruhga roli ochilmaydi (o'yin oxirigacha)
            data = {**data, "masked": True}
        if v.role == "afsungar":  # tun boshida bir kishini tanlaydi - u darhol o'ladi (blast_now)
            self.bomb = t
        if v.role == "suitsid":  # maqsadi - kunduzi osilish (Oq-Qora / paralar o'yinida shaxsiy g'alaba yo'q: _finish)
            v.won = True
            if not data.get("masked") and not self.sideless:
                ev.append(Event("suitsid_won", target=t))
        for u, x in self.votes.items():  # dushmanni osishga ovoz jami +2 (+1 resolve_vote'da), jamoadoshni -1
            if x == t:
                self.get(u).score += 1 if self.get(u).team != v.team else -1
        ev.append(Event("hanged", target=t, data={**data, "role": v.role}))
        if v.role == "podshoh" and not self.sideless:
            self.guards = []
            self._after_deaths(ev)  # jufti ham chiqadi - g'oliblar qatoriga tushmasin
            self._finish(MAFIA, ev, podshoh=True)
            return True
        if v.role == "tulki":
            v.won = True
            first = next((u for u, x in self.vote_log if x == t and self.votes.get(u) == t and self._alive(u)), None)
            if first is not None:  # tasdiq bosqichida ovoz beruvchilar chiqib ketgan bo'lishi mumkin
                self.get(first).alive = False
                ev.append(Event("tulki", t, first))
        return False

    def _end_day(self, ev: list) -> list[Event]:
        self.day += 1
        self.phase = NIGHT
        for p in self.alive():
            p.score += 1  # yana bir kun omon qoldi
            p.days += 1
        self._kick_afk(ev)
        self._after_deaths(ev)
        self.guards = []
        self._check_win(ev)
        return ev

    def _track_idle(self, expected: list[Player], acted) -> None:
        for p in expected:
            p.idle = 0 if p.uid in acted else p.idle + 1

    def _kick_afk(self, ev: list) -> None:
        for p in self.alive():
            if self.afk_limit and p.idle >= self.afk_limit:
                p.alive, p.afk = False, True
                ev.append(Event("afk", target=p.uid))

    def kill_player(self, uid: int) -> list[Event]:
        """O'yinchi guruhdan chiqdi yoki /leave qildi."""
        ev: list[Event] = []
        p = self.get(uid)
        if p and p.alive and self.phase != FINISHED:
            p.alive = False
            ev.append(Event("left", target=uid))
            self._after_deaths(ev)
            self._check_win(ev)
        return ev

    # ---------- g'alaba ----------
    def _check_win(self, ev: list) -> None:
        if self.phase == FINISHED:
            return
        alive = self.alive()
        killers = [p for p in alive if p.role in ("qotil", "vampir", "gazabkor")]  # tirik ekan tinch aholi yutmaydi
        mafia = [p for p in alive if p.team == MAFIA]
        if self.sides:  # ⚪⚫ bir jamoaning hammasi o'lsa - ikkinchisi yutadi
            left = {self.sides.get(p.uid) for p in alive}
            if not left:
                w = DRAW
            elif len(left) == 1:
                w = left.pop()
            elif self.day > self.max_days:
                w = DRAW
            else:
                return
            return self._finish(w, ev)
        if self.couple_mode:  # faqat juftlar: hamma tirik - bitta juft bo'lsa, o'sha yutadi
            if not alive:
                w = DRAW
            elif len(alive) <= 2 and all(p.uid in (alive[0].uid, self.pairs.get(alive[0].uid)) for p in alive):
                w = COUPLE
            elif self.day > self.max_days:
                w = DRAW
            else:
                return
            return self._finish(w, ev)
        if not alive:
            w = DRAW
        elif len(alive) == 2 and self.pairs.get(alive[0].uid) == alive[1].uid:
            w = COUPLE  # sevgi hamma narsadan ustun: tomonidan qat'i nazar
        elif len(alive) <= 2 and killers:
            w = killers[0].role
        elif not mafia and not killers:
            w = TOWN
        elif mafia and len(mafia) >= len(alive) - len(mafia) and not killers:
            w = MAFIA
        elif self.day > self.max_days:
            w = DRAW
        else:
            return
        self._finish(w, ev)

    def _finish(self, w: str, ev: list, podshoh: bool = False) -> None:
        """G'olib jamoadan faqat tiriklar yutadi. O'lib yutganlar (Suitsid, Tulki, G'azabkor) won=True ni
        o'limi paytida oladi va u saqlanadi."""
        self.winner, self.phase = w, FINISHED
        if self.sides:  # g'olib jamoaning hammasi (o'liklar ham); rollarning shaxsiy g'alabasi yo'q
            for p in self.players:
                p.won = self.sides.get(p.uid) == w
                p.score += 2 if p.alive else 0
            ev.append(Event("game_over", data={"winner": w, "winners": [p.uid for p in self.players if p.won]}))
            return
        if self.couple_mode:  # o'lib yutish (Suitsid, Tulki...) yo'q: faqat oxirgi tirik juft
            for p in self.players:
                p.won = w == COUPLE and p.alive
                p.score += 2 if p.alive else 0
            ev.append(Event("game_over", data={"winner": w, "winners": [p.uid for p in self.players if p.won]}))
            return
        for p in self.players:
            if not p.alive:
                p.won = p.won or (w == TOWN and p.avenged)
                continue
            p.score += 2  # oxirigacha tirik
            if w == COUPLE:
                p.won = True
            elif w == TOWN and p.team == TOWN:
                p.won = True
            elif w == MAFIA and (p.team == MAFIA or p.role == "sotqin" or (podshoh and p.team == NEUTRAL)):
                p.won = True
            elif p.role == w:
                p.won = True
            if p.role in ("konchi", "sehrgar", "aferist", "qaroqchi"):
                p.won = True
        ev.append(Event("game_over", data={"winner": w, "winners": [p.uid for p in self.players if p.won]}))
