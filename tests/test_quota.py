"""验收标准 2：连续 3 次 accept 后剩余 3，再 ban 后为 0。"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from app.models import QuotaEvent, SubscribeMessageQuota
from app.services.iam_stub import UserContext
from app.services.podcast import consume_one, register_quota_result
from tests.conftest import TPL_LIVE, TPL_UPDATE, headers


def post_quota(client, user: str, result: str, template_id: str = TPL_UPDATE):
    return client.post(
        "/api/mini/podcast/subscribe-quota",
        json={"template_id": template_id, "result": result},
        headers=headers(user),
    )


def test_three_accepts_then_ban(client, db):
    h = headers("u_a01")
    for _ in range(3):
        r = post_quota(client, "u_a01", "accept")
        assert r.status_code == 200, r.text
    me = client.get("/api/mini/podcast/subscriptions/me", headers=h).json()
    assert me["remaining_remind_count"] == 3

    r = post_quota(client, "u_a01", "ban")
    assert r.status_code == 200
    assert r.json()["available_count"] == 0
    assert r.json()["needs_guide"] is True

    me = client.get("/api/mini/podcast/subscriptions/me", headers=h).json()
    assert me["remaining_remind_count"] == 0

    row = db.execute(
        select(SubscribeMessageQuota).where(SubscribeMessageQuota.user_id == "u_a01")
    ).scalar_one()
    assert row.available_count == 0
    assert row.last_result == "ban"


def test_every_submit_appends_quota_event(client, db):
    for result in ("accept", "accept", "accept", "ban"):
        post_quota(client, "u_a02", result)
    events = db.execute(
        select(QuotaEvent)
        .where(QuotaEvent.user_id == "u_a02")
        .order_by(QuotaEvent.event_at, QuotaEvent.created_at)
    ).scalars().all()
    assert [(e.result, e.available_count_before, e.available_count_after) for e in events] == [
        ("accept", 0, 1),
        ("accept", 1, 2),
        ("accept", 2, 3),
        ("ban", 3, 0),
    ]
    assert events[-1].needs_guide_after is True
    assert events[0].needs_guide_after is False


def test_reject_only_records_without_changing_quota(client, db):
    post_quota(client, "u_a03", "accept")
    r = post_quota(client, "u_a03", "reject")
    assert r.status_code == 200
    assert r.json()["available_count"] == 1
    assert r.json()["last_result"] == "reject"
    row = db.execute(
        select(SubscribeMessageQuota).where(SubscribeMessageQuota.user_id == "u_a03")
    ).scalar_one()
    assert row.last_result_at is not None


def test_accept_records_last_accepted_at(client, monkeypatch):
    frozen = datetime(2026, 12, 13, 9, 0, 0, tzinfo=timezone.utc)
    monkeypatch.setattr("app.services.podcast.now_utc", lambda: frozen)
    r = post_quota(client, "u_a04", "accept")
    assert r.json()["last_accepted_at"].startswith("2026-12-13T09:00:00")


def test_accept_after_ban_clears_guide_flag(client):
    post_quota(client, "u_a05", "accept")
    post_quota(client, "u_a05", "ban")
    r = post_quota(client, "u_a05", "accept")
    assert r.json()["available_count"] == 1
    assert r.json()["needs_guide"] is False


def test_quota_is_per_template(client):
    post_quota(client, "u_a06", "accept")
    post_quota(client, "u_a06", "accept", template_id=TPL_LIVE)
    me = client.get("/api/mini/podcast/subscriptions/me", headers=headers("u_a06")).json()
    assert me["remaining_remind_count"] == 2
    assert {q["template_id"]: q["available_count"] for q in me["quotas"]} == {
        TPL_UPDATE: 1,
        TPL_LIVE: 1,
    }


def test_unknown_template_rejected(client):
    r = post_quota(client, "u_a07", "accept", template_id="tpl_not_registered")
    assert r.status_code == 400


def test_invalid_result_rejected(client):
    r = post_quota(client, "u_a07", "maybe")
    assert r.status_code == 422


def test_quota_requires_login(client):
    r = client.post(
        "/api/mini/podcast/subscribe-quota",
        json={"template_id": TPL_UPDATE, "result": "accept"},
    )
    assert r.status_code == 401


def test_consume_one_decrements_and_floors_at_zero(db):
    user = UserContext(user_id="u_a08", org_id="org_demo", site_id="site_hq", roles=["member"])
    register_quota_result(db, user, TPL_UPDATE, "accept")
    register_quota_result(db, user, TPL_UPDATE, "accept")
    assert consume_one(db, user, TPL_UPDATE) == 1
    assert consume_one(db, user, TPL_UPDATE) == 0
    assert consume_one(db, user, TPL_UPDATE) == 0
