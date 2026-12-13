from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import event, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from apriposter.db.models import Base, User, Workspace


def _ensure_sqlite_dir(database_url: str) -> None:
    url = make_url(database_url)
    if url.drivername.startswith("sqlite") and url.database and url.database != ":memory:":
        db_path = Path(url.database)
        db_path.parent.mkdir(parents=True, exist_ok=True)


def create_db_engine(database_url: str) -> AsyncEngine:
    """Create async SQLAlchemy engine with SQLite WAL & FK pragmas when applicable."""
    _ensure_sqlite_dir(database_url)
    engine = create_async_engine(database_url, echo=False, future=True)

    if engine.dialect.name == "sqlite":

        @event.listens_for(engine.sync_engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.close()

    return engine


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create async session factory."""
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def init_db(engine: AsyncEngine) -> None:
    """Create all tables if they do not exist and apply lightweight SQLite migrations."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        if engine.dialect.name == "sqlite":
            cols_res = await conn.execute(text("PRAGMA table_info(post_records)"))
            col_names = {row[1] for row in cols_res.fetchall()}
            if "content_hash" not in col_names:
                await conn.execute(
                    text("ALTER TABLE post_records ADD COLUMN content_hash VARCHAR(64)")
                )
                await conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_post_records_content_hash "
                        "ON post_records (content_hash)"
                    )
                )


async def ensure_default_workspace(
    session: AsyncSession, primary_admin_tg_id: int | None = None
) -> Workspace:
    """Ensure a default local User and Workspace exist on first startup."""
    result = await session.execute(select(Workspace).order_by(Workspace.id.asc()).limit(1))
    workspace = result.scalar_one_or_none()
    if workspace is not None:
        return workspace

    user = User(telegram_id=primary_admin_tg_id, username="local_admin", role="admin")
    session.add(user)
    await session.flush()

    workspace = Workspace(owner_id=user.id, name="Personal Workspace")
    session.add(workspace)
    await session.commit()
    await session.refresh(workspace)
    return workspace
