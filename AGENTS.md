# ApriPoster — Engineering Rules & Project Guidelines

## 1. Project Identity
**ApriPoster** is a lightweight, portable VK → Telegram autoposter and content-moderation tool designed for personal on-demand use (Windows PC / Android Termux) with a clean multi-tenant-ready architecture for future SaaS expansion.

## 2. Technology Stack & Constraints
- **Language:** Python 3.12+ (UTF-8 encoding for all files).
- **Concurrency:** Async-first (`asyncio`). Never block the event loop with synchronous I/O (`requests`, `time.sleep`, sync SQLite). Use `httpx.AsyncClient`, `asyncio.sleep`, and `aiosqlite`.
- **Bot Framework:** `aiogram 3.x` (long polling by default for zero-domain/local execution).
- **Web UI:** Zero-Node.js pure-Python stack — `FastAPI` + `Jinja2` + `HTMX` + Tailwind CSS CDN / lightweight custom CSS. Must run in the same `asyncio` process as the bot and scheduler.
- **Database:** `SQLAlchemy 2.0` (async) + `aiosqlite` (WAL mode) with multi-tenant-ready entities (`User` → `Workspace` → `Pipeline` → `PostRecord`). No raw SQL string interpolation.
- **Portability:** Must run cleanly on Windows 10/11, Android Termux, and Linux VPS without `node`, `npm`, `ffmpeg`, or heavy binary dependencies.

## 3. Strict Content Scope (NON-NEGOTIABLE)
- **Allowed post types ONLY:**
  1. Text-only posts (`text` non-empty, no attachments).
  2. Photo-only posts (`1..N` attachments, all of `type == "photo"`).
  3. Text + Photo posts (`text` non-empty, `1..N` attachments all of `type == "photo"`).
- **Skip immediately:**
  - Reposts (`copy_history` present in VK post).
  - Ads (`marked_as_ads == 1`).
  - Any post containing unsupported attachment types (`video`, `audio`, `poll`, `doc`, `article`, `clip`, `market`, `audio_playlist`, `graffiti`, `link` if treated as non-photo attachment — unless explicitly configured, default strict rule: reject any post with non-`photo` attachments).
- **On-Demand Catch-up Safety:** Never dump an unbounded backlog of old posts when started after days offline. Enforce per-pipeline `fetch_limit` and `max_age_hours` windows.

## 4. Security & Configuration
- Store all secrets (`TG_BOT_TOKEN`, `VK_TOKEN`, optional `AI_API_KEY`, `ADMIN_TG_IDS`) in `.env` (loaded via `pydantic-settings`). Never commit `.env`.
- Restrict Telegram bot moderation handlers to `ADMIN_TG_IDS` only.
- Optional AI (`AIAdapter`) must be strictly pluggable and disabled gracefully when no API key is configured.

## 5. Code Quality & Testing
- Keep functions small, typed (`from __future__ import annotations`, full type hints), and testable without live VK/TG network calls.
- All VK/Telegram/AI external calls must sit behind clean service interfaces so `pytest` + `pytest-asyncio` tests run offline using fixtures and mocks.
