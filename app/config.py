"""配置：全部从环境变量读取，不含任何硬编码密钥。"""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    database_url: str
    wx_subscribe_template_ids: tuple[str, ...]
    admin_role: str
    iam_fixture_path: Path


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    raw = os.environ.get("WX_SUBSCRIBE_TEMPLATE_IDS", "")
    template_ids = tuple(x.strip() for x in raw.split(",") if x.strip())
    fixture = os.environ.get("IAM_FIXTURE_PATH", str(REPO_ROOT / "fixtures" / "iam_users.json"))
    return Settings(
        database_url=os.environ.get("DATABASE_URL", "sqlite:///./podcast.db"),
        wx_subscribe_template_ids=template_ids,
        admin_role=os.environ.get("IAM_ADMIN_ROLE", "platform_admin"),
        iam_fixture_path=Path(fixture),
    )


def reset_settings_cache() -> None:
    """测试用：环境变量变更后清缓存。"""
    get_settings.cache_clear()
