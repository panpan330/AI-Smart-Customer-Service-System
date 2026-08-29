"""Probe tests for MySQL and Qdrant connectivity (all dependencies stubbed)."""

import asyncio

import pytest

from app.core.config import Settings
from app.db import session
from app.integrations import qdrant


def _settings(**kwargs) -> Settings:
    base = dict(
        mysql_host="127.0.0.1",
        mysql_port=3306,
        mysql_user="svc_user",
        mysql_password="p@ss:word/with#special",
        mysql_database="ai_customer_service",
        qdrant_url="http://127.0.0.1:6333",
        healthcheck_timeout_seconds=0.5,
    )
    base.update(kwargs)
    return Settings(**base)


class FakeConnection:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, *args, **kwargs):
        return None


class FakeEngine:
    def __init__(self, *, should_fail=False):
        self.should_fail = should_fail
        self.disposed = False

    def connect(self):
        if self.should_fail:
            raise RuntimeError("connection refused")
        return FakeConnection()

    async def dispose(self):
        self.disposed = True


class BrokenEngine(FakeEngine):
    def connect(self):
        raise RuntimeError("connection refused")


class FakeQdrantClient:
    def __init__(self, *, error=None, delay=0.0):
        self.error = error
        self.delay = delay
        self.closed = False

    async def get_collections(self):
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return {"collections": []}

    async def close(self):
        self.closed = True


class TestMySqlUrl:
    async def test_password_special_characters_are_escaped(self, monkeypatch):
        captured = {}

        def fake_create(url, **kwargs):
            captured["url"] = url
            return FakeEngine()

        monkeypatch.setattr(session, "create_async_engine", fake_create)
        engine = session.get_engine(_settings())
        assert hasattr(engine, "connect")
        # str(URL) 默认隐藏密码；显式渲染后才能验证特殊字符已转义
        raw = str(captured["url"])
        assert "p@ss:word/with#special" not in raw
        rendered = captured["url"].render_as_string(hide_password=False)
        assert "p@ss:word/with#special" not in rendered
        assert "%40" in rendered  # @ 已编码

    async def test_credentials_never_leak_via_repr(self, monkeypatch):
        captured = {}

        def fake_create(url, **kwargs):
            captured["url"] = url
            return FakeEngine()

        monkeypatch.setattr(session, "create_async_engine", fake_create)
        session.get_engine(_settings())
        # settings 的 repr 也不能暴露密码
        settings_repr = repr(_settings())
        assert "p@ss:word/with#special" not in settings_repr


class TestCheckMySql:
    async def test_success(self, monkeypatch):
        monkeypatch.setattr(session, "get_engine", lambda s: FakeEngine())
        await session.check_mysql(_settings())

    async def test_failure_propagates(self, monkeypatch):
        monkeypatch.setattr(session, "get_engine", lambda s: BrokenEngine())
        with pytest.raises(RuntimeError):
            await session.check_mysql(_settings())


class TestDisposeEngine:
    async def test_idempotent_when_nothing_created(self, monkeypatch):
        monkeypatch.setattr(session, "_engine", None)
        await session.dispose_engine()
        await session.dispose_engine()

    async def test_disposes_created_engine_then_idempotent(self, monkeypatch):
        engine = FakeEngine()
        monkeypatch.setattr(session, "_engine", engine)
        await session.dispose_engine()
        assert engine.disposed
        await session.dispose_engine()
        assert session._engine is None


class TestCheckQdrant:
    async def test_success(self, monkeypatch):
        monkeypatch.setattr(qdrant, "AsyncQdrantClient", lambda **kw: FakeQdrantClient())
        await qdrant.check_qdrant(_settings())

    async def test_failure_propagates(self, monkeypatch):
        monkeypatch.setattr(
            qdrant,
            "AsyncQdrantClient",
            lambda **kw: FakeQdrantClient(error=RuntimeError("boom")),
        )
        with pytest.raises(RuntimeError):
            await qdrant.check_qdrant(_settings())

    async def test_timeout_under_wait_for(self, monkeypatch):
        monkeypatch.setattr(
            qdrant,
            "AsyncQdrantClient",
            lambda **kw: FakeQdrantClient(delay=1.0),
        )
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(qdrant.check_qdrant(_settings()), timeout=0.3)

    async def test_client_prefers_rest_http(self, monkeypatch):
        captured = {}

        def fake_client(**kwargs):
            captured.update(kwargs)
            return FakeQdrantClient()

        monkeypatch.setattr(qdrant, "AsyncQdrantClient", fake_client)
        await qdrant.check_qdrant(_settings())
        assert captured["prefer_grpc"] is False
        assert captured["url"] == "http://127.0.0.1:6333"

    async def test_api_key_passed_but_secret_value_used(self, monkeypatch):
        captured = {}

        def fake_client(**kwargs):
            captured.update(kwargs)
            return FakeQdrantClient()

        monkeypatch.setattr(qdrant, "AsyncQdrantClient", fake_client)
        await qdrant.check_qdrant(_settings(qdrant_api_key="qdrant-secret-key"))
        assert captured["api_key"] == "qdrant-secret-key"


class TestCloseQdrantClient:
    async def test_idempotent_when_nothing_created(self, monkeypatch):
        monkeypatch.setattr(qdrant, "_client", None)
        await qdrant.close_qdrant_client()
        await qdrant.close_qdrant_client()

    async def test_closes_created_client_then_idempotent(self, monkeypatch):
        client = FakeQdrantClient()
        monkeypatch.setattr(qdrant, "_client", client)
        await qdrant.close_qdrant_client()
        assert client.closed
        await qdrant.close_qdrant_client()
        assert qdrant._client is None
