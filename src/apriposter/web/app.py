from __future__ import annotations

import base64
import secrets
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import FastAPI, Request, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from apriposter.config import Settings, get_settings
from apriposter.services.ai_adapter import AIAdapter
from apriposter.web.routes import create_web_router

if TYPE_CHECKING:
    from aiogram import Bot

    from apriposter.services.pipeline_runner import PipelineRunner
    from apriposter.services.vk_client import VkClient

WEB_DIR = Path(__file__).resolve().parent


def _check_basic_auth(auth_header: str | None, expected_user: str, expected_pass: str) -> bool:
    if not auth_header or not auth_header.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(auth_header[6:].strip()).decode("utf-8")
        username, password = decoded.split(":", 1)
    except Exception:
        return False
    return secrets.compare_digest(username, expected_user) and secrets.compare_digest(
        password, expected_pass
    )


def create_web_app(
    session_factory: async_sessionmaker[AsyncSession],
    vk_client: VkClient,
    runner: PipelineRunner,
    *,
    settings: Settings | None = None,
    ai_adapter: AIAdapter | None = None,
    bot: Bot | None = None,
) -> FastAPI:
    """Create FastAPI application with Jinja2 templates, optional Basic Auth, and headers."""
    cfg = settings or get_settings()
    app = FastAPI(title="ApriPoster", docs_url="/api/docs")

    @app.middleware("http")
    async def security_middleware(request: Request, call_next) -> Response:
        auth_password = cfg.web_auth_password.strip()
        if auth_password:
            auth_header = request.headers.get("Authorization")
            if not _check_basic_auth(auth_header, cfg.web_auth_username, auth_password):
                return Response(
                    content="Unauthorized",
                    status_code=401,
                    headers={"WWW-Authenticate": 'Basic realm="ApriPoster"'},
                )

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    templates = Jinja2Templates(directory=str(WEB_DIR / "templates"))
    app.mount("/static", StaticFiles(directory=str(WEB_DIR / "static")), name="static")
    app.include_router(
        create_web_router(
            session_factory=session_factory,
            vk_client=vk_client,
            runner=runner,
            templates=templates,
            settings=cfg,
            ai_adapter=ai_adapter or AIAdapter(),
            bot=bot,
        )
    )
    return app
