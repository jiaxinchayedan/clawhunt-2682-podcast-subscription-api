"""把 fixtures/ 灌入数据库并打印计数。

用法（在仓库根目录）：
    python scripts/seed.py                      # 读环境变量 DATABASE_URL
    DATABASE_URL=sqlite:///./podcast.db python scripts/seed.py

幂等：按业务键先清后插，重复执行结果一致。测试复用 seed_session()。
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import delete, func, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

import app.models  # noqa: F401,E402
from app.db import Base, get_engine, get_session_factory  # noqa: E402
from app.models import (  # noqa: E402
    ALL_COLUMN_KEY,
    PodcastColumn,
    PodcastSubscription,
    QuotaEvent,
    SubscribeMessageQuota,
)

FIXTURES = ROOT / "fixtures"
BASE_TIME = datetime(2026, 12, 1, 9, 0, 0, tzinfo=timezone.utc)


def load(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _audit(org_id: str, site_id: str, user_id: str, minutes: int) -> dict:
    ts = BASE_TIME + timedelta(minutes=minutes)
    return {
        "org_id": org_id,
        "site_id": site_id,
        "created_at": ts,
        "created_by": user_id,
        "updated_at": ts,
        "updated_by": user_id,
    }


def seed_columns(session: Session) -> int:
    """只灌栏目投影表（订阅接口需要它校验 column_id）。"""
    session.execute(delete(PodcastColumn))
    session.commit()
    columns = load("podcast_columns.json")["columns"]
    for i, c in enumerate(columns):
        session.add(
            PodcastColumn(
                column_id=c["column_id"],
                title=c["title"],
                sort_order=c["sort_order"],
                **_audit("org_demo", "site_hq", "system_seed", i),
            )
        )
    session.commit()
    return len(columns)


def seed_session(session: Session) -> dict[str, int]:
    subs = load("podcast_subscriptions.json")["subscriptions"]
    quota = load("subscribe_message_quota.json")

    session.execute(delete(QuotaEvent))
    session.execute(delete(SubscribeMessageQuota))
    session.execute(delete(PodcastSubscription))
    session.commit()

    seed_columns(session)
    for i, s in enumerate(subs):
        ts = BASE_TIME + timedelta(minutes=i)
        session.add(
            PodcastSubscription(
                user_id=s["user_id"],
                column_id=s["column_id"],
                column_key=s["column_id"] or ALL_COLUMN_KEY,
                status=s["status"],
                source=s["source"],
                subscribed_at=ts,
                cancelled_at=ts if s["status"] == "cancelled" else None,
                deleted_at=ts if s.get("soft_deleted") else None,
                **_audit(s["org_id"], s["site_id"], s["user_id"], i),
            )
        )
    for i, q in enumerate(quota["quota_rows"]):
        session.add(
            SubscribeMessageQuota(
                user_id=q["user_id"],
                template_id=q["template_id"],
                available_count=q["available_count"],
                needs_guide=q["needs_guide"],
                last_result=q["last_result"],
                last_result_at=BASE_TIME + timedelta(minutes=100 + i),
                last_accepted_at=BASE_TIME + timedelta(minutes=100 + i),
                **_audit(q["org_id"], "site_hq", q["user_id"], 100 + i),
            )
        )
    for i, e in enumerate(quota["quota_events"]):
        session.add(
            QuotaEvent(
                user_id=e["user_id"],
                template_id=e["template_id"],
                result=e["result"],
                available_count_before=e["available_count_before"],
                available_count_after=e["available_count_after"],
                needs_guide_after=e["needs_guide_after"],
                event_at=BASE_TIME + timedelta(minutes=100 + i),
                **_audit(e["org_id"], "site_hq", e["user_id"], 100 + i),
            )
        )
    session.commit()

    counts = {
        "columns": session.execute(select(func.count(PodcastColumn.id))).scalar_one(),
        "subscriptions": session.execute(
            select(func.count(PodcastSubscription.id))
        ).scalar_one(),
        "quota_rows": session.execute(
            select(func.count(SubscribeMessageQuota.id))
        ).scalar_one(),
        "quota_events": session.execute(select(func.count(QuotaEvent.id))).scalar_one(),
    }
    return counts


def main() -> int:
    engine = get_engine()
    Base.metadata.create_all(engine)
    session = get_session_factory()()
    counts = seed_session(session)
    session.close()
    print(
        "columns={columns} subscriptions={subscriptions} "
        "quota_rows={quota_rows} quota_events={quota_events}".format(**counts)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
