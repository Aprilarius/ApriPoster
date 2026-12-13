from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from apriposter.db.models import Pipeline, PostRecord
from apriposter.services.pipeline_runner import PipelineRunner

logger = logging.getLogger(__name__)


def _parse_hhmm(value: str | None) -> time | None:
    if not value or ":" not in value:
        return None
    try:
        hour_s, minute_s = value.strip().split(":", 1)
        return time(hour=int(hour_s), minute=int(minute_s))
    except (ValueError, TypeError):
        return None


def is_in_quiet_hours(now_local: datetime, start_hhmm: str | None, end_hhmm: str | None) -> bool:
    """Return True if now_local falls within [start, end), supporting overnight windows."""
    start = _parse_hhmm(start_hhmm)
    end = _parse_hhmm(end_hhmm)
    if start is None or end is None or start == end:
        return False

    current = now_local.time().replace(second=0, microsecond=0)
    if start < end:
        return start <= current < end
    # Overnight window (e.g. 23:00 to 08:00)
    return current >= start or current < end


def can_publish_pipeline_now(
    pipeline: Pipeline,
    *,
    now_utc: datetime,
    now_local: datetime,
    published_today_count: int,
) -> bool:
    """Check quiet hours, daily limit, and post interval for a pipeline."""
    if not pipeline.is_active:
        return False

    sched = pipeline.schedule_config or {}
    if is_in_quiet_hours(
        now_local,
        sched.get("quiet_hours_start"),
        sched.get("quiet_hours_end"),
    ):
        return False

    daily_limit = int(sched.get("daily_limit") or 20)
    if published_today_count >= daily_limit:
        return False

    interval_min = int(sched.get("post_interval_minutes") or 30)
    if pipeline.last_published_at is not None:
        last_pub = pipeline.last_published_at
        if last_pub.tzinfo is None:
            last_pub = last_pub.replace(tzinfo=UTC)
        if now_utc < last_pub + timedelta(minutes=interval_min):
            return False

    return True


class SchedulerService:
    """Background asyncio loop for periodic VK polling and scheduled queue publishing."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        runner: PipelineRunner,
        tick_seconds: float = 30.0,
    ) -> None:
        self._session_factory = session_factory
        self._runner = runner
        self._tick_seconds = tick_seconds

    async def run_once(self) -> None:
        """Execute one polling + queue publishing tick."""
        now_utc = datetime.now(UTC)
        now_local = datetime.now()

        # 1. Poll active pipelines due for polling
        async with self._session_factory() as session:
            result = await session.execute(
                select(Pipeline).where(
                    Pipeline.is_active.is_(True),
                    Pipeline.auto_poll_enabled.is_(True),
                )
            )
            pipelines = list(result.scalars().all())

        for pipeline in pipelines:
            last_fetch = pipeline.last_fetched_at
            if last_fetch is not None and last_fetch.tzinfo is None:
                last_fetch = last_fetch.replace(tzinfo=UTC)
            due = (
                last_fetch is None
                or now_utc >= last_fetch + timedelta(minutes=max(1, pipeline.poll_interval_minutes))
            )
            if due:
                await self._runner.fetch_pipeline(pipeline.id)

        # 2. Publish due queued posts (at most 1 per pipeline per tick)
        day_start_utc = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
        async with self._session_factory() as session:
            result = await session.execute(
                select(Pipeline).where(Pipeline.is_active.is_(True))
            )
            all_active = list(result.scalars().all())

            for pipeline in all_active:
                published_today = await session.scalar(
                    select(func.count(PostRecord.id)).where(
                        PostRecord.pipeline_id == pipeline.id,
                        PostRecord.status == "published",
                        PostRecord.published_at >= day_start_utc,
                    )
                )
                if not can_publish_pipeline_now(
                    pipeline,
                    now_utc=now_utc,
                    now_local=now_local,
                    published_today_count=int(published_today or 0),
                ):
                    continue

                next_post_id = await session.scalar(
                    select(PostRecord.id)
                    .where(
                        PostRecord.pipeline_id == pipeline.id,
                        PostRecord.status == "queued",
                        (PostRecord.scheduled_for.is_(None))
                        | (PostRecord.scheduled_for <= now_utc),
                    )
                    .order_by(PostRecord.created_at.asc())
                    .limit(1)
                )
                if next_post_id is not None:
                    await self._runner.publish_post_record(
                        int(next_post_id), notify_on_error=True
                    )

    async def run_forever(self, stop_event: asyncio.Event) -> None:
        """Run scheduler loop until stop_event is set."""
        logger.info("SchedulerService started (tick=%ss)", self._tick_seconds)
        while not stop_event.is_set():
            try:
                await self.run_once()
            except Exception:
                logger.exception("Unhandled error in SchedulerService tick")
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=self._tick_seconds)
            except TimeoutError:
                continue
        logger.info("SchedulerService stopped")
