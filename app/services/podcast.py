"""订阅与订阅消息额度的业务逻辑。"""
from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    ALL_COLUMN_KEY,
    PodcastColumn,
    PodcastSubscription,
    QuotaEvent,
    SubscribeMessageQuota,
)
from app.services.iam_stub import UserContext
from app.time_utils import now_utc


def _column_key(column_id: str | None) -> str:
    return column_id if column_id else ALL_COLUMN_KEY


def _alive(stmt, model):
    return stmt.where(model.deleted_at.is_(None))


def get_column(db: Session, org_id: str, column_id: str) -> PodcastColumn:
    stmt = _alive(select(PodcastColumn), PodcastColumn).where(
        PodcastColumn.org_id == org_id,
        PodcastColumn.column_id == column_id,
    )
    row = db.execute(stmt).scalar_one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="未登记的栏目 ID"
        )
    return row


def _find_subscription(
    db: Session, user: UserContext, column_id: str | None, alive_only: bool = True
) -> PodcastSubscription | None:
    """按 (org_id, user_id, column_key) 查唯一行。

    唯一约束不区分是否软删除；重新订阅时必须找到已被软删除的行并复活它，
    否则会撞唯一约束。
    """
    stmt = select(PodcastSubscription).where(
        PodcastSubscription.user_id == user.user_id,
        PodcastSubscription.org_id == user.org_id,
        PodcastSubscription.column_key == _column_key(column_id),
    )
    if alive_only:
        stmt = _alive(stmt, PodcastSubscription)
    return db.execute(stmt).scalar_one_or_none()


def subscribe(
    db: Session, user: UserContext, column_id: str | None, source: str
) -> tuple[PodcastSubscription, bool]:
    """幂等：已有 active 记录则原样返回（created=False），不新增行。"""
    if column_id:
        get_column(db, user.org_id, column_id)
    row = _find_subscription(db, user, column_id, alive_only=False)
    now = now_utc()
    if row is None:
        row = PodcastSubscription(
            org_id=user.org_id,
            site_id=user.site_id,
            created_by=user.user_id,
            created_at=now,
            updated_at=now,
            updated_by=user.user_id,
            user_id=user.user_id,
            column_id=column_id,
            column_key=_column_key(column_id),
            status="active",
            source=source,
            subscribed_at=now,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return row, True

    if row.status == "active" and row.deleted_at is None:
        return row, False

    # cancelled 或已软删除：复用同一行（复活）
    row.status = "active"
    row.source = source
    row.subscribed_at = now
    row.cancelled_at = None
    row.deleted_at = None
    row.updated_at = now
    row.updated_by = user.user_id
    db.commit()
    db.refresh(row)
    return row, True


def cancel(db: Session, user: UserContext, column_id: str | None) -> PodcastSubscription:
    row = _find_subscription(db, user, column_id)
    if row is None or row.deleted_at is not None or row.status != "active":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="没有可取消的订阅"
        )
    now = now_utc()
    row.status = "cancelled"
    row.cancelled_at = now
    row.updated_at = now
    row.updated_by = user.user_id
    db.commit()
    db.refresh(row)
    return row


def list_my_subscriptions(db: Session, user: UserContext) -> list[PodcastSubscription]:
    stmt = _alive(select(PodcastSubscription), PodcastSubscription).where(
        PodcastSubscription.user_id == user.user_id,
        PodcastSubscription.org_id == user.org_id,
        PodcastSubscription.status == "active",
    )
    return list(db.execute(stmt.order_by(PodcastSubscription.subscribed_at)).scalars())


def _get_or_create_quota(
    db: Session, user: UserContext, template_id: str
) -> SubscribeMessageQuota:
    stmt = _alive(select(SubscribeMessageQuota), SubscribeMessageQuota).where(
        SubscribeMessageQuota.user_id == user.user_id,
        SubscribeMessageQuota.org_id == user.org_id,
        SubscribeMessageQuota.template_id == template_id,
    )
    row = db.execute(stmt).scalar_one_or_none()
    if row is not None:
        return row
    now = now_utc()
    row = SubscribeMessageQuota(
        org_id=user.org_id,
        site_id=user.site_id,
        created_by=user.user_id,
        created_at=now,
        updated_at=now,
        updated_by=user.user_id,
        user_id=user.user_id,
        template_id=template_id,
        available_count=0,
        needs_guide=False,
    )
    db.add(row)
    db.flush()
    return row


def register_quota_result(
    db: Session, user: UserContext, template_id: str, result: str
) -> SubscribeMessageQuota:
    """额度状态机：accept +1；ban 置 0 并标记需引导；reject 只记录。每次都写 quota_events。"""
    row = _get_or_create_quota(db, user, template_id)
    now = now_utc()
    before = row.available_count
    row.last_result = result
    row.last_result_at = now
    row.updated_at = now
    row.updated_by = user.user_id
    if result == "accept":
        row.available_count = before + 1
        row.last_accepted_at = now
        row.needs_guide = False
    elif result == "ban":
        row.available_count = 0
        row.needs_guide = True
    # reject：只记录，不改额度
    db.add(
        QuotaEvent(
            org_id=user.org_id,
            site_id=user.site_id,
            created_by=user.user_id,
            created_at=now,
            updated_at=now,
            updated_by=user.user_id,
            user_id=user.user_id,
            template_id=template_id,
            result=result,
            available_count_before=before,
            available_count_after=row.available_count,
            needs_guide_after=row.needs_guide,
            event_at=now,
        )
    )
    db.commit()
    db.refresh(row)
    return row


def consume_one(db: Session, user: UserContext, template_id: str) -> int:
    """发送一次提醒时调用：额度 -1，不低于 0。返回剩余次数。发送流程不在本单范围。"""
    stmt = _alive(select(SubscribeMessageQuota), SubscribeMessageQuota).where(
        SubscribeMessageQuota.user_id == user.user_id,
        SubscribeMessageQuota.org_id == user.org_id,
        SubscribeMessageQuota.template_id == template_id,
    )
    row = db.execute(stmt).scalar_one_or_none()
    if row is None or row.available_count <= 0:
        return 0
    row.available_count -= 1
    row.updated_at = now_utc()
    db.commit()
    return row.available_count


def list_quotas(db: Session, user: UserContext) -> list[SubscribeMessageQuota]:
    stmt = _alive(select(SubscribeMessageQuota), SubscribeMessageQuota).where(
        SubscribeMessageQuota.user_id == user.user_id,
        SubscribeMessageQuota.org_id == user.org_id,
    )
    return list(db.execute(stmt.order_by(SubscribeMessageQuota.template_id)).scalars())


def list_quota_events(db: Session, user: UserContext) -> list[QuotaEvent]:
    stmt = _alive(select(QuotaEvent), QuotaEvent).where(
        QuotaEvent.user_id == user.user_id,
        QuotaEvent.org_id == user.org_id,
    )
    return list(db.execute(stmt.order_by(QuotaEvent.event_at)).scalars())


def subscription_stats(db: Session, org_id: str) -> dict:
    """各栏目 active 订阅数（以栏目投影表为左表，零订阅栏目也输出）+ 全部栏目桶。"""
    columns = list(
        db.execute(
            _alive(select(PodcastColumn), PodcastColumn)
            .where(PodcastColumn.org_id == org_id)
            .order_by(PodcastColumn.sort_order, PodcastColumn.column_id)
        ).scalars()
    )
    counts = dict(
        db.execute(
            select(PodcastSubscription.column_id, func.count(PodcastSubscription.id))
            .where(
                PodcastSubscription.deleted_at.is_(None),
                PodcastSubscription.status == "active",
                PodcastSubscription.org_id == org_id,
                PodcastSubscription.column_id.is_not(None),
            )
            .group_by(PodcastSubscription.column_id)
        ).all()
    )
    all_active = db.execute(
        select(func.count(PodcastSubscription.id)).where(
            PodcastSubscription.deleted_at.is_(None),
            PodcastSubscription.status == "active",
            PodcastSubscription.org_id == org_id,
            PodcastSubscription.column_id.is_(None),
        )
    ).scalar_one()

    rows = [
        {
            "column_id": c.column_id,
            "title": c.title,
            "active_count": int(counts.get(c.column_id, 0)),
        }
        for c in columns
    ]
    column_active_total = sum(r["active_count"] for r in rows)
    return {
        "columns": rows,
        "column_active_total": column_active_total,
        "subscribe_all_active": int(all_active),
        "total_active": column_active_total + int(all_active),
    }
