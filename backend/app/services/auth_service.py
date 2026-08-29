"""Authentication orchestration: register, login, authenticated user lookup."""

import anyio
import jwt as pyjwt
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import (
    AccountAlreadyExistsError,
    AuthNotConfiguredError,
    InvalidCredentialsError,
    UnauthorizedError,
)
from app.core.identities import normalize_email, normalize_phone
from app.core.security import JWTService, PasswordHasher, jwt_config_valid
from app.db.models.user import User, UserStatus, utc_now
from app.repositories.user_repository import UserRepository
from app.schemas.auth import TokenUser
from app.schemas.user import UserOut

_DUPLICATE_KEY_MARKERS = ("uk_users_email", "uk_users_phone")


def _is_duplicate_identity(exc: IntegrityError) -> bool:
    orig = exc.orig
    if orig is None:
        return False
    message = str(orig).lower()
    if "1062" not in message and "duplicate" not in message:
        return False
    return any(marker in message for marker in _DUPLICATE_KEY_MARKERS)


class AuthService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        hasher: PasswordHasher | None = None,
        jwt: JWTService | None = None,
    ) -> None:
        self._repo = UserRepository(session)
        self._session = session
        self._settings = settings
        self._hasher = hasher or PasswordHasher(settings)
        self._jwt = jwt or JWTService(settings)

    def _require_jwt_config(self) -> None:
        if not jwt_config_valid(self._settings):
            raise AuthNotConfiguredError()

    async def register(
        self, *, email: str | None, phone: str | None, password: str
    ) -> TokenUser:
        self._require_jwt_config()
        # 快路径：唯一性预检（最终保障是数据库唯一约束）
        if email is not None and await self._repo.get_by_email(email) is not None:
            raise AccountAlreadyExistsError()
        if phone is not None and await self._repo.get_by_phone(phone) is not None:
            raise AccountAlreadyExistsError()

        password_hash = await anyio.to_thread.run_sync(
            self._hasher.hash_password, password
        )
        user = User(
            email=email,
            phone=phone,
            password_hash=password_hash,
            role="USER",
            status="ACTIVE",
        )
        try:
            await self._repo.create(user)
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            if _is_duplicate_identity(exc):
                raise AccountAlreadyExistsError() from exc
            raise
        return self._token_for(user)

    async def login(self, account: str, password: str) -> TokenUser:
        self._require_jwt_config()
        user = await self._find_user(account)
        if user is None or user.status != UserStatus.ACTIVE.value:
            # 无效账号/禁用账号也执行虚拟校验，减少时序差异
            await anyio.to_thread.run_sync(self._hasher.verify_dummy, password)
            raise InvalidCredentialsError()

        valid = await anyio.to_thread.run_sync(
            self._hasher.verify_password, password, user.password_hash
        )
        if not valid:
            await anyio.to_thread.run_sync(self._hasher.verify_dummy, password)
            raise InvalidCredentialsError()

        needs_rehash = await anyio.to_thread.run_sync(
            self._hasher.needs_rehash, user.password_hash
        )
        if needs_rehash:
            new_hash = await anyio.to_thread.run_sync(
                self._hasher.hash_password, password
            )
            await self._repo.update_password_hash(user, new_hash)
        await self._repo.update_last_login(user, utc_now())
        await self._session.commit()
        return self._token_for(user)

    async def get_authenticated_user(self, token: str) -> User:
        self._require_jwt_config()
        try:
            claims = self._jwt.decode_token(token)
        except pyjwt.InvalidTokenError as exc:
            raise UnauthorizedError() from exc
        user_id = claims.get("sub")
        if not user_id:
            raise UnauthorizedError()
        user = await self._repo.get_by_id(user_id)
        if user is None or user.status != UserStatus.ACTIVE.value:
            raise UnauthorizedError()
        return user

    async def _find_user(self, account: str) -> User | None:
        """Find by email first, then by phone, using register-equivalent normalization."""
        stripped = (account or "").strip()
        if not stripped:
            return None
        normalized_email = normalize_email(stripped)
        if normalized_email and await self._repo.get_by_email(normalized_email) is not None:
            user = await self._repo.get_by_email(normalized_email)
            if user is not None:
                return user
        try:
            normalized_phone = normalize_phone(stripped)
        except ValueError:
            normalized_phone = None
        if normalized_phone is not None:
            user = await self._repo.get_by_phone(normalized_phone)
            if user is not None:
                return user
        return None

    def _token_for(self, user: User) -> TokenUser:
        access_token = self._jwt.create_token(user.id, user.role)
        return TokenUser(
            access_token=access_token,
            token_type="bearer",
            expires_in=self._settings.jwt_access_token_expire_seconds,
            user=UserOut.from_user(user),
        )
