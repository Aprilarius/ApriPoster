from __future__ import annotations

from datetime import UTC, datetime, timedelta

from apriposter.db.models import Pipeline
from apriposter.services.scheduler import can_publish_pipeline_now, is_in_quiet_hours


def test_quiet_hours_overnight_and_daytime() -> None:
    # Overnight 23:00 - 08:00
    assert is_in_quiet_hours(datetime(2026, 12, 13, 23, 30), "23:00", "08:00") is True
    assert is_in_quiet_hours(datetime(2026, 12, 14, 7, 59), "23:00", "08:00") is True
    assert is_in_quiet_hours(datetime(2026, 12, 14, 8, 0), "23:00", "08:00") is False
    assert is_in_quiet_hours(datetime(2026, 12, 14, 15, 0), "23:00", "08:00") is False

    # Daytime 12:00 - 14:00
    assert is_in_quiet_hours(datetime(2026, 12, 14, 13, 0), "12:00", "14:00") is True
    assert is_in_quiet_hours(datetime(2026, 12, 14, 14, 1), "12:00", "14:00") is False


def test_can_publish_pipeline_now_respects_interval_and_daily_limit() -> None:
    now_utc = datetime(2026, 12, 13, 15, 0, tzinfo=UTC)
    now_local = datetime(2026, 12, 13, 15, 0)
    pipeline = Pipeline(
        workspace_id=1,
        vk_source_id=1,
        tg_target_id=1,
        name="Test",
        is_active=True,
        schedule_config={
            "post_interval_minutes": 30,
            "quiet_hours_start": "23:00",
            "quiet_hours_end": "08:00",
            "daily_limit": 5,
        },
        last_published_at=now_utc - timedelta(minutes=10),
    )

    # Blocked by interval (10 < 30 min)
    assert (
        can_publish_pipeline_now(
            pipeline, now_utc=now_utc, now_local=now_local, published_today_count=0
        )
        is False
    )

    # Allowed after 35 min
    pipeline.last_published_at = now_utc - timedelta(minutes=35)
    assert (
        can_publish_pipeline_now(
            pipeline, now_utc=now_utc, now_local=now_local, published_today_count=4
        )
        is True
    )

    # Blocked by daily limit
    assert (
        can_publish_pipeline_now(
            pipeline, now_utc=now_utc, now_local=now_local, published_today_count=5
        )
        is False
    )
