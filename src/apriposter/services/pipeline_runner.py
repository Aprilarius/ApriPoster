from __future__ import annotations

import html
import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from apriposter.bot.keyboards import build_moderation_keyboard
from apriposter.db.models import Pipeline, PostRecord
from apriposter.security import sanitize_secrets
from apriposter.services.ai_adapter import AIAdapter
from apriposter.services.post_filter import evaluate_vk_post
from apriposter.services.tg_publisher import TelegramPublisher
from apriposter.services.vk_client import VkClient

logger = logging.getLogger(__name__)


class PipelineRunner:
    """Coordinates fetching VK posts, filtering, deduplication, moderation, and publishing."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        vk_client: VkClient,
        tg_publisher: TelegramPublisher | None,
        admin_tg_ids: list[int],
        ai_adapter: AIAdapter | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._vk = vk_client
        self._publisher = tg_publisher
        self._admin_ids = admin_tg_ids
        self._ai = ai_adapter

    async def fetch_pipeline(self, pipeline_id: int) -> dict[str, int]:
        """Fetch and filter posts for a single pipeline."""
        stats = {"accepted": 0, "skipped": 0, "duplicates": 0, "errors": 0}
        async with self._session_factory() as session:
            pipeline = await session.get(Pipeline, pipeline_id)
            if pipeline is None or not pipeline.vk_source:
                stats["errors"] += 1
                return stats

            try:
                raw_posts = await self._vk.fetch_wall(
                    owner_id=pipeline.vk_source.owner_id,
                    count=pipeline.fetch_limit,
                )
            except Exception as exc:
                logger.warning("VK fetch failed for pipeline %s: %s", pipeline_id, exc)
                stats["errors"] += 1
                return stats

            now = datetime.now(UTC)
            pipeline.last_fetched_at = now
            new_moderation_ids: list[int] = []

            # Process oldest-first so chronological order is preserved
            for raw in reversed(raw_posts):
                vk_post_id = raw.get("id")
                vk_owner_id = raw.get("owner_id", pipeline.vk_source.owner_id)
                if vk_post_id is None:
                    continue

                exists = await session.scalar(
                    select(PostRecord.id).where(
                        PostRecord.pipeline_id == pipeline.id,
                        PostRecord.vk_owner_id == int(vk_owner_id),
                        PostRecord.vk_post_id == int(vk_post_id),
                    )
                )
                if exists is not None:
                    stats["duplicates"] += 1
                    continue

                res = evaluate_vk_post(
                    raw,
                    pipeline.filter_config or {},
                    max_age_hours=pipeline.max_age_hours,
                    now=now,
                )
                vk_ts = raw.get("date")
                vk_dt = (
                    datetime.fromtimestamp(vk_ts, tz=UTC)
                    if isinstance(vk_ts, (int, float))
                    else now
                )

                if not res.accepted:
                    record = PostRecord(
                        pipeline_id=pipeline.id,
                        vk_owner_id=int(vk_owner_id),
                        vk_post_id=int(vk_post_id),
                        vk_published_at=vk_dt,
                        status="skipped",
                        skip_reason=res.skip_reason,
                        original_text=str(raw.get("text") or ""),
                        cleaned_text="",
                        photo_urls=[],
                    )
                    session.add(record)
                    stats["skipped"] += 1
                    continue

                target_status = "pending_moderation" if pipeline.moderation_required else "queued"
                dedup_enabled = (pipeline.filter_config or {}).get("dedup_by_content", True)
                if dedup_enabled and res.content_hash:
                    dup_content_id = await session.scalar(
                        select(PostRecord.id)
                        .join(Pipeline, PostRecord.pipeline_id == Pipeline.id)
                        .where(
                            Pipeline.tg_target_id == pipeline.tg_target_id,
                            PostRecord.content_hash == res.content_hash,
                            PostRecord.status != "skipped",
                        )
                        .limit(1)
                    )
                    if dup_content_id is not None:
                        record = PostRecord(
                            pipeline_id=pipeline.id,
                            vk_owner_id=int(vk_owner_id),
                            vk_post_id=int(vk_post_id),
                            vk_published_at=vk_dt,
                            status="skipped",
                            skip_reason="duplicate_content",
                            original_text=str(raw.get("text") or ""),
                            cleaned_text=res.cleaned_text,
                            photo_urls=res.photo_urls,
                            content_hash=res.content_hash,
                        )
                        session.add(record)
                        stats["skipped"] += 1
                        continue

                record = PostRecord(
                    pipeline_id=pipeline.id,
                    vk_owner_id=int(vk_owner_id),
                    vk_post_id=int(vk_post_id),
                    vk_published_at=vk_dt,
                    status=target_status,
                    original_text=str(raw.get("text") or ""),
                    cleaned_text=res.cleaned_text,
                    photo_urls=res.photo_urls,
                    content_hash=res.content_hash,
                )
                session.add(record)
                await session.flush()
                stats["accepted"] += 1
                if target_status == "pending_moderation":
                    new_moderation_ids.append(record.id)

            await session.commit()

        # Deliver moderation previews outside DB transaction
        if self._publisher and self._admin_ids:
            primary_admin = self._admin_ids[0]
            for post_id in new_moderation_ids:
                await self.send_moderation_preview(post_id, primary_admin)

        return stats

    async def fetch_all_active(self) -> dict[str, int]:
        """Fetch all active pipelines."""
        total = {"accepted": 0, "skipped": 0, "duplicates": 0, "errors": 0}
        async with self._session_factory() as session:
            result = await session.execute(
                select(Pipeline.id).where(Pipeline.is_active.is_(True))
            )
            ids = list(result.scalars().all())

        for pid in ids:
            res = await self.fetch_pipeline(pid)
            for key in total:
                total[key] += res[key]
        return total

    async def send_moderation_preview(self, post_id: int, chat_id: int) -> None:
        """Send formatted post preview with 1-tap moderation buttons to admin chat."""
        if not self._publisher:
            return
        async with self._session_factory() as session:
            post = await session.get(PostRecord, post_id)
            if not post or not post.pipeline:
                return
            fmt: dict[str, Any] = post.pipeline.format_config or {}
            vk_url = (
                f"https://vk.com/wall{post.vk_owner_id}_{post.vk_post_id}"
                if post.vk_owner_id != 0 and post.vk_post_id > 0
                else None
            )
            kb = build_moderation_keyboard(
                post.id,
                ai_enabled=bool(self._ai and self._ai.is_enabled),
                has_edited_text=post.edited_text is not None,
                vk_url=vk_url,
            )
            try:
                msgs = await self._publisher.publish(
                    chat_id=chat_id,
                    text=post.effective_text,
                    photo_urls=post.photo_urls or [],
                    signature_html=str(fmt.get("signature_html") or ""),
                    caption_strategy=post.pipeline.caption_strategy,
                    extra_markup=kb,
                )
                if msgs:
                    post.moderation_chat_id = chat_id
                    post.moderation_msg_id = msgs[-1].message_id
                    await session.commit()
            except Exception as exc:
                logger.warning("Failed to send moderation preview for post %s: %s", post_id, exc)

    async def publish_post_record(
        self, post_id: int, *, notify_on_error: bool = False
    ) -> tuple[bool, str | None]:
        """Publish a PostRecord to its pipeline's target Telegram channel."""
        if not self._publisher:
            return False, "Telegram bot is not configured"

        async with self._session_factory() as session:
            post = await session.get(PostRecord, post_id)
            if not post or not post.pipeline or not post.pipeline.tg_target:
                return False, "Post or target channel not found"

            pipeline = post.pipeline
            fmt: dict[str, Any] = pipeline.format_config or {}
            try:
                msgs = await self._publisher.publish(
                    chat_id=pipeline.tg_target.chat_id,
                    text=post.effective_text,
                    photo_urls=post.photo_urls or [],
                    signature_html=str(fmt.get("signature_html") or ""),
                    caption_strategy=pipeline.caption_strategy,
                    url_buttons=fmt.get("url_buttons"),
                )
                now = datetime.now(UTC)
                post.status = "published"
                post.published_at = now
                post.error_message = None
                if msgs:
                    post.target_msg_id = msgs[-1].message_id
                pipeline.last_published_at = now
                await session.commit()
                return True, None
            except Exception as exc:
                logger.exception("Failed to publish post %s", post_id)
                safe_err = sanitize_secrets(str(exc))[:500]
                post.status = "failed"
                post.error_message = safe_err
                await session.commit()
                if notify_on_error and self._admin_ids:
                    try:
                        await self._publisher._bot.send_message(
                            chat_id=self._admin_ids[0],
                            text=(
                                f"⚠️ <b>Ошибка публикации поста #{post_id}</b>\n"
                                f"Поток: {html.escape(pipeline.name)}\n"
                                f"Причина: <code>{html.escape(safe_err[:250])}</code>"
                            ),
                        )
                    except Exception:
                        pass
                return False, safe_err
