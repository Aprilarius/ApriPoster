from __future__ import annotations

import asyncio
import contextlib
import logging

import httpx
import uvicorn
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from apriposter.bot.handlers import create_admin_router
from apriposter.bot.middleware import AdminOnlyMiddleware
from apriposter.config import get_settings
from apriposter.db.engine import (
    create_db_engine,
    create_session_factory,
    ensure_default_workspace,
    init_db,
)
from apriposter.services.ai_adapter import AIAdapter
from apriposter.services.log_buffer import app_log_buffer
from apriposter.services.pipeline_runner import PipelineRunner
from apriposter.services.scheduler import SchedulerService
from apriposter.services.tg_publisher import TelegramPublisher
from apriposter.services.vk_client import VkClient
from apriposter.web.app import create_web_app

logger = logging.getLogger(__name__)


async def run_app() -> None:
    """Run database, Telegram bot, scheduler, and FastAPI Web UI in one asyncio loop."""
    settings = get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    app_log_buffer.set_secrets(
        [
            settings.tg_bot_token,
            settings.vk_token,
            settings.ai_api_key,
            settings.web_auth_password,
        ]
    )
    root_logger = logging.getLogger()
    if app_log_buffer not in root_logger.handlers:
        root_logger.addHandler(app_log_buffer)

    if settings.tg_bot_token.strip() and not settings.admin_tg_ids:
        logger.warning(
            "ADMIN_TG_IDS is empty! Bot will reject ALL users until your Telegram ID is added."
        )
    if settings.web_host == "0.0.0.0" and not settings.web_auth_password.strip():
        logger.warning(
            "WEB_HOST=0.0.0.0 with empty WEB_AUTH_PASSWORD! Set WEB_AUTH_PASSWORD in .env."
        )

    engine = create_db_engine(settings.database_url)
    await init_db(engine)
    session_factory = create_session_factory(engine)
    async with session_factory() as session:
        primary_admin = settings.admin_tg_ids[0] if settings.admin_tg_ids else None
        await ensure_default_workspace(session, primary_admin_tg_id=primary_admin)

    http_client = httpx.AsyncClient(timeout=25.0)
    vk_client = VkClient(token=settings.vk_token, http_client=http_client)
    ai_adapter = AIAdapter(
        api_key=settings.ai_api_key,
        base_url=settings.ai_base_url,
        model=settings.ai_model,
        http_client=http_client,
    )

    bot: Bot | None = None
    dp: Dispatcher | None = None
    tg_publisher: TelegramPublisher | None = None

    if settings.tg_bot_token.strip():
        bot = Bot(
            token=settings.tg_bot_token.strip(),
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
        tg_publisher = TelegramPublisher(bot=bot, http_client=http_client, ai_adapter=ai_adapter)
    else:
        logger.warning("TG_BOT_TOKEN is empty; Telegram bot and publishing are disabled.")

    runner = PipelineRunner(
        session_factory=session_factory,
        vk_client=vk_client,
        tg_publisher=tg_publisher,
        admin_tg_ids=settings.admin_tg_ids,
        ai_adapter=ai_adapter,
    )

    if bot is not None:
        dp = Dispatcher()
        admin_mw = AdminOnlyMiddleware(settings.admin_tg_ids)
        router = create_admin_router(
            session_factory=session_factory,
            runner=runner,
            ai_adapter=ai_adapter,
            web_url=f"http://{settings.web_host}:{settings.web_port}",
        )
        router.message.middleware(admin_mw)
        router.callback_query.middleware(admin_mw)
        dp.include_router(router)

    web_app = create_web_app(
        session_factory=session_factory,
        vk_client=vk_client,
        runner=runner,
        settings=settings,
        ai_adapter=ai_adapter,
        bot=bot,
    )
    uvicorn_cfg = uvicorn.Config(
        web_app,
        host=settings.web_host,
        port=settings.web_port,
        log_level=settings.log_level.lower(),
    )
    server = uvicorn.Server(uvicorn_cfg)

    stop_event = asyncio.Event()
    scheduler = SchedulerService(session_factory=session_factory, runner=runner, tick_seconds=30.0)
    tasks: list[asyncio.Task[None]] = [
        asyncio.create_task(scheduler.run_forever(stop_event), name="scheduler")
    ]
    if bot is not None and dp is not None:
        tasks.append(
            asyncio.create_task(
                dp.start_polling(bot, handle_signals=False),
                name="aiogram_polling",
            )
        )

    logger.info("Web UI available at http://%s:%s", settings.web_host, settings.web_port)
    try:
        await server.serve()
    finally:
        stop_event.set()
        if dp is not None:
            with contextlib.suppress(Exception):
                await dp.stop_polling()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if bot is not None:
            await bot.session.close()
        await http_client.aclose()
        await engine.dispose()
