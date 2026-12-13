"""小程序端接口。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user
from app.models import QUOTA_RESULTS, SUBSCRIPTION_SOURCES
from app.schemas import (
    MySubscriptionsOut,
    QuotaOut,
    QuotaSubmit,
    SubscriptionCreate,
    SubscriptionOut,
)
from app.services.iam_stub import UserContext
from app.services.podcast import (
    cancel,
    list_my_subscriptions,
    list_quotas,
    register_quota_result,
    subscribe,
)

router = APIRouter(prefix="/api/mini/podcast", tags=["mini-podcast"])


def _fmt(dt) -> str | None:
    return dt.isoformat() if dt else None


def _to_out(row) -> SubscriptionOut:
    return SubscriptionOut(
        id=str(row.id),
        column_id=row.column_id,
        status=row.status,
        source=row.source,
        subscribed_at=_fmt(row.subscribed_at),
        cancelled_at=_fmt(row.cancelled_at),
    )


def _quota_out(row) -> QuotaOut:
    return QuotaOut(
        template_id=row.template_id,
        available_count=row.available_count,
        needs_guide=row.needs_guide,
        last_accepted_at=_fmt(row.last_accepted_at),
        last_result=row.last_result,
    )


@router.post("/subscriptions", response_model=SubscriptionOut, status_code=201)
def create_subscription(
    body: SubscriptionCreate,
    response: Response,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    if body.source not in SUBSCRIPTION_SOURCES:
        raise HTTPException(status_code=422, detail="source 非法")
    row, created = subscribe(db, user, body.column_id, body.source)
    # 幂等：首次创建 201，重复提交返回同一行且 200
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return _to_out(row)


@router.delete("/subscriptions", response_model=SubscriptionOut)
def delete_subscription(
    column_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    return _to_out(cancel(db, user, column_id))


@router.get("/subscriptions/me", response_model=MySubscriptionsOut)
def my_subscriptions(
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    subs = list_my_subscriptions(db, user)
    quotas = list_quotas(db, user)
    return MySubscriptionsOut(
        subscriptions=[_to_out(s) for s in subs],
        remaining_remind_count=sum(q.available_count for q in quotas),
        quotas=[_quota_out(q) for q in quotas],
    )


@router.post("/subscribe-quota", response_model=QuotaOut)
def submit_quota(
    body: QuotaSubmit,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    if body.result not in QUOTA_RESULTS:
        raise HTTPException(status_code=422, detail="result 非法")
    allowed = get_settings().wx_subscribe_template_ids
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="未配置 WX_SUBSCRIBE_TEMPLATE_IDS",
        )
    if body.template_id not in allowed:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="未登记的模板 ID")
    return _quota_out(register_quota_result(db, user, body.template_id, body.result))
