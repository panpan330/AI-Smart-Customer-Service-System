"""Health response schema contract tests (D0 frozen contract)."""

from app.schemas.health import Dependencies, LiveResponse, ReadyResponse


def test_live_response_exact_contract():
    body = LiveResponse(status="ok", service="backend", version="0.1.0")
    assert body.model_dump() == {
        "status": "ok",
        "service": "backend",
        "version": "0.1.0",
    }


def test_dependencies_has_all_four_fields():
    deps = Dependencies(
        mysql="up",
        qdrant="up",
        llm_config="configured",
        embedding_config="configured",
    )
    assert deps.model_dump() == {
        "mysql": "up",
        "qdrant": "up",
        "llm_config": "configured",
        "embedding_config": "configured",
    }


def test_ready_response_ready_contract():
    deps = Dependencies(
        mysql="up",
        qdrant="up",
        llm_config="configured",
        embedding_config="configured",
    )
    body = ReadyResponse(status="ready", dependencies=deps)
    assert body.model_dump() == {
        "status": "ready",
        "dependencies": {
            "mysql": "up",
            "qdrant": "up",
            "llm_config": "configured",
            "embedding_config": "configured",
        },
    }


def test_ready_response_not_ready_keeps_all_fields():
    deps = Dependencies(
        mysql="down",
        qdrant="up",
        llm_config="not_configured",
        embedding_config="not_configured",
    )
    body = ReadyResponse(status="not_ready", dependencies=deps)
    assert body.model_dump()["status"] == "not_ready"
    assert set(body.model_dump()["dependencies"]) == {
        "mysql",
        "qdrant",
        "llm_config",
        "embedding_config",
    }
