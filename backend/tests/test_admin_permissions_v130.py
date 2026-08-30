"""v1.3 admin console permission matrix (HTTP level).

An ACTIVE ordinary USER must receive 403 FORBIDDEN on every admin console
endpoint, and the check happens BEFORE any resource/data query so a non-admin
cannot probe admin data through differential status codes. The admin 200 happy
path is covered by the minimal real MySQL integration run.
"""

import uuid

from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.db.models.user import utc_now
from app.db.session import get_session
from app.main import create_app


class FakeResult:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value


class FakeSession:
    def __init__(self):
        self.users = {}
        self.added = []

    async def get(self, model, ident):
        if model.__name__ == "User":
            return self.users.get(ident)
        return None

    async def execute(self, statement):
        compiled = statement.compile()
        params = compiled.params
        names = list(params.keys())
        values = list(params.values())
        value = values[0] if values else None
        if any("email" in name for name in names):
            return FakeResult(next((u for u in self.users.values() if u.email == value), None))
        if any("phone" in name for name in names):
            return FakeResult(next((u for u in self.users.values() if u.phone == value), None))
        if "id" in names:
            return FakeResult(self.users.get(value))
        return FakeResult(None)

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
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
        pass

    async def rollback(self):
        pass


class SessionProvider:
    def __init__(self):
        self.session = FakeSession()

    async def __call__(self):
        yield self.session


def _settings() -> Settings:
    return Settings(
        app_version="1.3.0",
        jwt_secret_key="s" * 40,
        argon2_time_cost=2,
        argon2_memory_cost_kib=1024,
        argon2_parallelism=2,
        jwt_access_token_expire_seconds=86400,
    )


def _client(provider: SessionProvider | None = None):
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: _settings()
    app.dependency_overrides[get_session] = provider or SessionProvider()
    return TestClient(app, raise_server_exceptions=False)


MISSING_SESSION = "00000000-0000-0000-0000-000000000099"


class TestAdminPermissionMatrix:
    def _user_token(self, client) -> str:
        res = client.post(
            "/api/v1/auth/register",
            json={"email": "plain@example.com", "password": "ExamplePass123!"},
        )
        assert res.status_code == 201
        return res.json()["data"]["access_token"]

    def test_all_admin_endpoints_forbidden_for_user(self):
        provider = SessionProvider()
        with _client(provider) as client:
            token = self._user_token(client)
            headers = {"Authorization": f"Bearer {token}"}
            cases = [
                ("GET", "/api/v1/admin/sessions?page=1&page_size=20", None),
                ("GET", "/api/v1/admin/feedback?page=1&page_size=20", None),
                ("GET", "/api/v1/admin/metrics/overview", None),
                ("GET", "/api/v1/admin/metrics/questions/daily", None),
                ("GET", f"/api/v1/admin/sessions/{MISSING_SESSION}", None),
                ("GET", f"/api/v1/admin/sessions/{MISSING_SESSION}/messages", None),
            ]
            for method, path, body in cases:
                res = client.request(method, path, headers=headers, json=body)
                assert res.status_code == 403, f"{method} {path} -> {res.status_code}"
                assert res.json()["error"]["code"] == "FORBIDDEN", f"{method} {path}"
                assert res.json()["error"]["retryable"] is False, f"{method} {path}"

    def test_missing_session_still_403_not_404(self):
        """权限先于资源查询：普通 USER 访问不存在的会话 UUID 得 403 而非 404。"""
        provider = SessionProvider()
        with _client(provider) as client:
            token = self._user_token(client)
            headers = {"Authorization": f"Bearer {token}"}
            res = client.get(
                f"/api/v1/admin/sessions/{MISSING_SESSION}",
                headers=headers,
            )
            assert res.status_code == 403
            assert res.json()["error"]["code"] == "FORBIDDEN"
