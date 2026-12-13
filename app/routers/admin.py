"""管理端接口。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require_admin
from app.schemas import StatsOut
from app.services.iam_stub import UserContext
from app.services.podcast import subscription_stats

router = APIRouter(prefix="/api/admin/podcast", tags=["admin-podcast"])


@router.get("/subscriptions/stats", response_model=StatsOut)
def subscription_stats_endpoint(
    db: Session = Depends(get_db),
    user: UserContext = Depends(require_admin),
):
    return StatsOut(**subscription_stats(db, user.org_id))
