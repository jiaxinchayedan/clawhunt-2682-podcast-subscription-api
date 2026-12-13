"""SQLAlchemy 2 模型。

业务表统一字段：id(UUID)、org_id、site_id、created_at、created_by、updated_at、updated_by、
deleted_at（软删除）。金额一律以「分」存整数 —— 本单各表没有金额字段，未新增金额列。
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

# column_id 为空表示「订阅全部栏目」。数据库唯一约束需要一个非空键，
# 因此用 column_key 承载：column_id 有值时取 column_id，否则取该哨兵值。
ALL_COLUMN_KEY = "__ALL__"

SUBSCRIPTION_STATUSES = ("active", "cancelled")
SUBSCRIPTION_SOURCES = ("list_page", "episode_page", "player_page")
QUOTA_RESULTS = ("accept", "ban", "reject")


class BaseMixin:
    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, nullable=False
    )
    org_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    site_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_by: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class PodcastColumn(Base, BaseMixin):
    """栏目投影表。

    栏目内容归「栏目内容管理后台」工单所有；本表只是把栏目目录投影过来，
    用于校验 column_id 与输出统计里「零订阅」的栏目。对接点见 README。
    """

    __tablename__ = "podcast_columns"

    column_id: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    __table_args__ = (
        UniqueConstraint("org_id", "column_id", name="uq_podcast_column_org_column"),
        CheckConstraint("sort_order >= 0", name="ck_podcast_column_sort_order"),
    )


class PodcastSubscription(Base, BaseMixin):
    __tablename__ = "podcast_subscriptions"

    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    column_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    column_key: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="list_page")
    subscribed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        # 主约束：跨库一致（PostgreSQL 与 SQLite 都把 NULL 视为互不相同，
        # 所以 (user_id, column_id) 在 column_id 为空时无法保证唯一）。
        UniqueConstraint(
            "org_id", "user_id", "column_key", name="uq_podcast_sub_user_column_key"
        ),
        # 附加约束：column_id 非空时与上一条等价，便于按订单字段名核对。
        UniqueConstraint(
            "org_id", "user_id", "column_id", name="uq_podcast_sub_user_column_id"
        ),
        CheckConstraint(
            "status in ('active','cancelled')", name="ck_podcast_sub_status"
        ),
        CheckConstraint(
            "source in ('list_page','episode_page','player_page')",
            name="ck_podcast_sub_source",
        ),
        Index("ix_podcast_sub_status_column", "org_id", "status", "column_id"),
    )


class SubscribeMessageQuota(Base, BaseMixin):
    __tablename__ = "subscribe_message_quota"

    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    template_id: Mapped[str] = mapped_column(String(64), nullable=False)
    # 微信一次性订阅消息可发送次数：用户每同意一次 +1，发送一次 -1。
    available_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # result=ban 时置 True，前端据此引导用户重新开启订阅消息。
    needs_guide: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # result=reject 时只记录，不改额度。
    last_result: Mapped[str | None] = mapped_column(String(16), nullable=True)
    last_result_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint(
            "org_id", "user_id", "template_id", name="uq_quota_user_template"
        ),
        CheckConstraint("available_count >= 0", name="ck_quota_available_non_negative"),
        CheckConstraint(
            "last_result is null or last_result in ('accept','ban','reject')",
            name="ck_quota_last_result",
        ),
    )


class QuotaEvent(Base, BaseMixin):
    """额度状态机事件流水（只追加，不修改）。

    每次 POST /subscribe-quota 写一条，便于对账与回溯；发送扣减不在本单范围。
    """

    __tablename__ = "quota_events"

    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    template_id: Mapped[str] = mapped_column(String(64), nullable=False)
    result: Mapped[str] = mapped_column(String(16), nullable=False)
    available_count_before: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    available_count_after: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    needs_guide_after: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    event_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "result in ('accept','ban','reject')", name="ck_quota_event_result"
        ),
        CheckConstraint(
            "available_count_after >= 0", name="ck_quota_event_after_non_negative"
        ),
        Index("ix_quota_events_user_tpl", "org_id", "user_id", "template_id", "event_at"),
    )
