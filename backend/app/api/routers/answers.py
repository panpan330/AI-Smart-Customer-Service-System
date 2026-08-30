"""Answer stream endpoint (v0.7 §9): POST SSE with idempotency and cancellation.

The router only authenticates, validates the header/body, runs the accept
transaction and converts the service event stream into a StreamingResponse.
"""

import json
import logging
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import StreamingResponse

from app.api.dependencies.auth import get_current_user
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.request_id import get_request_id
from app.db.models.user import User
from app.db.session import get_session_factory
from app.repositories.answer_repository import AnswerRepository
from app.repositories.knowledge_base_repository import KnowledgeBaseRepository
from app.schemas.answer import AnswerStreamRequest
from app.services.answer_service import (
    AcceptOutcome,
    AnswerService,
    SSEEvent,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/sessions", tags=["answers"])

_SSE_HEADERS = {
    "Content-Type": "text/event-stream; charset=utf-8",
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


def _encode_event(event: SSEEvent, run_id: str) -> str:
    if event.event == "ping":
        # 心跳注释帧：不占事件序号
        return ": ping\n\n"
    data = json.dumps(event.data, ensure_ascii=False, separators=(",", ":"))
    return (
        f"event: {event.event}\n"
        f"id: {run_id}:{event.seq}\n"
        f"data: {data}\n\n"
    )


@router.post("/{session_id}/answers/stream")
async def stream_answer(
    session_id: UUID,
    body: AnswerStreamRequest,
    request: Request,
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> StreamingResponse:
    request_id = get_request_id(request)
    # 幂等键：必填且必须是 UUID，统一保存 canonical lowercase
    if idempotency_key is None:
        raise AppError(
            "VALIDATION_ERROR",
            "缺少 Idempotency-Key 请求头",
            status_code=422,
            retryable=False,
        )
    try:
        key = str(UUID(idempotency_key)).lower()
    except (ValueError, AttributeError):
        raise AppError(
            "VALIDATION_ERROR",
            "Idempotency-Key 必须是 UUID",
            status_code=422,
            retryable=False,
        ) from None
    question = body.question.strip()
    if not question:
        raise AppError(
            "VALIDATION_ERROR",
            "问题不能为空",
            status_code=422,
            retryable=False,
        )
    if len(question) > settings.max_question_length:
        raise AppError(
            "VALIDATION_ERROR",
            "问题过长",
            status_code=422,
            retryable=False,
            details={"max_length": settings.max_question_length},
        )
    request_hash = AnswerService.request_hash_of(str(session_id), question)

    factory = get_session_factory(settings)
    service = _build_service(factory, settings)

    outcome = await service.accept(
        user.id, str(session_id), question, key, request_hash
    )
    if outcome.replay is not None:
        # 命中可重放记录：返回 SSE 200，不创建任何数据
        events = _replay_events_only(outcome, settings)
        return _response(events, outcome.run_id, request_id)

    async def event_stream() -> AsyncIterator[str]:
        try:
            async for event in service.stream_answer(
                user.id,
                outcome.run_id,
                request_id=request_id,
                is_disconnected=request.is_disconnected,
            ):
                yield _encode_event(event, outcome.run_id)
        finally:
            await _close_runtime(service)

    return _response(event_stream(), outcome.run_id, request_id)


def _build_service(factory: Any, settings: Settings) -> AnswerService:
    """Build the production runtime (replaced in tests)."""
    from app.ai.indexing.config import (
        build_index_config,
        config_hash_of,
        qdrant_collection_name,
    )
    from app.ai.providers.embedding import DashScopeEmbeddingProvider
    from app.ai.providers.qwen import QwenChatProvider
    from app.ai.providers.vector_store import QdrantVectorStore
    from app.ai.rag.orchestrator import RAGOrchestrator
    from app.ai.retrieval.hybrid_retriever import HybridRetriever

    vector_store = QdrantVectorStore(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key.get_secret_value() or None,
        timeout_seconds=settings.qdrant_operation_timeout_seconds,
        collection_name=qdrant_collection_name(
            settings.qdrant_collection_prefix,
            config_hash_of(build_index_config(settings)),
        ),
        dimensions=settings.embedding_dimensions,
    )
    embedding = DashScopeEmbeddingProvider(
        api_key=settings.embedding_api_key.get_secret_value(),
        endpoint_url=settings.embedding_endpoint_url,
        model=settings.embedding_model,
        dimensions=settings.embedding_dimensions,
        batch_size=settings.embedding_batch_size,
        timeout_seconds=settings.embedding_timeout_seconds,
        query_instruct=settings.embedding_query_instruct,
    )
    qwen = QwenChatProvider(
        api_key=settings.qwen_api_key.get_secret_value(),
        endpoint_url=settings.qwen_chat_completions_url,
        model=settings.qwen_primary_model,
        temperature=settings.qwen_temperature,
        max_output_tokens=settings.qwen_max_output_tokens,
        connect_timeout_seconds=settings.qwen_connect_timeout_seconds,
        read_timeout_seconds=settings.qwen_read_timeout_seconds,
        max_retries=settings.qwen_max_retries,
        retry_base_seconds=settings.qwen_retry_base_seconds,
        retry_max_seconds=settings.qwen_retry_max_seconds,
    )
    aux_provider = None
    if settings.qwen_aux_model and settings.qwen_api_key.get_secret_value():
        aux_provider = QwenChatProvider(
            api_key=settings.qwen_api_key.get_secret_value(),
            endpoint_url=settings.qwen_chat_completions_url,
            model=settings.qwen_aux_model,
            temperature=settings.rewrite_temperature,
            max_output_tokens=settings.rewrite_max_output_tokens,
            connect_timeout_seconds=settings.qwen_connect_timeout_seconds,
            read_timeout_seconds=settings.qwen_read_timeout_seconds,
            max_retries=0,
        )
    retriever = HybridRetriever(
        settings=settings,
        embedding_provider=embedding,
        vector_store=vector_store,
        session_factory=factory,
    )
    orchestrator = RAGOrchestrator(
        retriever=retriever,
        qwen_provider=qwen,
        settings=settings,
    )
    return AnswerService(
        factory, settings, orchestrator, aux_provider=aux_provider
    )


async def _close_runtime(service: AnswerService) -> None:
    """Close the production runtime resources (no-op for test stubs)."""
    providers = []
    main = getattr(service._orchestrator, "_qwen", None)
    aux = getattr(service, "_aux_provider", None)
    if main is not None:
        providers.append(main)
    if aux is not None and aux is not main:
        providers.append(aux)
    for provider in providers:
        closer = getattr(provider, "aclose", None)
        if callable(closer):
            await closer()


def _replay_events_only(
    outcome: AcceptOutcome, settings: Settings
) -> AsyncIterator[str]:
    async def _generate() -> AsyncIterator[str]:
        replay = outcome.replay
        assert replay is not None
        run_id = outcome.run_id
        quota = outcome.quota
        quota_remaining = outcome.quota_remaining
        # 加载最终路由知识库（名称用于展示）
        routed_ids: list[str] = []
        name_by_id: dict[str, str] = {}
        async with get_session_factory(settings)() as session:
            run = await AnswerRepository(session).get_run(run_id)
            if run is not None:
                routed_ids = list(run.routed_knowledge_base_ids or [])
                kbs = await KnowledgeBaseRepository(session).list_by_ids(routed_ids)
                name_by_id = {kb.id: kb.name for kb in kbs}
        events: list[SSEEvent] = [
            SSEEvent(
                event="meta",
                seq=1,
                data={"run_id": run_id, "replayed": True, "quota": quota},
            ),
        ]
        seq = 2
        if routed_ids:
            events.append(
                SSEEvent(
                    event="route",
                    seq=seq,
                    data={
                        "strategy": "auto",
                        "knowledge_bases": [
                            {
                                "id": kb_id,
                                "name": name_by_id.get(kb_id, kb_id),
                            }
                            for kb_id in routed_ids
                        ],
                    },
                )
            )
            seq += 1
        events.append(SSEEvent(event="delta", seq=seq, data={"content": replay.content}))
        seq += 1
        events.append(
            SSEEvent(
                event="sources",
                seq=seq,
                data={"items": [vars(item) for item in replay.citations]},
            )
        )
        seq += 1
        if replay.suggestions:
            events.append(
                SSEEvent(
                    event="suggestions",
                    seq=seq,
                    data={"status": "ready", "items": list(replay.suggestions)},
                )
            )
        else:
            events.append(
                SSEEvent(
                    event="suggestions",
                    seq=seq,
                    data={"items": [], "status": "skipped"},
                )
            )
        seq += 1
        events.append(
            SSEEvent(
                event="usage",
                seq=seq,
                data={"tokens": replay.tokens, "quota_remaining": quota_remaining},
            )
        )
        seq += 1
        events.append(
            SSEEvent(
                event="done",
                seq=seq,
                data={
                    "status": "fallback"
                    if replay.finish_reason == "fallback"
                    else "completed",
                    "reason": replay.finish_reason,
                },
            )
        )
        for event in events:
            yield _encode_event(event, run_id)

    return _generate()


def _response(
    stream: AsyncIterator[str], run_id: str, request_id: str
) -> StreamingResponse:
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers={
            **_SSE_HEADERS,
            "X-Request-ID": request_id,
        },
    )
