---
description: "Phased task list for ApriPoster VK -> Telegram Autoposter"
---

# Tasks: ApriPoster (`001-vk-tg-autoposter`)

**Input**: Design documents from `/specs/001-vk-tg-autoposter/`
**Prerequisites**: `plan.md`, `spec.md`, `data-model.md`

## Phase 1: Setup & Project Skeleton

- [x] T001 Create `pyproject.toml`, `.env.example`, `.gitignore` updates (`data/`, `.env`, `.venv/`), and `src/apriposter/` package structure
- [x] T002 Implement `src/apriposter/config.py` using `pydantic-settings` (`TG_BOT_TOKEN`, `VK_TOKEN`, `ADMIN_TG_IDS`, `DATABASE_URL`, `WEB_HOST`, `WEB_PORT`, optional `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL`)
- [x] T003 [P] Configure `pytest`, `pytest-asyncio`, and `ruff` in `pyproject.toml`

---

## Phase 2: Database & Multi-Tenant-Ready Models (Foundational)

- [x] T004 Implement `src/apriposter/db/engine.py` with `create_async_engine`, SQLite WAL + foreign_keys pragmas, and `init_db()`
- [x] T005 Implement SQLAlchemy 2.0 models in `src/apriposter/db/models.py` (`User`, `Workspace`, `VkSource`, `TgTarget`, `Pipeline`, `PostRecord`, `AppSetting`) per `data-model.md`
- [x] T006 Implement seed helper to auto-create default `User` and `Workspace` on first startup if DB is empty

**Checkpoint**: Database initializes cleanly and passes schema smoke test.

---

## Phase 3: US2 — VK Fetcher, Strict Filter & Text Cleaner (Priority: P1)

- [x] T007 [P] [US2] Implement `src/apriposter/services/vk_client.py` (`wall.get`, `utils.resolveScreenName`, `v=5.199`, async rate limiter ≤3 req/s, backoff on errors 6/29)
- [x] T008 [P] [US2] Implement `src/apriposter/services/post_filter.py`:
  - Reject `copy_history` (reposts) and `marked_as_ads == 1`
  - Reject any post with non-`photo` attachments (`video`, `audio`, `poll`, `doc`, `article`, `clip`, etc.)
  - Extract max-resolution photo URLs from `sizes`
  - Enforce `max_age_hours` catch-up window and `skip_pinned`
  - Clean `[club123|Name]` / `[id123|Name]`, `#tag@group`, tail-cut phrases, and stop-words
- [x] T009 [US2] Write unit tests in `tests/unit/test_post_filter.py` covering reposts, ads, video/poll/doc rejections, text-only, photo-only, text+photo, and text cleanup

---

## Phase 4: US3 — Telegram Publisher & Pre-Moderation Bot (Priority: P1)

- [x] T010 [P] [US3] Implement `src/apriposter/services/tg_publisher.py`:
  - HTML escaping + signature + URL buttons (single message)
  - `send_message`, `send_photo`, `send_media_group` (2–10 photos) with `httpx` + `BufferedInputFile` fallback
  - Caption >1024-char handling (`hidden_link` for 1 photo, `split_message` for albums)
- [x] T011 [P] [US3] Implement `src/apriposter/bot/middleware.py` restricting all handlers/callbacks to `ADMIN_TG_IDS`
- [x] T012 [US3] Implement `src/apriposter/bot/keyboards.py` and `src/apriposter/bot/handlers.py`:
  - `/start`, `/fetch` (manual fetch trigger)
  - Pre-moderation delivery (exact preview + inline controls)
  - Callbacks: `Publish now`, `Queue`, `Edit text` (FSM compatible with Telegram native AI editor), optional `AI Rewrite`, `Skip`
- [x] T013 [US3] Write unit tests in `tests/unit/test_tg_publisher.py` covering >1024-char strategies, album splitting, and HTML escaping

---

## Phase 5: US1 & US4 — Pipeline Runner & Smart Scheduler (Priority: P1/P2)

- [x] T014 [US1] Implement `src/apriposter/services/pipeline_runner.py` connecting `VkClient` → `PostFilter` → deduplicated `PostRecord` persistence → moderation or auto-queue
- [x] T015 [US4] Implement `src/apriposter/services/scheduler.py` for background VK polling (when `auto_poll_enabled`) and queue publishing respecting `post_interval_minutes`, `quiet_hours`, and `daily_limit`
- [x] T016 [US2] Write integration test in `tests/integration/test_pipeline_runner.py` with mocked VK & Telegram clients verifying catch-up window and zero duplicates
- [x] T017 [US4] Write unit tests in `tests/unit/test_scheduler.py` for quiet hours, intervals, and daily limits

---

## Phase 6: US5 — Zero-Build FastAPI + HTMX Web UI (Priority: P2)

- [x] T018 [P] [US5] Implement `src/apriposter/web/app.py` and `templates/base.html` + `static/style.css` (zero Node.js, responsive mobile+desktop layout)
- [x] T019 [US5] Implement `src/apriposter/web/routes.py` and templates:
  - Dashboard (`GET /`) with pipeline cards, HTMX active toggle, and "Fetch Now" button
  - Pipeline create/edit form (`GET/POST /pipelines/...`) for VK source, TG target, filters, signature, caption strategy, and schedule
  - Queue viewer (`GET /queue`) with HTMX "Publish Now" and "Skip" actions
  - History viewer (`GET /history`) showing published, skipped (with reason), and failed posts

---

## Phase 7: US6 & Runtime Packaging (Priority: P3)

- [x] T020 [P] [US6] Implement `src/apriposter/services/ai_adapter.py` (optional OpenAI-compatible/Gemini/OpenRouter client, disabled when `AI_API_KEY` is empty) and wire `ai_compress` + `✨ AI-рерайт` button
- [x] T021 Implement `src/apriposter/main.py` & `__main__.py` running `uvicorn`, `aiogram` polling, and `SchedulerLoop` in one `asyncio` process with graceful shutdown
- [x] T022 [P] Create `start.bat` (Windows 1-click launcher), `start.sh` (Android Termux / Linux launcher), and `README.md` with setup instructions for Windows & Termux

---

## Phase 8: Extended Autoposting & Admin UX

- [x] T023 Wire `url_buttons` (`Label | URL`) and custom `ai_prompt` into pipeline create/edit Web UI and add `POST /pipelines/fetch-all`
- [x] T024 Upgrade Queue UI with photo thumbnails, inline text editor (`GET/POST /queue/{post_id}/edit`), and exact `scheduled_for` scheduling
- [x] T025 Upgrade History UI with status/pipeline filters (`GET /history?status=...`) and failed-post retry (`POST /history/{post_id}/retry`)
- [x] T026 Add Diagnostics & Connection Status page (`GET /settings`, `POST /settings/test-connections`) and navbar link
- [x] T027 Enhance Telegram bot with `/cancel`, `/pipelines` (inline toggle/fetch), and `🔗 Пост в ВК` button on moderation previews
- [x] T028 [P] Add unit tests in `tests/unit/test_web_helpers.py` for `_parse_url_buttons`, `build_moderation_keyboard`, and `AdminOnlyMiddleware`
- [x] T029 Expand `tests/integration/test_pipeline_runner.py` covering `/settings`, `/queue/{id}/edit`, `/history?status=skipped`, and `/history/{id}/retry`
- [x] T030 Run `ruff check src tests` and `pytest -v` to verify Phase 8

---

## Phase 9: Advanced Filtering, Sandbox Preview & Backup/Restore

- [x] T031 Add `content_hash` column to `PostRecord` (`models.py`) and safe SQLite auto-migration in `init_db` (`engine.py`)
- [x] T032 Implement literal & `re:` regex `replace_rules` and `compute_content_hash` in `post_filter.py`
- [x] T033 Implement cross-post `duplicate_content` deduplication per target channel in `pipeline_runner.py`
- [x] T034 Wire `replace_rules`, `dedup_by_content`, and HTMX Filter Sandbox (`POST /pipelines/preview-text`) into `routes.py` and `pipeline_form.html`
- [x] T035 Add bulk queue approval (`POST /queue/approve-all`) in `routes.py` and `queue.html`
- [x] T036 Add JSON pipeline export/import (`GET /settings/export`, `POST /settings/import`) in `routes.py` and `settings.html`
- [x] T037 Add `/queue` command to Telegram bot (`handlers.py`)
- [x] T038 Expand unit & integration tests and run `ruff` + `pytest`

---

## Phase 10: Observability, Manual Composer, Quick-Delay & Docker

- [x] T039 Implement `RingBufferLogHandler` in `src/apriposter/services/log_buffer.py` and attach in `main.py`
- [x] T040 Add `/logs` and `/logs/partial` Web UI routes + templates (`logs.html`, `partials/log_rows.html`)
- [x] T041 Add Manual Post Composer (`GET /compose`, `POST /compose`, `compose.html`) and navbar links in `base.html`
- [x] T042 Add bot quick-delay buttons (`⏰ +1ч`, `⏰ +3ч`) in `keyboards.py` and `handlers.py`
- [x] T043 Add background publish failure alerts to admin chat in `pipeline_runner.py` and `scheduler.py`
- [x] T044 Add `Dockerfile`, `.dockerignore`, `docker-compose.yml`, and Docker instructions in `README.md`
- [x] T045 Add unit & integration tests (`test_log_buffer.py`, `test_web_helpers.py`, `test_pipeline_runner.py`) and run `ruff` + `pytest`

---

## Phase 11: Security Audit, Refactoring & v1.0.0 Release

- [x] T046 Create `src/apriposter/security.py` (`sanitize_secrets`, `validate_public_http_url`) and redact secrets in `RingBufferLogHandler`
- [x] T047 Fix fail-closed `AdminOnlyMiddleware` when `ADMIN_TG_IDS` is empty and add startup warnings in `main.py`
- [x] T048 Add optional HTTP Basic Auth (`WEB_AUTH_USERNAME`, `WEB_AUTH_PASSWORD`) and security headers to FastAPI in `config.py` and `web/app.py`
- [x] T049 Enforce SSRF & 15 MB download cap in `tg_publisher.py`, plus HTML-safe `render_post_html_bounded`
- [x] T050 Fix manual-post VK URL and HTML-escape/sanitize admin error alerts in `pipeline_runner.py`
- [x] T051 Extract `src/apriposter/web/helpers.py`, fix `urlencode` redirects, 2 MB import limit, and invalid datetime handling in `routes.py`
- [x] T052 Bump version to `1.0.0`, add `CHANGELOG.md`, update `README.md` & `.env.example`, and configure pytest loop scope
- [x] T053 Add `tests/unit/test_security.py`, expand `tests/integration/test_pipeline_runner.py`, and run `ruff` + `pytest`
