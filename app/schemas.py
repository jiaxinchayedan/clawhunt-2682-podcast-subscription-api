from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.models import QUOTA_RESULTS, SUBSCRIPTION_SOURCES


class SubscriptionCreate(BaseModel):
    column_id: str | None = Field(default=None, max_length=64)
    source: str = Field(default="list_page")


class SubscriptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    column_id: str | None
    status: str
    source: str
    subscribed_at: str
    cancelled_at: str | None


class QuotaSubmit(BaseModel):
    template_id: str = Field(min_length=1, max_length=64)
    result: str


class QuotaOut(BaseModel):
    template_id: str
    available_count: int
    needs_guide: bool
    last_accepted_at: str | None
    last_result: str | None


class MySubscriptionsOut(BaseModel):
    subscriptions: list[SubscriptionOut]
    remaining_remind_count: int
    quotas: list[QuotaOut]


class ColumnStat(BaseModel):
    column_id: str
    title: str
    active_count: int


class StatsOut(BaseModel):
    columns: list[ColumnStat]
    column_active_total: int
    subscribe_all_active: int
    total_active: int


__all__ = [
    "SubscriptionCreate",
    "SubscriptionOut",
    "QuotaSubmit",
    "QuotaOut",
    "MySubscriptionsOut",
    "ColumnStat",
    "StatsOut",
    "SUBSCRIPTION_SOURCES",
    "QUOTA_RESULTS",
]
