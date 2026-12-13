"""验收标准 3：统计接口返回的各栏目订阅数与测试数据一致。"""
from __future__ import annotations

from tests.conftest import ADMIN, headers

STATS_URL = "/api/admin/podcast/subscriptions/stats"


def test_stats_match_seed_fixture(seeded_client):
    r = seeded_client.get(STATS_URL, headers=ADMIN)
    assert r.status_code == 200, r.text
    body = r.json()

    assert [c["active_count"] for c in body["columns"]] == [5, 3, 0]
    assert [c["column_id"] for c in body["columns"]] == [
        "col_founders",
        "col_growth",
        "col_ops",
    ]
    assert body["column_active_total"] == 8
    assert body["subscribe_all_active"] == 4
    assert body["total_active"] == 12


def test_stats_excludes_cancelled_and_soft_deleted(seeded_client):
    body = seeded_client.get(STATS_URL, headers=ADMIN).json()
    # org_demo 里 1 条 cancelled（u_a06 col_growth）与 1 条软删（u_a08 col_founders）都不计入
    assert body["column_active_total"] == 8
    assert body["total_active"] == 12


def test_stats_scoped_by_org(seeded_client):
    # u_b01 属于 org_partner，不是管理员；org_partner 的 4 行不会被 org_demo 的管理员看到
    body = seeded_client.get(STATS_URL, headers=ADMIN).json()
    assert body["total_active"] == 12


def test_stats_reflects_new_subscription(seeded_client):
    r = seeded_client.post(
        "/api/mini/podcast/subscriptions",
        json={"column_id": "col_ops"},
        headers=headers("u_a08"),
    )
    assert r.status_code == 201
    body = seeded_client.get(STATS_URL, headers=ADMIN).json()
    assert [c["active_count"] for c in body["columns"]] == [5, 3, 1]
    assert body["column_active_total"] == 9


def test_stats_requires_admin(seeded_client):
    r = seeded_client.get(STATS_URL, headers=headers("u_a01"))
    assert r.status_code == 403


def test_stats_requires_login(seeded_client):
    assert seeded_client.get(STATS_URL).status_code == 401
