from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ["WX_SUBSCRIBE_TEMPLATE_IDS"] = "tpl_podcast_update,tpl_podcast_live"
os.environ["IAM_ADMIN_ROLE"] = "platform_admin"
os.environ["DATABASE_URL"] = "sqlite://"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import app.models  # noqa: F401,E402
from app.config import reset_settings_cache  # noqa: E402
from app.db import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.iam_stub import reset_iam_cache  # noqa: E402
from scripts.seed import seed_columns, seed_session  # noqa: E402

reset_settings_cache()
reset_iam_cache()

TPL_UPDATE = "tpl_podcast_update"
TPL_LIVE = "tpl_podcast_live"


def headers(user_id: str) -> dict[str, str]:
    """身份由 iam_stub 按 fixtures/iam_users.json 解析，这里只传 user_id。"""
    return {"X-User-Id": user_id}


ADMIN = headers("admin_a01")


@pytest.fixture()
def session_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    bootstrap = factory()
    seed_columns(bootstrap)  # 栏目投影表：订阅接口要靠它校验 column_id
    bootstrap.close()
    yield factory
    engine.dispose()


@pytest.fixture()
def db(session_factory):
    s = session_factory()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture()
def client(session_factory):
    def _override():
        s = session_factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def seeded_db(db):
    seed_session(db)
    return db


@pytest.fixture()
def seeded_client(client, db):
    seed_session(db)
    return client
