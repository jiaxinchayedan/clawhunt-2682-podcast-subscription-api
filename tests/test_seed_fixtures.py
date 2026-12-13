"""fixtures/ 与 seed 的一致性（合同 evidence 的前置数据）。"""
from __future__ import annotations

from sqlalchemy import func, select

from app.models import PodcastColumn, PodcastSubscription, QuotaEvent, SubscribeMessageQuota
from app.services.iam_stub import authenticate
from scripts.seed import load, seed_session


def test_iam_fixture_has_11_fictional_accounts():
    users = load("iam_users.json")["users"]
    assert len(users) == 11
    assert len({u["user_id"] for u in users}) == 11
    assert {u["org_id"] for u in users} == {"org_demo", "org_partner"}
    assert authenticate("u_a01") is not None
    assert authenticate("nobody") is None


def test_columns_fixture_has_3_rows():
    columns = load("podcast_columns.json")["columns"]
    assert [c["column_id"] for c in columns] == ["col_founders", "col_growth", "col_ops"]
    assert [c["sort_order"] for c in columns] == [1, 2, 3]


def test_seed_counts_and_composition(seeded_db):
    counts = {
        "columns": seeded_db.execute(select(func.count(PodcastColumn.id))).scalar_one(),
        "subscriptions": seeded_db.execute(
            select(func.count(PodcastSubscription.id))
        ).scalar_one(),
        "quota_rows": seeded_db.execute(
            select(func.count(SubscribeMessageQuota.id))
        ).scalar_one(),
        "quota_events": seeded_db.execute(select(func.count(QuotaEvent.id))).scalar_one(),
    }
    assert counts == {
        "columns": 3,
        "subscriptions": 18,
        "quota_rows": 1,
        "quota_events": 2,
    }

    rows = seeded_db.execute(select(PodcastSubscription)).scalars().all()
    org_a = [r for r in rows if r.org_id == "org_demo"]
    org_b = [r for r in rows if r.org_id == "org_partner"]
    assert len(org_a) == 14
    assert len(org_b) == 4

    def bucket(rows, org):
        alive = [r for r in rows if r.deleted_at is None]
        return {
            "column_active": len(
                [r for r in alive if r.status == "active" and r.column_id is not None]
            ),
            "all_active": len(
                [r for r in alive if r.status == "active" and r.column_id is None]
            ),
            "cancelled": len([r for r in alive if r.status == "cancelled"]),
            "soft_deleted": len([r for r in rows if r.deleted_at is not None]),
        }

    assert bucket(org_a, "org_demo") == {
        "column_active": 8,
        "all_active": 4,
        "cancelled": 1,
        "soft_deleted": 1,
    }
    assert bucket(org_b, "org_partner") == {
        "column_active": 2,
        "all_active": 0,
        "cancelled": 2,
        "soft_deleted": 0,
    }


def test_seed_is_idempotent(db):
    first = seed_session(db)
    second = seed_session(db)
    assert first == second
    assert second["subscriptions"] == 18
    assert second["quota_rows"] == 1
