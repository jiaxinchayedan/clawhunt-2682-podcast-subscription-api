"""创建 podcast_columns / podcast_subscriptions / subscribe_message_quota / quota_events

Revision ID: 0001_podcast_sub_init
Revises:
Create Date: 2026-12-13

目标数据库：PostgreSQL 16。类型与约束只用 SQLAlchemy 通用类型，
因此同一份迁移也能在 SQLite 上执行（开发环境无 PostgreSQL 服务时使用）。
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_podcast_sub_init"
down_revision = None
branch_labels = None
depends_on = None


def _audit_columns():
    return [
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("org_id", sa.String(64), nullable=False, server_default=""),
        sa.Column("site_id", sa.String(64), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(64), nullable=False, server_default=""),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.String(64), nullable=False, server_default=""),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "podcast_columns",
        *_audit_columns(),
        sa.Column("column_id", sa.String(64), nullable=False),
        sa.Column("title", sa.String(128), nullable=False, server_default=""),
        sa.Column("sort_order", sa.Integer, nullable=False, server_default="0"),
        sa.UniqueConstraint("org_id", "column_id", name="uq_podcast_column_org_column"),
        sa.CheckConstraint("sort_order >= 0", name="ck_podcast_column_sort_order"),
        comment="栏目目录投影表（栏目内容管理工单为数据源）",
    )

    op.create_table(
        "podcast_subscriptions",
        *_audit_columns(),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("column_id", sa.String(64), nullable=True),
        sa.Column("column_key", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("source", sa.String(32), nullable=False, server_default="list_page"),
        sa.Column("subscribed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "org_id", "user_id", "column_key", name="uq_podcast_sub_user_column_key"
        ),
        sa.UniqueConstraint(
            "org_id", "user_id", "column_id", name="uq_podcast_sub_user_column_id"
        ),
        sa.CheckConstraint("status in ('active','cancelled')", name="ck_podcast_sub_status"),
        sa.CheckConstraint(
            "source in ('list_page','episode_page','player_page')",
            name="ck_podcast_sub_source",
        ),
        comment="节目订阅关系；column_id 为空表示订阅全部栏目",
    )
    op.create_index(
        "ix_podcast_sub_status_column",
        "podcast_subscriptions",
        ["org_id", "status", "column_id"],
    )

    op.create_table(
        "subscribe_message_quota",
        *_audit_columns(),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("template_id", sa.String(64), nullable=False),
        sa.Column("available_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("last_accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("needs_guide", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("last_result", sa.String(16), nullable=True),
        sa.Column("last_result_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("org_id", "user_id", "template_id", name="uq_quota_user_template"),
        sa.CheckConstraint("available_count >= 0", name="ck_quota_available_non_negative"),
        sa.CheckConstraint(
            "last_result is null or last_result in ('accept','ban','reject')",
            name="ck_quota_last_result",
        ),
        comment="微信一次性订阅消息可发送次数登记",
    )

    op.create_table(
        "quota_events",
        *_audit_columns(),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("template_id", sa.String(64), nullable=False),
        sa.Column("result", sa.String(16), nullable=False),
        sa.Column("available_count_before", sa.Integer, nullable=False, server_default="0"),
        sa.Column("available_count_after", sa.Integer, nullable=False, server_default="0"),
        sa.Column("needs_guide_after", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("event_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("result in ('accept','ban','reject')", name="ck_quota_event_result"),
        sa.CheckConstraint(
            "available_count_after >= 0", name="ck_quota_event_after_non_negative"
        ),
        comment="额度状态机事件流水（只追加）",
    )
    op.create_index(
        "ix_quota_events_user_tpl",
        "quota_events",
        ["org_id", "user_id", "template_id", "event_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_quota_events_user_tpl", table_name="quota_events")
    op.drop_table("quota_events")
    op.drop_table("subscribe_message_quota")
    op.drop_index("ix_podcast_sub_status_column", table_name="podcast_subscriptions")
    op.drop_table("podcast_subscriptions")
    op.drop_table("podcast_columns")
