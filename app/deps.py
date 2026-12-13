"""FastAPI 依赖：数据库会话 + 身份（走 iam_stub 桩）。"""
from __future__ import annotations

from fastapi import Depends, Header, HTTPException, status

from app.config import get_settings
from app.services.iam_stub import UserContext, authenticate


def get_current_user(
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
) -> UserContext:
    user = authenticate(x_user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录")
    return user


def require_admin(user: UserContext = Depends(get_current_user)) -> UserContext:
    if not user.has_role(get_settings().admin_role):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="需要管理端权限")
    return user
