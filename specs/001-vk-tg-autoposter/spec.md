# Feature Specification: ApriPoster VK → Telegram Autoposter

**Feature Branch**: `001-vk-tg-autoposter`

**Created**: 2026-12-13

**Status**: Draft

**Input**: User description: "Бот/программа для переноса постов (только текст, фото, текст+фото; без репостов, видео, музыки, опросов) из любых открытых пабликов и страниц ВКонтакте в каналы Telegram с расширенным управлением автопостингом, предмодерацией, умной фильтрацией, расписанием, локальным запуском по требованию (ПК или старый Android) и заделом под SaaS."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Pipeline Configuration (VK Source → Telegram Channel) (Priority: P1)

As a channel admin, I want to create and manage autoposting pipelines linking any open VK public/page to my Telegram channel—with custom filters, text cleanup rules, signature, and on/off toggle—so that I can control how content flows from VK to Telegram.

**Why this priority**: Pipelines are the core unit of the entire system; without configured source-to-target links, no fetching or publishing can occur.

**Independent Test**: Create a pipeline via the Web UI (or seed config), toggle it active/inactive, and verify it persists in SQLite with its filter, signature, and schedule settings.

**Acceptance Scenarios**:

1. **Given** a valid VK public URL or screen name (e.g., `https://vk.com/apri_test`) and a Telegram channel ID/username, **When** the admin creates a pipeline, **Then** the system resolves the VK `owner_id`, saves the pipeline in the workspace, and displays it in the pipeline list.
2. **Given** an existing pipeline, **When** the admin updates stop-words, tail-cut phrases, HTML signature, or URL button settings, **Then** subsequent fetched posts use the updated rules without restarting the app.

---

### User Story 2 - On-Demand & Periodic VK Fetching with Strict Filtering (Priority: P1)

As a channel admin running the app on-demand, I want to click "Fetch Now" (in Telegram or Web UI) or let the background poller run while open, so that only fresh, clean text/photo posts are collected while reposts, ads, and unsupported media are automatically skipped without flooding me with old backlog.

**Why this priority**: Reliable, noise-free content extraction within the strict text+photo scope is the primary value proposition.

**Independent Test**: Run the VK fetcher against mocked `wall.get` responses containing text-only, photo-only, text+photo, repost (`copy_history`), ad (`marked_as_ads`), video, poll, and old posts; verify only eligible fresh posts enter `pending_moderation` and no duplicates are created on a second run.

**Acceptance Scenarios**:

1. **Given** a VK wall response with a repost (`copy_history`), an ad (`marked_as_ads=1`), a post with a `video` attachment, and a valid `text + photo` post, **When** the fetcher processes the wall, **Then** only the `text + photo` post is queued for moderation and the others are recorded as skipped with reasons.
2. **Given** the app was offline for 5 days and the pipeline has `max_age_hours=24` and `fetch_limit=15`, **When** the admin triggers "Fetch Now", **Then** only posts from the last 24 hours (up to 15) are evaluated and older posts are ignored.
3. **Given** a post contains VK markup (`[club123|My Group]`, `#news@my_group`) and a configured tail phrase, **When** the cleaner processes it, **Then** the markup is normalized, the tail is stripped, and the pipeline signature is appended cleanly.

---

### User Story 3 - 1-Tap Pre-Moderation & Publishing in Telegram Bot (Priority: P1)

As a channel admin, I want new filtered posts to arrive in my Telegram bot with a realistic preview and 1-tap buttons (`Publish now`, `Queue`, `Edit text`, `Skip`), so I can review, optionally polish text using Telegram's built-in AI editor, and publish in seconds.

**Why this priority**: Pre-moderation in Telegram is the daily workflow for the admin and solves Telegram's 1024-char caption limit gracefully.

**Independent Test**: Send a `PostRecord` to the moderation handler (mocked or test chat), trigger `Edit text` → reply with new text → trigger `Publish now`, and verify the exact formatted message/album is sent to the target channel.

**Acceptance Scenarios**:

1. **Given** a `text + 1 photo` post whose cleaned text + signature exceeds 1024 characters and caption strategy is `hidden_link`, **When** the post is previewed or published, **Then** it is sent as a text message with a hidden photo link preview (`<= 4096` chars) instead of failing with `CAPTION_TOO_LONG`.
2. **Given** an album (`2–10 photos`) with text > 1024 characters, **When** published, **Then** the system sends the media group followed by the text message (`split_message` fallback).
3. **Given** a post in pre-moderation, **When** the admin taps `✏️ Править` and sends edited text (optionally refined via Telegram's native client-side AI button), **Then** the post's `edited_text` is saved and the preview updates immediately.
4. **Given** a post in pre-moderation, **When** the admin taps `✅ Опубликовать` or `❌ Пропустить`, **Then** the post is immediately published to the channel (or marked `skipped`) and the moderation buttons are updated to reflect the final status.

---

### User Story 4 - Publishing Queue & Smart Scheduling (Priority: P2)

As a channel admin, I want approved posts placed in a queue to be published automatically according to a configurable interval, quiet hours, and daily post cap, so my channel stays active evenly even when I moderate a batch of posts at once.

**Why this priority**: Separates moderation time (batch review when PC is on) from publishing time, enabling smooth channel pacing.

**Independent Test**: Enqueue 3 posts with a 30-minute interval and quiet hours configured; advance/mock the scheduler clock and verify posts publish strictly outside quiet hours and respect the interval.

**Acceptance Scenarios**:

1. **Given** 3 posts in `queued` status and a pipeline interval of 60 minutes, **When** the scheduler runs, **Then** it publishes one post and schedules/waits 60 minutes before the next.
2. **Given** the current local time falls inside configured quiet hours (e.g., `23:00–08:00`), **When** the scheduler ticks, **Then** queued posts remain `queued` until quiet hours end.

---

### User Story 5 - Zero-Build Local Web UI (Priority: P2)

As a channel admin, I want a clean browser dashboard at `http://localhost:8000` (and accessible on local Wi-Fi if enabled) to create pipelines, edit filters/signatures/schedules, trigger "Fetch Now", and inspect or manage the queue and post history.

**Why this priority**: Complex settings (stop-words, regex, signatures, schedules) are tedious in bot chat commands and much faster in a web form.

**Independent Test**: Open `http://localhost:8000`, create a pipeline, trigger "Fetch Now", and cancel a queued post via HTMX without page errors.

**Acceptance Scenarios**:

1. **Given** the app is running locally, **When** the admin opens `http://localhost:8000`, **Then** the dashboard loads with zero Node.js build steps and displays active pipelines, queue count, and recent post statuses.
2. **Given** a queued post in the Web UI, **When** the admin clicks "Publish Now" or "Skip", **Then** the item updates in place via HTMX and reflects in the database.

---

### User Story 6 - Optional Pluggable AI Adapter (Priority: P3)

As a channel admin who later adds an AI API key (OpenAI-compatible, Gemini, or OpenRouter), I want an optional `✨ AI-рерайт` button in pre-moderation and optional `ai_compress` for long captions, while keeping everything working cleanly without a key.

**Why this priority**: Adds automated rewriting/compression later without blocking v1 or requiring paid API keys at launch.

**Independent Test**: With `AI_API_KEY` unset, verify `✨ AI-рерайт` is hidden and `ai_compress` falls back to `split_message`; with a mocked `AIAdapter`, verify rewrite updates `edited_text` while preserving `original_text`.

**Acceptance Scenarios**:

1. **Given** no AI API key is configured, **When** a post enters pre-moderation, **Then** no AI rewrite button is shown and no AI API calls are attempted.
2. **Given** an AI API key is configured, **When** the admin taps `✨ AI-рерайт`, **Then** the text is rewritten using the pipeline's custom prompt and the preview updates with an option to revert to the original.

---

### Edge Cases

- What happens when a VK public has a pinned post from 2 years ago? The fetcher MUST NOT stop pagination at the pinned post or re-import it after its first evaluation.
- What happens when VK returns rate-limit error `6` or `29`? The fetcher MUST back off exponentially and not crash the scheduler or other pipelines.
- What happens when a VK photo URL is temporarily unreachable by Telegram servers? The publisher MUST fall back to downloading the image bytes in memory via `httpx` and uploading via `BufferedInputFile`.
- What happens when a user without admin privileges messages the Telegram bot? The bot MUST ignore or deny the request without exposing any pipeline data.
- What happens when the bot does not have admin/posting rights in the target Telegram channel? The publisher MUST mark the post `failed`, record the Telegram error message, and notify the admin.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST support configuring multiple `Pipeline` entities linking a VK source (own or foreign open public/page) to a Telegram target channel.
- **FR-002**: System MUST fetch VK wall posts via VK API `v=5.199` (`wall.get`) both on-demand ("Fetch Now") and on a configurable polling interval while running.
- **FR-003**: System MUST strictly allow only text-only, photo-only (1–10), and text+photo posts; reposts (`copy_history`), ads (`marked_as_ads=1`), and posts with any non-`photo` attachment MUST be skipped.
- **FR-004**: System MUST deduplicate posts per `(pipeline_id, vk_owner_id, vk_post_id)` and enforce `fetch_limit` and `max_age_hours` catch-up boundaries.
- **FR-005**: System MUST clean VK text artifacts (mentions, `@group` hashtags, configurable tail-cut phrases, stop-words, optional link removal) and append configurable HTML signatures and inline URL buttons (for single-message posts).
- **FR-006**: System MUST handle Telegram's 1024-char caption limit via configurable strategy (`hidden_link` for 1 photo, `split_message`, or optional `ai_compress`).
- **FR-007**: System MUST provide a Telegram bot pre-moderation workflow restricted to `ADMIN_TG_IDS` with `Publish now`, `Queue`, `Edit text` (compatible with Telegram's native AI editor), optional `AI Rewrite`, and `Skip`.
- **FR-008**: System MUST provide a publishing queue respecting per-pipeline intervals, quiet hours, and daily limits.
- **FR-009**: System MUST expose a zero-build FastAPI + Jinja2 + HTMX Web UI for managing pipelines, filters, queue, and post history.
- **FR-010**: System MUST provide an optional pluggable `AIAdapter` interface that is disabled by default when no API key is configured.

### Key Entities

- **User & Workspace**: Multi-tenant root entities (`User` owns `Workspace`; v1 uses a default local workspace).
- **VkSource**: Resolved VK community/page (`owner_id`, `screen_name`, `title`).
- **TgTarget**: Destination Telegram channel (`chat_id`, `title`, `username`).
- **Pipeline**: Source → Target link with JSON/structured config for filters, text cleanup, caption strategy, signature, URL buttons, moderation mode, and schedule.
- **PostRecord**: Fetched VK post with lifecycle status (`fetched`, `pending_moderation`, `queued`, `published`, `skipped`, `failed`), original/cleaned/edited text, photo URLs, `skip_reason`, `scheduled_for`, and `published_at`.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of reposts, ads, and non-text/photo posts in test fixtures are rejected before Telegram delivery.
- **SC-002**: Re-running "Fetch Now" on an unchanged VK wall produces 0 duplicate posts in moderation or target channels.
- **SC-003**: Posts with >1024-char text and 1+ photos publish cleanly without Telegram `CAPTION_TOO_LONG` errors.
- **SC-004**: The entire application starts with a single command (`python -m apriposter`), requires zero Node.js tooling, and idles under 120 MB RAM on Windows/Linux.
- **SC-005**: Full automated unit & integration test suite (`pytest`) passes offline in under 10 seconds using mocked VK and Telegram clients.

## Assumptions

- The user has a Telegram Bot Token from `@BotFather` and adds the bot as an administrator to target Telegram channels.
- The user has a VK Service Token or User Token (for public walls where service tokens are restricted).
- Telegram's built-in AI Text Editor (Cocoon Network) is a client-side Telegram app feature; bots cannot invoke it via API, so ApriPoster integrates with it naturally through the `Edit text` reply flow.
