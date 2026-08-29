"""Authentication dependencies: Bearer token -> current user (checked against DB)."""

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AuthNotConfiguredError, UnauthorizedError
from app.core.security import jwt_config_valid
from app.db.models.user import User
from app.db.session import get_session
from app.services.auth_service import AuthService

_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> User:
    # JWT 未配置时认证端点统一返回 503（应用本身仍可启动）
    if not jwt_config_valid(settings):
        raise AuthNotConfiguredError()
    if credentials is None or not credentials.credentials:
        raise UnauthorizedError()
    service = AuthService(session, settings)
    return await service.get_authenticated_user(credentials.credentials)
