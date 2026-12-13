from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock

from apriposter.bot.middleware import AdminOnlyMiddleware
from apriposter.security import sanitize_secrets, validate_public_http_url
from apriposter.services.log_buffer import RingBufferLogHandler
from apriposter.services.tg_publisher import render_post_html_bounded


async def test_admin_middleware_fail_closed_when_empty() -> None:
    mw = AdminOnlyMiddleware([])
    handler = AsyncMock(return_value="ok")
    res = await mw(handler, SimpleNamespace(), {"event_from_user": SimpleNamespace(id=123)})
    assert res is None
    handler.assert_not_awaited()


def test_sanitize_secrets_redacts_tokens() -> None:
    raw = (
        "Failed POST https://api.telegram.org/bot123456:ABCdefGHIjklMNOpqrsTUVwxyz/getMe "
        "access_token=vk1.a.secret_value_123 Bearer my_secret_bearer custom_secret_99"
    )
    sanitized = sanitize_secrets(raw, extra_secrets=["custom_secret_99"])
    assert "ABCdefGHIjklMNOpqrsTUVwxyz" not in sanitized
    assert "vk1.a.secret_value_123" not in sanitized
    assert "my_secret_bearer" not in sanitized
    assert "custom_secret_99" not in sanitized
    assert "[REDACTED]" in sanitized


def test_validate_public_http_url_blocks_ssrf_targets() -> None:
    assert validate_public_http_url("https://sun9.userapi.com/photo.jpg") is True
    assert validate_public_http_url("http://localhost:8000/test") is False
    assert validate_public_http_url("http://127.0.0.1/admin") is False
    assert validate_public_http_url("http://169.254.169.254/latest/meta-data/") is False
    assert validate_public_http_url("http://10.0.0.1/internal") is False
    assert validate_public_http_url("file:///etc/passwd") is False


def test_log_buffer_redacts_registered_secrets() -> None:
    handler = RingBufferLogHandler(maxlen=10)
    handler.set_secrets(["super_secret_vk_token"])
    logger = logging.getLogger("test.security.log")
    logger.setLevel(logging.INFO)
    logger.handlers = [handler]
    logger.propagate = False

    logger.error("Request failed with token super_secret_vk_token")
    entries = handler.get_entries()
    assert len(entries) == 1
    assert "super_secret_vk_token" not in entries[0].message
    assert "[REDACTED]" in entries[0].message


def test_render_post_html_bounded_preserves_signature() -> None:
    sig = '<a href="https://t.me/mychan">Подписаться</a>'
    body = "X" * 5000
    rendered = render_post_html_bounded(body, sig, limit=4096)
    assert len(rendered) <= 4096
    assert rendered.endswith(sig)
