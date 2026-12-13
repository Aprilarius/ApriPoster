from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def build_moderation_keyboard(
    post_id: int,
    *,
    ai_enabled: bool = False,
    has_edited_text: bool = False,
    vk_url: str | None = None,
) -> InlineKeyboardMarkup:
    """Build 1-tap pre-moderation inline keyboard."""
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(text="✅ Опубликовать", callback_data=f"mod:pub:{post_id}"),
            InlineKeyboardButton(text="🕒 В очередь", callback_data=f"mod:queue:{post_id}"),
        ],
        [
            InlineKeyboardButton(text="⏰ +1ч", callback_data=f"mod:delay1:{post_id}"),
            InlineKeyboardButton(text="⏰ +3ч", callback_data=f"mod:delay3:{post_id}"),
        ],
        [
            InlineKeyboardButton(text="✏️ Править", callback_data=f"mod:edit:{post_id}"),
            InlineKeyboardButton(text="❌ Пропустить", callback_data=f"mod:skip:{post_id}"),
        ],
    ]

    extra_row: list[InlineKeyboardButton] = []
    if ai_enabled:
        extra_row.append(
            InlineKeyboardButton(text="✨ AI-рерайт", callback_data=f"mod:ai:{post_id}")
        )
    if has_edited_text:
        extra_row.append(
            InlineKeyboardButton(text="↩️ Сбросить правку", callback_data=f"mod:reset:{post_id}")
        )
    if vk_url:
        extra_row.append(InlineKeyboardButton(text="🔗 Пост в ВК", url=vk_url))
    if extra_row:
        rows.append(extra_row)

    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_pipelines_keyboard(pipelines: list[tuple[int, str, bool]]) -> InlineKeyboardMarkup:
    """Build inline keyboard for /pipelines management in Telegram."""
    rows: list[list[InlineKeyboardButton]] = []
    for pid, name, is_active in pipelines:
        state_icon = "🟢" if is_active else "⏸️"
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{state_icon} {name[:24]}",
                    callback_data=f"pipe:toggle:{pid}",
                ),
                InlineKeyboardButton(
                    text="📥 Забрать",
                    callback_data=f"pipe:fetch:{pid}",
                ),
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)
