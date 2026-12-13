"""统一时间源。测试用 monkeypatch 冻结时间，不引入 freezegun。"""
from __future__ import annotations

from datetime import datetime, timezone


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
