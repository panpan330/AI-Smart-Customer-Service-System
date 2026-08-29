"""Health check endpoints: liveness (process only) and readiness (dependencies)."""

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any

from fastapi import APIRouter, Depends, Response, status

from app.core.checks import check_embedding_config, check_llm_config
from app.core.config import Settings, get_settings
from app.db.session import check_mysql
from app.integrations.qdrant import check_qdrant
from app.schemas.health import Dependencies, LiveResponse, ReadyResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/health", tags=["health"])

_UP_STATES = {
    "mysql": "up",
    "qdrant": "up",
    "llm_config": "configured",
    "embedding_config": "configured",
}
_DOWN_STATES = {
    "mysql": "down",
    "qdrant": "down",
    "llm_config": "not_configured",
    "embedding_config": "not_configured",
}

_EXTERNAL_PROBES = frozenset({"mysql", "qdrant"})


@router.get("/live", response_model=LiveResponse)
async def live(settings: Settings = Depends(get_settings)) -> LiveResponse:
    return LiveResponse(status="ok", service="backend", version=settings.app_version)


async def _checked(
    name: str, coro: Coroutine[Any, Any, Any], settings: Settings
) -> tuple[str, str]:
    try:
        if name in _EXTERNAL_PROBES:
            await asyncio.wait_for(coro, timeout=settings.healthcheck_timeout_seconds)
        else:
            await coro
        return name, _UP_STATES[name]
    except Exception as exc:  # noqa: BLE001 - every failure maps to a stable "down" state
        # 结构化 warning：只记录依赖名、异常类型和结果状态，绝不记录异常消息或连接信息
        logger.warning(
            "dependency check failed: dependency=%s exception_type=%s status=%s",
            name,
            type(exc).__name__,
            _DOWN_STATES[name],
        )
        return name, _DOWN_STATES[name]


@router.get(
    "/ready",
    response_model=ReadyResponse,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadyResponse}},
)
async def ready(
    response: Response, settings: Settings = Depends(get_settings)
) -> ReadyResponse:
    checks: dict[str, Coroutine[Any, Any, Any]] = {
        "mysql": check_mysql(settings),
        "qdrant": check_qdrant(settings),
        "llm_config": check_llm_config(settings),
        "embedding_config": check_embedding_config(settings),
    }
    results = await asyncio.gather(
        *(_checked(name, coro, settings) for name, coro in checks.items())
    )
    states = dict(results)
    dependencies = Dependencies.model_validate(states)
    is_ready = all(states[name] == _UP_STATES[name] for name in _UP_STATES)
    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadyResponse(status="not_ready", dependencies=dependencies)
    return ReadyResponse(status="ready", dependencies=dependencies)
