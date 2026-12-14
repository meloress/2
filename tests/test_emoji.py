import asyncio

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import SendMessage
from aiogram.types import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb

from mafia_zone import emoji


@pytest.fixture(autouse=True)
def mapping():
    emoji.DISABLED = False
    emoji.load({"⚖️": "222", "💼": "555", "💣": "777", "🙂": "1", "🙂️": "2"})
    yield
    emoji.load({})
    emoji.DISABLED = False


def test_premiumize_only_known_and_whole_emoji():
    out = emoji.premiumize("⚖ sud · ⚖️ sud · 💣 Afsungar · 🤵🏻 Don · 👨‍💼 Advokat · 💼")
    assert out.count('emoji-id="222"') == 2 and '<tg-emoji emoji-id="777">💣</tg-emoji>' in out
    assert "🤵🏻 Don" in out  # to'plamda yo'q - oddiy qoladi
    assert "👨‍💼 Advokat" in out and out.endswith('<tg-emoji emoji-id="555">💼</tg-emoji>')  # ZWJ bo'lagi emas
    assert emoji.IDS["🙂"] == "1"  # takrorlansa birinchisi


def test_premiumize_skips_links_and_code():
    html = '💣 <a href="tg://user?id=1">💣 Ali</a> <code>💣</code> 💣'
    out = emoji.premiumize(html)
    assert out.count("tg-emoji emoji-id") == 2 and '<a href="tg://user?id=1">💣 Ali</a>' in out


def test_iconize_buttons():
    kb = emoji.iconize(Kb(inline_keyboard=[[Btn(text="⚖️ Ovoz", callback_data="x"),
                                            Btn(text="⚖️", callback_data="y"),
                                            Btn(text="🤵🏻 Don", callback_data="z", style="danger")]]))
    a, b, c = kb.inline_keyboard[0]
    assert (a.text, a.icon_custom_emoji_id) == ("Ovoz", "222")
    assert b.icon_custom_emoji_id is None  # faqat emoji bo'lsa, matn bo'sh qolmasin
    assert c.text == "🤵🏻 Don" and c.icon_custom_emoji_id is None and c.style == "danger"


def test_middleware_falls_back_and_disables():
    calls = []

    async def make_request(bot, method):
        calls.append(method)
        if "tg-emoji" in method.text:
            raise TelegramBadRequest(method=method, message="Bad Request: custom emoji not allowed")
        return "ok"

    m = SendMessage(chat_id=1, text="⚖️ Sud", reply_markup=Kb(inline_keyboard=[[Btn(text="⚖️ Ovoz", callback_data="v")]]))
    assert asyncio.run(emoji.PremiumEmoji()(make_request, None, m)) == "ok"
    assert len(calls) == 2 and "tg-emoji" in calls[0].text and calls[1].text == "⚖️ Sud"
    assert calls[0].reply_markup.inline_keyboard[0][0].icon_custom_emoji_id == "222"
    assert not emoji.IDS  # bir marta rad etilsa - o'chadi, keyingi xabarlar bir marta ketadi
    assert asyncio.run(emoji.PremiumEmoji()(make_request, None, m)) == "ok" and len(calls) == 3


def test_load_pack_failure_is_quiet():
    class Bot:
        async def get_sticker_set(self, name):
            raise RuntimeError("yo'q")
    asyncio.run(emoji.load_pack(Bot(), "Nope"))
    assert emoji.IDS  # fixture mosligi o'zgarmadi


def test_names_keep_plain_emoji_in_text_and_buttons():
    """Niknamedagi oddiy emoji premium emojiga almashtirilmaydi: matnda ham, tugmada ham."""
    from mafia_zone import pro, texts
    calls = []

    async def make_request(bot, method):
        calls.append(method)
        return "ok"

    name = pro.short("💣 Ali 💼")
    m = SendMessage(chat_id=1, text=f"💣 <b>{texts.escape(name)}</b>",
                    reply_markup=Kb(inline_keyboard=[[Btn(text=name, callback_data="v"),
                                                      Btn(text=f"3. {name}", callback_data="w")]]))
    asyncio.run(emoji.PremiumEmoji()(make_request, None, m))
    sent = calls[-1]
    assert sent.text == '<tg-emoji emoji-id="777">💣</tg-emoji> <b>💣 Ali 💼</b>'  # botniki - almashadi, ism - yo'q
    a, b = sent.reply_markup.inline_keyboard[0]
    assert (a.text, a.icon_custom_emoji_id) == ("💣 Ali 💼", None) and b.text == "3. 💣 Ali 💼"
    assert pro.short(name) == name  # ikki marta o'ralmaydi


def test_user_text_kept_as_sent():
    """O'yinchi yozgani (so'nggi so'z, o'liklar chati...): premium emoji saqlanadi, oddiy emoji almashtirilmaydi."""
    from aiogram.types import MessageEntity
    from mafia_zone import texts
    u16 = lambda s: len(s.encode("utf-16-le")) // 2  # Telegram ofsetlari UTF-16 da
    text = "xayr 💣 do'stlar 😎"
    at = u16(text[:text.index("😎")])
    ents = [MessageEntity(type="custom_emoji", offset=at, length=2, custom_emoji_id="999"),
            MessageEntity(type="bold", offset=0, length=4),  # o'yinchi formatlashi saqlanadi
            MessageEntity(type="text_link", offset=5, length=2, url="https://x.y")]  # havola - yo'q
    said = texts.said(text, ents)
    assert '<tg-emoji emoji-id="999">😎</tg-emoji>' in said and "<b>xayr</b>" in said and "x.y" not in said
    long = texts.said("a" * 600, [MessageEntity(type="italic", offset=0, length=3),
                                  MessageEntity(type="bold", offset=490, length=50)])
    assert "<i>aaa</i>" in long and "<b>" not in long  # kesilgan joydan oshgan formatlash tashlanadi
    out = emoji.premiumize("💣 " + texts.ghost("Ali", said))
    assert out.startswith('<tg-emoji emoji-id="777">💣</tg-emoji>')  # botning o'z matni - almashtiriladi
    assert "<b>xayr</b> 💣 do'stlar" in out and 'emoji-id="999"' in out and texts.USER_MARK not in out
    assert texts.USER_MARK not in emoji.premiumize(texts.said("salom"))
    assert texts.said("<b>x</b>") == f"{texts.USER_MARK}&lt;b&gt;x&lt;/b&gt;{texts.USER_MARK}"
    cut = texts.said("+  " + text, [MessageEntity(type="custom_emoji", offset=3 + at, length=2, custom_emoji_id="999")],
                     skip=3)  # "+" va bo'shliq olib tashlanadi
    assert cut.startswith(texts.USER_MARK + "xayr") and 'emoji-id="999">😎<' in cut


def test_role_portraits_every_role_its_own():
    """Har bir rol emojisi o'z portretiga almashadi: 🤵🏻 Don va 🤵🏼 Mafiya farqlanadi, 👨‍⚕️ ichidagi 👨 (Tinch) emas."""
    from mafia_zone import config, texts
    from mafia_zone.engine.roles import ROLES
    assert set(config.ROLE_EMOJI) == set(ROLES) and len(set(config.ROLE_EMOJI.values())) == len(ROLES)
    emoji.load_roles(config.ROLE_EMOJI)
    for code in ROLES:
        out = emoji.premiumize(texts.role(code))
        assert out.count("<tg-emoji") == 1 and f'emoji-id="{config.ROLE_EMOJI[code]}"' in out, code


def test_icon_emoji_money_items_teams_phases():
    """Pul, himoyalar, jamoa sarlavhalari, tun/kun: o'z rasmi; 👤 (profil) oddiy qoladi; 🤵 jamoa nomi - Don."""
    from mafia_zone import config
    emoji.load_roles(config.ROLE_EMOJI, config.ICON_EMOJI)
    for e, i in config.ICON_EMOJI.items():
        assert emoji.premiumize(f"{e} x") == f'<tg-emoji emoji-id="{i}">{e}</tg-emoji> x', e
    assert "<tg-emoji" not in emoji.premiumize("👤 Ism")
    assert config.ICON_EMOJI["🤵"] == config.ROLE_EMOJI["don"]
    assert f'emoji-id="{config.ROLE_EMOJI["mafiya"]}"' in emoji.premiumize("🤵🏼 Mafiya")  # teri rangi - o'z portreti


def test_captions_premiumized_too():
    """Rasm/fayl izohi va izoh tahriri ham premium belgilar oladi (chek adminga, panel e'loni)."""
    from aiogram.methods import EditMessageCaption, SendDocument, SendPhoto
    calls = []

    async def make_request(bot, method):
        calls.append(method)
        return "ok"
    for m in (SendPhoto(chat_id=1, photo="x", caption="💣 chek"), SendDocument(chat_id=1, document="x", caption="💣 chek"),
              EditMessageCaption(chat_id=1, message_id=2, caption="💣 chek")):
        asyncio.run(emoji.PremiumEmoji()(make_request, None, m))
        assert calls[-1].caption == '<tg-emoji emoji-id="777">💣</tg-emoji> chek', type(m).__name__


def test_group_can_turn_role_portraits_off():
    """/settings 🖼 Rol emojilari ❌: shu guruhda va shu guruh o'yinchisining shaxsiy chatida faqat rol portretlari
    oddiy emoji (matn va tugma ikonkasi); 💵 🌙 kabi belgilar va boshqa guruhlar o'zgarmaydi; bazadan tiklanadi."""
    import asyncio
    from aiogram.methods import SendMessage
    from aiogram.types import InlineKeyboardButton as B, InlineKeyboardMarkup as K
    from mafia_zone import config, db, handlers, runner, texts
    emoji.load_roles(config.ROLE_EMOJI, config.ICON_EMOJI)
    don, money = texts.role("don"), "💵 100"
    assert emoji.premiumize(don, roles=False) == don and "<tg-emoji" in emoji.premiumize(money, roles=False)
    assert "<tg-emoji" not in emoji.premiumize("🤵 Mafiya", roles=False)  # 🤵 = Don portreti - u ham rol
    for head in ("🏘 Tinch aholilar - 5", "🪙 Yakka rollar - 1"):  # jamoa sarlavhalari ham oddiy
        assert "<tg-emoji" not in emoji.premiumize(head, roles=False) and "<tg-emoji" in emoji.premiumize(head)
    assert "<tg-emoji" in emoji.premiumize("🌙 💎 🛡", roles=False)

    async def go():
        await db.init()
        chat, other, uid = -99001, -99002, 99001
        await db.group_settings(chat, "G")
        s = await db.group_settings(chat)
        assert s["role_emoji"] is True and "s:role_emoji" in str(handlers.settings_kb(s))
        await db.save_group_settings(chat, {**s, "role_emoji": False})
        sent = []

        async def make_request(bot, method):
            sent.append(method)
            return "ok"
        kb = K(inline_keyboard=[[B(text=f"{don} x", callback_data="a")]])
        from types import SimpleNamespace
        r = SimpleNamespace(chat_id=chat)
        runner.PLAYING[uid] = r
        try:
            for c in (chat, uid, other):
                await emoji.PremiumEmoji()(make_request, None, SendMessage(chat_id=c, text=f"{don} {money}", reply_markup=kb))
        finally:
            runner.PLAYING.pop(uid, None)
        off_group, off_pm, on = sent
        for m in (off_group, off_pm):  # rol oddiy, pul premium, tugmada rol ikonkasi yo'q
            assert m.text.count("<tg-emoji") == 1 and config.ICON_EMOJI["💵"] in m.text
            assert not m.reply_markup.inline_keyboard[0][0].icon_custom_emoji_id
        assert on.text.count("<tg-emoji") == 2 and on.reply_markup.inline_keyboard[0][0].icon_custom_emoji_id
        emoji.ROLES_OFF.clear()
        await db.load_role_emoji()  # restartdan keyin ham o'chiq
        assert chat in emoji.ROLES_OFF
        await db.save_group_settings(chat, {**s, "role_emoji": True})
        assert chat not in emoji.ROLES_OFF
    asyncio.run(go())
