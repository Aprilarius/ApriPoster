from __future__ import annotations

import html
import logging
from typing import Any

import httpx
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    BufferedInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    LinkPreviewOptions,
    Message,
)

from apriposter.security import validate_public_http_url
from apriposter.services.ai_adapter import AIAdapter

logger = logging.getLogger(__name__)

TG_MESSAGE_LIMIT = 4096
TG_CAPTION_LIMIT = 1024
MAX_PHOTO_BYTES = 15 * 1024 * 1024


def render_post_html(text: str, signature_html: str = "") -> str:
    """Escape raw post text for Telegram HTML mode and append signature HTML."""
    escaped = html.escape(text.strip()) if text else ""
    sig = signature_html.strip()
    if escaped and sig:
        return f"{escaped}\n\n{sig}"
    return escaped or sig


def build_url_buttons(url_buttons: list[dict[str, str]] | None) -> InlineKeyboardMarkup | None:
    """Build inline URL keyboard from pipeline format_config."""
    if not url_buttons:
        return None
    rows: list[list[InlineKeyboardButton]] = []
    for btn in url_buttons:
        label = str(btn.get("text", "")).strip()
        url = str(btn.get("url", "")).strip()
        if label and url:
            rows.append([InlineKeyboardButton(text=label, url=url)])
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


def _truncate_text(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def render_post_html_bounded(
    text: str, signature_html: str = "", limit: int = TG_MESSAGE_LIMIT
) -> str:
    """Render HTML post within limit, truncating body text without breaking signature HTML."""
    escaped = html.escape(text.strip()) if text else ""
    sig = signature_html.strip()
    if not escaped:
        return sig[:limit]
    if not sig:
        return _truncate_text(escaped, limit)

    sep = "\n\n"
    full = f"{escaped}{sep}{sig}"
    if len(full) <= limit:
        return full

    body_budget = max(0, limit - len(sep) - len(sig))
    if body_budget == 0:
        return sig[:limit]
    return f"{_truncate_text(escaped, body_budget)}{sep}{sig}"


class TelegramPublisher:
    """Publishes text, single photo, and photo albums to Telegram with 1024-char handling."""

    def __init__(
        self,
        bot: Bot,
        http_client: httpx.AsyncClient | None = None,
        ai_adapter: AIAdapter | None = None,
    ) -> None:
        self._bot = bot
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(timeout=20.0)
        self._ai = ai_adapter

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _download_photo(self, url: str, idx: int) -> BufferedInputFile:
        if not validate_public_http_url(url):
            raise ValueError(f"Blocked non-public photo URL: {url}")
        chunks: list[bytes] = []
        total = 0
        async with self._client.stream("GET", url) as resp:
            resp.raise_for_status()
            async for chunk in resp.aiter_bytes(chunk_size=65536):
                total += len(chunk)
                if total > MAX_PHOTO_BYTES:
                    raise ValueError(f"Photo exceeds {MAX_PHOTO_BYTES} bytes limit")
                chunks.append(chunk)
        return BufferedInputFile(b"".join(chunks), filename=f"photo_{idx}.jpg")

    async def publish(
        self,
        chat_id: int | str,
        *,
        text: str,
        photo_urls: list[str],
        signature_html: str = "",
        caption_strategy: str = "hidden_link",
        url_buttons: list[dict[str, str]] | None = None,
        extra_markup: InlineKeyboardMarkup | None = None,
    ) -> list[Message]:
        """Publish post to chat_id and return sent Message objects."""
        photos = photo_urls[:10]
        rendered = render_post_html(text, signature_html)
        markup = extra_markup or build_url_buttons(url_buttons)

        # Case 1: Text-only
        if not photos:
            bounded_html = render_post_html_bounded(text, signature_html, TG_MESSAGE_LIMIT)
            msg = await self._bot.send_message(
                chat_id=chat_id,
                text=bounded_html or " ",
                reply_markup=markup,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
            return [msg]

        # Optional AI compression if caption exceeds 1024
        if len(rendered) > TG_CAPTION_LIMIT and caption_strategy == "ai_compress":
            if self._ai and self._ai.is_enabled:
                sig_len = len(signature_html.strip()) + 4
                budget = max(300, TG_CAPTION_LIMIT - sig_len)
                compressed = await self._ai.compress(text, max_chars=budget)
                if compressed:
                    rendered = render_post_html(compressed, signature_html)

        # Case 2: Single photo
        if len(photos) == 1:
            photo_url = photos[0]
            if len(rendered) <= TG_CAPTION_LIMIT:
                msg = await self._send_single_photo(chat_id, photo_url, rendered, markup)
                return [msg]

            if caption_strategy == "hidden_link":
                hidden = f'<a href="{html.escape(photo_url, quote=True)}">&#8203;</a>{rendered}'
                if len(hidden) <= TG_MESSAGE_LIMIT:
                    msg = await self._bot.send_message(
                        chat_id=chat_id,
                        text=hidden,
                        reply_markup=markup,
                        link_preview_options=LinkPreviewOptions(
                            is_disabled=False,
                            show_above_text=True,
                        ),
                    )
                    return [msg]

            # Fallback: split_message
            photo_msg = await self._send_single_photo(chat_id, photo_url, "", None)
            bounded_html = render_post_html_bounded(text, signature_html, TG_MESSAGE_LIMIT)
            text_msg = await self._bot.send_message(
                chat_id=chat_id,
                text=bounded_html,
                reply_markup=markup,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
            return [photo_msg, text_msg]

        # Case 3: Media group (2..10 photos)
        if len(rendered) <= TG_CAPTION_LIMIT:
            msgs = await self._send_media_group(chat_id, photos, caption=rendered)
            if extra_markup:
                ctrl = await self._bot.send_message(
                    chat_id=chat_id,
                    text="Управление постом:",
                    reply_markup=extra_markup,
                )
                msgs.append(ctrl)
            return msgs

        # Album with >1024 chars -> split_message
        msgs = await self._send_media_group(chat_id, photos, caption="")
        bounded_html = render_post_html_bounded(text, signature_html, TG_MESSAGE_LIMIT)
        text_msg = await self._bot.send_message(
            chat_id=chat_id,
            text=bounded_html,
            reply_markup=markup,
            link_preview_options=LinkPreviewOptions(is_disabled=True),
        )
        msgs.append(text_msg)
        return msgs

    async def _send_single_photo(
        self,
        chat_id: int | str,
        photo_url: str,
        caption: str,
        markup: InlineKeyboardMarkup | None,
    ) -> Message:
        try:
            return await self._bot.send_photo(
                chat_id=chat_id,
                photo=photo_url,
                caption=caption or None,
                reply_markup=markup,
            )
        except TelegramBadRequest as exc:
            logger.debug("Direct photo URL failed (%s), falling back to upload", exc)
            file_obj = await self._download_photo(photo_url, 0)
            return await self._bot.send_photo(
                chat_id=chat_id,
                photo=file_obj,
                caption=caption or None,
                reply_markup=markup,
            )

    async def _send_media_group(
        self,
        chat_id: int | str,
        photo_urls: list[str],
        caption: str,
    ) -> list[Message]:
        media: list[Any] = [
            InputMediaPhoto(media=url, caption=caption if idx == 0 and caption else None)
            for idx, url in enumerate(photo_urls)
        ]
        try:
            return await self._bot.send_media_group(chat_id=chat_id, media=media)
        except TelegramBadRequest as exc:
            logger.debug("Direct media group URLs failed (%s), falling back to upload", exc)
            uploaded_media = []
            for idx, url in enumerate(photo_urls):
                file_obj = await self._download_photo(url, idx)
                uploaded_media.append(
                    InputMediaPhoto(
                        media=file_obj,
                        caption=caption if idx == 0 and caption else None,
                    )
                )
            return await self._bot.send_media_group(chat_id=chat_id, media=uploaded_media)
