"""FastAPI application factory and module-level entrypoint."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routers.admin import router as admin_router
from app.api.routers.answers import router as answers_router
from app.api.routers.auth import router as auth_router
from app.api.routers.documents import router as documents_router
from app.api.routers.feedback import router as feedback_router
from app.api.routers.health import router as health_router
from app.api.routers.knowledge_bases import router as knowledge_bases_router
from app.api.routers.sessions import router as sessions_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.request_id import RequestIDMiddleware
from app.db.session import dispose_engine
from app.integrations.qdrant import close_qdrant_client

_REST_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
_ALLOWED_HEADERS = (
    "Authorization",
    "Content-Type",
    "X-Request-ID",
    "X-Idempotency-Key",
    "Idempotency-Key",
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # 启动阶段不连接任何外部服务；关闭阶段幂等释放资源
    yield
    await dispose_engine()
    await close_qdrant_client()


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO)
    )
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=list(_REST_METHODS),
        allow_headers=list(_ALLOWED_HEADERS),
    )
    application.add_middleware(RequestIDMiddleware)
    register_exception_handlers(application)
    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(sessions_router)
    application.include_router(answers_router)
    application.include_router(admin_router)
    application.include_router(feedback_router)
    application.include_router(knowledge_bases_router)
    application.include_router(documents_router)
    return application


app = create_app()
