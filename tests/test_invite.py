"""🤝 Do'stni taklif qilish: inline karta (rasm + tugma), rejim o'chiq bo'lsa - eski ulashish oynasi."""
import asyncio
from pathlib import Path
from types import SimpleNamespace as NS

from mafia_zone import config, handlers, panel, runner, texts

UID = 8_400_001


def test_button_follows_inline_mode(monkeypatch):
    monkeypatch.setattr(runner, "BOT_USERNAME", "TestBot")
    last = lambda: [handlers.start_kb(UID).inline_keyboard[-1][0], runner.profile_kb([], UID).inline_keyboard[-2][0]]
    monkeypatch.setattr(runner, "INLINE", False)
    assert all(b.text == texts.INVITE_BTN and "share/url" in b.url for b in last())
    monkeypatch.setattr(runner, "INLINE", True)
    for b in last():
        c = b.switch_inline_query_chosen_chat
        assert b.url is None and c.query == "" and c.allow_user_chats and c.allow_group_chats
        assert runner.bold_kb(runner.Kb(inline_keyboard=[[b]])).inline_keyboard[0][0].switch_inline_query_chosen_chat == c


def test_inline_card(monkeypatch):
    monkeypatch.setattr(runner, "BOT_USERNAME", "TestBot")
    out = []

    async def answer(results, **kw):
        out.append((results, kw))
    q = NS(query="nimadir", from_user=NS(id=UID, full_name="Ali <b>"), answer=answer)
    monkeypatch.setattr(config, "PANEL_URL", "https://x.uz")
    monkeypatch.setattr(runner, "INLINE", False)
    asyncio.run(handlers.on_inline(q))
    assert runner.INLINE  # rejim bot ishlab turganda yoqilgan bo'lsa ham tugma yangisiga o'tadi
    (r,), kw = out[0]
    assert kw["is_personal"]  # har kimga o'z taklif havolasi
    assert r.photo_url == "https://x.uz/static/invite.jpg" and "Ali &lt;b&gt;" in r.caption
    assert texts.USER_MARK not in r.caption and len(r.caption) <= 1024 and r.parse_mode == "HTML"
    play, add = (row[0] for row in r.reply_markup.inline_keyboard)
    assert play.url == f"https://t.me/TestBot?start=ref{UID}" and "startgroup" in add.url
    pic = Path(panel.STATIC, "invite.jpg").read_bytes()
    assert pic[:3] == b"\xff\xd8\xff" and len(pic) < 1_000_000
    monkeypatch.setattr(config, "PANEL_URL", "")
    r = handlers.invite_result(UID, "Ali")  # https manzil yo'q - rasmsiz maqola
    assert r.type == "article" and "Admiral" not in r.title and r.input_message_content.parse_mode == "HTML"


def test_inline_query_is_polled():
    from aiogram import Dispatcher
    assert handlers.router.inline_query.handlers and "inline_query" in handlers.router.resolve_used_update_types()
