import json
import random

import pytest

from mafia_zone.engine.game import COUPLE, DAY, FINISHED, MAX_DAYS, VOTING, Game, Player
from mafia_zone.engine.roles import MAFIA, ROLES, TOWN
from mafia_zone.engine.setup import deal


def mk(*roles, **items):
    """mk('don', 'doktor', ...) -> uid 1, 2, ... ; items: p3={'shield': 1}"""
    ps = [Player(i + 1, f"p{i + 1}", r, items=items.get(f"p{i + 1}", {})) for i, r in enumerate(roles)]
    return Game(1, 42, ps, afk_limit=0)


def kinds(ev):
    return [e.kind for e in ev]


def night(g, *acts):
    if g.phase == DAY:  # kunni ovozsiz o'tkazib yuborish
        g.start_voting()
        g.resolve_vote()
    if g.day == 1 and any(k == "shoot" for _, k, _ in acts):  # 1-tunda Komissar otmaydi - sahna 2-tunga
        g.day = 2
    for uid, kind, target in acts:
        assert g.submit(uid, kind, target), (uid, kind, target)
    return g.resolve_night()


def test_komissar_only_checks_first_night():
    """1-tun: Komissar faqat tekshiradi (otish tugmasi yo'q, submit ham rad etadi); 2-tundan - tekshirish yoki otish."""
    g = mk("komissar", "don", "tinch", "tinch", "tinch")
    assert g.available_actions(1) == ["check"] and not g.submit(1, "shoot", 2)
    assert g.submit(1, "check", 2)
    g.resolve_night()
    g.start_voting()
    g.resolve_vote()
    assert g.day == 2 and g.available_actions(1) == ["check", "shoot"] and g.submit(1, "shoot", 2)
    g = mk("komissar", "don", "serjant", "tinch", "tinch")
    g.day = 2  # Serjant otish ro'yxatida yo'q (tekshirishda bor)
    assert 3 not in g.targets(1, "shoot") and 3 in g.targets(1, "check") and not g.submit(1, "shoot", 3)
    g = mk("komissar", "don", "tinch", "tinch", "tinch")
    g.couple_mode = True  # 💞 paralar o'yini: 1-tundan tekshirish ham, otish ham
    assert g.day == 1 and g.available_actions(1) == ["check", "shoot"] and g.submit(1, "shoot", 2)


def vote(g, *pairs):
    g.start_voting()
    for v, t in pairs:
        assert g.cast_vote(v, t), (v, t)
    return g.resolve_vote()


# ---------- taqsimot ----------
# balans (2026-10): tinch aholi 60% yutardi - mafiya ~1/4 dan biroz ko'p
MAFIA_COUNT = {4: 1, 5: 1, 6: 2, 7: 2, 8: 2, 9: 2, 10: 3, 11: 3, 12: 3, 13: 3, 14: 4, 17: 4, 18: 5, 21: 5, 60: 15}
@pytest.mark.parametrize("n", range(4, 61))
def test_deal(n):
    for seed in range(30):
        r = deal(n, random.Random(seed))
        assert len(r) == n
        assert r.count("don") == 1 and r.count("komissar") == 1
        assert sum(ROLES[x].team == MAFIA for x in r) == MAFIA_COUNT.get(n, max(1, (n + 2) // 4))
        assert ("podshoh" not in r) or "qorovul" in r
        assert ("aka" in r) == ("uka" in r)
        assert all(x in ROLES for x in r)
        # balans: kichik o'yin bir zarbada tugamasin, katta o'yinda bo'sh Tinch kam bo'lsin
        assert n > 7 or not {"afsungar", "suitsid", "podshoh"} & set(r)
        assert n >= 12 or not {"qotil", "gazabkor", "sehrgar", "vampir"} & set(r)
        assert not 30 <= n <= 40 or r.count("tinch") <= 6  # 40+ da takrorlanadiganlar tugaydi
        assert all(r.count(x) == 1 for x in set(r) - {"tinch", "mafiya", "daydi", "kezuvchi", "ovchi", "janob"})


def test_deal_disabled():
    for seed in range(50):
        r = deal(20, random.Random(seed), frozenset({"qotil", "doktor", "aka"}))
        assert not {"qotil", "doktor", "aka", "uka"} & set(r)


# ---------- tun ----------
def test_mafia_kill_and_doctor_save():
    g = mk("don", "doktor", "tinch", "tinch", "tinch")
    ev = night(g, (1, "mafia_kill", 3), (2, "heal", 3))
    assert g.get(3).alive and "saved" in kinds(ev)
    ev = night(g, (1, "mafia_kill", 3))
    assert not g.get(3).alive


def _next_night(g):
    g.start_voting()
    g.resolve_vote()


def test_doctor_heals_others_on_consecutive_nights():
    """Boshqalarni ketma-ket tunlarda ham davolay oladi."""
    g = mk("don", "doktor", "tinch", "tinch", "tinch")
    night(g, (2, "heal", 3))
    _next_night(g)
    assert 3 in g.targets(2, "heal") and g.submit(2, "heal", 3)


def test_doctor_cannot_heal_self_two_nights_in_a_row():
    """O'zini ketma-ket 2 tun davolay olmaydi; bir tun oralab - yana mumkin."""
    g = mk("don", "doktor", "tinch", "tinch", "tinch")
    night(g, (2, "heal", 2))
    _next_night(g)
    assert 2 not in g.targets(2, "heal") and not g.submit(2, "heal", 2)
    night(g, (2, "heal", 3))
    _next_night(g)
    assert 2 in g.targets(2, "heal") and g.submit(2, "heal", 2)


def test_kezuvchi_blocks_don():
    g = mk("don", "kezuvchi", "tinch", "tinch", "tinch")
    ev = night(g, (1, "mafia_kill", 3), (2, "block", 1))
    assert g.get(3).alive and "blocked" in kinds(ev)


def test_don_absent_mafia_majority():
    g = mk("don", "mafiya", "mafiya", "tinch", "tinch", "tinch", "tinch", "tinch")
    night(g, (2, "mafia_kill", 4), (3, "mafia_kill", 4))
    assert not g.get(4).alive


def test_afsungar_takes_don_and_mafiya_promoted():
    """Tunda o'ldirilgan Afsungar kunduzi qotilini (faqat roli ko'rinadi) tanlab olib ketadi."""
    g = mk("don", "mafiya", "afsungar", "tinch", "tinch", "tinch", "tinch")
    night(g, (1, "mafia_kill", 3))
    assert not g.get(3).alive and g.get(1).alive and g.vendetta == [3, [1]]  # tongda hali hech kim ketmadi
    assert g.afsungar_take(5, 0) is None and g.afsungar_take(3, 7) is None  # boshqa odam / yo'q tugma
    ev = g.afsungar_take(3, 0)
    assert not g.get(1).alive and any(e.kind == "revenge" and e.uid == 3 and e.target == 1 for e in ev)
    assert g.get(2).role == "don" and "promoted" in kinds(ev) and g.get(3).avenged
    assert g.vendetta == [] and g.afsungar_take(3, 0) is None  # bir marta


def test_afsungar_may_forgive_or_loses_choice_at_voting():
    g = mk("don", "mafiya", "afsungar", "tinch", "tinch", "tinch", "tinch")
    night(g, (1, "mafia_kill", 3))
    assert [e.kind for e in g.afsungar_take(3, None)] == ["forgave"] and g.get(1).alive and not g.get(3).avenged
    g = mk("don", "mafiya", "afsungar", "tinch", "tinch", "tinch", "tinch")
    night(g, (1, "mafia_kill", 3))
    ev = g.start_voting()  # kun oxirigacha tanlamadi - qotil baribir ketadi
    assert not g.get(1).alive and any(e.kind == "revenge" and e.target == 1 for e in ev) and g.phase == VOTING
    assert any(e.kind == "result" and e.data["kind"] == "vendetta_auto" for e in ev)
    assert g.afsungar_take(3, 0) is None  # osish boshlangach - kech


def test_don_heir_order():
    """Don o'lsa navbat: Mafiya -> Advokat -> Jurnalist (o'yin raqamidan qat'i nazar); Aka/Uka va Yollanma - hech qachon
    (o'zlari o'ldira oladi, o'z hujumi bilan davom etadi)."""
    for roles, heir in ((("don", "jurnalist", "advokat", "yollanma", "mafiya"), 5),
                        (("don", "jurnalist", "advokat", "yollanma", "aka"), 3),
                        (("don", "jurnalist", "uka", "advokat", "aka"), 4),
                        (("don", "jurnalist", "aka", "uka", "tinch"), 2),
                        (("don", "yollanma", "jurnalist", "tinch", "tinch"), 3)):
        g = mk(*roles, "tinch", "tinch", "tinch", "tinch", "tinch")
        g.get(1).alive = False
        g._after_deaths([])
        assert g.get(heir).role == "don" and sum(p.role == "don" for p in g.alive()) == 1, roles


def test_yollanma_alone_keeps_hitting_without_don():
    g = mk("don", "yollanma", "komissar", "sehrgar", "tinch", "tinch", "tinch", "tinch")
    g.get(1).alive = False
    g._after_deaths([])
    assert g.get(2).role == "yollanma" and not g.by_role("don") and g.available_actions(2) == ["hit"]
    ev = night(g, (2, "hit", 4))  # Sehrgarga Don o'qi o'tmaydi, Yollanmaniki o'tadi
    assert not g.get(4).alive and "mafia_idle" not in kinds(ev)


def test_afsungar_wins_with_town_after_revenge():
    g = mk("don", "afsungar", "tinch", "tinch")
    night(g, (1, "mafia_kill", 2))
    g.afsungar_take(2, 0)
    assert g.winner == TOWN and g.get(2).won  # Donni olib ketdi - o'lgan bo'lsa ham yutadi


def test_afsungar_no_choice_when_killer_already_dead():
    g = mk("don", "afsungar", "komissar", "tinch", "tinch")
    night(g, (1, "mafia_kill", 2), (3, "shoot", 1))  # Don Afsungarni o'ldirdi, Komissar Donni otdi - bir tunda
    assert g.winner == TOWN and g.vendetta == [] and not g.get(2).won  # olib ketadigan qotil qolmadi


def test_hanged_afsungar_takes_chosen_one_at_once():
    g = mk("don", "mafiya", "afsungar", "doktor", "tinch", "tinch", "tinch")
    night(g)
    vote(g, (1, 3), (2, 3), (5, 3))
    assert not g.get(3).alive and g.phase != FINISHED
    assert g.available_actions(3) == ["blast"] and 3 not in g.targets(3, "blast") and 1 in g.targets(3, "blast")
    assert g.submit(4, "heal", 2) and not g.all_acted()  # o'lgan Afsungar ham kutiladi
    assert g.blast_now(3, 3) is None and g.blast_now(5, 2) is None
    ev = g.blast_now(3, 2)  # shu zahoti - tong kutilmaydi, Doktor ham saqlay olmaydi
    assert not g.get(2).alive and any(e.kind == "revenge" and e.uid == 3 and e.target == 2 for e in ev)
    assert g.get(3).avenged and g.available_actions(3) == [] and g.blast_now(3, 1) is None  # bir marta
    night(g, (4, "heal", 5))
    assert not g.get(2).alive


def test_hanged_afsungar_may_skip_and_wins_with_town():
    g = mk("don", "afsungar", "tinch", "tinch", "tinch")
    night(g)
    vote(g, (1, 2), (3, 2))
    night(g, (2, "skip", None))
    assert all(p.alive for p in g.players if p.uid != 2) and g.available_actions(2) == []
    g = mk("don", "afsungar", "tinch", "tinch", "tinch")
    night(g)
    vote(g, (3, 2), (4, 2))
    g.blast_now(2, 1)
    assert g.winner == TOWN and g.get(2).won


def test_afsungar_loses_when_mafia_wins():
    g = mk("don", "mafiya", "afsungar", "tinch")
    night(g, (1, "mafia_kill", 3))
    assert g.winner == MAFIA and not g.get(3).won


def test_suitsid():
    """Suitsid faqat kunduzi osilsa yutadi; tunda o'lsa - oddiy o'lim (hech kimni olib ketmaydi)."""
    g = mk("don", "mafiya", "suitsid", "tinch", "tinch", "tinch", "tinch")
    night(g, (1, "mafia_kill", 3))
    assert not g.get(3).alive and g.get(1).alive and not g.get(3).won
    g = mk("don", "mafiya", "suitsid", "tinch", "tinch", "tinch", "tinch")
    night(g)
    ev = vote(g, (1, 3), (2, 3), (4, 3))
    assert not g.get(3).alive and g.get(3).won and "suitsid_won" in kinds(ev)


def test_voris_transforms():
    g = mk("don", "voris", "tinch", "tinch", "tinch", "tinch")
    night(g, (1, "mafia_kill", 2))
    assert g.get(2).alive and g.get(2).role == "mafiya"
    g = mk("don", "voris", "komissar", "tinch", "tinch", "tinch")
    night(g, (3, "shoot", 2))
    assert g.get(2).alive and g.get(2).role == "serjant"


def test_sehrgar_immunity():
    g = mk("don", "sehrgar", "komissar", "yollanma", "tinch", "tinch", "tinch", "tinch")
    night(g, (1, "mafia_kill", 2), (3, "shoot", 2))
    assert g.get(2).alive
    night(g, (4, "hit", 2))
    assert not g.get(2).alive


def test_qotil_immune_to_mafia():
    g = mk("don", "qotil", "tinch", "tinch", "tinch", "tinch")
    night(g, (1, "mafia_kill", 2), (2, "kill", 3))
    assert g.get(2).alive and not g.get(3).alive


def test_advokat_defends_from_hanging():
    """Advokat (2026-12-18, egasining talabi): istalgan odamni dordan oqlab oladi, rolini yashirmaydi; kim qutqargani aniq aytiladi."""
    from mafia_zone import texts
    for confirm in (False, True):
        g = mk("don", "advokat", "komissar", "qorovul", *["tinch"] * 5)
        g.confirm = confirm
        assert set(g.targets(2, "defend")) == set(range(1, 10))  # hamma chiqadi, faqat mafiya emas
        ev = night(g, (2, "defend", 1), (3, "check", 1), (4, "guard", 5))
        assert [e.data["result"] for e in ev if e.kind == "checked"] == ["don"]  # Komissar haqiqiy rolni ko'radi
        g = Game.from_dict(json.loads(json.dumps(g.to_dict())))
        s = g.get(2).score
        ev = vote(g, (3, 1), (5, 1), (6, 1))
        if confirm:
            for u in (3, 5, 6):
                g.cast_confirm(u, True)
            ev = g.resolve_confirm()
        assert g.get(1).alive and g.get(2).score == s + 3 - 1 + 1  # qutqardi, ovoz bermadi, kun omon qoldi
        pub, priv = texts.morning(g, ev)
        line = next(t for t in pub if "dordan" in t)
        assert texts.role("advokat") in line and texts.role("qorovul") not in line
        assert [u for u, t in priv if "qutqardingiz" in t] == [2]
        assert 1 not in g.targets(2, "defend") and 2 in g.targets(2, "defend")  # ketma-ket 2 tun bir odam - yo'q
        night(g)
        vote(g, (3, 1), (5, 1), (6, 1))
        if confirm:
            g.cast_confirm(3, True)
            g.resolve_confirm()
        assert not g.get(1).alive  # himoya bir kunlik


def test_rope_save_names_the_right_saver():
    from mafia_zone import texts
    q, a = texts.role("qorovul"), texts.role("advokat")
    for acts, who in (([(4, "guard", 5)], {q}), ([(2, "defend", 5)], {a}), ([(4, "guard", 5), (2, "defend", 5)], {q, a}),
                      ([(2, "defend", 5), (6, "steal", 2)], {a})):  # Aferist o'g'irlasa ham - Advokatning himoyasi
        g = mk("don", "advokat", "komissar", "qorovul", "tinch", "aferist", *["tinch"] * 4)
        night(g, *acts)
        line = next(t for t in texts.morning(g, vote(g, (1, 5), (3, 5)))[0] if "dordan" in t)
        assert g.get(5).alive and {r for r in (q, a) if r in line} == who, acts
    g = mk("don", "advokat", "qorovul", *["tinch"] * 5)
    night(g, (3, "guard", 4))
    d = g.to_dict()
    del d["guards"]
    g = Game.from_dict({**d, "guarded": 4})  # yangilanishdan oldin saqlangan o'yin
    line = texts.morning(g, vote(g, (1, 4), (2, 4)))[0][0]
    assert g.get(4).alive and q in line and a not in line


def test_doc_disguise():
    g = mk("don", "advokat", "komissar", "tinch", "tinch", "tinch", "tinch", p1={"doc": 1})
    ev = night(g, (3, "check", 1))
    assert [e.data["result"] for e in ev if e.kind == "checked"] == ["tinch"] and "item_used" in kinds(ev)
    ev = night(g, (3, "check", 1))
    assert [e.data["result"] for e in ev if e.kind == "checked"] == ["don"]  # aniq rol


def test_sotqin_looks_town():
    g = mk("don", "sotqin", "komissar", "tinch", "tinch")
    ev = night(g, (3, "check", 2))
    assert ev[0].data["result"] == "tinch"


def test_aka_uka_pair_and_link():
    g = mk("don", "aka", "uka", "tinch", "tinch", "tinch", "tinch", "tinch", "tinch", "tinch", "tinch", "tinch")
    night(g, (2, "pair", 5), (3, "pair", 5))
    assert not g.get(5).alive
    night(g, (2, "pair", 6), (3, "pair", 7))
    assert g.get(6).alive and g.get(7).alive
    vote(g, (4, 2), (6, 2), (7, 2))
    assert not g.get(2).alive and not g.get(3).alive


def test_aka_uka_never_become_don_and_keep_pair_attack():
    """Aka-Uka bir butun: Don o'lib, mafiyadan faqat ular qolsa - Don bo'lmaydi, birga hujum qilishda davom etadi."""
    g = mk("don", "aka", "uka", "komissar", "tinch", "tinch", "tinch", "tinch", "tinch")
    night(g, (4, "shoot", 1))
    assert g.get(2).role == "aka" and g.get(3).role == "uka" and not g.by_role("don")
    assert g.phase != FINISHED  # mafiya tugamadi
    night(g, (2, "pair", 5), (3, "pair", 5))  # keyingi tunda birga hujum
    assert not g.get(5).alive
    night(g, (4, "shoot", 3))
    assert not g.get(3).alive and not g.get(2).alive  # bog'lanish qoladi
    g = Game.from_dict(json.loads(json.dumps(g.to_dict())))  # saqlanib qayta yuklansa ham
    assert g.bros == [2, 3]


def test_vampir_and_verbena():
    g = mk("don", "vampir", "tinch", "tinch", "tinch", "tinch", p3={"verbena": 1})
    night(g, (2, "bite", 3))
    assert g.get(3).alive
    night(g, (2, "bite", 3))
    assert not g.get(3).alive


def test_shield():
    g = mk("don", "tinch", "tinch", "tinch", "tinch", p2={"shield": 1})
    night(g, (1, "mafia_kill", 2))
    assert g.get(2).alive and g.get(2).items["shield"] == 0


def test_item_works_once_per_game():
    """5 ta qalqon bo'lsa ham bir o'yinda faqat bir marta ishlaydi; qolgani o'yindan keyinga qoladi."""
    g = mk("don", "tinch", "tinch", "tinch", "tinch", "tinch", "tinch", p2={"shield": 5})
    night(g, (1, "mafia_kill", 2))
    assert g.get(2).alive and g.get(2).items["shield"] == 4
    g = Game.from_dict(g.to_dict())  # saqlash/tiklashdan keyin ham eslab qoladi
    g.phase = "night"
    ev = night(g, (1, "mafia_kill", 2))
    assert not g.get(2).alive and g.get(2).items["shield"] == 4 and "item_used" not in [e.kind for e in ev]


def test_aferist_steals_kill_and_check():
    g = mk("don", "aferist", "tinch", "tinch", "tinch", "tinch", "komissar", "tinch")
    ev = night(g, (1, "mafia_kill", 3), (2, "steal", 1))
    assert not g.get(3).alive and "stolen" in kinds(ev)
    ev = night(g, (7, "check", 1), (2, "steal", 7))
    checked = [e for e in ev if e.kind == "checked"]
    assert checked[0].uid == 2 and checked[0].data["result"] == "don"


def test_ovchi_checks_at_night_and_kills_by_day():
    """Ovchi tunda faqat tanlaydi (otish yo'q); tongda roli ochiladi; kunduzi osishgacha o'ldirishi mumkin."""
    from mafia_zone import texts
    from mafia_zone.engine.game import HUNT_FINE
    g = mk("don", "ovchi", "mafiya", "tinch", "tinch", "tinch", "tinch", "tinch")
    assert g.available_actions(2) == ["check"]
    ev = night(g, (2, "check", 3), (1, "mafia_kill", 8))
    assert g.get(3).alive and g.hunt == [[2, 3]]  # tunda hech kim otilmadi
    assert next(e for e in ev if e.kind == "checked").data["result"] == "mafiya"
    _, priv = texts.morning(g, ev)
    assert not any(u == 2 and "Tekshiruv" in t for u, t in priv)  # Ovchiga tugmali alohida xabar (runner)
    assert g.hunter_kill(4) is None  # Ovchi emas
    hev = g.hunter_kill(2)
    assert not g.get(3).alive and hev[0].kind == "hunted" and hev[0].data == {"role": "mafiya", "fine": 0}
    assert g.hunter_kill(2) is None and not g.hunt  # bir marta
    pub, _ = texts.morning(g, hev)
    assert "murdasi topildi" in pub[0] and texts.role("ovchi") in pub[0] and not any("jarima" in t for t in pub)
    # tinch aholi: jarima 100-200, kunduzi ovoz berish boshlangach - kech
    g = mk("don", "ovchi", "tinch", "tinch", "tinch", "tinch", "tinch")
    night(g, (2, "check", 3))
    g2 = Game.from_dict(json.loads(json.dumps(g.to_dict())))  # saqlanib, qayta ishga tushsa ham
    hev = g2.hunter_kill(2)
    assert HUNT_FINE[0] <= hev[0].data["fine"] <= HUNT_FINE[1] and g2.get(2).role == "ovchi"  # qobiliyat qoladi
    pub, priv = texts.morning(g2, hev)
    assert any("jarima" in t for t in pub) and {u for u, _ in priv} >= {2, 3}
    night(g, (2, "check", 4))
    g.start_voting()
    assert g.hunter_kill(2) is None and g.get(4).alive  # osish boshlandi - kech


def test_ovchi_hunt_needs_own_check():
    """Uxlatilgan yoki Aferist o'g'irlagan tekshiruv - o'ldirish huquqi yo'q; nishon tunda o'lsa ham."""
    g = mk("don", "ovchi", "kezuvchi", "tinch", "tinch", "tinch", "tinch", "tinch")
    night(g, (2, "check", 4), (3, "block", 2))
    assert g.hunt == []
    g = mk("don", "ovchi", "aferist", "tinch", "tinch", "tinch", "tinch", "tinch")
    night(g, (2, "check", 4), (3, "steal", 2))
    assert g.hunt == []
    g = mk("don", "ovchi", "tinch", "tinch", "tinch", "tinch", "tinch", "tinch")
    night(g, (2, "check", 4), (1, "mafia_kill", 4))
    assert g.hunt == [] and not g.get(4).alive


def test_skip_night_action():
    g = Game(1, 42, [Player(i + 1, f"p{i + 1}", r) for i, r in enumerate(
        ["don", "mafiya", "doktor", "komissar", "tinch", "tinch", "tinch", "tinch"])], afk_limit=1)
    for uid, kind in [(1, "skip"), (2, "mafia_kill"), (3, "skip"), (4, "skip")]:
        assert g.submit(uid, kind, 5 if kind == "mafia_kill" else None)
    assert not g.submit(5, "skip", None)  # Tinchda tungi harakat yo'q
    assert g.all_acted()
    ev = g.resolve_night()
    assert all(p.alive for p in g.players)  # Don "hech kim" dedi: mafiya ovozi hisobga olinmaydi
    assert "mafia_idle" in kinds(ev) and "afk" not in kinds(ev)  # skip AFK emas
    g.afk_limit = 0  # quyidagi ovozsiz kun AFK sanalmasin
    g.start_voting(); g.resolve_vote()
    assert g.submit(2, "skip", None) and g.submit(1, "mafia_kill", 6)  # mafiyachi skip, Don tanladi
    g.resolve_night()
    assert not g.get(6).alive


def test_gazabkor_sacrifice():
    g = mk("don", "gazabkor", *["tinch"] * 10)
    for t in (3, 4, 5):
        night(g, (2, "rage", t))
    assert g.get(2).kills == 3
    night(g, (2, "sacrifice", None))
    assert not g.get(2).alive and g.get(2).won


def test_serjant_promoted():
    g = mk("don", "komissar", "serjant", "tinch", "tinch", "tinch", "tinch")
    night(g, (1, "mafia_kill", 2))
    assert g.get(3).role == "komissar"


def test_daydi_and_jurnalist():
    g = mk("don", "jurnalist", "daydi", "tinch", "tinch", "doktor", "tinch", "tinch")
    ev = night(g, (1, "mafia_kill", 4), (3, "visit", 4), (6, "heal", 5), (2, "interview", 5))
    w = next(e for e in ev if e.kind == "witness")
    assert w.data["killers"] == [1] and w.data["roles"] == ["don"]
    assert next(e for e in ev if e.kind == "interview").data["visitors"] == [6]
    from mafia_zone import texts
    _, priv = texts.morning(g, ev)
    assert any(u == 3 and texts.role("don") in t for u, t in priv)  # Daydi qotilni roli bilan ko'radi


def test_daydi_dead_gets_no_visit_result():
    """La'natlangan uyga borib o'lgan Daydiga "tun tinch o'tdi" kabi natija bormaydi."""
    g = mk("don", "daydi", "sehrgar", "tinch", "tinch", "tinch", "tinch", "tinch")
    ev = night(g, (1, "mafia_kill", 4), (3, "curse", 5), (2, "visit", 5))
    assert not g.get(2).alive
    assert not any(e.uid == 2 and e.kind in ("result", "witness") for e in ev)


def test_konchi_dig():
    from mafia_zone import texts
    g = mk("don", "konchi", "tinch", "tinch", "tinch")
    ev = night(g, (2, "dig", None))
    d = next(e for e in ev if e.kind == "dug").data
    assert 10 <= d["dollars"] <= 2000 and 0 <= d["diamonds"] <= 3
    pub, priv = texts.morning(g, ev)
    assert any(f"{d['dollars']} 💵" in x and "topdi" in x for x in pub)  # guruhga ham
    assert "10 dan 2000" in texts.role_card(g, 2) and "%" not in texts.role_card(g, 2)
    g.get(2).items = {"shield": 2}
    assert "Qalqon" not in texts.role_card(g, 2) and "Jamoa" not in texts.role_card(g, 2)  # buyum/jamoa yozilmaydi


def test_konchi_dig_distribution():
    from mafia_zone.engine.game import dig_loot
    import random as _r
    rng = _r.Random(1)
    loot = [dig_loot(rng) for _ in range(100_000)]
    dollars = [x for x, _ in loot]
    gems = [y for _, y in loot]
    assert min(dollars) >= 10 and max(dollars) <= 2000 and max(dollars) > 1000
    assert 0.04 < sum(x > 500 for x in dollars) / len(loot) < 0.06  # 500 dan tepasi - 5%
    assert 0.18 < sum(x <= 50 for x in dollars) / len(loot) < 0.22
    assert 0.38 < sum(150 < x <= 300 for x in dollars) / len(loot) < 0.42  # 151-300 - 40%
    assert set(gems) <= {0, 1, 2, 3} and 0.75 < gems.count(0) / len(loot) < 0.79 and gems.count(3) < gems.count(2)


# ---------- kun ----------
def test_janob_double_vote():
    g = mk("don", "janob", "tinch", "tinch", "tinch")
    night(g)
    vote(g, (2, 1), (3, 4))
    assert not g.get(1).alive


def test_tie_no_hang():
    g = mk("don", "tinch", "tinch", "tinch", "tinch")
    night(g)
    ev = vote(g, (2, 1), (3, 4))
    assert "no_hang" in kinds(ev)


def test_qorovul_and_podshoh():
    g = mk("don", "mafiya", "qorovul", "podshoh", *["tinch"] * 5)
    night(g, (3, "guard", 4))
    ev = vote(g, (1, 4), (2, 4))
    assert g.get(4).alive and "guard_saved" in kinds(ev)
    night(g)
    vote(g, (1, 4), (2, 4))
    assert g.phase == FINISHED and g.winner == MAFIA


def test_qorovul_saves_after_confirm():
    """Tasdiq yoqiq: Qorovul himoyalagan odamga ovoz berilsa avval 👍/👎 chiqadi; rozi bo'lishsa - Qorovul qutqaradi,
    rozi bo'lmasa - oddiy "rahm" (himoya ko'rinmaydi)."""
    for yes, saved in ((True, True), (False, False)):
        g = mk("don", "mafiya", "qorovul", "tinch", *["tinch"] * 5)
        g.confirm = True
        night(g, (3, "guard", 4))
        g.start_voting()
        g.cast_vote(1, 4), g.cast_vote(2, 4)
        ev = g.resolve_vote()
        assert g.phase == "confirm" and "guard_saved" not in kinds(ev) and "candidate" in kinds(ev)
        for u in (5, 6, 7):
            g.cast_confirm(u, yes)
        ev = g.resolve_confirm()
        assert g.get(4).alive and ("guard_saved" in kinds(ev)) == saved and ("spared" in kinds(ev)) != saved
        if saved:
            assert next(e for e in ev if e.kind == "guard_saved").data == {"yes": 3, "no": 0, "by": [[3, "guard"]]}


def test_tulki_takes_first_voter():
    g = mk("don", "tulki", "tinch", "tinch", "tinch", "tinch", "tinch")
    night(g)
    ev = vote(g, (3, 2), (4, 2), (5, 2))
    assert not g.get(3).alive and g.get(2).won and g.get(4).alive
    from mafia_zone import texts
    line = next(t for t in texts.morning(g, ev)[0] if "ayyorlik" in t)
    assert line.startswith("🦊") and line.count("🦊") == 1  # emoji rol nomida bor, ikkinchisi kerak emas


def test_qaroqchi_vote_steal():
    g = mk("don", "qaroqchi", "tinch", "tinch", "tinch", "tinch")
    for seed in range(100):
        g.seed = seed
        ev = night(g, (2, "rob", 3))
        if ev[0].data["what"] == "vote":
            g.start_voting()
            assert not g.can_vote(3)
            return
    pytest.fail("vote o'g'irlash hech chiqmadi")


# ---------- g'alaba ----------
def test_town_wins():
    g = mk("don", "tinch", "tinch", "tinch", "tinch")
    night(g)
    vote(g, (2, 1), (3, 1))
    assert g.winner == TOWN and g.get(2).won and not g.get(1).won


def test_only_alive_teammates_win():
    # 1-tun: Don Komissarni o'ldiradi; kunduzi Donni osishadi -> Tinchlar yutadi, lekin o'lgan Komissar emas
    g = mk("don", "komissar", "suitsid", "tinch", "tinch", "tinch")
    night(g, (1, "mafia_kill", 2))
    vote(g, (3, 1), (4, 1), (5, 1))
    assert g.winner == TOWN and not g.get(2).won and g.get(3).won and g.get(4).won and not g.get(1).won
    # Suitsid osilib yutadi - o'yin oxirida ham g'olib qoladi
    g = mk("don", "mafiya", "suitsid", "tinch", "tinch", "tinch", "tinch")
    night(g)
    vote(g, (4, 3), (5, 3), (6, 3))
    night(g)
    vote(g, (4, 2), (5, 2), (6, 2))
    night(g)
    vote(g, (4, 1), (5, 1), (6, 1))
    assert g.winner == TOWN and g.get(3).won and not g.get(3).alive


def test_mafia_wins_parity_and_sotqin():
    g = mk("don", "sotqin", "tinch", "tinch")
    night(g, (1, "mafia_kill", 3))
    vote(g, (1, 4), (2, 4))
    assert g.winner == MAFIA and g.get(2).won


def test_qotil_solo():
    g = mk("don", "qotil", "tinch")
    night(g, (1, "mafia_kill", 3))
    assert g.winner == "qotil" and g.get(2).won


def test_gazabkor_blocks_town_win_and_wins_last_two():
    g = mk("don", "gazabkor", "komissar", "tinch", "tinch")
    night(g, (3, "shoot", 1))
    assert g.phase != FINISHED  # mafiya yo'q, lekin G'azabkor tirik - tinch aholi hali yutmadi
    g.start_voting()
    g.resolve_vote()
    night(g, (2, "rage", 3), (3, "shoot", 4))
    assert g.winner == "gazabkor" and g.get(2).won


def test_qaroqchi_wins_if_alive():
    g = mk("don", "qaroqchi", "komissar", "tinch", "tinch")
    night(g, (3, "shoot", 1))
    assert g.winner == TOWN and g.get(2).won


# ---------- saqlash ----------
def test_roundtrip_json():
    g = mk("don", "doktor", "tinch", "tinch", "tinch")
    g.submit(1, "mafia_kill", 3)
    g.submit(2, "heal", 4)
    g2 = Game.from_dict(json.loads(json.dumps(g.to_dict())))
    assert g2 == g


# ---------- simulyator ----------
def play_random(seed: int) -> Game:
    rng = random.Random(seed)
    n = rng.randint(4, 60)
    g = Game.create(1, [(i, f"p{i}") for i in range(1, n + 1)], seed,
                    items={i: {"shield": rng.randint(0, 1), "doc": rng.randint(0, 1)} for i in range(1, n + 1)})
    for _ in range(g.max_days + 2):
        for p in g.alive():
            acts = g.available_actions(p.uid)
            if not acts or rng.random() < 0.1:
                continue
            k = rng.choice(acts)
            ts = g.targets(p.uid, k)
            if ts or k in ("dig", "sacrifice"):
                assert g.submit(p.uid, k, rng.choice(ts) if ts else None)
        g = Game.from_dict(json.loads(json.dumps(g.to_dict())))
        g.resolve_night()
        if g.phase == FINISHED:
            return g
        g = Game.from_dict(json.loads(json.dumps(g.to_dict())))  # Ovchi nishoni (hunt) ham saqlanishi kerak
        for u, t in list(g.hunt):  # kunduzi: ba'zan o'ldiradi, ba'zan rahm qiladi
            if rng.random() < 0.5:
                can = g.phase == DAY and g.get(u).alive and g.get(t).alive  # ikki Ovchi bir nishon: ikkinchisi kech
                assert bool(g.hunter_kill(u)) == can, (seed, u, t)
        if g.phase == FINISHED:
            return g
        if g.vendetta and rng.random() < 0.5:  # Afsungar: ba'zan olib ketadi/kechiradi, ba'zan kutadi (avtomatik)
            g.afsungar_take(g.vendetta[0], rng.choice([None] + list(range(len(g.vendetta[1])))))
            if g.phase == FINISHED:
                return g
        g.start_voting()
        if g.phase == FINISHED:  # Afsungar avtomatik qasosi o'yinni tugatishi mumkin
            return g
        alive = [p.uid for p in g.alive()]
        for u in alive:
            if g.can_vote(u):
                g.cast_vote(u, rng.choice([None] + [x for x in alive if x != u]))
        g.resolve_vote()
        if g.phase == FINISHED:
            return g
    raise AssertionError(f"seed {seed}: o'yin tugamadi")


def test_simulate_many():
    for seed in range(10_000):
        g = play_random(seed)
        assert g.winner is not None
        assert g.day <= g.max_days + 1
        # o'lgan o'yinchi faqat o'limi bilan yutadigan rollarda g'olib bo'ladi
        assert all(p.alive or p.role in ("suitsid", "tulki", "gazabkor") or (p.avenged and g.winner == TOWN)
                   for p in g.players if p.won), seed
        if g.winner in (TOWN, MAFIA):
            assert all(p.won for p in g.alive() if p.team == g.winner), seed


def test_afk_kicked():
    g = mk("don", "doktor", "tinch", "tinch", "tinch", "tinch", "tinch", "tinch", "tinch", "tinch")
    g.afk_limit = 3
    # Doktor 3 tun davolamadi -> chiqariladi; tinchlar hech qachon ovoz bermadi, lekin qoladi (vazifasi yo'q)
    for t in (10, 9):
        assert "afk" not in kinds(night(g, (1, "mafia_kill", t)))
        vote(g, (1, None))
    ev = night(g, (1, "mafia_kill", 8))
    assert not g.get(2).alive and "afk" in kinds(ev)
    assert all(g.get(u).alive for u in range(3, 8))


# ---------- ikki bosqichli osish ----------
def nominate(g, *pairs):
    g.start_voting()
    for v, t in pairs:
        assert g.cast_vote(v, t)
    return g.resolve_vote()


def test_confirm_yes_hangs():
    g = mk("don", "tinch", "tinch", "tinch", "tinch", "tinch")
    g.confirm = True
    night(g)
    ev = nominate(g, (2, 1), (3, 1))
    assert g.phase == "confirm" and g.candidate == 1 and "candidate" in kinds(ev)
    assert not g.cast_confirm(1, False)  # nomzod o'zi ovoz bermaydi
    for u in (2, 3, 4):
        assert g.cast_confirm(u, True)
    g.cast_confirm(5, False)
    ev = g.resolve_confirm()
    assert not g.get(1).alive and g.winner == TOWN


def test_confirm_no_spares_and_janob_weight():
    g = mk("don", "janob", "tinch", "tinch", "tinch", "tinch")
    g.confirm = True
    night(g)
    nominate(g, (1, 3), (4, 3))
    g.cast_confirm(1, True)
    g.cast_confirm(2, False)  # Janob: 2 ovoz -> 1:2, 👎 ko'p - rahm
    ev = g.resolve_confirm()
    assert g.get(3).alive and "spared" in kinds(ev) and g.phase == "night" and g.day == 2


def test_ticket_gives_active_role():
    for seed in range(50):
        g = Game.create(1, [(i, f"p{i}") for i in range(1, 11)], seed, items={i: {"ticket": 1} for i in (1, 2)})
        before = {p.uid: p.role for p in g.players}
        used = g.use_tickets()
        for uid in (1, 2):
            assert g.get(uid).role != "tinch"
            assert (uid in used) == (before[uid] == "tinch")
        assert sorted(before.values()) == sorted(p.role for p in g.players)  # tarkib o'zgarmaydi


def test_simulate_with_confirm():
    for seed in range(3000):
        rng = random.Random(seed)
        n = rng.randint(4, 60)
        g = Game.create(1, [(i, f"p{i}") for i in range(1, n + 1)], seed, confirm=True)
        for _ in range(g.max_days + 2):
            for p in g.alive():
                acts = g.available_actions(p.uid)
                if acts:
                    k = rng.choice(acts)
                    ts = g.targets(p.uid, k)
                    g.submit(p.uid, k, rng.choice(ts) if ts else None)
            g.resolve_night()
            if g.phase == FINISHED:
                break
            g.start_voting()
            alive = [p.uid for p in g.alive()]
            for u in alive:
                if g.can_vote(u):
                    g.cast_vote(u, rng.choice([None] + [x for x in alive if x != u]))
            g.resolve_vote()
            if g.phase == "confirm":
                for u in alive:
                    if g.can_confirm(u):
                        g.cast_confirm(u, rng.random() < 0.6)
                g = Game.from_dict(json.loads(json.dumps(g.to_dict())))
                g.resolve_confirm()
            if g.phase == FINISHED:
                break
        assert g.phase == FINISHED, seed


# ---------- yashirin hissa balli (g'oliblar tartibi) ----------
def test_hidden_score_orders_winners():
    from mafia_zone import texts
    # ro'yxatda komissar va doktor oxirida: tartib qo'shilish navbatiga emas, o'yinga qarab bo'lishi kerak
    g = mk("don", "tinch", "tinch", "tinch", "doktor", "komissar")
    night(g, (1, "mafia_kill", 2), (5, "heal", 4), (6, "check", 1))  # tinch o'ldi, komissar Donni topdi
    assert g.get(1).score == 3 and g.get(6).score == 3 and g.get(5).score == 0
    s5 = g.get(5).score  # kun omon qoldi +1, ovoz bermadi -1
    night(g, (1, "mafia_kill", 3), (5, "heal", 3), (6, "check", 1))  # doktor qutqardi
    assert g.get(3).alive and g.get(5).score == s5 + 3
    g2 = Game.from_dict(json.loads(json.dumps(g.to_dict())))  # ball saqlanadi
    assert [p.score for p in g2.players] == [p.score for p in g.players]
    vote(g, (3, 1), (4, 1), (5, 1), (6, 1))  # Don osildi - tinch aholi yutdi
    assert g.phase == FINISHED and g.get(4).score < g.get(5).score < g.get(6).score
    text = texts.game_over(g)
    won = text.split("G'oliblar")[1].split("Qolgan")[0]
    assert won.index("p6") < won.index("p5") < won.index("p3")
    assert "ball" not in text.lower() and "ochko" not in text.lower()  # foydalanuvchiga ko'rsatilmaydi


def test_score_penalties():
    g = mk("don", "mafiya", "tinch", "tinch", "tinch", "tinch", "tinch")
    vote(g, (1, 2), (3, 4))  # durang - hech kim osilmaydi: faqat kun omon qolgani uchun
    assert g.get(1).score == g.get(3).score == 1
    vote(g, (1, 2), (3, 2), (4, 2))  # mafiya osildi: tinchlar +2, Don (sherigini osdi) -1
    assert g.get(3).score > 0 and g.get(1).score < g.get(3).score


def test_score_fair_rules():
    """Qorovul dordan qutqarsa +3, osilmagan dushmanga ovoz +1,
    ovoz bermaslik -1; ball teng bo'lsa ko'p kun yashagan yuqorida."""
    from mafia_zone import texts
    g = mk("don", "advokat", "qorovul", "komissar", "tinch", "tinch", "tinch", "tinch")
    night(g, (2, "defend", 1), (3, "guard", 5), (4, "check", 1))
    s = {p.uid: p.score for p in g.players}
    vote(g, (1, 5), (2, 5), (4, 5), (6, 5), (7, 1), (8, 1))  # 5 osilishi kerak edi - Qorovul qutqardi
    d = {p.uid: p.score - s[p.uid] - 1 for p in g.players}  # -1: kun omon qoldi
    assert d[3] == 3 - 1  # qutqardi (+3), ovoz bermadi (-1)
    assert d[7] == d[8] == 1 and d[6] == 0 and d[5] == -1  # Donga ovoz (osilmasa ham) +1; 5 ovoz bermadi
    a, b = mk("tinch", "tinch").players
    a.score = b.score = 3
    b.days = 2
    g2 = Game(1, 1, [a, b], afk_limit=0)
    assert texts.game_over(g2).index("p2") < texts.game_over(g2).index("p1")  # teng ball - ko'p yashagan oldinda


# ---------- tungi natija xabarlari ----------
def _results(ev):
    return {(e.uid, e.data["kind"]): e.data["ok"] for e in ev if e.kind == "result"}


def test_night_results_for_every_actor():
    g = mk("don", "doktor", "komissar", "kezuvchi", "daydi", "qotil", "tinch", "tinch", "tinch", "advokat")
    ev = night(g, (1, "mafia_kill", 7), (2, "heal", 7), (3, "shoot", 8), (4, "block", 9), (5, "visit", 9),
               (6, "kill", 3), (10, "defend", 1))
    r = _results(ev)
    assert r[(2, "heal")] is True and g.get(7).alive  # doktor qutqardi
    assert r[(3, "shoot")] is True and r[(6, "kill")] is True  # komissar tinchni otdi, qotil komissarni
    assert r[(4, "block")] is True and r[(10, "defend")] is True and r[(5, "visit")] is False
    from mafia_zone import texts
    _, priv = texts.morning(g, ev)
    to = {}
    for uid, t in priv:
        to.setdefault(uid, []).append(t)
    for uid in (2, 3, 4, 5, 6, 10):
        assert uid in to, uid
    assert any("qutqar" in t for t in to[2]) and any("Doktor" in t for t in to[7])  # hujum qilingan o'zi ham biladi


def test_heal_without_attack_and_failed_attack():
    g = mk("don", "doktor", "komissar", "sehrgar", "tinch", "tinch", "tinch")
    ev = night(g, (2, "heal", 5), (3, "shoot", 4))  # sehrgar komissar o'qidan himoyalangan
    r = _results(ev)
    assert r[(2, "heal")] is False and r[(3, "shoot")] is False and g.get(4).alive


def test_skip_feed_texts():
    from mafia_zone import texts
    assert "dam" in texts.skip_feed("doktor")
    assert texts.skip_feed("don") is None  # ertalab "Don hech kimni tanlamadi" chiqadi
    assert texts.skip_feed("qotil")


def test_blocked_player_cannot_vote_next_day():
    g = mk("don", "kezuvchi", "doktor", "tinch", "tinch", "tinch", "tinch")
    night(g, (2, "block", 3), (3, "heal", 4))
    g.start_voting()
    assert not g.can_vote(3) and g.can_vote(4)  # uxlatilgan - ertangi ovozdan ham mahrum
    g.resolve_vote()  # hech kim osilmaydi, o'yin davom etadi
    night(g)
    g.start_voting()
    assert g.can_vote(3)  # faqat bir kun



def test_check_shows_exact_role():
    from mafia_zone import texts
    g = mk("don", "qotil", "komissar", "tinch", "tinch", "tinch")
    ev = night(g, (3, "check", 2))
    _, priv = texts.morning(g, ev)
    assert any(texts.role("qotil") in t for u, t in priv if u == 3)


def test_doctor_and_patient_both_told():
    from mafia_zone import texts

    def pms(g, ev):
        out = {}
        for uid, t in texts.morning(g, ev)[1]:
            out.setdefault(uid, []).append(t)
        return out
    g = mk("don", "doktor", "tinch", "tinch", "tinch", "tinch")
    to = pms(g, night(g, (1, "mafia_kill", 3), (2, "heal", 3)))
    assert any("qutqardingiz" in t for t in to[2])
    assert len(to[3]) == 1 and "Doktor" in to[3][0] and "qutqar" in to[3][0]  # bitta xabar, takror emas
    g = mk("don", "doktor", "tinch", "tinch", "tinch", "tinch")
    to = pms(g, night(g, (1, "mafia_kill", 3), (2, "heal", 4)))
    assert any("hech kim hujum qilmadi" in t for t in to[2]) and any("Doktor" in t for t in to[4])


# ---------- himoyalar bekorga yonmasin ----------
def test_doc_only_for_mafia_and_neutrals():
    g = mk("don", "komissar", "tinch", "doktor", "tinch", "tinch", p3={"doc": 1}, p4={"doc": 1})
    ev = night(g, (2, "check", 3))
    assert [e.data["result"] for e in ev if e.kind == "checked"] == ["tinch"] and "item_used" not in kinds(ev)
    assert g.get(3).items["doc"] == 1  # tinch aholida hujjat yonmaydi
    ev = night(g, (2, "check", 4))
    assert [e.data["result"] for e in ev if e.kind == "checked"] == ["doktor"] and g.get(4).items["doc"] == 1
    g = mk("don", "qotil", "komissar", "tinch", "tinch", "tinch", "tinch", p2={"doc": 1})
    ev = night(g, (3, "check", 2))
    assert [e.data["result"] for e in ev if e.kind == "checked"] == ["tinch"] and g.get(2).items["doc"] == 0


def test_doc_covers_every_check_that_night():
    g = mk("don", "komissar", "komissar", "tinch", "tinch", "tinch", "tinch", p1={"doc": 1})
    ev = night(g, (2, "check", 1), (3, "check", 1))
    assert [e.data["result"] for e in ev if e.kind == "checked"] == ["tinch", "tinch"]
    assert kinds(ev).count("item_used") == 1  # (Ovchiga Hujjat ishlamaydi: test_doc_does_not_fool_ovchi)


def test_suitsid_shield_works_at_night():
    g = mk("don", "suitsid", "tinch", "tinch", "tinch", "tinch", "mafiya", p2={"shield": 1})
    ev = night(g, (1, "mafia_kill", 2))  # tunda o'lish unga foyda bermaydi - qalqon odatdagidek saqlaydi
    assert g.get(2).alive and g.get(2).items["shield"] == 0 and "item_used" in kinds(ev)


def test_tulki_votesave_not_used():
    g = mk("don", "tulki", "tinch", "tinch", "tinch", "tinch", "mafiya", p2={"votesave": 1})
    ev = vote(g, (3, 2), (4, 2))
    assert not g.get(2).alive and g.get(2).won and g.get(2).items["votesave"] == 1
    assert "vote_saved" not in kinds(ev)


# ---------- 💞 paralar o'yini ----------
def test_couple_pairs_only_real_couples():
    from mafia_zone.engine.game import couple_pairs
    pairs = couple_pairs([1, 2, 3, 4, 5], {1: 2, 2: 1, 3: 9, 4: 5, 5: 4})  # 3 ning jufti o'yinda yo'q
    assert pairs == {1: 2, 2: 1, 4: 5, 5: 4}


def couple_game(*roles):
    g = mk(*roles)
    g.couple_mode = True
    g.pairs = {u: (u + 1 if u % 2 else u - 1) for u in range(1, len(roles) + 1)}  # 1-2, 3-4, 5-6 ...
    return g


def test_partner_dies_too_and_serializes():
    g = couple_game("don", "tinch", "tinch", "tinch", "tinch", "tinch", "doktor", "mafiya")
    ev = night(g, (1, "mafia_kill", 3))
    assert not g.get(3).alive and not g.get(4).alive
    assert any(e.kind == "heartbreak" and e.target == 4 for e in ev)
    g2 = Game.from_dict(json.loads(json.dumps(g.to_dict())))
    assert g2.pairs == g.pairs and g2.couple_mode


def test_random_pairs_boy_with_girl_when_possible():
    import random
    from mafia_zone.engine.game import random_pairs
    for seed in range(200):
        g = {1: "m", 2: "m", 3: "f", 4: "f", 5: "f", 6: None}
        p = random_pairs([1, 2, 3, 4, 5, 6, 7], g, random.Random(seed))
        assert all(p[p[u]] == u and p[u] != u for u in p)
        assert {g.get(p[1]), g.get(p[2])} == {"f"}  # ikkala o'g'il bola qiz bola bilan
        assert len(p) == 6  # 7 kishi: bittasi juftsiz
    assert random_pairs([1, 2], {1: "m", 2: "m"}, random.Random(1)) == {1: 2, 2: 1}  # qiz yo'q - o'zaro


def test_couple_mode_no_teams_anyone_can_be_killed():
    g = couple_game("don", "tinch", "mafiya", "tinch", "tinch", "tinch")
    assert 3 in g.targets(1, "mafia_kill") and 2 not in g.targets(1, "mafia_kill")  # sherik mumkin, jufti - yo'q
    night(g, (1, "mafia_kill", 3))  # Don mafiyani o'ldirdi: 3-4 jufti chiqdi
    assert not g.get(3).alive and not g.get(4).alive and g.phase != FINISHED  # mafiya "yutmaydi"
    vote(g, (1, 5), (2, 5), (5, 1))
    assert g.phase == FINISHED and g.winner == "couple"
    assert {p.uid for p in g.players if p.won} == {1, 2}  # faqat oxirgi tirik juft


def test_couple_mode_ignores_side_wins():
    g = couple_game("don", "tinch", "podshoh", "tinch", "suitsid", "tinch")
    vote(g, (1, 3), (2, 3))  # Podshoh osildi - oddiy o'yindagidek tugamaydi
    assert g.phase != FINISHED and not g.get(4).alive
    night(g)
    vote(g, (1, 5), (2, 5))  # Suitsid osildi - paralar o'yinida shaxsiy g'alaba yo'q
    assert g.phase == FINISHED and g.winner == COUPLE and not g.get(5).won and {1, 2} == {p.uid for p in g.players if p.won}


def test_simulate_couple_mode():
    from mafia_zone import texts
    from mafia_zone.engine.game import DRAW
    wins = 0
    for seed in range(2000):
        rng = random.Random(seed)
        n = rng.randrange(4, 41, 2)
        g = Game.create(1, [(i, f"p{i}") for i in range(1, n + 1)], seed)
        g.couple_mode = True
        g.pairs = {u: (u + 1 if u % 2 else u - 1) for u in range(1, n + 1)}
        for _ in range(g.max_days + 2):
            for p in g.alive():
                acts = g.available_actions(p.uid)
                if acts and rng.random() > 0.1:
                    k = rng.choice(acts)
                    ts = g.targets(p.uid, k)
                    if ts or k in ("dig", "sacrifice"):
                        assert g.submit(p.uid, k, rng.choice(ts) if ts else None)
            texts.morning(g, g.resolve_night())
            if g.phase == FINISHED:
                break
            g.start_voting()
            for p in g.alive():
                if g.can_vote(p.uid):
                    g.cast_vote(p.uid, rng.choice([None] + [x.uid for x in g.alive() if x.uid != p.uid]))
            texts.morning(g, g.resolve_vote())
            if g.phase == FINISHED:
                break
        assert g.phase == FINISHED and g.winner in ("couple", DRAW), (seed, g.winner)
        winners = {p.uid for p in g.players if p.won}
        if g.winner == "couple":
            a = next(iter(winners))
            assert winners == {a, g.pairs[a]}, seed  # har doim bitta juft
            wins += 1
        else:
            assert not winners, seed
        texts.game_over(g)
    assert wins > 1500


def test_healed_player_keeps_shield():
    g = mk("don", "doktor", "tinch", "tinch", "tinch", "tinch", "komissar", p3={"shield": 1, "verbena": 1})
    ev = night(g, (1, "mafia_kill", 3), (7, "shoot", 3), (2, "heal", 3))  # ikki hujum + davolash
    assert g.get(3).alive and g.get(3).items == {"shield": 1, "verbena": 1} and "item_used" not in kinds(ev)


def test_protections_never_double_spent():
    """Tasodifiy o'yinlar: davolangan odamning qalqoni/verbenasi hech qachon yonmaydi."""
    for seed in range(3000):
        rng = random.Random(seed)
        n = rng.randint(6, 30)
        g = Game.create(1, [(i, f"p{i}") for i in range(1, n + 1)], seed,
                        items={i: {k: rng.randint(0, 1) for k in ("shield", "verbena", "doc")} for i in range(1, n + 1)})
        for _ in range(5):
            for p in g.alive():
                acts = g.available_actions(p.uid)
                if acts:
                    k = rng.choice(acts)
                    ts = g.targets(p.uid, k)
                    if ts or k in ("dig", "sacrifice"):
                        g.submit(p.uid, k, rng.choice(ts) if ts else None)
            ev = g.resolve_night()
            healed = {e.target for e in ev if e.kind == "result" and e.data["kind"] == "heal"}
            assert not any(e.kind == "item_used" and e.uid in healed and e.data["item"] in ("shield", "verbena")
                           for e in ev), seed
            if g.phase == FINISHED:
                break
            g.start_voting()
            g.resolve_vote()
            if g.phase == FINISHED:
                break


def test_checked_player_is_told():
    from mafia_zone import texts
    g = mk("don", "komissar", "tinch", "tinch", "tinch")
    _, priv = texts.morning(g, night(g, (2, "check", 1)))
    assert (1, texts.CHECKED_YOU) in priv and not any(u == 1 and "Komissar" in t for u, t in priv)  # kim - aytilmaydi


# ---------- o'yindan chiqqan o'yinchi (/leave, guruhdan chiqish) ----------
def test_left_podshoh_is_not_hanged_and_mafia_does_not_win():
    """Podshoh ovozda yetakchi bo'lib /leave qilsa, o'lik Podshoh "osilib" mafiyaga g'alaba bermasin."""
    g = mk("don", "mafiya", "qorovul", "podshoh", *["tinch"] * 5)
    night(g)
    g.start_voting()
    for v in (1, 2, 5):
        g.cast_vote(v, 4)
    assert "left" in kinds(g.kill_player(4))
    ev = g.resolve_vote()
    assert "hanged" not in kinds(ev) and g.phase != FINISHED and g.winner is None


def test_left_tulki_is_not_hanged():
    g = mk("don", "tulki", "tinch", "tinch", "tinch", "tinch", "tinch")
    night(g)
    g.start_voting()
    for v in (3, 4, 5):
        g.cast_vote(v, 2)
    g.kill_player(2)
    ev = g.resolve_vote()
    assert "hanged" not in kinds(ev) and "tulki" not in kinds(ev)
    assert g.get(3).alive and not g.get(2).won


def test_votes_of_left_players_do_not_count():
    """Chiqib ketganning ovozi hisoblanmaydi: qolganlarning ovozi hal qiladi."""
    g = mk("don", "tinch", "tinch", "tinch", "tinch", "tinch", "tinch")
    night(g)
    g.start_voting()
    g.cast_vote(2, 3), g.cast_vote(4, 3), g.cast_vote(5, 6)
    g.kill_player(2), g.kill_player(4)
    ev = g.resolve_vote()
    assert [e.target for e in ev if e.kind == "hanged"] == [6] and g.get(3).alive


def test_left_candidate_is_not_hanged_in_confirm():
    g = mk("don", "mafiya", "qorovul", "podshoh", *["tinch"] * 5)
    g.confirm = True
    night(g)
    vote(g, (1, 4), (2, 4), (5, 4))
    assert g.candidate == 4
    for v in (1, 2, 5, 6):
        g.cast_confirm(v, True)
    g.kill_player(4)
    ev = g.resolve_confirm()
    assert "hanged" not in kinds(ev) and g.phase != FINISHED


def test_confirms_of_left_players_do_not_count():
    g = mk("don", "tinch", "tinch", "tinch", "tinch", "tinch", "tinch")
    g.confirm = True
    night(g)
    vote(g, (2, 3), (4, 3))
    g.cast_confirm(2, True), g.cast_confirm(4, True), g.cast_confirm(5, False)
    g.kill_player(2), g.kill_player(4)
    assert g.confirm_tally() == (0, 1)
    assert "spared" in kinds(g.resolve_confirm()) and g.get(3).alive


def test_night_actions_on_left_player_are_dropped():
    """Tunda chiqib ketgan o'yinchini tekshirish/o'g'irlash/o'ldirish bekor bo'ladi."""
    g = mk("don", "komissar", "qaroqchi", "jurnalist", "tinch", "tinch", "tinch", "tinch")
    g.submit(1, "mafia_kill", 5)
    g.submit(2, "check", 5)
    g.submit(3, "rob", 5)
    g.submit(4, "interview", 5)
    g.kill_player(5)
    ev = g.resolve_night()
    assert not [e for e in ev if e.target == 5 and e.kind != "result"], [(e.kind, e.target) for e in ev]


def test_don_target_left_falls_back_to_mafia_votes():
    g = mk("don", "mafiya", "tinch", "tinch", "tinch", "tinch", "tinch")
    g.submit(1, "mafia_kill", 3)
    g.submit(2, "mafia_kill", 4)
    g.kill_player(3)
    ev = g.resolve_night()
    assert [e.target for e in ev if e.kind == "killed"] == [4]


def test_simulate_leaves_never_hit_left_players():
    """Har fazada kimdir chiqib ketadi: chiqqan o'yinchi osilmaydi, tekshirilmaydi, o'g'irlanmaydi."""
    from mafia_zone.engine.game import CONFIRM, NIGHT, VOTING
    DEATH = {"killed", "hanged", "tulki", "checked", "interview", "robbed", "steal_empty", "stolen", "vote_saved",
             "guard_saved", "candidate", "mafia_result", "afk"}
    bad = []
    for seed in range(1500):
        rng = random.Random(seed)
        n = rng.randint(5, 20)
        g = Game.create(1, [(i, f"p{i}") for i in range(1, n + 1)], seed, confirm=rng.random() < .5)
        gone = set()
        for _ in range(60):
            if g.phase == FINISHED:
                break
            if g.alive() and rng.random() < .4:
                u = rng.choice(g.alive()).uid
                g.kill_player(u); gone.add(u)
                if g.phase == FINISHED:
                    break
            if g.phase == NIGHT:
                for p in g.alive():
                    acts = g.available_actions(p.uid)
                    if acts:
                        k = rng.choice(acts); ts = g.targets(p.uid, k)
                        g.submit(p.uid, k, rng.choice(ts) if ts else None)
                if g.alive() and rng.random() < .5:
                    u = rng.choice(g.alive()).uid; g.kill_player(u); gone.add(u)
                    if g.phase == FINISHED: break
                ev = g.resolve_night()
            elif g.phase == DAY:
                g.start_voting(); continue
            elif g.phase == VOTING:
                al = [p.uid for p in g.alive()]
                for v in al:
                    g.cast_vote(v, rng.choice([x for x in al if x != v] + [None]))
                if al and rng.random() < .5:
                    u = rng.choice(al); g.kill_player(u); gone.add(u)
                    if g.phase == FINISHED: break
                ev = g.resolve_vote()
            else:
                for p in g.alive():
                    g.cast_confirm(p.uid, rng.random() < .6)
                if rng.random() < .5 and g.candidate is not None and g.get(g.candidate).alive:
                    g.kill_player(g.candidate); gone.add(g.candidate)
                    if g.phase == FINISHED: break
                ev = g.resolve_confirm()
            for e in ev:
                if e.kind in DEATH and e.target in gone:
                    bad.append((seed, e.kind))
    assert not bad, bad[:10]


# ---------- dvijok auditi (2026-10-09) ----------
def test_blocked_mafiya_vote_does_not_count():
    """Kezuvchi uxlatgan Mafiya bu tun hech narsa qila olmaydi - o'ldirishga ovozi ham hisoblanmaydi."""
    g = mk("don", "mafiya", "kezuvchi", "tinch", "tinch", "tinch", "tinch")
    g.submit(2, "mafia_kill", 4)
    g.submit(3, "block", 2)
    ev = g.resolve_night()
    assert g.get(4).alive and "killed" not in kinds(ev)


def test_aferist_cannot_steal_block():
    """Uxlatish birinchi bajariladi: Aferist uni o'g'irlay olmaydi, Kezuvchiga qarama-qarshi xabar bormaydi."""
    g = mk("don", "kezuvchi", "aferist", "tinch", "tinch", "tinch", "tinch")
    g.submit(2, "block", 4)
    g.submit(3, "steal", 2)
    ev = g.resolve_night()
    assert "stolen" not in kinds(ev) and "steal_empty" in kinds(ev)
    assert any(e.kind == "blocked" and e.uid == 4 for e in ev)


def test_aferist_never_sees_role():
    """Aferist faqat harakat o'g'irlaydi: harakatsiz odamni tanlasa qo'li bo'sh, rol hech qachon ko'rinmaydi."""
    g = mk("don", "aferist", "tinch", "tinch", "tinch", "tinch")
    g.submit(2, "steal", 3)
    ev = g.resolve_night()
    assert [(e.kind, e.data) for e in ev if e.uid == 2] == [("steal_empty", {})]


def test_qotil_immune_to_aka_uka():
    """Qotil: "Mafiya sizga tegolmaydi" - Aka-Uka hujumi ham."""
    g = mk("don", "aka", "uka", "qotil", "tinch", "tinch", "tinch", "tinch")
    g.submit(2, "pair", 4)
    g.submit(3, "pair", 4)
    g.resolve_night()
    assert g.get(4).alive


def test_immune_attacker_is_told_fail_even_if_target_died():
    """Komissar Sehrgarga o'q uzdi (ta'sir qilmaydi), Vampir uni tishlab o'ldirdi: Komissarga "omon qoldi"."""
    g = mk("don", "komissar", "sehrgar", "vampir", *["tinch"] * 9)
    g.day = 2  # 1-tunda Komissar otmaydi
    g.submit(2, "shoot", 3)
    g.submit(4, "bite", 3)
    ev = g.resolve_night()
    assert not g.get(3).alive
    res = {e.uid: e.data["ok"] for e in ev if e.kind == "result"}
    assert res[2] is False and res[4] is True


def test_blocked_doctor_can_heal_same_target_next_night():
    """Uxlatilgan Doktor davolamadi - ertasi kuni o'sha odamni davolay oladi."""
    g = mk("don", "doktor", "kezuvchi", "tinch", "tinch", "tinch", "tinch")
    night(g, (2, "heal", 4), (3, "block", 2))
    g.start_voting(), g.resolve_vote()
    assert 4 in g.targets(2, "heal")


def test_promotion_skips_aka_uka_and_mafia_is_told():
    """Don o'lsa Aka/Uka emas, boshqa mafiyadosh Don bo'ladi; jamoa yangi Donni biladi."""
    from mafia_zone import texts
    g = mk("don", "aka", "uka", "jurnalist", *["tinch"] * 8)
    g.get(1).alive = False
    ev = []
    g._after_deaths(ev)
    assert g.get(4).role == "don" and g.get(2).role == "aka"
    _, priv = texts.morning(g, ev)
    assert {u for u, t in priv if "Don" in t or texts.role("don") in t} >= {2, 3, 4}


def test_komissar_check_reaches_serjant_promoted_same_night():
    """Komissar tekshirib, shu tun o'ldirildi: Serjant (endi Komissar) natijani baribir oladi."""
    from mafia_zone import texts
    g = mk("don", "komissar", "serjant", "tinch", "tinch", "tinch", "tinch")
    g.submit(1, "mafia_kill", 2)
    g.submit(2, "check", 1)
    ev = g.resolve_night()
    assert g.get(3).role == "komissar"
    _, priv = texts.morning(g, ev)
    assert any(u == 3 and "Tekshiruv natijasi" in t for u, t in priv)


def test_death_pm_does_not_say_shot():
    """Tunda o'ldirish - har doim ham otish emas (zahar, tishlash, la'nat, Tulki)."""
    from mafia_zone import texts
    assert "otib" not in texts.death_pm(False) and "osib" in texts.death_pm(True)


def test_sehrgar_curse_kills_visitors_not_target():
    """La'natlangan odam tirik qoladi; o'sha tun uning oldiga kelganlar (Doktor, Komissar, Don ham) o'ladi."""
    from mafia_zone import texts
    from mafia_zone.engine.roles import ROLES
    assert "kelganlar o'ladi" in ROLES["sehrgar"].about
    g = mk("don", "sehrgar", "doktor", "komissar", *["tinch"] * 8)
    ev = night(g, (2, "curse", 5), (3, "heal", 5), (4, "check", 5), (1, "mafia_kill", 6))
    assert g.get(5).alive and not g.get(3).alive and not g.get(4).alive and not g.get(6).alive
    assert g.get(2).alive and g.get(1).alive  # Sehrgar o'z la'natidan o'lmaydi; Don boshqa uyga borgan
    assert sorted(e.target for e in ev if e.kind == "result" and e.uid == 2 and e.data["ok"]) == [3, 4]
    pub, _ = texts.morning(g, ev)
    assert sum("la'natlangan uyga kirib" in t for t in pub) == 2

    g = mk("don", "sehrgar", *["tinch"] * 10)  # Don la'natlangan uyga bordi: o'zi o'ladi, nishon ham (mafiya o'qi)
    night(g, (2, "curse", 5), (1, "mafia_kill", 5))
    assert not g.get(1).alive and not g.get(5).alive

    g = mk("don", "sehrgar", *["tinch"] * 10)  # hech kim kelmadi - hech kim o'lmaydi, Sehrgarga aytiladi
    ev = night(g, (2, "curse", 5))
    assert all(p.alive for p in g.players)
    _, priv = texts.morning(g, ev)
    assert any(u == 2 and "hech kim kelmadi" in t for u, t in priv)


# ---------- kunduzgi osish: eng ko'p ovoz olgan o'yinchi osiladi ----------
def test_single_vote_hangs_even_if_others_skip():
    """1 kishi X ga, qolganlar "hech kimga" bosdi: "hech kim" raqib emas - X osiladi."""
    g = mk("don", "tinch", "tinch", "tinch", "tinch")
    night(g)
    ev = vote(g, (2, 3), (4, None), (5, None))
    assert [e.target for e in ev if e.kind == "hanged"] == [3]


def test_only_skips_or_no_votes_no_hang():
    g = mk("don", "tinch", "tinch", "tinch", "tinch")
    night(g)
    assert "no_hang" in kinds(vote(g, (2, None), (4, None)))
    night(g)
    assert "no_hang" in kinds(vote(g))


def test_confirm_more_yes_hangs_tie_spares():
    """Tasdiq: faqat 👍 ko'p bo'lsa osiladi; teng (0:0, 1:1, 3:3) yoki 👎 ko'p - rahm."""
    for confirms, hanged in (([], False), ([(4, True), (5, False)], False), ([(4, False)], False),
                             ([(4, True), (5, True), (1, False)], True),
                             ([(1, True), (4, True), (5, True), (6, False), (7, False), (8, False)], False)):
        g = mk("don", "tinch", "tinch", "tinch", "tinch", "tinch", "tinch", "tinch")
        g.confirm = True
        night(g)
        vote(g, (2, 3))
        for u, yes in confirms:
            assert g.cast_confirm(u, yes)
        ev = g.resolve_confirm()
        assert ("hanged" in kinds(ev)) is hanged, (confirms, kinds(ev))


def test_confirm_decision_matches_shown_tally_fuzz():
    """Tugmada/guruhda ko'ringan 👍/👎 (confirm_tally) bilan qaror bir xil: osish faqat 👍 > 👎."""
    import random as _r
    rng = _r.Random(7)
    for _ in range(3000):
        roles = ["don"] + [rng.choice(["tinch", "janob", "tinch", "doktor"]) for _ in range(rng.randint(5, 14))]
        g = mk(*roles)
        g.confirm = True
        night(g)
        alive = [p.uid for p in g.alive()]
        cand = rng.choice(alive)
        g.start_voting()
        g.cast_vote(next(u for u in alive if u != cand), cand)
        g.resolve_vote()
        if g.candidate != cand:
            continue
        for u in alive:
            if u != cand and rng.random() < .8:
                g.cast_confirm(u, rng.random() < .5)
                if rng.random() < .2:
                    g.cast_confirm(u, rng.random() < .5)  # fikrini o'zgartirdi - oxirgisi hisoblanadi
        yes, no = g.confirm_tally()
        ev = g.resolve_confirm()
        hanged = any(e.kind in ("hanged", "vote_saved") for e in ev)
        assert hanged == (yes > no), (yes, no, kinds(ev))
        for e in ev:
            if e.kind in ("hanged", "spared") and "yes" in e.data:
                assert (e.data["yes"], e.data["no"]) == (yes, no)  # e'londagi son = ko'ringan son
        assert not g.cast_confirm(alive[0], True)  # tasdiq tugagach bosish hisoblanmaydi


# ---------- hujum natijasida sabab aytiladi ----------
def _why(ev, uid):
    return [e.data.get("why") for e in ev if e.kind == "result" and e.uid == uid]


def _mafia_why(ev):
    return [(e.data["killed"], e.data.get("why")) for e in ev if e.kind == "mafia_result"]


def test_failed_attack_says_why():
    from mafia_zone import texts
    g = mk("don", "doktor", "tinch", "tinch", "tinch", "tinch")  # Doktor davoladi
    ev = g.resolve_night() if not (g.submit(1, "mafia_kill", 3) and g.submit(2, "heal", 3)) else g.resolve_night()
    assert _mafia_why(ev) == [(False, "heal")]
    _, priv = texts.morning(g, ev)
    assert any(u == 1 and "Doktor" in t for u, t in priv)

    g = mk("don", "tinch", "tinch", "tinch", "tinch", "tinch", p3={"shield": 1})  # Qalqon
    g.submit(1, "mafia_kill", 3)
    assert _mafia_why(g.resolve_night()) == [(False, "shield")]

    g = mk("don", "kezuvchi", "tinch", "tinch", "tinch", "tinch")  # Don uxlatildi
    g.submit(1, "mafia_kill", 3), g.submit(2, "block", 1)
    assert _mafia_why(g.resolve_night()) == [(False, "blocked")]

    g = mk("don", "aferist", "tinch", "tinch", "tinch", "tinch")  # Aferist o'g'irladi (nishonni u o'ldirdi)
    g.submit(1, "mafia_kill", 3), g.submit(2, "steal", 1)
    ev = g.resolve_night()
    assert _mafia_why(ev) == [(False, "stolen")] and not g.get(3).alive
    from mafia_zone import texts
    mafia_pm = [t for u, t in texts.morning(g, ev)[1] if u == 1 and "Mafiyaning nishoni" in t]
    assert mafia_pm and "o'ldirildi" in mafia_pm[0] and "Aferist" in mafia_pm[0] and "omon" not in mafia_pm[0]

    g = mk("don", "aferist", "doktor", "tinch", "tinch", "tinch")  # o'g'irlandi, lekin Doktor qutqardi
    g.submit(1, "mafia_kill", 4), g.submit(2, "steal", 1), g.submit(3, "heal", 4)
    ev = g.resolve_night()
    assert g.get(4).alive and [t for u, t in texts.morning(g, ev)[1] if u == 1 and "omon qoldi" in t]

    g = mk("don", "komissar", "sehrgar", "voris", "qotil", *["tinch"] * 8, p6={"verbena": 1})
    g.day = 2  # 1-tunda Komissar otmaydi
    g.submit(2, "shoot", 3)  # Sehrgarga Komissar o'qi ta'sir qilmaydi
    g.submit(5, "kill", 4)   # Qotil Vorisni o'ldirdi - oddiy o'lim
    assert _why(g.resolve_night(), 2) == ["immune"]

    g = mk("don", "komissar", "voris", "tinch", "tinch", "tinch", "tinch")
    g.day = 2  # 1-tunda Komissar otmaydi
    g.submit(2, "shoot", 3)  # Voris Serjantga aylandi
    assert _why(g.resolve_night(), 2) == ["transformed"]

    g = mk("don", "vampir", *["tinch"] * 10, p3={"verbena": 1})
    g.submit(2, "bite", 3)
    assert _why(g.resolve_night(), 2) == ["verbena"]


def test_mafia_result_only_counts_mafia_kill():
    """Don uxlatildi, nishonni boshqa birov o'ldirdi: mafiyaga "siz o'ldirdingiz" deyilmaydi."""
    g = mk("don", "kezuvchi", "qotil", *["tinch"] * 10)
    g.submit(1, "mafia_kill", 4), g.submit(2, "block", 1), g.submit(3, "kill", 4)
    ev = g.resolve_night()
    assert not g.get(4).alive and _mafia_why(ev) == [(False, "blocked")]


def test_daydi_told_about_failed_attack_and_qorovul_about_save():
    from mafia_zone import texts
    g = mk("don", "daydi", "doktor", "tinch", "tinch", "tinch")
    g.submit(1, "mafia_kill", 4), g.submit(2, "visit", 4), g.submit(3, "heal", 4)
    ev = g.resolve_night()
    assert [e.data.get("attacked") for e in ev if e.kind == "result" and e.uid == 2] == [True]
    _, priv = texts.morning(g, ev)
    assert any(u == 2 and "hujum" in t for u, t in priv)
    g = mk("don", "qorovul", "tinch", "tinch", "tinch", "tinch")
    night(g, (2, "guard", 3))
    ev = vote(g, (1, 3), (4, 3))
    _, priv = texts.morning(g, ev)
    assert any(u == 2 and "qutqardingiz" in t for u, t in priv)


def test_immune_target_told():
    from mafia_zone import texts
    g = mk("don", "komissar", "sehrgar", *["tinch"] * 10)
    g.submit(1, "mafia_kill", 3), g.submit(2, "shoot", 3)
    _, priv = texts.morning(g, g.resolve_night())
    assert sum(1 for u, t in priv if u == 3 and t == texts.IMMUNE_YOU) == 1  # bir marta, ikki hujum bo'lsa ham


def test_konchi_tunnel_collapse_and_iron_shield(monkeypatch):
    """Qazishda tunnel qulasa Konchi o'ladi ("N-tunneldan topildi"); 🪖 Temir qalqon bir marta saqlaydi."""
    from mafia_zone import texts
    from mafia_zone.engine import game as gm
    monkeypatch.setattr(gm, "DIG_DEATH", 1.0)  # har qazish - qulash
    g = mk("don", "konchi", *["tinch"] * 8, p2={"ironshield": 1})
    ev = night(g, (2, "dig", None))
    assert g.get(2).alive and [e.kind for e in ev if e.uid == 2][:3] == ["item_used", "dig_saved", "dug"]
    pub, _ = texts.morning(g, ev)
    assert any("temir qalqondan foydalandi va kondan omon chiqdi" in t for t in pub)
    ev = night(g, (2, "dig", None))  # qalqon bir o'yinda bir marta: endi halok
    col = [e for e in ev if e.kind == "collapsed"]
    assert not g.get(2).alive and len(col) == 1 and 1 <= col[0].data["tunnel"] <= gm.TUNNELS
    assert "dug" not in [e.kind for e in ev] and 2 in texts.victims(ev)
    pub, _ = texts.morning(g, ev)
    assert any(t.startswith("🪦 Bugun tunda") and f"{col[0].data['tunnel']}-tunneldan topildi" in t for t in pub)
    monkeypatch.setattr(gm, "DIG_DEATH", 0.0)  # qulamasa - odatdagidek
    g = mk("don", "konchi", *["tinch"] * 8)
    ev = night(g, (2, "dig", None))
    assert g.get(2).alive and "dug" in [e.kind for e in ev]


def test_deal_killer_cap_and_balance_table():
    """Qotil neytrallar ko'pi bilan 1 ta; 5/6/10 kishida maxsus tinch rol 1 ta kam, 7 da 1 ta ko'p (prod statistikasi)."""
    from mafia_zone.engine import setup
    killers = {"qotil", "gazabkor", "sehrgar", "vampir"}
    for n in range(12, 61):
        for seed in range(30):
            assert sum(x in killers for x in deal(n, random.Random(seed))) <= setup.MAX_KILLERS, (n, seed)
    plain = lambda n: [deal(n, random.Random(s)).count("tinch") for s in range(20)]
    assert set(plain(5)) == {2} and set(plain(6)) == {2} and set(plain(7)) == {0} and set(plain(10)) == {2}


def test_assign_rotates_roles():
    """Bir xil 8 kishi 400 o'yin: Don ketma-ket kamdan-kam (tasodif ~12.5%), uzoq vaqt Tinch qolish yo'q,
    uzoq muddatda hamma teng (har kim Don ~50 marta)."""
    from collections import Counter
    from mafia_zone.engine.setup import assign
    hist = {u: [] for u in range(8)}
    don, again, tinch_streak, cur = Counter(), 0, 0, Counter()
    for g in range(400):
        rng = random.Random(g)
        roles = assign(deal(8, rng), [hist[u] for u in range(8)], random.Random(f"{g}:a"))
        assert sorted(roles) == sorted(deal(8, random.Random(g)))  # tarkib o'zgarmaydi
        for u, r in enumerate(roles):
            again += r == "don" and hist[u][:1] == ["don"]
            don[u] += r == "don"
            cur[u] = cur[u] + 1 if r == "tinch" else 0
            tinch_streak = max(tinch_streak, cur[u])
            hist[u] = [r] + hist[u][:2]
    assert again / 400 < 0.04, again
    assert all(35 <= don[u] <= 65 for u in range(8)), don
    assert tinch_streak <= 5, tinch_streak


def test_konchi_always_from_15():
    from mafia_zone.engine.setup import KONCHI_ALWAYS
    for n in range(KONCHI_ALWAYS, 61):
        for seed in range(20):
            assert "konchi" in deal(n, random.Random(seed)), (n, seed)
    assert all("konchi" not in deal(20, random.Random(s), frozenset({"konchi"})) for s in range(20))  # o'chirilgan
    assert not all("konchi" in deal(14, random.Random(s)) for s in range(40))  # 14 da - tasodifiy


def test_doc_does_not_fool_ovchi():
    """Ovchiga Hujjat ishlamaydi va sarflanmaydi; o'sha tun Komissarga esa ishlaydi."""
    g = mk("don", "ovchi", "komissar", "tinch", "tinch", "tinch", "tinch", p1={"doc": 1})
    ev = night(g, (2, "check", 1), (3, "check", 1))
    res = {e.uid: e.data["result"] for e in ev if e.kind == "checked"}
    assert res == {2: "don", 3: "tinch"} and g.get(1).items["doc"] == 0
    g = mk("don", "ovchi", "tinch", "tinch", "tinch", "tinch", p1={"doc": 1})
    ev = night(g, (2, "check", 1))
    assert [e.data["result"] for e in ev if e.kind == "checked"] == ["don"] and g.get(1).items["doc"] == 1


def test_couple_bros_land_on_one_pair():
    """💞 Aka va Uka bitta juftga: Akaning jufti bilan Uka egasi almashadi; sotib olingan rol tortib olinmaydi."""
    g = couple_game("aka", "doktor", "don", "uka", "tinch", "tinch")
    g.bros_to_pair()
    assert [p.role for p in g.players] == ["aka", "uka", "don", "doktor", "tinch", "tinch"]
    g = couple_game("aka", "doktor", "don", "uka")
    g.get(2).items["r_doktor"] = 1  # Akaning jufti Doktorni sotib olgan - Ukaning jufti bilan almashadi
    g.bros_to_pair()
    assert [p.role for p in g.players] == ["don", "doktor", "aka", "uka"]
    g = mk("aka", "doktor", "don", "uka")  # oddiy o'yin - o'zgarishsiz
    g.bros_to_pair()
    assert [p.role for p in g.players] == ["aka", "doktor", "don", "uka"]


def test_komissar_rifle_pierces_every_protection():
    """🔫 Miltiq: faqat Komissarda; o'qi Doktor, qalqon, immunitet (Sehrgar), Voris o'zgarishidan o'tadi; bir marta."""
    g = mk("komissar", "doktor", "don", "tinch", "sehrgar", "mafiya", "tinch", "tinch", p1={"rifle": 1}, p3={"shield": 1})
    g.day = 2
    assert g.has_rifle(1) and not g.has_rifle(2)
    assert g.submit(1, "shoot", 3, rifle=True) and g.submit(2, "heal", 3)
    ev = g.resolve_night()
    assert not g.get(3).alive and "shield" in g.get(3).used  # Doktor ham, qalqon ham qutqarmadi; qalqon ketdi
    assert any(e.kind == "item_used" and e.uid == 3 and e.data == {"item": "shield", "pierced": True} for e in ev)
    pierced = next(e for e in ev if e.kind == "pierced")
    assert pierced.target == 3 and pierced.data["by"] == ["heal", "shield"]
    from mafia_zone import texts
    _, priv = texts.morning(g, ev)
    mine = [t for u, t in priv if u == 3]
    assert mine == ["🔫 Tunda sizni miltiq bilan otishdi — 👨‍⚕️ Doktorning davosi, 🛡 Qalqoningiz yordam bera olmadi."]
    heal = next(e for e in ev if e.kind == "result" and e.uid == 2)
    assert heal.data["died"] and not heal.data["ok"]  # Doktorga "hech kim hujum qilmadi" deyilmaydi
    assert any(e.kind == "item_used" and e.uid == 1 and e.data["item"] == "rifle" for e in ev)
    assert not g.has_rifle(1) and g.rifle == []  # bir o'yinda bir marta
    g.start_voting(); g.resolve_vote()
    assert g.submit(1, "shoot", 5, rifle=True) and 1 not in g.rifle  # miltiq tugadi - oddiy o'q
    g.resolve_night()
    assert g.get(5).alive  # Sehrgar Komissar o'qidan immun
    # miltiq bilan Sehrgar ham, Voris ham o'ladi
    for victim in ("sehrgar", "voris"):
        g = mk("komissar", "don", victim, "tinch", "tinch", p1={"rifle": 1})
        night(g)
        g.start_voting(); g.resolve_vote()
        assert g.submit(1, "shoot", 3, rifle=True)
        g.resolve_night()
        assert not g.get(3).alive and g.get(3).role == victim
    # tanlovni o'zgartirsa yoki uxlatilsa - miltiq sarflanmaydi
    g = mk("komissar", "kezuvchi", "don", "tinch", "tinch", p1={"rifle": 1})
    g.day = 2
    assert g.submit(1, "shoot", 3, rifle=True) and g.submit(1, "shoot", 3) and g.rifle == []
    assert g.submit(1, "shoot", 3, rifle=True) and g.submit(2, "block", 1)
    g.resolve_night()
    assert g.get(3).alive and g.has_rifle(1)
    g = mk("tinch", "komissar", "don", "tinch", p1={"rifle": 1})  # Komissar emas - miltiq ishlamaydi
    assert not g.has_rifle(1)


def test_vest_stops_qotil_and_yollanma_only():
    """🦺 Bronejilet: Qotil va Yollanma qotildan 1 marta saqlaydi; mafiya/Komissar o'qidan emas (u yerda qalqon)."""
    g = mk("don", "yollanma", "tinch", "qotil", "tinch", "tinch", "tinch", "tinch", p3={"vest": 1})
    ev = night(g, (2, "hit", 3))
    assert g.get(3).alive and "vest" in g.get(3).used and any(e.kind == "saved" and e.data["by"] == "vest" for e in ev)
    ev = night(g, (4, "kill", 3))  # bir o'yinda bir marta
    assert not g.get(3).alive
    g = mk("don", "tinch", "tinch", "qotil", "tinch", "tinch", p3={"vest": 1, "shield": 1})
    night(g, (1, "mafia_kill", 3), (4, "kill", 3))  # mafiya ham otdi - Bronejilet yetmaydi, qalqon ishlaydi
    assert g.get(3).alive and g.get(3).used == ["shield"]
    g = mk("don", "tinch", "tinch", "tinch", "tinch", p3={"vest": 1})
    night(g, (1, "mafia_kill", 3))
    assert not g.get(3).alive and g.get(3).items == {"vest": 1}
