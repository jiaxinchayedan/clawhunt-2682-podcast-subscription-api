"""S2-IAM（身份、角色与数据范围）接口桩。

桩数据来自 fixtures/iam_users.json（11 个虚构账号），只做「用户是否存在 + 角色与数据范围」，
**不校验任何令牌签名**，生产必须替换。

对接点：把 authenticate() 换成真实 IAM 的令牌校验与数据范围解析，
保持返回的 UserContext 字段不变（user_id / org_id / site_id / roles）。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from app.config import get_settings


@dataclass(frozen=True)
class UserContext:
    user_id: str
    org_id: str
    site_id: str
    roles: list[str] = field(default_factory=list)

    def has_role(self, role: str) -> bool:
        return role in self.roles


@lru_cache(maxsize=4)
def _load_users(path: str) -> dict[str, dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    users = data["users"] if isinstance(data, dict) else data
    return {u["user_id"]: u for u in users}


def reset_iam_cache() -> None:
    _load_users.cache_clear()


def authenticate(user_id: str | None) -> UserContext | None:
    """按 user_id 查桩数据；查不到返回 None（由调用方转 401）。"""
    if not user_id:
        return None
    record = _load_users(str(get_settings().iam_fixture_path)).get(user_id)
    if record is None:
        return None
    return UserContext(
        user_id=record["user_id"],
        org_id=record["org_id"],
        site_id=record.get("site_id", ""),
        roles=list(record.get("roles", [])),
    )
