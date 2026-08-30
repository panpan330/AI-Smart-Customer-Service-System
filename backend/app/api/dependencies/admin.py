"""Admin authorization dependency: current DB user must be ADMIN + ACTIVE."""

from fastapi import Depends

from app.api.dependencies.auth import get_current_user
from app.core.errors import ForbiddenError
from app.db.models.user import User


async def get_current_admin(user: User = Depends(get_current_user)) -> User:
    # get_current_user 已做每请求数据库复核（不信任 Token 中的陈旧 role）
    if user.role != "ADMIN" or user.status != "ACTIVE":
        raise ForbiddenError()
    return user
