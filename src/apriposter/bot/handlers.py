from __future__ import annotations

import html
import logging
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from apriposter.bot.keyboards import build_moderation_keyboard, build_pipelines_keyboard
from apriposter.db.models import Pipeline, PostRecord

if TYPE_CHECKING:
    from apriposter.services.ai_adapter import AIAdapter
    from apriposter.services.pipeline_runner import PipelineRunner

logger = logging.getLogger(__name__)


class EditPostState(StatesGroup):
    waiting_for_text = State()


def create_admin_router(
    session_factory: async_sessionmaker[AsyncSession],
    runner: PipelineRunner,
    ai_adapter: AIAdapter,
    web_url: str = "http://127.0.0.1:8000",
) -> Router:
    """Create aiogram Router with admin commands and pre-moderation callbacks."""
    router = Router(name="admin")

    @router.message(Command("start", "help"))
    async def cmd_start(message: Message) -> None:
        await message.answer(
            "👋 <b>ApriPoster</b> готов к работе.\n\n"
            "Команды:\n"
            "• /fetch — забрать свежие посты из всех активных потоков\n"
            "• /pipelines — список потоков (вкл/выкл и ручной сбор)\n"
            "• /queue — ближайшие посты в очереди и на модерации\n"
            "• /status — статистика по потокам и очереди\n"
            "• /cancel — отменить текущее редактирование текста\n\n"
            f"🌐 Веб-панель: <code>{web_url}</code>"
        )

    @router.message(Command("cancel"))
    async def cmd_cancel(message: Message, state: FSMContext) -> None:
        current = await state.get_state()
        await state.clear()
        if current:
            await message.answer("Редактирование отменено.")
        else:
            await message.answer("Нет активного действия для отмены.")

    @router.message(Command("queue"))
    async def cmd_queue(message: Message) -> None:
        async with session_factory() as session:
            posts = list(
                (
                    await session.execute(
                        select(PostRecord)
                        .where(PostRecord.status.in_(["queued", "pending_moderation"]))
                        .order_by(PostRecord.created_at.asc())
                        .limit(5)
                    )
                )
                .scalars()
                .all()
            )
        if not posts:
            await message.answer("🕒 Очередь и предмодерация пусты.")
            return

        lines = ["🕒 <b>Ближайшие посты в очереди (до 5):</b>\n"]
        for p in posts:
            pipe_name = html.escape(p.pipeline.name if p.pipeline else str(p.pipeline_id))
            snippet = html.escape((p.effective_text or "(только фото)").replace("\n", " ")[:70])
            sched = (
                f" | ⏰ {p.scheduled_for.strftime('%d.%m %H:%M UTC')}"
                if p.scheduled_for
                else ""
            )
            lines.append(f"• <b>#{p.id}</b> [{p.status}] {pipe_name}{sched}\n  <i>{snippet}</i>")
        await message.answer("\n".join(lines))

    @router.message(Command("pipelines"))
    async def cmd_pipelines(message: Message) -> None:
        async with session_factory() as session:
            pipes = list(
                (await session.execute(select(Pipeline).order_by(Pipeline.id.desc())))
                .scalars()
                .all()
            )
        if not pipes:
            await message.answer(f"Потоков пока нет. Создайте первый в веб-панели: {web_url}")
            return
        kb = build_pipelines_keyboard([(p.id, p.name, p.is_active) for p in pipes])
        await message.answer(
            "⚙️ <b>Потоки (нажмите для паузы/включения или сбора):</b>",
            reply_markup=kb,
        )

    @router.callback_query(F.data.startswith("pipe:"))
    async def on_pipeline_action(callback: CallbackQuery) -> None:
        if not callback.data or not callback.message:
            return
        parts = callback.data.split(":", 2)
        if len(parts) != 3 or not parts[2].isdigit():
            return
        _, action, raw_id = parts
        pid = int(raw_id)

        if action == "toggle":
            async with session_factory() as session:
                pipe = await session.get(Pipeline, pid)
                if not pipe:
                    await callback.answer("Поток не найден", show_alert=True)
                    return
                pipe.is_active = not pipe.is_active
                await session.commit()
                pipes = list(
                    (await session.execute(select(Pipeline).order_by(Pipeline.id.desc())))
                    .scalars()
                    .all()
                )
            kb = build_pipelines_keyboard([(p.id, p.name, p.is_active) for p in pipes])
            await callback.answer("Статус обновлён")
            if isinstance(callback.message, Message):
                await callback.message.edit_reply_markup(reply_markup=kb)
            return

        if action == "fetch":
            await callback.answer("Запускаю сбор...")
            res = await runner.fetch_pipeline(pid)
            if isinstance(callback.message, Message):
                await callback.message.answer(
                    f"📥 Поток #{pid}: новых {res['accepted']}, "
                    f"пропущено {res['skipped']}, дублей {res['duplicates']}."
                )
            return

    @router.message(Command("status"))
    async def cmd_status(message: Message) -> None:
        async with session_factory() as session:
            active_pipelines = await session.scalar(
                select(func.count(Pipeline.id)).where(Pipeline.is_active.is_(True))
            )
            pending_mod = await session.scalar(
                select(func.count(PostRecord.id)).where(PostRecord.status == "pending_moderation")
            )
            queued = await session.scalar(
                select(func.count(PostRecord.id)).where(PostRecord.status == "queued")
            )
            published = await session.scalar(
                select(func.count(PostRecord.id)).where(PostRecord.status == "published")
            )

        await message.answer(
            "📊 <b>Статус ApriPoster</b>\n"
            f"• Активных потоков: <b>{active_pipelines or 0}</b>\n"
            f"• На модерации: <b>{pending_mod or 0}</b>\n"
            f"• В очереди: <b>{queued or 0}</b>\n"
            f"• Опубликовано: <b>{published or 0}</b>"
        )

    @router.message(Command("fetch"))
    async def cmd_fetch(message: Message) -> None:
        status_msg = await message.answer("⏳ Проверяю активные потоки ВКонтакте...")
        summary = await runner.fetch_all_active()
        await status_msg.edit_text(
            "✅ <b>Проверка завершена</b>\n"
            f"• Новых на модерацию/очередь: <b>{summary['accepted']}</b>\n"
            f"• Пропущено фильтрами: <b>{summary['skipped']}</b>\n"
            f"• Ошибок: <b>{summary['errors']}</b>"
        )

    @router.callback_query(F.data.startswith("mod:"))
    async def on_moderation_action(callback: CallbackQuery, state: FSMContext) -> None:
        if not callback.data or not callback.message:
            return
        parts = callback.data.split(":", 2)
        if len(parts) != 3:
            return
        _, action, raw_id = parts
        if not raw_id.isdigit():
            return
        post_id = int(raw_id)

        if action == "pub":
            ok, err = await runner.publish_post_record(post_id)
            if ok:
                await callback.answer("Опубликовано!")
                await _clear_markup(callback.message, "✅ Опубликовано в канал")
            else:
                await callback.answer(f"Ошибка: {err}", show_alert=True)
            return

        if action == "queue":
            async with session_factory() as session:
                post = await session.get(PostRecord, post_id)
                if not post:
                    await callback.answer("Пост не найден", show_alert=True)
                    return
                post.status = "queued"
                await session.commit()
            await callback.answer("Добавлено в очередь")
            await _clear_markup(callback.message, "🕒 В очереди на публикацию")
            return

        if action in {"delay1", "delay3"}:
            hours = 1 if action == "delay1" else 3
            target_utc = datetime.now(UTC) + timedelta(hours=hours)
            async with session_factory() as session:
                post = await session.get(PostRecord, post_id)
                if not post:
                    await callback.answer("Пост не найден", show_alert=True)
                    return
                post.status = "queued"
                post.scheduled_for = target_utc
                await session.commit()
            local_str = target_utc.astimezone().strftime("%H:%M")
            await callback.answer(f"Отложено на +{hours}ч (до {local_str})")
            await _clear_markup(callback.message, f"⏰ Отложено на +{hours}ч (в {local_str})")
            return

        if action == "skip":
            async with session_factory() as session:
                post = await session.get(PostRecord, post_id)
                if not post:
                    await callback.answer("Пост не найден", show_alert=True)
                    return
                post.status = "skipped"
                post.skip_reason = "user_skipped"
                await session.commit()
            await callback.answer("Пропущено")
            await _clear_markup(callback.message, "❌ Пропущено")
            return

        if action == "edit":
            await state.set_state(EditPostState.waiting_for_text)
            await state.update_data(post_id=post_id)
            await callback.answer()
            await callback.message.answer(
                "✏️ Отправьте новый текст ответным сообщением.\n"
                "<i>Подсказка: вставьте исходный текст в поле ввода Telegram и используйте "
                "встроенную кнопку AI-редактора Telegram, затем отправьте сюда.</i>"
            )
            return

        if action == "ai":
            if not ai_adapter.is_enabled:
                await callback.answer("AI-ключ не настроен в .env", show_alert=True)
                return
            async with session_factory() as session:
                post = await session.get(PostRecord, post_id)
                if not post:
                    await callback.answer("Пост не найден", show_alert=True)
                    return
                prompt = (post.pipeline.format_config or {}).get("ai_prompt")
                rewritten = await ai_adapter.rewrite(post.effective_text, prompt=prompt)
                if not rewritten:
                    await callback.answer("Не удалось переписать через AI", show_alert=True)
                    return
                post.edited_text = rewritten
                await session.commit()

            await callback.answer("Текст обновлён через AI")
            if callback.message.chat:
                await runner.send_moderation_preview(post_id, callback.message.chat.id)
            return

        if action == "reset":
            async with session_factory() as session:
                post = await session.get(PostRecord, post_id)
                if not post:
                    await callback.answer("Пост не найден", show_alert=True)
                    return
                post.edited_text = None
                await session.commit()
            await callback.answer("Правка сброшена")
            if callback.message.chat:
                await runner.send_moderation_preview(post_id, callback.message.chat.id)
            return

    @router.message(EditPostState.waiting_for_text)
    async def on_edited_text_received(message: Message, state: FSMContext) -> None:
        data = await state.get_data()
        post_id = data.get("post_id")
        await state.clear()
        if not post_id or not message.text:
            await message.answer("Отменено: ожидался текст.")
            return

        async with session_factory() as session:
            post = await session.get(PostRecord, int(post_id))
            if not post:
                await message.answer("Пост не найден.")
                return
            post.edited_text = message.text.strip()
            await session.commit()

        await message.answer("✏️ Текст обновлён! Новый предпросмотр:")
        await runner.send_moderation_preview(int(post_id), message.chat.id)

    return router


async def _clear_markup(msg: object, status_note: str) -> None:
    try:
        if isinstance(msg, Message):
            if msg.text and msg.text.startswith("Управление постом"):
                await msg.edit_text(status_note)
            else:
                await msg.edit_reply_markup(reply_markup=None)
                await msg.reply(status_note)
    except Exception:
        pass


def get_moderation_keyboard_for_post(post: PostRecord, ai_enabled: bool):
    return build_moderation_keyboard(
        post.id,
        ai_enabled=ai_enabled,
        has_edited_text=post.edited_text is not None,
        vk_url=f"https://vk.com/wall{post.vk_owner_id}_{post.vk_post_id}",
    )
