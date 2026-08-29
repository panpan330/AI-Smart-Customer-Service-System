"""User repository tests with a fake session (no real database)."""

from datetime import datetime

from app.db.models.user import User
from app.repositories.user_repository import UserRepository


class FakeResult:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value


class FakeSession:
    def __init__(self, *, user=None):
        self.user = user
        self.get_calls = []
        self.execute_calls = []
        self.added = []
        self.flush_count = 0
        self.executed_statements = []

    async def get(self, model, ident):
        self.get_calls.append((model, ident))
        return self.user

    async def execute(self, statement):
        self.execute_calls.append(statement)
        self.executed_statements.append(str(statement))
        return FakeResult(self.user)

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        self.flush_count += 1


def _user(email="a@b.com") -> User:
    return User(
        id="00000000-0000-0000-0000-000000000001",
        email=email,
        phone=None,
        password_hash="x" * 60,
        created_at=datetime(2026, 8, 28),
        updated_at=datetime(2026, 8, 28),
    )


class TestUserRepository:
    async def test_get_by_id_uses_session_get(self):
        user = _user()
        session = FakeSession(user=user)
        repo = UserRepository(session)
        result = await repo.get_by_id("some-id")
        assert result is user
        assert session.get_calls == [(User, "some-id")]

    async def test_get_by_email_returns_user(self):
        user = _user()
        session = FakeSession(user=user)
        repo = UserRepository(session)
        result = await repo.get_by_email("a@b.com")
        assert result is user
        sql = session.executed_statements[0]
        # 参数化查询：值走绑定参数，不拼接进 SQL
        assert "FROM users" in sql
        assert "users.email" in sql

    async def test_get_by_phone_returns_user(self):
        user = _user()
        session = FakeSession(user=user)
        repo = UserRepository(session)
        result = await repo.get_by_phone("+8613812345678")
        assert result is user

    async def test_get_by_email_missing_returns_none(self):
        session = FakeSession(user=None)
        repo = UserRepository(session)
        assert await repo.get_by_email("missing@b.com") is None

    async def test_create_adds_and_flushes(self):
        user = _user()
        session = FakeSession()
        repo = UserRepository(session)
        result = await repo.create(user)
        assert result is user
        assert session.added == [user]
        assert session.flush_count == 1

    async def test_update_last_login_sets_field_and_flushes(self):
        user = _user()
        session = FakeSession()
        repo = UserRepository(session)
        at = datetime(2026, 8, 29, 1, 2, 3)
        await repo.update_last_login(user, at)
        assert user.last_login_at == at
        assert session.flush_count == 1

    async def test_update_password_hash_flushes(self):
        user = _user()
        session = FakeSession()
        repo = UserRepository(session)
        await repo.update_password_hash(user, "$argon2id$new-hash")
        assert user.password_hash == "$argon2id$new-hash"
        assert session.flush_count == 1
