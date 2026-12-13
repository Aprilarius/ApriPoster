from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from apriposter.db.engine import (
    create_db_engine,
    create_session_factory,
    ensure_default_workspace,
    init_db,
)
from apriposter.db.models import Pipeline, TgTarget, VkSource
from apriposter.services.pipeline_runner import PipelineRunner
from apriposter.services.tg_publisher import TelegramPublisher
from apriposter.web.app import create_web_app


async def test_pipeline_runner_deduplicates_and_filters() -> None:
    engine = create_db_engine("sqlite+aiosqlite:///:memory:")
    await init_db(engine)
    session_factory = create_session_factory(engine)

    async with session_factory() as session:
        ws = await ensure_default_workspace(session, primary_admin_tg_id=999)
        src = VkSource(
            workspace_id=ws.id,
            raw_input="https://vk.com/test",
            owner_id=-123,
            screen_name="test",
            title="Test Public",
        )
        tgt = TgTarget(workspace_id=ws.id, chat_id="@test_tg", title="Test TG")
        session.add_all([src, tgt])
        await session.flush()

        pipeline = Pipeline(
            workspace_id=ws.id,
            vk_source_id=src.id,
            tg_target_id=tgt.id,
            name="Test Pipe",
            is_active=True,
            moderation_required=True,
            fetch_limit=15,
            max_age_hours=24,
        )
        session.add(pipeline)
        await session.commit()
        pipeline_id = pipeline.id

    now_ts = int((datetime.now(UTC) - timedelta(hours=1)).timestamp())
    mock_vk = AsyncMock()
    mock_vk.fetch_wall = AsyncMock(
        return_value=[
            {"id": 1, "owner_id": -123, "date": now_ts, "text": "Валидный пост"},
            {
                "id": 2,
                "owner_id": -123,
                "date": now_ts,
                "text": "Репост",
                "copy_history": [{"id": 50}],
            },
            {
                "id": 3,
                "owner_id": -123,
                "date": now_ts,
                "text": "Видео",
                "attachments": [{"type": "video", "video": {}}],
            },
        ]
    )

    mock_bot = AsyncMock()
    mock_bot.send_message = AsyncMock(return_value=SimpleNamespace(message_id=77))
    publisher = TelegramPublisher(bot=mock_bot)

    runner = PipelineRunner(
        session_factory=session_factory,
        vk_client=mock_vk,
        tg_publisher=publisher,
        admin_tg_ids=[999],
    )

    res1 = await runner.fetch_pipeline(pipeline_id)
    assert res1 == {"accepted": 1, "skipped": 2, "duplicates": 0, "errors": 0}
    mock_bot.send_message.assert_awaited_once()

    # Re-fetch same wall -> 0 accepted, 3 duplicates
    res2 = await runner.fetch_pipeline(pipeline_id)
    assert res2 == {"accepted": 0, "skipped": 0, "duplicates": 3, "errors": 0}

    # Smoke test FastAPI Web UI routes
    app = create_web_app(session_factory=session_factory, vk_client=mock_vk, runner=runner)
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/pipelines/new").status_code == 200
        assert client.get("/queue").status_code == 200
        assert client.get("/history").status_code == 200
        assert client.get("/settings").status_code == 200

        # Filtered history
        hist_skipped = client.get("/history?status=skipped")
        assert hist_skipped.status_code == 200
        assert "repost" in hist_skipped.text

        # Inline queue edit
        edit_resp = client.post(
            "/queue/1/edit",
            data={"edited_text": "Обновлённый текст", "scheduled_for": "2026-12-20T12:30"},
        )
        assert edit_resp.status_code == 200
        assert "Обновлённый текст" in edit_resp.text

        # Retry failed post
        async with session_factory() as session:
            from apriposter.db.models import PostRecord

            post = await session.get(PostRecord, 1)
            assert post is not None
            post.status = "failed"
            post.error_message = "network glitch"
            await session.commit()

        retry_resp = client.post("/history/1/retry", follow_redirects=False)
        assert retry_resp.status_code == 303
        assert mock_bot.send_message.await_count == 2

        # Filter sandbox preview
        preview_resp = client.post(
            "/pipelines/preview-text",
            data={
                "sample_text": "Привет [club1|Тест]! vk.com/a",
                "replace_rules_raw": "vk.com/a => t.me/b",
                "strip_vk_mentions": "true",
                "signature_html": "<b>Sig</b>",
            },
        )
        assert preview_resp.status_code == 200
        assert "Привет Тест! t.me/b" in preview_resp.text

        # Export & import backup JSON
        export_resp = client.get("/settings/export")
        assert export_resp.status_code == 200
        exported = export_resp.json()
        assert len(exported["pipelines"]) == 1

        # Modify name in exported JSON and import as a second pipeline
        import json

        exported["pipelines"][0]["name"] = "Imported Pipe"
        import_resp = client.post(
            "/settings/import",
            files={
                "file": (
                    "backup.json",
                    json.dumps(exported).encode("utf-8"),
                    "application/json",
                )
            },
            follow_redirects=False,
        )
        assert import_resp.status_code == 303

        # Cross-post content deduplication: new VK post ID with identical text is skipped
        mock_vk.fetch_wall = AsyncMock(
            return_value=[
                {"id": 99, "owner_id": -123, "date": now_ts, "text": "Валидный пост"},
            ]
        )
        res_dup = await runner.fetch_pipeline(pipeline_id)
        assert res_dup == {"accepted": 0, "skipped": 1, "duplicates": 0, "errors": 0}

        # Bulk approve pending_moderation -> queued
        async with session_factory() as session:
            from apriposter.db.models import PostRecord

            session.add(
                PostRecord(
                    pipeline_id=pipeline_id,
                    vk_owner_id=-123,
                    vk_post_id=100,
                    vk_published_at=datetime.now(UTC),
                    status="pending_moderation",
                    original_text="Mod post",
                    cleaned_text="Mod post",
                    photo_urls=[],
                )
            )
            await session.commit()

        approve_resp = client.post("/queue/approve-all", follow_redirects=False)
        assert approve_resp.status_code == 303

        # Logs viewer
        assert client.get("/logs").status_code == 200
        assert client.get("/logs/partial?level=ALL").status_code == 200

        # Manual post composer
        assert client.get("/compose").status_code == 200
        compose_resp = client.post(
            "/compose",
            data={
                "pipeline_id": str(pipeline_id),
                "text": "Ручной пост из веб-панели",
                "photo_urls_raw": "",
                "scheduled_for": "",
                "action": "queue",
            },
            follow_redirects=False,
        )
        assert compose_resp.status_code == 303
        queue_html = client.get("/queue").text
        assert "Ручной пост из веб-панели" in queue_html

        # Invalid datetime in queue edit does not crash (returns 200)
        bad_dt_resp = client.post(
            "/queue/1/edit",
            data={"edited_text": "Текст", "scheduled_for": "not-a-date"},
        )
        assert bad_dt_resp.status_code == 200

        # Reject oversized >2MB import payload
        oversized = b"{" + (b" " * (2 * 1024 * 1024 + 10)) + b"}"
        big_import = client.post(
            "/settings/import",
            files={"file": ("big.json", oversized, "application/json")},
            follow_redirects=False,
        )
        assert big_import.status_code == 303
        assert "2" in big_import.headers["location"]

        # Security headers present on responses
        root_resp = client.get("/")
        assert root_resp.headers.get("X-Content-Type-Options") == "nosniff"
        assert root_resp.headers.get("X-Frame-Options") == "SAMEORIGIN"

    # HTTP Basic Auth enforcement when web_auth_password is configured
    from apriposter.config import Settings

    auth_settings = Settings(web_auth_username="admin", web_auth_password="s3cr3t_password")
    auth_app = create_web_app(
        session_factory=session_factory,
        vk_client=mock_vk,
        runner=runner,
        settings=auth_settings,
    )
    with TestClient(auth_app) as auth_client:
        assert auth_client.get("/").status_code == 401
        assert auth_client.get("/", auth=("admin", "wrong")).status_code == 401
        assert auth_client.get("/", auth=("admin", "s3cr3t_password")).status_code == 200

    await publisher.close()
    await engine.dispose()
