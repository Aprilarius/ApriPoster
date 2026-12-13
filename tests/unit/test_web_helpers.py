from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

from apriposter.bot.keyboards import build_moderation_keyboard
from apriposter.bot.middleware import AdminOnlyMiddleware
from apriposter.web.routes import _parse_replace_rules, _parse_url_buttons


def test_parse_url_buttons_filters_invalid_lines() -> None:
    raw = (
        "Наш сайт | https://example.com\n"
        "bad line without pipe\n"
        "bad scheme | ftp://example.com\n"
        "Чат | tg://resolve?domain=testchat\n"
    )
    parsed = _parse_url_buttons(raw)
    assert parsed == [
        {"text": "Наш сайт", "url": "https://example.com"},
        {"text": "Чат", "url": "tg://resolve?domain=testchat"},
    ]


def test_build_moderation_keyboard_with_vk_url_and_ai() -> None:
    kb = build_moderation_keyboard(
        42,
        ai_enabled=True,
        has_edited_text=True,
        vk_url="https://vk.com/wall-123_456",
    )
    flat_texts = [btn.text for row in kb.inline_keyboard for btn in row]
    assert "✅ Опубликовать" in flat_texts
    assert "⏰ +1ч" in flat_texts
    assert "⏰ +3ч" in flat_texts
    assert "✨ AI-рерайт" in flat_texts
    assert "↩️ Сбросить правку" in flat_texts
    assert "🔗 Пост в ВК" in flat_texts


def test_parse_replace_rules() -> None:
    raw = (
        "vk.com/old => t.me/new\n"
        "re:Реклама\\. => \n"
        "invalid line without separator\n"
    )
    assert _parse_replace_rules(raw) == [
        {"find": "vk.com/old", "replace": "t.me/new"},
        {"find": "re:Реклама\\.", "replace": ""},
    ]


async def test_admin_only_middleware_blocks_non_admins() -> None:
    mw = AdminOnlyMiddleware([100, 200])
    handler = AsyncMock(return_value="ok")

    allowed = await mw(handler, SimpleNamespace(), {"event_from_user": SimpleNamespace(id=100)})
    assert allowed == "ok"
    assert handler.await_count == 1

    blocked = await mw(handler, SimpleNamespace(), {"event_from_user": SimpleNamespace(id=999)})
    assert blocked is None
    assert handler.await_count == 1
