"""验收标准 1：重复订阅同一栏目只保留一条 active 记录。"""
from __future__ import annotations

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models import ALL_COLUMN_KEY, PodcastSubscription
from app.time_utils import now_utc
from tests.conftest import headers


def active_count(db, user_id: str) -> int:
    return db.execute(
        select(func.count(PodcastSubscription.id)).where(
            PodcastSubscription.user_id == user_id,
            PodcastSubscription.status == "active",
            PodcastSubscription.deleted_at.is_(None),
        )
    ).scalar_one()


def test_repeat_subscribe_same_column_keeps_one_active(client, db):
    h = headers("u_a01")
    r1 = client.post("/api/mini/podcast/subscriptions", json={"column_id": "col_founders"}, headers=h)
    r2 = client.post("/api/mini/podcast/subscriptions", json={"column_id": "col_founders"}, headers=h)

    assert r1.status_code == 201, r1.text
    assert r2.status_code == 200, r2.text
    assert r1.json()["id"] == r2.json()["id"]
    assert r1.json()["status"] == "active"
    assert active_count(db, "u_a01") == 1


def test_repeat_subscribe_is_idempotent_keeps_original_time(client, db, monkeypatch):
    h = headers("u_a02")
    frozen = now_utc()
    monkeypatch.setattr("app.services.podcast.now_utc", lambda: frozen)
    first = client.post(
        "/api/mini/podcast/subscriptions",
        json={"column_id": "col_founders", "source": "list_page"},
        headers=h,
    ).json()
    monkeypatch.setattr(
        "app.services.podcast.now_utc", lambda: frozen.replace(year=frozen.year + 1)
    )
    second = client.post(
        "/api/mini/podcast/subscriptions",
        json={"column_id": "col_founders", "source": "player_page"},
        headers=h,
    ).json()

    assert second["id"] == first["id"]
    assert second["subscribed_at"] == first["subscribed_at"]
    assert second["source"] == "list_page"
    assert active_count(db, "u_a02") == 1


def test_subscribe_all_columns_null_column_id(client, db):
    h = headers("u_a03")
    a = client.post("/api/mini/podcast/subscriptions", json={}, headers=h).json()
    b = client.post("/api/mini/podcast/subscriptions", json={}, headers=h).json()

    assert a["column_id"] is None
    assert a["id"] == b["id"]
    rows = db.execute(
        select(PodcastSubscription).where(PodcastSubscription.user_id == "u_a03")
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].column_key == ALL_COLUMN_KEY


def test_all_columns_and_single_column_are_separate_rows(client, db):
    h = headers("u_a04")
    client.post("/api/mini/podcast/subscriptions", json={}, headers=h)
    client.post("/api/mini/podcast/subscriptions", json={"column_id": "col_founders"}, headers=h)
    assert active_count(db, "u_a04") == 2


def test_db_unique_constraint_blocks_duplicate(db):
    now = now_utc()
    common = dict(
        org_id="org_demo", site_id="site_hq", created_by="u", updated_by="u",
        created_at=now, updated_at=now, user_id="u_a05", column_id=None,
        column_key=ALL_COLUMN_KEY, status="active", source="list_page", subscribed_at=now,
    )
    db.add(PodcastSubscription(**common))
    db.commit()
    db.add(PodcastSubscription(**common))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_unknown_column_rejected(client):
    r = client.post(
        "/api/mini/podcast/subscriptions",
        json={"column_id": "col_not_exists"},
        headers=headers("u_a01"),
    )
    assert r.status_code == 400


def test_cancel_then_resubscribe_reuses_row(client, db):
    h = headers("u_a06")
    first = client.post(
        "/api/mini/podcast/subscriptions", json={"column_id": "col_founders"}, headers=h
    ).json()
    deleted = client.delete(
        "/api/mini/podcast/subscriptions", params={"column_id": "col_founders"}, headers=h
    )
    assert deleted.status_code == 200
    assert deleted.json()["status"] == "cancelled"
    assert deleted.json()["cancelled_at"] is not None
    assert active_count(db, "u_a06") == 0

    again = client.post(
        "/api/mini/podcast/subscriptions", json={"column_id": "col_founders"}, headers=h
    )
    assert again.status_code == 201
    assert again.json()["id"] == first["id"]
    assert again.json()["status"] == "active"
    assert again.json()["cancelled_at"] is None
    assert active_count(db, "u_a06") == 1


def test_cancel_without_subscription_returns_404(client):
    r = client.delete(
        "/api/mini/podcast/subscriptions",
        params={"column_id": "col_founders"},
        headers=headers("u_a07"),
    )
    assert r.status_code == 404


def test_me_returns_subscriptions_and_zero_quota(client):
    h = headers("u_a08")
    client.post("/api/mini/podcast/subscriptions", json={"column_id": "col_founders"}, headers=h)
    r = client.get("/api/mini/podcast/subscriptions/me", headers=h)
    assert r.status_code == 200
    body = r.json()
    assert len(body["subscriptions"]) == 1
    assert body["subscriptions"][0]["column_id"] == "col_founders"
    assert body["remaining_remind_count"] == 0
    assert body["quotas"] == []


def test_requires_login(client):
    assert client.post("/api/mini/podcast/subscriptions", json={}).status_code == 401
    assert client.get("/api/mini/podcast/subscriptions/me").status_code == 401
    assert client.delete(
        "/api/mini/podcast/subscriptions", params={"column_id": "col_founders"}
    ).status_code == 401


def test_unknown_user_is_rejected_by_iam_stub(client):
    r = client.post(
        "/api/mini/podcast/subscriptions", json={}, headers=headers("not_in_fixture")
    )
    assert r.status_code == 401


def test_invalid_source_rejected(client):
    r = client.post(
        "/api/mini/podcast/subscriptions",
        json={"column_id": "col_founders", "source": "unknown_page"},
        headers=headers("u_a01"),
    )
    assert r.status_code == 422


def test_soft_deleted_rows_are_ignored(client, db):
    h = headers("u_a01")
    client.post("/api/mini/podcast/subscriptions", json={"column_id": "col_founders"}, headers=h)
    row = db.execute(
        select(PodcastSubscription).where(
            PodcastSubscription.user_id == "u_a01",
            PodcastSubscription.column_id == "col_founders",
        )
    ).scalar_one()
    row.deleted_at = now_utc()
    db.commit()

    r = client.get("/api/mini/podcast/subscriptions/me", headers=h)
    assert r.json()["subscriptions"] == []

    # 重新订阅复用同一行并复活（唯一约束不区分软删除，不能新建行）
    again = client.post(
        "/api/mini/podcast/subscriptions", json={"column_id": "col_founders"}, headers=h
    ).json()
    assert again["id"] == str(row.id)
    assert active_count(db, "u_a01") == 1
    rows = db.execute(
        select(PodcastSubscription).where(
            PodcastSubscription.user_id == "u_a01",
            PodcastSubscription.column_id == "col_founders",
        )
    ).scalars().all()
    assert len(rows) == 1
