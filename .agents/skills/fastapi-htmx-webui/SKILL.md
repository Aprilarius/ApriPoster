---
name: fastapi-htmx-webui
description: >-
  Guidelines for ApriPoster's zero-Node.js Web UI (FastAPI + Jinja2 + HTMX),
  single-process asyncio runtime (uvicorn + aiogram + scheduler), and portable
  SQLite/SQLAlchemy 2.0 persistence across Windows PC and Android Termux.
---

# FastAPI + HTMX Zero-Build Web UI & Runtime Skill

Use this skill when building or modifying the Web UI, FastAPI routes, database setup, or application entrypoint in ApriPoster.

## 1. Zero-Node.js Web Stack
- **Backend:** `FastAPI` + `Jinja2Templates` + `HTMX` (loaded from CDN or bundled static `htmx.min.js` for offline reliability).
- **Styling:** Clean, responsive dark/light-friendly CSS (or Tailwind Play CDN + minimal custom CSS) so it works great on both desktop browsers and mobile screens.
- **No build step:** Never require `node`, `npm`, `vite`, or `webpack`. All templates live in `src/apriposter/web/templates/` and static assets in `src/apriposter/web/static/`.
- **HTMX patterns:**
  - Use `hx-post`, `hx-delete`, `hx-swap="outerHTML"` / `innerHTML` for instant pipeline toggles, "Fetch Now" triggers, queue actions, and filter updates without full-page reloads.
  - Return small HTML partials from `templates/partials/` for HTMX requests.

## 2. Single-Process Async Runtime
Run everything inside one `asyncio` event loop (`src/apriposter/main.py`) so startup is a single command (`python -m apriposter`):
1. Initialize SQLite database & run schema creation / lightweight migrations.
2. Start `uvicorn.Server` programmatically (`await server.serve()`) on `127.0.0.1:8000` (or `0.0.0.0:8000` if LAN access from phone is enabled).
3. Start `aiogram` `Dispatcher.start_polling(bot, handle_signals=False)` as a background `asyncio.Task`.
4. Start the background `SchedulerLoop` (`asyncio.Task`) for periodic VK polling (when enabled) and scheduled queue publishing.
5. Handle `SIGINT`/`SIGTERM` gracefully: cancel background tasks, close `httpx.AsyncClient` and `bot.session`, dispose SQLAlchemy engine.

## 3. Database Portability (SQLite → PostgreSQL Ready)
- Use `SQLAlchemy 2.0` `AsyncEngine` with `sqlite+aiosqlite:///./data/apriposter.db`.
- On SQLite connection startup, enable WAL mode and foreign keys:
  ```sql
  PRAGMA journal_mode=WAL;
  PRAGMA foreign_keys=ON;
  ```
- Design all models with explicit `Workspace` / `User` foreign keys so multi-tenant SaaS migration to PostgreSQL (`asyncpg`) later requires only changing `DATABASE_URL`.
- Avoid SQLite-specific raw SQL; stick to standard SQLAlchemy ORM & JSON column types.

## 4. Windows & Android Termux Compatibility
- Always use `pathlib.Path` for file paths (`data/`, `.env`, logs).
- Keep dependencies pure Python where possible (avoid packages requiring Rust/C++ compilers on Termux if pure-Python wheels exist).
- Provide simple launcher scripts (`start.bat` for Windows, `start.sh` for Termux/Linux).
