"""Auth API tests via TestClient with overridden session/settings (no real DB)."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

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
        self.flush_error = None
        self.committed = 0
        self.rolled_back = 0
        self.added = []

    def _by_email(self, email):
        return next((u for u in self.users.values() if u.email == email), None)

    def _by_phone(self, phone):
        return next((u for u in self.users.values() if u.phone == phone), None)

    async def get(self, model, ident):
        if model.__name__ == "User":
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


class SessionProvider:
    def __init__(self):
        self.session = FakeSession()

    async def __call__(self):
        yield self.session


def _settings(**kwargs) -> Settings:
    base = dict(
        app_version="0.2.0",
        jwt_secret_key="s" * 40,
        argon2_time_cost=2,
        argon2_memory_cost_kib=1024,
        argon2_parallelism=2,
        jwt_access_token_expire_seconds=86400,
    )
    base.update(kwargs)
    return Settings(**base)


def _client(provider: SessionProvider | None = None, settings: Settings | None = None):
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings or _settings()
    app.dependency_overrides[get_session] = provider or SessionProvider()
    return TestClient(app, raise_server_exceptions=False)


def _register(client, email=None, phone=None, password="ExamplePass123!"):
    payload = {"password": password}
    if email is not None:
        payload["email"] = email
    if phone is not None:
        payload["phone"] = phone
    return client.post("/api/v1/auth/register", json=payload)


class TestRegisterEndpoint:
    def test_email_register_201_with_token_and_user(self):
        provider = SessionProvider()
        with _client(provider) as client:
            res = _register(client, email="  Alice@Example.COM  ")
        assert res.status_code == 201
        body = res.json()
        assert body["data"]["token_type"] == "bearer"
        assert body["data"]["expires_in"] == 86400
        assert body["data"]["user"]["email"] == "alice@example.com"
        assert body["data"]["user"]["role"] == "user"
        assert body["data"]["user"]["status"] == "active"
        assert body["request_id"]
        assert res.headers["X-Request-ID"] == body["request_id"]
        assert res.headers["Cache-Control"] == "no-store"
        assert res.headers["Pragma"] == "no-cache"

    def test_phone_register_201(self):
        provider = SessionProvider()
        with _client(provider) as client:
            res = _register(client, phone="13812345678")
        assert res.status_code == 201
        assert res.json()["data"]["user"]["phone"] == "+8613812345678"

    def test_both_identities_422(self):
        with _client() as client:
            res = _register(client, email="a@b.com", phone="13812345678")
        assert res.status_code == 422
        assert res.json()["error"]["code"] == "VALIDATION_ERROR"

    def test_neither_identity_422(self):
        with _client() as client:
            res = _register(client, email=None, phone=None)
        assert res.status_code == 422

    def test_duplicate_email_409(self):
        provider = SessionProvider()
        with _client(provider) as client:
            first = _register(client, email="alice@example.com")
            assert first.status_code == 201
            second = _register(client, email="alice@example.com")
        assert second.status_code == 409
        assert second.json()["error"]["code"] == "ACCOUNT_ALREADY_EXISTS"

    def test_concurrent_unique_constraint_conflict_409(self):
        provider = SessionProvider()
        # 模拟并发窗口：查询未见，flush 时唯一约束冲突
        provider.session.flush_error = IntegrityError(
            "INSERT INTO users",
            {},
            Exception(
                "(1062, \"Duplicate entry 'alice@example.com' for key "
                "'users.uk_users_email'\")"
            ),
        )
        with _client(provider) as client:
            res = _register(client, email="alice@example.com")
        assert res.status_code == 409
        assert res.json()["error"]["code"] == "ACCOUNT_ALREADY_EXISTS"

    def test_jwt_not_configured_503_and_health_still_ok(self):
        provider = SessionProvider()
        with _client(provider, settings=_settings(jwt_secret_key="")) as client:
            res = _register(client, email="alice@example.com")
            live = client.get("/health/live")
        assert res.status_code == 503
        assert res.json()["error"]["code"] == "AUTH_NOT_CONFIGURED"
        assert live.status_code == 200


class TestLoginEndpoint:
    def test_login_success_200(self):
        provider = SessionProvider()
        with _client(provider) as client:
            _register(client, email="alice@example.com")
            res = client.post(
                "/api/v1/auth/login",
                json={"account": "alice@example.com", "password": "ExamplePass123!"},
            )
        assert res.status_code == 200
        assert res.json()["data"]["user"]["email"] == "alice@example.com"

    def test_login_wrong_password_401(self):
        provider = SessionProvider()
        with _client(provider) as client:
            _register(client, email="alice@example.com")
            res = client.post(
                "/api/v1/auth/login",
                json={"account": "alice@example.com", "password": "WrongPass123!"},
            )
        assert res.status_code == 401
        body = res.json()["error"]
        assert body["code"] == "INVALID_CREDENTIALS"
        assert body["retryable"] is False

    def test_login_unknown_account_401(self):
        with _client() as client:
            res = client.post(
                "/api/v1/auth/login",
                json={"account": "nobody@example.com", "password": "ExamplePass123!"},
            )
        assert res.status_code == 401

    def test_login_invalid_format_401(self):
        with _client() as client:
            res = client.post(
                "/api/v1/auth/login",
                json={"account": "!!not-valid!!", "password": "ExamplePass123!"},
            )
        assert res.status_code == 401

    def test_login_token_response_no_store_headers(self):
        provider = SessionProvider()
        with _client(provider) as client:
            _register(client, email="alice@example.com")
            res = client.post(
                "/api/v1/auth/login",
                json={"account": "alice@example.com", "password": "ExamplePass123!"},
            )
        assert res.headers["Cache-Control"] == "no-store"
        assert res.headers["Pragma"] == "no-cache"


class TestMeEndpoint:
    def _login_token(self, client) -> str:
        _register(client, email="alice@example.com")
        res = client.post(
            "/api/v1/auth/login",
            json={"account": "alice@example.com", "password": "ExamplePass123!"},
        )
        return res.json()["data"]["access_token"]

    def test_me_with_token_200(self):
        provider = SessionProvider()
        with _client(provider) as client:
            token = self._login_token(client)
            res = client.get(
                "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
            )
        assert res.status_code == 200
        data = res.json()["data"]
        assert data["email"] == "alice@example.com"
        assert data["role"] == "user"

    def test_me_without_token_401_with_www_authenticate(self):
        with _client() as client:
            res = client.get("/api/v1/auth/me")
        assert res.status_code == 401
        assert res.headers.get("WWW-Authenticate") == "Bearer"
        assert res.json()["error"]["code"] == "UNAUTHORIZED"

    def test_me_with_garbage_token_401(self):
        with _client() as client:
            res = client.get(
                "/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"}
            )
        assert res.status_code == 401

    def test_me_with_wrong_secret_token_401(self):
        # 用错误 secret 签发的 token
        import time
        import uuid

        import jwt as pyjwt


        bad = pyjwt.encode(
            {
                "sub": str(uuid.uuid4()),
                "jti": str(uuid.uuid4()),
                "iat": int(time.time()),
                "nbf": int(time.time()),
                "exp": int(time.time()) + 3600,
                "iss": "ai-customer-service",
                "aud": "ai-customer-service-web",
            },
            "z" * 40,
            algorithm="HS256",
        )
        with _client() as client:
            res = client.get(
                "/api/v1/auth/me", headers={"Authorization": f"Bearer {bad}"}
            )
        assert res.status_code == 401

    def test_me_jwt_not_configured_503(self):
        with _client(settings=_settings(jwt_secret_key="")) as client:
            res = client.get("/api/v1/auth/me")
        assert res.status_code == 503
        assert res.json()["error"]["code"] == "AUTH_NOT_CONFIGURED"
