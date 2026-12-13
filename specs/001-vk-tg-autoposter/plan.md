# Implementation Plan: ApriPoster VK → Telegram Autoposter

**Branch**: `001-vk-tg-autoposter` | **Date**: 2026-12-13 | **Spec**: [spec.md](file:///c:/Users/Bahadur/Desktop/ApriPoster/specs/001-vk-tg-autoposter/spec.md)

**Input**: Feature specification from `/specs/001-vk-tg-autoposter/spec.md`

## Summary

Build **ApriPoster**, a lightweight, single-process Python 3.12+ async application combining:
1. A **VK Wall Fetcher & Strict Filter** (`httpx` + VK API `v=5.199`) that pulls only text-only, photo-only, and text+photo posts while skipping reposts, ads, and unsupported attachments.
2. A **Telegram Pre-Moderation Bot & Publisher** (`aiogram 3.x`) with 1-tap inline buttons, 1024-char caption handling (`hidden_link` / `split_message` / optional `ai_compress`), and seamless compatibility with Telegram's client-side AI Text Editor.
3. A **Queue & Scheduler** respecting per-pipeline intervals, quiet hours, and daily caps.
4. A **Zero-Build Web UI** (`FastAPI` + `Jinja2` + `HTMX`) served at `http://localhost:8000` for pipeline, filter, and queue management—requiring zero Node.js and running cleanly on Windows PC or Android Termux.

## Technical Context

**Language/Version**: Python 3.12+  
**Primary Dependencies**: `aiogram>=3.13`, `fastapi>=0.115`, `uvicorn[standard]>=0.32`, `jinja2>=3.1`, `httpx>=0.27`, `sqlalchemy[asyncio]>=2.0`, `aiosqlite>=0.20`, `pydantic-settings>=2.6`  
**Storage**: SQLite (`data/apriposter.db`, WAL mode) via SQLAlchemy 2.0 async; PostgreSQL-ready schema  
**Testing**: `pytest`, `pytest-asyncio`, `respx` (or `httpx.MockTransport`) for offline VK/TG/AI mocks  
**Target Platform**: Windows 10/11 (local on-demand), Android Termux, Linux VPS  
**Project Type**: Single-process async web + bot service  
**Performance Goals**: <120 MB RAM idle; fetch+filter cycle <2s per pipeline  
**Constraints**: Zero Node.js/npm; zero `ffmpeg`/`yt-dlp`; strict text+photo-only scope; zero-key-first AI  
**Scale/Scope**: Single admin workspace in v1 (5–20 pipelines), multi-tenant-ready DB schema for SaaS

## Constitution Check

- [x] **I. Lightweight Portability**: Pure Python 3.12+, zero Node.js, zero heavy media binaries.
- [x] **II. Strict Content Scope**: Allowlist `photo` attachments only; reject `copy_history`, `marked_as_ads`, and any non-photo attachment.
- [x] **III. Safe On-Demand Catch-Up**: Enforces `fetch_limit`, `max_age_hours`, and `(pipeline_id, vk_owner_id, vk_post_id)` deduplication.
- [x] **IV. Multi-Tenant-Ready Data Model**: `User` → `Workspace` → `Pipeline` → `PostRecord`.
- [x] **V. Admin-First Dual Control**: Telegram bot for 1-tap moderation + FastAPI/HTMX Web UI for configuration & queue.
- [x] **VI. Zero-Key-First AI**: 100% functional without AI keys; optional `AIAdapter` cleanly pluggable.

## Project Structure

### Documentation (this feature)

```text
specs/001-vk-tg-autoposter/
├── spec.md              # Feature specification
├── data-model.md        # SQLAlchemy 2.0 schema & entity lifecycle
├── plan.md              # This implementation plan
└── tasks.md             # Phased, dependency-ordered task list
```

### Source Code (repository root)

```text
src/
└── apriposter/
    ├── __init__.py
    ├── __main__.py          # Entrypoint: python -m apriposter
    ├── main.py              # Single-process asyncio orchestrator (uvicorn + aiogram + scheduler)
    ├── config.py            # pydantic-settings (.env)
    ├── db/
    │   ├── __init__.py
    │   ├── engine.py        # AsyncEngine, WAL pragma, session factory
    │   └── models.py        # User, Workspace, VkSource, TgTarget, Pipeline, PostRecord, AppSetting
    ├── services/
    │   ├── __init__.py
    │   ├── vk_client.py     # VK API v5.199 client with rate limiter & backoff
    │   ├── post_filter.py   # Strict text/photo filter, no-repost, no-ad, text cleaner
    │   ├── tg_publisher.py  # sendMessage / sendPhoto / sendMediaGroup + 1024-char strategies
    │   ├── pipeline_runner.py # Orchestrates fetch -> filter -> save -> send to moderation/queue
    │   ├── scheduler.py     # Background polling & queue publishing (intervals, quiet hours, caps)
    │   └── ai_adapter.py    # Optional pluggable AI interface (disabled if no API key)
    ├── bot/
    │   ├── __init__.py
    │   ├── middleware.py    # ADMIN_TG_IDS access control
    │   ├── keyboards.py     # Inline moderation keyboards
    │   └── handlers.py      # /start, /fetch, moderation callbacks, FSM edit text
    └── web/
        ├── __init__.py
        ├── app.py           # FastAPI app + Jinja2Templates + static mount
        ├── routes.py        # Dashboard, pipelines CRUD, fetch trigger, queue, history
        ├── static/
        │   └── style.css
        └── templates/
            ├── base.html
            ├── dashboard.html
            ├── pipeline_form.html
            ├── queue.html
            ├── history.html
            └── partials/
                ├── pipeline_row.html
                └── queue_item.html
tests/
├── unit/
│   ├── test_post_filter.py
│   ├── test_tg_publisher.py
│   └── test_scheduler.py
└── integration/
    └── test_pipeline_runner.py
```

**Structure Decision**: Single Python package `src/apriposter/` with clear separation between DB, domain services, Telegram bot handlers, and FastAPI/HTMX web routes. Launcher scripts (`start.bat`, `start.sh`) and `.env.example` sit at the repository root.

## Complexity Tracking

No constitution violations.
