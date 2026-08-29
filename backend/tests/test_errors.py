"""Request ID middleware and unified error envelope tests."""

import logging
import re
import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError

from app.core.errors import (
    AccountAlreadyExistsError,
    AppError,
    AuthNotConfiguredError,
    InvalidCredentialsError,
    UnauthorizedError,
    register_exception_handlers,
)
from app.core.request_id import RequestIDMiddleware

UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


class _Body(BaseModel):
    email: str = Field(min_length=5)
    password: str


def _build_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestIDMiddleware)
    register_exception_handlers(app)

    @app.get("/ok")
    async def ok():
        return {"status": "ok"}

    @app.post("/validate")
    async def validate(body: _Body):
        return {"received": True}

    @app.get("/app-error")
    async def app_error():
        raise InvalidCredentialsError()

    @app.get("/conflict")
    async def conflict():
        raise AccountAlreadyExistsError()

    @app.get("/unauthorized")
    async def unauthorized():
        raise UnauthorizedError()

    @app.get("/not-configured")
    async def not_configured():
        raise AuthNotConfiguredError()

    @app.get("/crash")
    async def crash():
        raise RuntimeError("secret-internal-detail: hunter2")

    @app.get("/db-error")
    async def db_error():
        # 未被业务层处理的数据库异常（如连接失败/未知约束冲突）
        raise SQLAlchemyError("SELECT secret_sql FROM users", {}, Exception("connection refused"))

    return app


def _client() -> TestClient:
    return TestClient(_build_app(), raise_server_exceptions=False)


class TestRequestIDMiddleware:
    def test_every_response_has_request_id_header(self):
        with _client() as client:
            res = client.get("/ok")
        assert UUID_RE.match(res.headers["X-Request-ID"])

    def test_valid_client_request_id_is_kept(self):
        rid = str(uuid.uuid4())
        with _client() as client:
            res = client.get("/ok", headers={"X-Request-ID": rid})
        assert res.headers["X-Request-ID"] == rid

    def test_invalid_client_request_id_is_regenerated(self):
        with _client() as client:
            res = client.get("/ok", headers={"X-Request-ID": "not-a-uuid"})
        assert UUID_RE.match(res.headers["X-Request-ID"])

    def test_error_response_has_same_request_id(self):
        rid = str(uuid.uuid4())
        with _client() as client:
            res = client.get("/app-error", headers={"X-Request-ID": rid})
        assert res.headers["X-Request-ID"] == rid
        assert res.json()["request_id"] == rid


class TestUnifiedErrors:
    def test_app_error_envelope(self):
        with _client() as client:
            res = client.get("/app-error")
        assert res.status_code == 401
        body = res.json()
        assert body["error"]["code"] == "INVALID_CREDENTIALS"
        assert body["error"]["message"] == "账号或密码错误"
        assert body["error"]["details"] == {}
        assert body["error"]["retryable"] is False
        assert UUID_RE.match(body["request_id"])

    def test_account_conflict_envelope(self):
        with _client() as client:
            res = client.get("/conflict")
        assert res.status_code == 409
        assert res.json()["error"]["code"] == "ACCOUNT_ALREADY_EXISTS"

    def test_unauthorized_envelope(self):
        with _client() as client:
            res = client.get("/unauthorized")
        assert res.status_code == 401
        assert res.json()["error"]["code"] == "UNAUTHORIZED"

    def test_auth_not_configured_envelope(self):
        with _client() as client:
            res = client.get("/not-configured")
        assert res.status_code == 503
        assert res.json()["error"]["code"] == "AUTH_NOT_CONFIGURED"

    def test_validation_error_422_never_leaks_input_or_password(self):
        with _client() as client:
            res = client.post(
                "/validate",
                json={"email": "x", "password": "SuperSecret123!"},
            )
        assert res.status_code == 422
        body = res.json()
        assert body["error"]["code"] == "VALIDATION_ERROR"
        fields = body["error"]["details"]["fields"]
        assert fields and all("field" in f and "reason" in f for f in fields)
        assert any(f["field"] == "body.email" for f in fields)
        # 禁止泄漏 input 原值、密码、请求 body
        raw = res.text
        assert "SuperSecret123!" not in raw
        assert '"input"' not in raw
        assert '"password"' not in raw

    def test_unexpected_error_500_does_not_leak_internal_detail(self, caplog):
        with caplog.at_level(logging.ERROR, logger="app.core.errors"):
            with _client() as client:
                res = client.get("/crash")
        assert res.status_code == 500
        assert res.json()["error"]["code"] == "INTERNAL_ERROR"
        raw = res.text
        assert "hunter2" not in raw
        assert "Traceback" not in raw
        # 日志不记录异常消息/堆栈，只记录类型
        assert "hunter2" not in caplog.text
        assert "Traceback" not in caplog.text
        assert "RuntimeError" in caplog.text

    def test_database_error_503_dependency_unavailable_no_sql_leak(self, caplog):
        with caplog.at_level(logging.ERROR, logger="app.core.errors"):
            with _client() as client:
                res = client.get("/db-error")
        assert res.status_code == 503
        body = res.json()
        assert body["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
        assert body["error"]["retryable"] is True
        raw = res.text
        # 不得泄漏原始 SQL、连接信息或底层异常消息
        assert "secret_sql" not in raw
        assert "connection refused" not in raw
        assert "SELECT" not in raw
        assert "SQLAlchemyError" not in raw
        # 日志只记录异常类型（允许类型名），不记录原始消息/堆栈
        assert "SQLAlchemyError" in caplog.text
        assert "secret_sql" not in caplog.text
        assert "connection refused" not in caplog.text


class TestErrorTypes:
    def test_app_error_defaults(self):
        err = AppError("CUSTOM", "自定义错误", status_code=400)
        assert err.code == "CUSTOM"
        assert err.status_code == 400
        assert err.retryable is False
        assert err.details == {}

    def test_all_known_errors_are_app_errors(self):
        for exc in (
            InvalidCredentialsError(),
            AccountAlreadyExistsError(),
            UnauthorizedError(),
            AuthNotConfiguredError(),
        ):
            assert isinstance(exc, AppError)
