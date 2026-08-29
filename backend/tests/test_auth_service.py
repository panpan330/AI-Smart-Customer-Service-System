"""AuthService unit tests with fake session/hasher (no real database)."""

import uuid
from datetime import datetime

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.core.errors import (
    AccountAlreadyExistsError,
    AuthNotConfiguredError,
    InvalidCredentialsError,
    UnauthorizedError,
)
from app.db.models.user import User, UserStatus, utc_now
from app.services.auth_service import AuthService


class FakeHasher:
    def __init__(self):
        self.verify_dummy_calls = 0

    def hash_password(self, password: str) -> str:
        return f"hash({password})"

    def verify_password(self, password: str, password_hash: str) -> bool:
        return password_hash == f"hash({password})"

    def needs_rehash(self, password_hash: str) -> bool:
        return False

    def dummy_hash(self) -> str:
        return "dummy-hash"

    def verify_dummy(self, password: str) -> None:
        self.verify_dummy_calls += 1


class FakeResult:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value


class FakeSession:
    def __init__(self):
        self.users: dict[str, User] = {}
        self.flush_error: BaseException | None = None
        self.committed = 0
        self.rolled_back = 0
        self.added: list[User] = []

    def _by_email(self, email):
        return next((u for u in self.users.values() if u.email == email), None)

    def _by_phone(self, phone):
        return next((u for u in self.users.values() if u.phone == phone), None)

    async def get(self, model, ident):
        if model is User:
            return self.users.get(ident)
        return None

    async def execute(self, statement):
        compiled = statement.compile()
        params = compiled.params
        values = list(params.values())
        value = values[0] if values else None
        names = list(params.keys())
        if any("email" in name for name in names):
            return FakeResult(self._by_email(value))
        if any("phone" in name for name in names):
            return FakeResult(self._by_phone(value))
        return FakeResult(None)

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        if self.flush_error is not None:
            raise self.flush_error
        # 模拟 SQLAlchemy Python 侧 default（id/created_at/updated_at）
        for user in self.added:
            if user.id is None:
                user.id = str(uuid.uuid4())
            now = utc_now()
            if user.created_at is None:
                user.created_at = now
            if user.updated_at is None:
                user.updated_at = now
            self.users[user.id] = user
        self.added.clear()

    async def commit(self):
        self.committed += 1

    async def rollback(self):
        self.rolled_back += 1


def _settings(**kwargs) -> Settings:
    base = dict(
        jwt_secret_key="s" * 40,
        argon2_time_cost=2,
        argon2_memory_cost_kib=1024,
        argon2_parallelism=2,
        jwt_access_token_expire_seconds=86400,
    )
    base.update(kwargs)
    return Settings(**base)


def _user(email="alice@example.com", phone=None, status="ACTIVE") -> User:
    return User(
        id="11111111-1111-1111-1111-111111111111",
        email=email,
        phone=phone,
        password_hash="hash(ExamplePass123!)",
        role="USER",
        status=status,
        created_at=datetime(2026, 8, 28),
        updated_at=datetime(2026, 8, 28),
    )


def _make_service(session, settings=None, hasher=None):
    return AuthService(
        session,
        settings or _settings(),
        hasher=hasher or FakeHasher(),
    )


class TestRegister:
    async def test_email_registration_creates_user_and_token(self):
        session = FakeSession()
        hasher = FakeHasher()
        service = _make_service(session, hasher=hasher)
        result = await service.register(
            email="alice@example.com", phone=None, password="ExamplePass123!"
        )
        assert session.committed == 1
        assert len(session.users) == 1
        user = next(iter(session.users.values()))
        assert user.email == "alice@example.com"
        assert user.password_hash == "hash(ExamplePass123!)"
        assert result.user.email == "alice@example.com"
        assert result.access_token
        assert result.expires_in == 86400

    async def test_duplicate_email_raises_409(self):
        session = FakeSession()
        existing = _user()
        session.users[existing.id] = existing
        # 预置已存在用户：先查命中直接 409
        service = _make_service(session)
        with pytest.raises(AccountAlreadyExistsError):
            await service.register(
                email="alice@example.com", phone=None, password="x" * 10
            )

    async def test_unique_constraint_conflict_maps_to_409(self):
        session = FakeSession()
        # 查询返回 None（并发窗口），flush 时唯一约束冲突
        session.flush_error = IntegrityError(
            "INSERT INTO users",
            {},
            Exception(
                "(1062, \"Duplicate entry 'alice@example.com' for key "
                "'users.uk_users_email'\")"
            ),
        )
        service = _make_service(session)
        with pytest.raises(AccountAlreadyExistsError):
            await service.register(
                email="alice@example.com", phone=None, password="ExamplePass123!"
            )
        assert session.rolled_back >= 1

    async def test_other_integrity_error_propagates(self):
        session = FakeSession()
        session.flush_error = IntegrityError(
            "INSERT INTO users",
            {},
            Exception("(1452, 'Cannot add or update a child row')"),
        )
        service = _make_service(session)
        with pytest.raises(IntegrityError):
            await service.register(
                email="alice@example.com", phone=None, password="ExamplePass123!"
            )

    async def test_auth_not_configured_when_jwt_invalid(self):
        session = FakeSession()
        service = _make_service(session, settings=_settings(jwt_secret_key="short"))
        with pytest.raises(AuthNotConfiguredError):
            await service.register(
                email="a@b.com", phone=None, password="ExamplePass123!"
            )


class TestLogin:
    async def test_login_email_success_updates_last_login(self):
        session = FakeSession()
        user = _user()
        session.users[user.id] = user
        service = _make_service(session)
        result = await service.login("alice@example.com", "ExamplePass123!")
        assert result.user.email == "alice@example.com"
        assert user.last_login_at is not None
        assert session.committed >= 1

    async def test_login_phone_success(self):
        session = FakeSession()
        user = _user(email=None, phone="+8613812345678")
        session.users[user.id] = user
        service = _make_service(session)
        result = await service.login("13812345678", "ExamplePass123!")
        assert result.user.phone == "+8613812345678"

    async def test_login_wrong_password_401_and_dummy_verified(self):
        session = FakeSession()
        user = _user()
        session.users[user.id] = user
        hasher = FakeHasher()
        service = _make_service(session, hasher=hasher)
        with pytest.raises(InvalidCredentialsError):
            await service.login("alice@example.com", "WrongPass123!")
        assert hasher.verify_dummy_calls == 1

    async def test_login_unknown_account_401_and_dummy_verified(self):
        session = FakeSession()
        hasher = FakeHasher()
        service = _make_service(session, hasher=hasher)
        with pytest.raises(InvalidCredentialsError):
            await service.login("missing@example.com", "ExamplePass123!")
        assert hasher.verify_dummy_calls == 1

    async def test_login_disabled_account_401(self):
        session = FakeSession()
        user = _user(status=UserStatus.DISABLED.value)
        session.users[user.id] = user
        service = _make_service(session)
        with pytest.raises(InvalidCredentialsError):
            await service.login("alice@example.com", "ExamplePass123!")

    async def test_login_invalid_account_format_401(self):
        session = FakeSession()
        service = _make_service(session)
        with pytest.raises(InvalidCredentialsError):
            await service.login("not-an-account!!", "ExamplePass123!")


class TestAuthenticatedUser:
    async def test_me_returns_active_user_from_db(self):
        session = FakeSession()
        user = _user()
        session.users[user.id] = user
        service = _make_service(session)
        token = service._jwt.create_token(user.id, user.role)
        result = await service.get_authenticated_user(token)
        assert result.id == user.id

    async def test_me_rejects_user_deleted_from_db(self):
        session = FakeSession()  # 空库：token 有效但用户不存在
        service = _make_service(session)
        token = service._jwt.create_token(
            "99999999-9999-9999-9999-999999999999", "USER"
        )
        with pytest.raises(UnauthorizedError):
            await service.get_authenticated_user(token)

    async def test_me_rejects_disabled_user(self):
        session = FakeSession()
        user = _user(status=UserStatus.DISABLED.value)
        session.users[user.id] = user
        service = _make_service(session)
        token = service._jwt.create_token(user.id, user.role)
        with pytest.raises(UnauthorizedError):
            await service.get_authenticated_user(token)

    async def test_me_rejects_garbage_token(self):
        session = FakeSession()
        service = _make_service(session)
        with pytest.raises(UnauthorizedError):
            await service.get_authenticated_user("not-a-jwt")

    async def test_me_auth_not_configured(self):
        session = FakeSession()
        service = _make_service(session, settings=_settings(jwt_secret_key=""))
        with pytest.raises(AuthNotConfiguredError):
            await service.get_authenticated_user("anything")
