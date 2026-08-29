"""API tests for /health/live and /health/ready using stubbed dependency checks."""

import asyncio
import logging

from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import create_app

REAL_READY_BODY = {
    "status": "ready",
    "dependencies": {
        "mysql": "up",
        "qdrant": "up",
        "llm_config": "configured",
        "embedding_config": "configured",
    },
}


def _ok_settings() -> Settings:
    return Settings(
        app_version="0.3.0",
        healthcheck_timeout_seconds=0.5,
        qwen_api_key="sk-qwen-abc",
        qwen_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        qwen_primary_model="qwen-max",
        qwen_aux_model="qwen-turbo",
        openai_api_key="sk-openai-abc",
        openai_base_url="https://api.openai.com/v1",
        embedding_model="text-embedding-3-small",
        embedding_dimensions=1536,
    )


async def _ok(*args, **kwargs):
    return None


async def _fail(*args, **kwargs):
    raise RuntimeError("simulated dependency failure")


def _install_checks(monkeypatch, *, mysql=None, qdrant=None, llm=None, embedding=None):
    monkeypatch.setattr(
        "app.api.routers.health.check_mysql", mysql if mysql is not None else _ok
    )
    monkeypatch.setattr(
        "app.api.routers.health.check_qdrant", qdrant if qdrant is not None else _ok
    )
    monkeypatch.setattr(
        "app.api.routers.health.check_llm_config", llm if llm is not None else _ok
    )
    monkeypatch.setattr(
        "app.api.routers.health.check_embedding_config",
        embedding if embedding is not None else _ok,
    )


def _client(monkeypatch, settings: Settings | None = None):
    # 每次替换依赖后创建独立应用实例，使用明确的 FastAPI dependency override
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings or _ok_settings()
    return TestClient(app)


def test_live_returns_exact_contract(monkeypatch):
    with _client(monkeypatch) as client:
        res = client.get("/health/live")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "service": "backend", "version": "0.3.0"}


def test_ready_all_dependencies_up(monkeypatch):
    _install_checks(monkeypatch)
    with _client(monkeypatch) as client:
        res = client.get("/health/ready")
    assert res.status_code == 200
    assert res.json() == REAL_READY_BODY


def test_ready_mysql_down_still_reports_qdrant(monkeypatch):
    _install_checks(monkeypatch, mysql=_fail)
    with _client(monkeypatch) as client:
        res = client.get("/health/ready")
    assert res.status_code == 503
    body = res.json()
    assert body["status"] == "not_ready"
    assert body["dependencies"]["mysql"] == "down"
    assert body["dependencies"]["qdrant"] == "up"
    assert body["dependencies"]["llm_config"] == "configured"
    assert body["dependencies"]["embedding_config"] == "configured"


def test_ready_qdrant_down_returns_503(monkeypatch):
    _install_checks(monkeypatch, qdrant=_fail)
    with _client(monkeypatch) as client:
        res = client.get("/health/ready")
    assert res.status_code == 503
    assert res.json()["dependencies"]["qdrant"] == "down"
    assert res.json()["dependencies"]["mysql"] == "up"


def test_ready_qdrant_timeout_marks_only_qdrant_down(monkeypatch):
    async def _slow(*args, **kwargs):
        await asyncio.sleep(5)

    _install_checks(monkeypatch, qdrant=_slow)
    with _client(monkeypatch) as client:
        res = client.get("/health/ready")
    assert res.status_code == 503
    body = res.json()["dependencies"]
    assert body["qdrant"] == "down"
    # 单项超时不能影响其他检查的独立结果
    assert body["mysql"] == "up"
    assert body["llm_config"] == "configured"
    assert body["embedding_config"] == "configured"


def test_ready_llm_placeholder_returns_503(monkeypatch):
    async def _llm_fail(*args, **kwargs):
        raise ValueError("LLM configuration is missing or still a placeholder")

    _install_checks(monkeypatch, llm=_llm_fail)
    with _client(monkeypatch) as client:
        res = client.get("/health/ready")
    assert res.status_code == 503
    body = res.json()["dependencies"]
    assert body["llm_config"] == "not_configured"
    assert body["embedding_config"] == "configured"


def test_ready_embedding_not_configured_returns_503(monkeypatch):
    async def _embedding_fail(*args, **kwargs):
        raise ValueError("Embedding configuration is missing or still a placeholder")

    _install_checks(monkeypatch, embedding=_embedding_fail)
    with _client(monkeypatch) as client:
        res = client.get("/health/ready")
    assert res.status_code == 503
    body = res.json()["dependencies"]
    assert body["embedding_config"] == "not_configured"
    assert body["llm_config"] == "configured"


def test_ready_failure_keeps_all_four_dependency_fields(monkeypatch):
    _install_checks(monkeypatch, mysql=_fail, qdrant=_fail)
    with _client(monkeypatch) as client:
        res = client.get("/health/ready")
    assert res.status_code == 503
    assert set(res.json()["dependencies"]) == {
        "mysql",
        "qdrant",
        "llm_config",
        "embedding_config",
    }


def test_ready_never_leaks_internals(monkeypatch, caplog):
    class SensitiveFailure(RuntimeError):
        pass

    async def _leaky(*args, **kwargs):
        raise SensitiveFailure(
            "mysql+pymysql://alice:hunter2@db.internal.example:3306/app "
            "Traceback (most recent call last): File x.py line 1"
        )

    _install_checks(monkeypatch, mysql=_leaky, qdrant=_leaky)
    with caplog.at_level(logging.WARNING, logger="app.api.routers.health"):
        with _client(monkeypatch) as client:
            res = client.get("/health/ready")
    assert res.status_code == 503
    raw = res.text
    for secret in ("hunter2", "db.internal.example", "Traceback", "pymysql://"):
        assert secret not in raw
    # 结构化 warning 只记录依赖名、异常类型和结果状态
    assert "mysql" in caplog.text
    assert "SensitiveFailure" in caplog.text
    assert "hunter2" not in caplog.text
    assert "Traceback" not in caplog.text


def test_live_still_serves_when_dependencies_down(monkeypatch):
    _install_checks(monkeypatch, mysql=_fail, qdrant=_fail)
    with _client(monkeypatch) as client:
        res = client.get("/health/ready")
        assert res.status_code == 503
        res = client.get("/health/live")
        assert res.status_code == 200
