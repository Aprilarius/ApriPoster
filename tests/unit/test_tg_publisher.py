from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

from apriposter.services.tg_publisher import TelegramPublisher, build_url_buttons, render_post_html


def _make_mock_bot() -> AsyncMock:
    bot = AsyncMock()
    bot.send_message = AsyncMock(return_value=SimpleNamespace(message_id=10))
    bot.send_photo = AsyncMock(return_value=SimpleNamespace(message_id=11))
    bot.send_media_group = AsyncMock(
        return_value=[SimpleNamespace(message_id=12), SimpleNamespace(message_id=13)]
    )
    return bot


def test_render_post_html_escapes_user_text() -> None:
    rendered = render_post_html("5 < 10 & <b>raw</b>", '<a href="https://t.me/ch">Канал</a>')
    assert "5 &lt; 10 &amp; &lt;b&gt;raw&lt;/b&gt;" in rendered
    assert '<a href="https://t.me/ch">Канал</a>' in rendered


def test_build_url_buttons() -> None:
    kb = build_url_buttons([{"text": "Источник", "url": "https://vk.com/post"}])
    assert kb is not None
    assert kb.inline_keyboard[0][0].text == "Источник"


async def test_single_photo_short_caption_uses_send_photo() -> None:
    bot = _make_mock_bot()
    pub = TelegramPublisher(bot=bot)
    await pub.publish(
        "@test_chan",
        text="Короткий пост",
        photo_urls=["https://vk.com/p1.jpg"],
    )
    bot.send_photo.assert_awaited_once()
    bot.send_message.assert_not_awaited()
    await pub.close()


async def test_single_photo_long_caption_uses_hidden_link() -> None:
    bot = _make_mock_bot()
    pub = TelegramPublisher(bot=bot)
    long_text = "А" * 1200
    await pub.publish(
        "@test_chan",
        text=long_text,
        photo_urls=["https://vk.com/p1.jpg"],
        caption_strategy="hidden_link",
    )
    bot.send_message.assert_awaited_once()
    kwargs = bot.send_message.await_args.kwargs
    assert "&#8203;" in kwargs["text"]
    assert kwargs["link_preview_options"].show_above_text is True
    bot.send_photo.assert_not_awaited()
    await pub.close()


async def test_album_long_caption_uses_split_message() -> None:
    bot = _make_mock_bot()
    pub = TelegramPublisher(bot=bot)
    long_text = "Б" * 1200
    msgs = await pub.publish(
        "@test_chan",
        text=long_text,
        photo_urls=["https://vk.com/p1.jpg", "https://vk.com/p2.jpg"],
        caption_strategy="hidden_link",
    )
    bot.send_media_group.assert_awaited_once()
    bot.send_message.assert_awaited_once()
    assert len(msgs) == 3
    await pub.close()
