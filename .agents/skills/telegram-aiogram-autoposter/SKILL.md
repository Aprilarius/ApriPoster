---
name: telegram-aiogram-autoposter
description: >-
  Best practices for aiogram 3.x publishing, 1024-char photo caption handling,
  media groups, and 1-tap pre-moderation inline keyboards (including Telegram's
  client-side AI editor workflow) in ApriPoster.
---

# Telegram & aiogram 3.x Autoposter Skill

Use this skill when implementing or modifying Telegram channel publishing, pre-moderation bot handlers, media groups, or caption-length strategies in ApriPoster.

## 1. Bot Architecture & Access Control
- Use `aiogram 3.x` (`Bot`, `Dispatcher`, `Router`, `FSMContext`) with `DefaultBotProperties(parse_mode=ParseMode.HTML)`.
- **Security:** Every message/callback handler in the admin router must check `user.id in settings.admin_tg_ids` via a middleware or filter. Silently ignore or reject unauthorized users.
- Always HTML-escape user/VK text (`html.escape(text)`) before wrapping with HTML tags (such as the pipeline signature or hidden link).

## 2. Telegram Limits & Caption Strategy
Telegram enforces strict limits:
- `sendMessage`: up to **4096** characters.
- `sendPhoto` / `sendMediaGroup` caption: up to **1024** characters.
- `sendMediaGroup`: **2 to 10** media items per album.

### Handling >10 Photos
- If a VK post has >10 photos (rare, max 10 in VK, but guard anyway), slice or split into batches of ≤10.

### Handling Text >1024 Chars with Photos
Support three configurable pipeline modes when `len(rendered_caption) > 1024`:
1. **`hidden_link` (when `len(photos) == 1` and `len(rendered_text) <= 4096`):**
   - Send via `bot.send_message(..., text=f'<a href="{photo_url}">&#8203;</a>{rendered_text}', link_preview_options=LinkPreviewOptions(is_disabled=False, show_above_text=True))`.
   - If `len(photos) > 1` (album), fall back automatically to `split_message`.
2. **`split_message`:**
   - Send the photo/album first with no caption (or short header), then immediately send the full text via `bot.send_message`.
3. **`ai_compress` (only if `AIAdapter` is enabled):**
   - Compress text to `<= 950` chars (leaving room for signature), then send normally with caption. Fallback to `split_message` if AI fails or is disabled.

## 3. Pre-Moderation Inline Keyboard & State Machine
Send preview to admin chat using the exact same rendering logic as the target channel.
Attach an inline control panel (for albums, send the control message right after the media group and link its `message_id` to `PostRecord`):
- `✅ Опубликовать` (`mod:pub:{post_id}`) → publish immediately to target channel.
- `🕒 В очередь` (`mod:queue:{post_id}`) → move status to `queued` for scheduler.
- `✏️ Править` (`mod:edit:{post_id}`) → enter `FSMContext` `waiting_for_edited_text`.
  - **Zero-key Telegram AI compatibility:** Instruct the admin: *"Отправь новый текст ответным сообщением (можешь отредактировать его встроенной кнопкой AI в Telegram перед отправкой)"*.
  - When admin sends the new text, update `PostRecord.edited_text`, clear FSM state, and re-render the preview.
- `✨ AI-рерайт` (`mod:ai:{post_id}`) → shown **only** when optional `AIAdapter` is configured; rewrites text and updates preview (keep `original_text` for rollback).
- `❌ Пропустить` (`mod:skip:{post_id}`) → mark `skipped` and update/delete preview controls.

## 4. Inline URL Buttons
- `reply_markup` with URL buttons works on `sendMessage` and `sendPhoto` (single message).
- Telegram **does not** support `reply_markup` on `sendMediaGroup` — skip URL buttons on albums or document this clearly in pipeline settings.
