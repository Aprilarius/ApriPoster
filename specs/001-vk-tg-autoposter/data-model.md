# Data Model: ApriPoster (`001-vk-tg-autoposter`)

All models use **SQLAlchemy 2.0** (`DeclarativeBase`, `Mapped`, `mapped_column`) with **SQLite (`aiosqlite`)** locally and portable types compatible with **PostgreSQL (`asyncpg`)** for future SaaS deployment.

## Entity Relationship Overview

```text
User (1) ──< Workspace (N)
Workspace (1) ──< VkSource (N)
Workspace (1) ──< TgTarget (N)
Workspace (1) ──< Pipeline (N)
VkSource (1) ──< Pipeline (N)
TgTarget (1) ──< Pipeline (N)
Pipeline (1) ──< PostRecord (N)
```

## Tables

### 1. `users`
- `id`: `int` (PK, autoincrement)
- `telegram_id`: `int | None` (unique, indexed)
- `username`: `str | None` (max 64)
- `role`: `str` (`"admin"` | `"user"`, default `"admin"`)
- `created_at`: `datetime` (UTC)

### 2. `workspaces`
- `id`: `int` (PK)
- `owner_id`: `int` (FK → `users.id`)
- `name`: `str` (max 100, default `"Personal Workspace"`)
- `created_at`: `datetime` (UTC)

### 3. `vk_sources`
- `id`: `int` (PK)
- `workspace_id`: `int` (FK → `workspaces.id`)
- `raw_input`: `str` (URL or screen name, e.g. `https://vk.com/apri_test`)
- `owner_id`: `int` (resolved VK ID, negative for communities, indexed)
- `screen_name`: `str | None`
- `title`: `str` (resolved community/page title)
- `created_at`: `datetime` (UTC)

### 4. `tg_targets`
- `id`: `int` (PK)
- `workspace_id`: `int` (FK → `workspaces.id`)
- `chat_id`: `str` (numeric ID `-100...` or `@channel_username`, indexed)
- `title`: `str`
- `created_at`: `datetime` (UTC)

### 5. `pipelines`
- `id`: `int` (PK)
- `workspace_id`: `int` (FK → `workspaces.id`)
- `vk_source_id`: `int` (FK → `vk_sources.id`)
- `tg_target_id`: `int` (FK → `tg_targets.id`)
- `name`: `str` (max 120)
- `is_active`: `bool` (default `True`)
- `auto_poll_enabled`: `bool` (default `True` while app is running)
- `poll_interval_minutes`: `int` (default `5`)
- `moderation_required`: `bool` (default `True`)
- `fetch_limit`: `int` (default `15`)
- `max_age_hours`: `int` (default `24`)
- `caption_strategy`: `str` (`"hidden_link"` | `"split_message"` | `"ai_compress"`, default `"hidden_link"`)
- `filter_config`: `dict` (JSON):
  - `stop_words: list[str]`
  - `tail_cut_phrases: list[str]`
  - `strip_vk_mentions: bool` (default `True`)
  - `strip_group_hashtags: bool` (default `True`)
  - `skip_external_links: bool` (default `False`)
  - `skip_pinned: bool` (default `True`)
- `format_config`: `dict` (JSON):
  - `signature_html: str` (e.g. `"\n\n👉 <a href='https://t.me/mychan'>Мой канал</a>"`)
  - `url_buttons: list[dict[str, str]]` (`[{"text": "...", "url": "..."}]`)
  - `ai_prompt: str | None`
- `schedule_config`: `dict` (JSON):
  - `post_interval_minutes: int` (default `30`)
  - `quiet_hours_start: str | None` (`"23:00"`)
  - `quiet_hours_end: str | None` (`"08:00"`)
  - `daily_limit: int` (default `20`)
- `last_fetched_at`: `datetime | None`
- `last_published_at`: `datetime | None`
- `created_at`: `datetime` (UTC)

### 6. `post_records`
- `id`: `int` (PK)
- `pipeline_id`: `int` (FK → `pipelines.id`, indexed)
- `vk_owner_id`: `int` (indexed)
- `vk_post_id`: `int` (indexed)
- `vk_published_at`: `datetime` (UTC)
- `status`: `str` (indexed):
  - `"fetched"` | `"pending_moderation"` | `"queued"` | `"published"` | `"skipped"` | `"failed"`
- `skip_reason`: `str | None` (e.g. `"repost"`, `"ad"`, `"unsupported_attachment:video"`, `"stop_word"`, `"user_skipped"`)
- `original_text`: `str` (default `""`)
- `cleaned_text`: `str` (default `""`)
- `edited_text`: `str | None`
- `photo_urls`: `list[str]` (JSON list of max-res VK photo URLs, 0–10 items)
- `moderation_chat_id`: `int | None`
- `moderation_msg_id`: `int | None` (inline keyboard control message ID)
- `target_msg_id`: `int | None`
- `scheduled_for`: `datetime | None` (UTC, indexed)
- `published_at`: `datetime | None` (UTC)
- `error_message`: `str | None`
- `created_at`: `datetime` (UTC)

**Unique Constraint**: `uq_pipeline_vk_post` on `(pipeline_id, vk_owner_id, vk_post_id)`.

### 7. `app_settings`
- `key`: `str` (PK, max 100)
- `value`: `str` (JSON-encoded or plain string for runtime-editable non-secret settings such as UI language, LAN bind toggle, or active AI model name).
