from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from urllib.parse import urlencode

from fastapi import APIRouter, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from apriposter.config import Settings
from apriposter.db.engine import ensure_default_workspace
from apriposter.db.models import Pipeline, PostRecord, TgTarget, VkSource
from apriposter.security import sanitize_secrets, validate_public_http_url
from apriposter.services.ai_adapter import AIAdapter
from apriposter.services.log_buffer import app_log_buffer
from apriposter.services.pipeline_runner import PipelineRunner
from apriposter.services.post_filter import evaluate_vk_post
from apriposter.services.tg_publisher import render_post_html
from apriposter.services.vk_client import VkClient
from apriposter.web.helpers import (
    format_local_datetime,
    format_replace_rules,
    format_url_buttons,
    parse_local_datetime,
    parse_replace_rules,
    parse_url_buttons,
    split_lines,
    sqlite_file_info,
)

# Re-export for backward compatibility with unit tests
_parse_url_buttons = parse_url_buttons
_parse_replace_rules = parse_replace_rules

MAX_IMPORT_BYTES = 2 * 1024 * 1024

if TYPE_CHECKING:
    from aiogram import Bot


def create_web_router(
    session_factory: async_sessionmaker[AsyncSession],
    vk_client: VkClient,
    runner: PipelineRunner,
    templates: Jinja2Templates,
    settings: Settings,
    ai_adapter: AIAdapter,
    bot: Bot | None = None,
) -> APIRouter:
    router = APIRouter()

    @router.get("/", response_class=HTMLResponse)
    async def dashboard(request: Request, fetch_all_msg: str | None = None) -> HTMLResponse:
        async with session_factory() as session:
            pipelines = list(
                (await session.execute(select(Pipeline).order_by(Pipeline.id.desc())))
                .scalars()
                .all()
            )
            pending_count = await session.scalar(
                select(func.count(PostRecord.id)).where(PostRecord.status == "pending_moderation")
            )
            queued_count = await session.scalar(
                select(func.count(PostRecord.id)).where(PostRecord.status == "queued")
            )
            published_count = await session.scalar(
                select(func.count(PostRecord.id)).where(PostRecord.status == "published")
            )

        return templates.TemplateResponse(
            request,
            "dashboard.html",
            {
                "pipelines": pipelines,
                "pending_count": pending_count or 0,
                "queued_count": queued_count or 0,
                "published_count": published_count or 0,
                "fetch_all_msg": fetch_all_msg,
            },
        )

    @router.post("/pipelines/fetch-all")
    async def fetch_all_pipelines() -> RedirectResponse:
        summary = await runner.fetch_all_active()
        msg = (
            f"Сбор завершён: новых {summary['accepted']}, "
            f"пропущено {summary['skipped']}, дублей {summary['duplicates']}"
        )
        return RedirectResponse(url=f"/?{urlencode({'fetch_all_msg': msg})}", status_code=303)

    @router.get("/pipelines/new", response_class=HTMLResponse)
    async def new_pipeline_form(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request,
            "pipeline_form.html",
            {
                "pipeline": None,
                "error": None,
                "url_buttons_text": "",
                "replace_rules_text": "",
            },
        )

    @router.post("/pipelines/preview-text", response_class=HTMLResponse)
    async def preview_filter_text(
        request: Request,
        sample_text: str = Form(""),
        signature_html: str = Form(""),
        stop_words: str = Form(""),
        tail_cut_phrases: str = Form(""),
        replace_rules_raw: str = Form(""),
        strip_vk_mentions: bool = Form(False),
        strip_group_hashtags: bool = Form(False),
        skip_external_links: bool = Form(False),
    ) -> HTMLResponse:
        fake_post = {
            "id": 0,
            "date": int(datetime.now(UTC).timestamp()),
            "text": sample_text,
            "attachments": [],
        }
        cfg = {
            "stop_words": split_lines(stop_words),
            "tail_cut_phrases": split_lines(tail_cut_phrases),
            "replace_rules": parse_replace_rules(replace_rules_raw),
            "strip_vk_mentions": strip_vk_mentions,
            "strip_group_hashtags": strip_group_hashtags,
            "skip_external_links": skip_external_links,
            "skip_pinned": False,
        }
        res = evaluate_vk_post(fake_post, cfg, max_age_hours=24)
        rendered = render_post_html(res.cleaned_text, signature_html) if res.accepted else ""
        return templates.TemplateResponse(
            request,
            "partials/preview_result.html",
            {
                "accepted": res.accepted,
                "skip_reason": res.skip_reason,
                "rendered": rendered,
                "char_count": len(rendered),
            },
        )

    @router.post("/pipelines")
    async def create_pipeline(
        request: Request,
        name: str = Form(...),
        vk_input: str = Form(...),
        tg_chat_id: str = Form(...),
        tg_title: str = Form(""),
        poll_interval_minutes: int = Form(5),
        fetch_limit: int = Form(15),
        max_age_hours: int = Form(24),
        caption_strategy: str = Form("hidden_link"),
        moderation_required: bool = Form(False),
        auto_poll_enabled: bool = Form(False),
        stop_words: str = Form(""),
        tail_cut_phrases: str = Form(""),
        replace_rules_raw: str = Form(""),
        strip_vk_mentions: bool = Form(False),
        strip_group_hashtags: bool = Form(False),
        skip_external_links: bool = Form(False),
        skip_pinned: bool = Form(False),
        dedup_by_content: bool = Form(False),
        signature_html: str = Form(""),
        url_buttons_raw: str = Form(""),
        ai_prompt: str = Form(""),
        post_interval_minutes: int = Form(30),
        quiet_hours_start: str = Form(""),
        quiet_hours_end: str = Form(""),
        daily_limit: int = Form(20),
    ):
        try:
            resolved = await vk_client.resolve_source(vk_input)
        except Exception as exc:
            safe_err = sanitize_secrets(str(exc), [settings.vk_token])
            return templates.TemplateResponse(
                request,
                "pipeline_form.html",
                {
                    "pipeline": None,
                    "error": f"Не удалось определить источник ВК: {safe_err}",
                    "url_buttons_text": url_buttons_raw,
                    "replace_rules_text": replace_rules_raw,
                },
                status_code=400,
            )

        async with session_factory() as session:
            ws = await ensure_default_workspace(session)
            vk_source = VkSource(
                workspace_id=ws.id,
                raw_input=vk_input.strip(),
                owner_id=resolved.owner_id,
                screen_name=resolved.screen_name,
                title=resolved.title,
            )
            tg_target = TgTarget(
                workspace_id=ws.id,
                chat_id=tg_chat_id.strip(),
                title=tg_title.strip() or tg_chat_id.strip(),
            )
            session.add_all([vk_source, tg_target])
            await session.flush()

            pipeline = Pipeline(
                workspace_id=ws.id,
                vk_source_id=vk_source.id,
                tg_target_id=tg_target.id,
                name=name.strip(),
                is_active=True,
                auto_poll_enabled=auto_poll_enabled,
                poll_interval_minutes=max(1, poll_interval_minutes),
                moderation_required=moderation_required,
                fetch_limit=max(1, min(100, fetch_limit)),
                max_age_hours=max(1, max_age_hours),
                caption_strategy=caption_strategy,
                filter_config={
                    "stop_words": split_lines(stop_words),
                    "tail_cut_phrases": split_lines(tail_cut_phrases),
                    "replace_rules": parse_replace_rules(replace_rules_raw),
                    "strip_vk_mentions": strip_vk_mentions,
                    "strip_group_hashtags": strip_group_hashtags,
                    "skip_external_links": skip_external_links,
                    "skip_pinned": skip_pinned,
                    "dedup_by_content": dedup_by_content,
                },
                format_config={
                    "signature_html": signature_html.strip(),
                    "url_buttons": parse_url_buttons(url_buttons_raw),
                    "ai_prompt": ai_prompt.strip() or None,
                },
                schedule_config={
                    "post_interval_minutes": max(1, post_interval_minutes),
                    "quiet_hours_start": quiet_hours_start.strip() or None,
                    "quiet_hours_end": quiet_hours_end.strip() or None,
                    "daily_limit": max(1, daily_limit),
                },
            )
            session.add(pipeline)
            await session.commit()

        return RedirectResponse(url="/", status_code=303)

    @router.get("/pipelines/{pipeline_id}/edit", response_class=HTMLResponse)
    async def edit_pipeline_form(request: Request, pipeline_id: int) -> HTMLResponse:
        async with session_factory() as session:
            pipeline = await session.get(Pipeline, pipeline_id)
            if not pipeline:
                raise HTTPException(status_code=404, detail="Pipeline not found")
        fmt = pipeline.format_config or {}
        fc = pipeline.filter_config or {}
        return templates.TemplateResponse(
            request,
            "pipeline_form.html",
            {
                "pipeline": pipeline,
                "error": None,
                "url_buttons_text": format_url_buttons(fmt.get("url_buttons")),
                "replace_rules_text": format_replace_rules(fc.get("replace_rules")),
            },
        )

    @router.post("/pipelines/{pipeline_id}/edit")
    async def update_pipeline(
        pipeline_id: int,
        name: str = Form(...),
        tg_chat_id: str = Form(...),
        tg_title: str = Form(""),
        poll_interval_minutes: int = Form(5),
        fetch_limit: int = Form(15),
        max_age_hours: int = Form(24),
        caption_strategy: str = Form("hidden_link"),
        moderation_required: bool = Form(False),
        auto_poll_enabled: bool = Form(False),
        stop_words: str = Form(""),
        tail_cut_phrases: str = Form(""),
        replace_rules_raw: str = Form(""),
        strip_vk_mentions: bool = Form(False),
        strip_group_hashtags: bool = Form(False),
        skip_external_links: bool = Form(False),
        skip_pinned: bool = Form(False),
        dedup_by_content: bool = Form(False),
        signature_html: str = Form(""),
        url_buttons_raw: str = Form(""),
        ai_prompt: str = Form(""),
        post_interval_minutes: int = Form(30),
        quiet_hours_start: str = Form(""),
        quiet_hours_end: str = Form(""),
        daily_limit: int = Form(20),
    ):
        async with session_factory() as session:
            pipeline = await session.get(Pipeline, pipeline_id)
            if not pipeline:
                raise HTTPException(status_code=404, detail="Pipeline not found")

            pipeline.name = name.strip()
            if pipeline.tg_target:
                pipeline.tg_target.chat_id = tg_chat_id.strip()
                pipeline.tg_target.title = tg_title.strip() or tg_chat_id.strip()
            pipeline.auto_poll_enabled = auto_poll_enabled
            pipeline.poll_interval_minutes = max(1, poll_interval_minutes)
            pipeline.moderation_required = moderation_required
            pipeline.fetch_limit = max(1, min(100, fetch_limit))
            pipeline.max_age_hours = max(1, max_age_hours)
            pipeline.caption_strategy = caption_strategy
            pipeline.filter_config = {
                "stop_words": split_lines(stop_words),
                "tail_cut_phrases": split_lines(tail_cut_phrases),
                "replace_rules": parse_replace_rules(replace_rules_raw),
                "strip_vk_mentions": strip_vk_mentions,
                "strip_group_hashtags": strip_group_hashtags,
                "skip_external_links": skip_external_links,
                "skip_pinned": skip_pinned,
                "dedup_by_content": dedup_by_content,
            }
            pipeline.format_config = {
                "signature_html": signature_html.strip(),
                "url_buttons": parse_url_buttons(url_buttons_raw),
                "ai_prompt": ai_prompt.strip() or None,
            }
            pipeline.schedule_config = {
                "post_interval_minutes": max(1, post_interval_minutes),
                "quiet_hours_start": quiet_hours_start.strip() or None,
                "quiet_hours_end": quiet_hours_end.strip() or None,
                "daily_limit": max(1, daily_limit),
            }
            await session.commit()

        return RedirectResponse(url="/", status_code=303)

    @router.post("/pipelines/{pipeline_id}/toggle", response_class=HTMLResponse)
    async def toggle_pipeline(request: Request, pipeline_id: int) -> HTMLResponse:
        async with session_factory() as session:
            pipeline = await session.get(Pipeline, pipeline_id)
            if not pipeline:
                raise HTTPException(status_code=404, detail="Pipeline not found")
            pipeline.is_active = not pipeline.is_active
            await session.commit()
            await session.refresh(pipeline)

        return templates.TemplateResponse(
            request,
            "partials/pipeline_row.html",
            {"pipeline": pipeline, "fetch_msg": None},
        )

    @router.post("/pipelines/{pipeline_id}/fetch", response_class=HTMLResponse)
    async def fetch_pipeline_now(request: Request, pipeline_id: int) -> HTMLResponse:
        summary = await runner.fetch_pipeline(pipeline_id)
        async with session_factory() as session:
            pipeline = await session.get(Pipeline, pipeline_id)
            if not pipeline:
                raise HTTPException(status_code=404, detail="Pipeline not found")

        msg = (
            f"Новых: {summary['accepted']}, "
            f"пропущено: {summary['skipped']}, "
            f"дублей: {summary['duplicates']}"
        )
        return templates.TemplateResponse(
            request,
            "partials/pipeline_row.html",
            {"pipeline": pipeline, "fetch_msg": msg},
        )

    @router.post("/pipelines/{pipeline_id}/delete")
    async def delete_pipeline(pipeline_id: int) -> RedirectResponse:
        async with session_factory() as session:
            pipeline = await session.get(Pipeline, pipeline_id)
            if pipeline:
                await session.delete(pipeline)
                await session.commit()
        return RedirectResponse(url="/", status_code=303)

    @router.get("/queue", response_class=HTMLResponse)
    async def queue_page(request: Request) -> HTMLResponse:
        async with session_factory() as session:
            posts = list(
                (
                    await session.execute(
                        select(PostRecord)
                        .where(PostRecord.status.in_(["queued", "pending_moderation"]))
                        .order_by(PostRecord.created_at.asc())
                    )
                )
                .scalars()
                .all()
            )
        return templates.TemplateResponse(request, "queue.html", {"posts": posts})

    @router.post("/queue/approve-all")
    async def queue_approve_all() -> RedirectResponse:
        async with session_factory() as session:
            await session.execute(
                update(PostRecord)
                .where(PostRecord.status == "pending_moderation")
                .values(status="queued")
            )
            await session.commit()
        return RedirectResponse(url="/queue", status_code=303)

    @router.get("/queue/{post_id}/edit", response_class=HTMLResponse)
    async def queue_edit_form(request: Request, post_id: int) -> HTMLResponse:
        async with session_factory() as session:
            post = await session.get(PostRecord, post_id)
            if not post:
                raise HTTPException(status_code=404, detail="Post not found")
        return templates.TemplateResponse(
            request,
            "partials/queue_edit_form.html",
            {
                "post": post,
                "scheduled_local": format_local_datetime(post.scheduled_for),
            },
        )

    @router.post("/queue/{post_id}/edit", response_class=HTMLResponse)
    async def queue_edit_save(
        request: Request,
        post_id: int,
        edited_text: str = Form(""),
        scheduled_for: str = Form(""),
    ) -> HTMLResponse:
        async with session_factory() as session:
            post = await session.get(PostRecord, post_id)
            if not post:
                raise HTTPException(status_code=404, detail="Post not found")
            cleaned_input = edited_text.strip()
            post.edited_text = cleaned_input if cleaned_input != post.cleaned_text else None
            post.scheduled_for = parse_local_datetime(scheduled_for)
            await session.commit()
            await session.refresh(post)
        return templates.TemplateResponse(
            request,
            "partials/queue_item.html",
            {"post": post, "action_note": "Сохранено"},
        )

    @router.post("/queue/{post_id}/publish", response_class=HTMLResponse)
    async def queue_publish_now(request: Request, post_id: int) -> HTMLResponse:
        ok, err = await runner.publish_post_record(post_id)
        async with session_factory() as session:
            post = await session.get(PostRecord, post_id)
        if not post:
            return HTMLResponse("")
        return templates.TemplateResponse(
            request,
            "partials/queue_item.html",
            {"post": post, "action_note": "Опубликовано" if ok else f"Ошибка: {err}"},
        )

    @router.post("/queue/{post_id}/skip", response_class=HTMLResponse)
    async def queue_skip(request: Request, post_id: int) -> HTMLResponse:
        async with session_factory() as session:
            post = await session.get(PostRecord, post_id)
            if not post:
                return HTMLResponse("")
            post.status = "skipped"
            post.skip_reason = "user_skipped_web"
            await session.commit()
            await session.refresh(post)
        return templates.TemplateResponse(
            request,
            "partials/queue_item.html",
            {"post": post, "action_note": "Пропущено"},
        )

    @router.get("/history", response_class=HTMLResponse)
    async def history_page(
        request: Request,
        status: str = "all",
        pipeline_id: int | None = None,
    ) -> HTMLResponse:
        async with session_factory() as session:
            stmt = select(PostRecord).order_by(PostRecord.created_at.desc()).limit(100)
            if status and status != "all":
                stmt = stmt.where(PostRecord.status == status)
            if pipeline_id is not None:
                stmt = stmt.where(PostRecord.pipeline_id == pipeline_id)
            posts = list((await session.execute(stmt)).scalars().all())
            pipelines = list(
                (await session.execute(select(Pipeline).order_by(Pipeline.name.asc())))
                .scalars()
                .all()
            )
        return templates.TemplateResponse(
            request,
            "history.html",
            {
                "posts": posts,
                "pipelines": pipelines,
                "current_status": status,
                "current_pipeline_id": pipeline_id,
            },
        )

    @router.post("/history/{post_id}/retry")
    async def history_retry(post_id: int) -> RedirectResponse:
        async with session_factory() as session:
            post = await session.get(PostRecord, post_id)
            if post and post.status == "failed":
                post.status = "queued"
                post.error_message = None
                await session.commit()
        await runner.publish_post_record(post_id)
        return RedirectResponse(url="/history", status_code=303)

    @router.get("/logs", response_class=HTMLResponse)
    async def logs_page(request: Request, level: str = "ALL") -> HTMLResponse:
        entries = app_log_buffer.get_entries(level=level, limit=100)
        return templates.TemplateResponse(
            request,
            "logs.html",
            {"entries": entries, "level": level.upper()},
        )

    @router.get("/logs/partial", response_class=HTMLResponse)
    async def logs_partial(request: Request, level: str = "ALL") -> HTMLResponse:
        entries = app_log_buffer.get_entries(level=level, limit=100)
        return templates.TemplateResponse(
            request,
            "partials/log_rows.html",
            {"entries": entries},
        )

    @router.get("/compose", response_class=HTMLResponse)
    async def compose_form(request: Request) -> HTMLResponse:
        async with session_factory() as session:
            pipelines = list(
                (await session.execute(select(Pipeline).order_by(Pipeline.id.desc())))
                .scalars()
                .all()
            )
        return templates.TemplateResponse(
            request,
            "compose.html",
            {"pipelines": pipelines, "error": None},
        )

    @router.post("/compose")
    async def compose_submit(
        request: Request,
        pipeline_id: int = Form(...),
        text: str = Form(""),
        photo_urls_raw: str = Form(""),
        scheduled_for: str = Form(""),
        action: str = Form("queue"),
    ):
        clean_text = text.strip()
        photo_urls = [
            u.strip()
            for u in photo_urls_raw.splitlines()
            if validate_public_http_url(u)
        ][:10]

        if not clean_text and not photo_urls:
            async with session_factory() as session:
                pipelines = list(
                    (await session.execute(select(Pipeline).order_by(Pipeline.id.desc())))
                    .scalars()
                    .all()
                )
            return templates.TemplateResponse(
                request,
                "compose.html",
                {
                    "pipelines": pipelines,
                    "error": "Введите текст или добавьте хотя бы одну ссылку на фото.",
                },
                status_code=400,
            )

        now = datetime.now(UTC)
        manual_post_id = -int(now.timestamp() * 1_000_000)
        async with session_factory() as session:
            pipeline = await session.get(Pipeline, pipeline_id)
            if not pipeline:
                raise HTTPException(status_code=404, detail="Pipeline not found")
            record = PostRecord(
                pipeline_id=pipeline.id,
                vk_owner_id=0,
                vk_post_id=manual_post_id,
                vk_published_at=now,
                status="queued",
                original_text=clean_text,
                cleaned_text=clean_text,
                photo_urls=photo_urls,
                scheduled_for=parse_local_datetime(scheduled_for),
            )
            session.add(record)
            await session.commit()
            await session.refresh(record)
            record_id = record.id

        if action == "publish":
            await runner.publish_post_record(record_id)
            return RedirectResponse(url="/history", status_code=303)
        return RedirectResponse(url="/queue", status_code=303)

    @router.get("/settings", response_class=HTMLResponse)
    async def settings_page(request: Request, import_msg: str | None = None) -> HTMLResponse:
        db_path, db_size = sqlite_file_info(settings.database_url)
        return templates.TemplateResponse(
            request,
            "settings.html",
            {
                "tg_configured": bool(settings.tg_bot_token.strip()),
                "vk_configured": bool(settings.vk_token.strip()),
                "admin_count": len(settings.admin_tg_ids),
                "ai_enabled": ai_adapter.is_enabled,
                "ai_model": settings.ai_model,
                "ai_base_url": settings.ai_base_url,
                "db_path": db_path,
                "db_size": db_size,
                "web_bind": f"{settings.web_host}:{settings.web_port}",
                "import_msg": import_msg,
            },
        )

    @router.get("/settings/export")
    async def export_pipelines() -> Response:
        async with session_factory() as session:
            pipelines = list(
                (await session.execute(select(Pipeline).order_by(Pipeline.id.asc())))
                .scalars()
                .all()
            )
        payload = {
            "version": 1,
            "pipelines": [
                {
                    "name": p.name,
                    "is_active": p.is_active,
                    "auto_poll_enabled": p.auto_poll_enabled,
                    "poll_interval_minutes": p.poll_interval_minutes,
                    "moderation_required": p.moderation_required,
                    "fetch_limit": p.fetch_limit,
                    "max_age_hours": p.max_age_hours,
                    "caption_strategy": p.caption_strategy,
                    "filter_config": p.filter_config,
                    "format_config": p.format_config,
                    "schedule_config": p.schedule_config,
                    "vk_source": {
                        "raw_input": p.vk_source.raw_input,
                        "owner_id": p.vk_source.owner_id,
                        "screen_name": p.vk_source.screen_name,
                        "title": p.vk_source.title,
                    },
                    "tg_target": {
                        "chat_id": p.tg_target.chat_id,
                        "title": p.tg_target.title,
                    },
                }
                for p in pipelines
                if p.vk_source and p.tg_target
            ],
        }
        return Response(
            content=json.dumps(payload, ensure_ascii=False, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="apriposter-pipelines.json"'},
        )

    @router.post("/settings/import")
    async def import_pipelines(file: UploadFile) -> RedirectResponse:
        try:
            raw_bytes = await file.read(MAX_IMPORT_BYTES + 1)
            if len(raw_bytes) > MAX_IMPORT_BYTES:
                raise ValueError("Файл превышает лимит 2 МБ")
            data = json.loads(raw_bytes.decode("utf-8"))
            items = data.get("pipelines")
            if not isinstance(items, list):
                raise ValueError("Missing 'pipelines' list")
        except Exception as exc:
            err_q = urlencode({"import_msg": f"Ошибка импорта: {exc}"})
            return RedirectResponse(url=f"/settings?{err_q}", status_code=303)

        imported = 0
        skipped = 0
        async with session_factory() as session:
            ws = await ensure_default_workspace(session)
            existing_names = set(
                (await session.execute(select(Pipeline.name))).scalars().all()
            )
            for item in items:
                if not isinstance(item, dict) or not item.get("name"):
                    continue
                pname = str(item["name"]).strip()
                if pname in existing_names:
                    skipped += 1
                    continue
                vk_data = item.get("vk_source") or {}
                tg_data = item.get("tg_target") or {}
                if "owner_id" not in vk_data or "chat_id" not in tg_data:
                    continue

                vk_source = VkSource(
                    workspace_id=ws.id,
                    raw_input=str(vk_data.get("raw_input") or vk_data["owner_id"]),
                    owner_id=int(vk_data["owner_id"]),
                    screen_name=vk_data.get("screen_name"),
                    title=str(vk_data.get("title") or vk_data["owner_id"]),
                )
                tg_target = TgTarget(
                    workspace_id=ws.id,
                    chat_id=str(tg_data["chat_id"]),
                    title=str(tg_data.get("title") or tg_data["chat_id"]),
                )
                session.add_all([vk_source, tg_target])
                await session.flush()

                pipeline = Pipeline(
                    workspace_id=ws.id,
                    vk_source_id=vk_source.id,
                    tg_target_id=tg_target.id,
                    name=pname,
                    is_active=bool(item.get("is_active", True)),
                    auto_poll_enabled=bool(item.get("auto_poll_enabled", True)),
                    poll_interval_minutes=int(item.get("poll_interval_minutes", 5)),
                    moderation_required=bool(item.get("moderation_required", True)),
                    fetch_limit=int(item.get("fetch_limit", 15)),
                    max_age_hours=int(item.get("max_age_hours", 24)),
                    caption_strategy=str(item.get("caption_strategy", "hidden_link")),
                    filter_config=item.get("filter_config") or {},
                    format_config=item.get("format_config") or {},
                    schedule_config=item.get("schedule_config") or {},
                )
                session.add(pipeline)
                existing_names.add(pname)
                imported += 1
            await session.commit()

        ok_q = urlencode(
            {"import_msg": f"Импортировано: {imported}, пропущено дублей: {skipped}"}
        )
        return RedirectResponse(url=f"/settings?{ok_q}", status_code=303)

    @router.post("/settings/test-connections", response_class=HTMLResponse)
    async def test_connections(request: Request) -> HTMLResponse:
        tg_result = "Не настроен (TG_BOT_TOKEN пуст)"
        tg_ok = False
        if bot is not None:
            try:
                me = await bot.get_me()
                tg_result = f"OK (@{me.username})"
                tg_ok = True
            except Exception as exc:
                tg_result = f"Ошибка: {sanitize_secrets(str(exc), [settings.tg_bot_token])}"

        vk_result = "Не настроен (VK_TOKEN пуст)"
        vk_ok = False
        if settings.vk_token.strip():
            try:
                await vk_client.call("users.get", {"user_ids": 1})
                vk_result = "OK (VK API v5.199 отвечает)"
                vk_ok = True
            except Exception as exc:
                vk_result = f"Ошибка: {sanitize_secrets(str(exc), [settings.vk_token])}"

        return templates.TemplateResponse(
            request,
            "partials/connection_test.html",
            {
                "tg_ok": tg_ok,
                "tg_result": tg_result,
                "vk_ok": vk_ok,
                "vk_result": vk_result,
            },
        )

    return router
