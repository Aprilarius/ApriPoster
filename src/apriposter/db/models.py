from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    """Return timezone-aware UTC datetime."""
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Base declarative class for ApriPoster models."""


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    telegram_id: Mapped[int | None] = mapped_column(Integer, unique=True, index=True)
    username: Mapped[str | None] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(20), default="admin")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    workspaces: Mapped[list[Workspace]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(100), default="Personal Workspace")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    owner: Mapped[User] = relationship(back_populates="workspaces")
    vk_sources: Mapped[list[VkSource]] = relationship(
        back_populates="workspace", cascade="all, delete-orphan"
    )
    tg_targets: Mapped[list[TgTarget]] = relationship(
        back_populates="workspace", cascade="all, delete-orphan"
    )
    pipelines: Mapped[list[Pipeline]] = relationship(
        back_populates="workspace", cascade="all, delete-orphan"
    )


class VkSource(Base):
    __tablename__ = "vk_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    raw_input: Mapped[str] = mapped_column(String(255))
    owner_id: Mapped[int] = mapped_column(Integer, index=True)
    screen_name: Mapped[str | None] = mapped_column(String(128))
    title: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    workspace: Mapped[Workspace] = relationship(back_populates="vk_sources")
    pipelines: Mapped[list[Pipeline]] = relationship(back_populates="vk_source")


class TgTarget(Base):
    __tablename__ = "tg_targets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    chat_id: Mapped[str] = mapped_column(String(128), index=True)
    title: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    workspace: Mapped[Workspace] = relationship(back_populates="tg_targets")
    pipelines: Mapped[list[Pipeline]] = relationship(back_populates="tg_target")


def default_filter_config() -> dict[str, Any]:
    return {
        "stop_words": [],
        "tail_cut_phrases": [],
        "replace_rules": [],
        "strip_vk_mentions": True,
        "strip_group_hashtags": True,
        "skip_external_links": False,
        "skip_pinned": True,
        "dedup_by_content": True,
    }


def default_format_config() -> dict[str, Any]:
    return {
        "signature_html": "",
        "url_buttons": [],
        "ai_prompt": None,
    }


def default_schedule_config() -> dict[str, Any]:
    return {
        "post_interval_minutes": 30,
        "quiet_hours_start": None,
        "quiet_hours_end": None,
        "daily_limit": 20,
    }


class Pipeline(Base):
    __tablename__ = "pipelines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    vk_source_id: Mapped[int] = mapped_column(ForeignKey("vk_sources.id", ondelete="CASCADE"))
    tg_target_id: Mapped[int] = mapped_column(ForeignKey("tg_targets.id", ondelete="CASCADE"))

    name: Mapped[str] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    auto_poll_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    poll_interval_minutes: Mapped[int] = mapped_column(Integer, default=5)
    moderation_required: Mapped[bool] = mapped_column(Boolean, default=True)
    fetch_limit: Mapped[int] = mapped_column(Integer, default=15)
    max_age_hours: Mapped[int] = mapped_column(Integer, default=24)
    caption_strategy: Mapped[str] = mapped_column(String(32), default="hidden_link")

    filter_config: Mapped[dict[str, Any]] = mapped_column(JSON, default=default_filter_config)
    format_config: Mapped[dict[str, Any]] = mapped_column(JSON, default=default_format_config)
    schedule_config: Mapped[dict[str, Any]] = mapped_column(JSON, default=default_schedule_config)

    last_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    workspace: Mapped[Workspace] = relationship(back_populates="pipelines")
    vk_source: Mapped[VkSource] = relationship(back_populates="pipelines", lazy="selectin")
    tg_target: Mapped[TgTarget] = relationship(back_populates="pipelines", lazy="selectin")
    posts: Mapped[list[PostRecord]] = relationship(
        back_populates="pipeline", cascade="all, delete-orphan"
    )


class PostRecord(Base):
    __tablename__ = "post_records"
    __table_args__ = (
        UniqueConstraint("pipeline_id", "vk_owner_id", "vk_post_id", name="uq_pipeline_vk_post"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pipeline_id: Mapped[int] = mapped_column(
        ForeignKey("pipelines.id", ondelete="CASCADE"), index=True
    )
    vk_owner_id: Mapped[int] = mapped_column(Integer, index=True)
    vk_post_id: Mapped[int] = mapped_column(Integer, index=True)
    vk_published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    status: Mapped[str] = mapped_column(String(32), index=True, default="fetched")
    skip_reason: Mapped[str | None] = mapped_column(String(128))

    original_text: Mapped[str] = mapped_column(Text, default="")
    cleaned_text: Mapped[str] = mapped_column(Text, default="")
    edited_text: Mapped[str | None] = mapped_column(Text)
    photo_urls: Mapped[list[str]] = mapped_column(JSON, default=list)
    content_hash: Mapped[str | None] = mapped_column(String(64), index=True)

    moderation_chat_id: Mapped[int | None] = mapped_column(Integer)
    moderation_msg_id: Mapped[int | None] = mapped_column(Integer)
    target_msg_id: Mapped[int | None] = mapped_column(Integer)

    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    pipeline: Mapped[Pipeline] = relationship(back_populates="posts", lazy="selectin")

    @property
    def effective_text(self) -> str:
        """Return edited text if set, otherwise cleaned text."""
        if self.edited_text is not None:
            return self.edited_text
        return self.cleaned_text


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
