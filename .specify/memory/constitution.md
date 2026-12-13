# ApriPoster Constitution

## Core Principles

### I. Lightweight Portability & Zero-Bloat Runtime
ApriPoster MUST run in a single Python 3.12+ async process with minimal memory footprint (~50–100 MB RAM) and zero Node.js/npm or heavy media binary (`ffmpeg`, `yt-dlp`) dependencies. Every component—Telegram bot, VK fetcher, scheduler, and Web UI—MUST operate cleanly on a local Windows PC, an old Android device via Termux, or a Linux VPS/container without code changes.

### II. Strict Content Scope & No-Repost Rule (NON-NEGOTIABLE)
ApriPoster transfers **only** posts containing plain text, photos (1–10), or text with photos. Any post containing unsupported attachments (`video`, `clip`, `audio`, `poll`, `doc`, `article`, `market`, `audio_playlist`, etc.), any repost (`copy_history`), or any VK-marked advertisement (`marked_as_ads == 1`) MUST be skipped before media download or moderation delivery.

### III. Safe On-Demand Catch-Up & Deduplication
Because ApriPoster is designed to be launched on-demand ("when the admin wants") as well as periodically, starting the app after days offline MUST NEVER flood the Telegram channel or admin chat. Every fetch MUST enforce configurable `fetch_limit` and `max_age_hours` windows, and every seen post MUST be deduplicated by `(pipeline_id, vk_owner_id, vk_post_id)` regardless of whether it was published, queued, or skipped.

### IV. Multi-Tenant-Ready Data Model from Day One
Even though v1 serves a single local admin without login friction, the database schema MUST model `User` → `Workspace` → `Pipeline` → `PostRecord` cleanly using standard SQLAlchemy 2.0 ORM and portable types so migrating from local SQLite to multi-user PostgreSQL SaaS requires no schema rewrite.

### V. Admin-First Dual Control (Telegram Bot + Zero-Build Web UI)
Operational moderation (1-tap publish, queue, edit, skip, preview) belongs in the Telegram bot where admins already work. Pipeline configuration, filter rules, schedules, and queue management belong in a zero-build Web UI (`FastAPI` + `Jinja2` + `HTMX`) accessible from both desktop and mobile browsers.

### VI. Zero-Key-First AI & Pluggable Extensions
ApriPoster MUST deliver 100% of its core autoposting, filtering, formatting, and pre-moderation value with **zero** external AI API keys. Pre-moderation editing MUST seamlessly support Telegram's native client-side AI Text Editor workflow, while an optional `AIAdapter` (OpenAI-compatible / Gemini / OpenRouter) remains cleanly pluggable when an API key is provided.

## Technical & Security Constraints

- **Async-First I/O:** All network and DB operations MUST use `asyncio` (`httpx`, `aiogram 3`, `SQLAlchemy[asyncio]` + `aiosqlite`).
- **Access Control:** Bot admin commands and callbacks MUST verify `user_id in ADMIN_TG_IDS`. Secrets (`TG_BOT_TOKEN`, `VK_TOKEN`, optional `AI_API_KEY`) MUST reside only in `.env`.
- **Offline Testability:** External VK, Telegram, and AI API calls MUST be abstracted behind service interfaces so the test suite (`pytest`) runs deterministically without live network access.

## Governance

This Constitution supersedes ad-hoc implementation choices. Any feature or change violating Principles I–VI requires an explicit amendment to this document and a corresponding update to the feature specification and plan.

**Version**: 1.0.0 | **Ratified**: 2026-12-13 | **Last Amended**: 2026-12-13
