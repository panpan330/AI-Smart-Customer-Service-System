"""HybridRetriever orchestration (v0.6 §6): query embedding, parallel recall, fusion.

The retriever orchestrates only; providers own supplier/Qdrant calls, RRF is
a pure function and repositories resolve the ACTIVE hybrid index version and
the knowledge base — the retriever never builds business SQL and never
accepts a user-constructed Filter. Both branches use the exact same
`knowledge_base_id + index_version_id` Filter. Either branch failing is a
safe dependency error (never a silent empty result or single-branch
degradation); the still-running sibling task is cancelled and awaited so no
background task is left behind. The query itself is used in memory only and
is never logged.
"""

import asyncio
import logging
import time
import uuid
from collections.abc import Sequence
from typing import Any

from qdrant_client.models import (
    Document,
    FieldCondition,
    Filter,
    MatchAny,
    MatchValue,
)

from app.ai.indexing.config import (
    DENSE_VECTOR_NAME,
    SPARSE_ALGORITHM,
    SPARSE_VECTOR_NAME,
    bm25_document,
)
from app.ai.providers.embedding import DashScopeEmbeddingProvider, EmbeddingError
from app.ai.providers.vector_store import QdrantIndexError, QdrantVectorStore
from app.ai.retrieval.config import (
    QUERY_PAYLOAD_FIELDS,
    retrieval_config_version,
)
from app.ai.retrieval.models import (
    BranchHit,
    RetrievalResult,
)
from app.ai.retrieval.rrf import fuse_branches
from app.core.config import Settings
from app.repositories.index_version_repository import IndexVersionRepository
from app.repositories.knowledge_base_repository import KnowledgeBaseRepository

logger = logging.getLogger(__name__)


class RetrievalError(Exception):
    """Safe retrieval failure carrying a stable code and retry class."""

    def __init__(self, code: str, safe_message: str, *, retryable: bool) -> None:
        super().__init__(safe_message)
        self.code = code
        self.safe_message = safe_message
        self.retryable = retryable


class HybridRetriever:
    def __init__(
        self,
        *,
        settings: Settings,
        embedding_provider: DashScopeEmbeddingProvider,
        vector_store: QdrantVectorStore,
        session_factory: Any,
    ) -> None:
        self._settings = settings
        self._embedding = embedding_provider
        self._store = vector_store
        self._factory = session_factory

    async def embed_query(self, text: str) -> Any:
        """Expose query-role Dense Embedding so routing reuses one call."""
        return await self._embedding.embed_query(text)

    async def retrieve(self, knowledge_base_id: str, query: str) -> RetrievalResult:
        """Retrieve fused candidates for one ACTIVE knowledge base (single)."""
        return await self.retrieve_many([knowledge_base_id], query)

    async def retrieve_many(
        self,
        knowledge_base_ids: Sequence[str],
        query: str,
        *,
        query_vector: list[float] | None = None,
    ) -> RetrievalResult:
        """Retrieve fused candidates across one or more ACTIVE knowledge bases.

        Uses a single joint ``knowledge_base_id IN (...)`` filter so the whole
        candidate pool is ranked together (global RRF + exact dedup + Fused
        Top-K + Evidence Gate). Each candidate keeps its own
        ``knowledge_base_id`` from the point payload.
        """
        ids = tuple(dict.fromkeys(knowledge_base_ids))  # 去重保序
        if not ids:
            raise RetrievalError(
                "RETRIEVAL_KB_INVALID", "知识库不可用", retryable=False
            )
        cleaned = query.strip()
        if not cleaned:
            raise RetrievalError(
                "RETRIEVAL_EMPTY_QUERY", "检索查询为空", retryable=False
            )
        start_total = time.monotonic()

        # 1. 服务端解析唯一 ACTIVE hybrid 版本 + 验证知识库 ACTIVE
        async with self._factory() as session:
            active = await IndexVersionRepository(session).get_active()
            kbs = await KnowledgeBaseRepository(session).list_by_ids(ids)
        if (
            active is None
            or active.status != "ACTIVE"
            or active.sparse_algorithm != SPARSE_ALGORITHM
        ):
            raise RetrievalError(
                "RETRIEVAL_DEPENDENCY_UNAVAILABLE",
                "混合检索索引不可用",
                retryable=False,
            )
        if not kbs or any(kb.status != "ACTIVE" for kb in kbs):
            raise RetrievalError(
                "RETRIEVAL_KB_INVALID", "知识库不可用", retryable=False
            )
        index_version_id = active.id

        # 2. DashScope query-role Dense Embedding（只发送冻结 instruct；query_vector 可复用）
        start_embed = time.monotonic()
        if query_vector is not None:
            query_vector_v = query_vector
            usage: dict[str, int] = {}
            embed_ms = 0
        else:
            try:
                embedded = await self._embedding.embed_query(cleaned)
            except EmbeddingError as exc:
                raise RetrievalError(
                    "RETRIEVAL_DEPENDENCY_UNAVAILABLE",
                    exc.safe_message,
                    retryable=exc.retryable,
                ) from exc
            query_vector_v = list(embedded.vectors[0])
            usage = dict(embedded.usage)
            embed_ms = _ms_since(start_embed)

        # 3. 同一联合 Filter 的两路并发 Qdrant 召回（knowledge_base_id IN (...)；单库仍 MatchValue）
        single = len(ids) == 1
        query_filter = Filter(
            must=[
                FieldCondition(
                    key="knowledge_base_id",
                    match=(
                        MatchValue(value=ids[0])
                        if single
                        else MatchAny(any=list(ids))
                    ),
                ),
                FieldCondition(
                    key="index_version_id",
                    match=MatchValue(value=index_version_id),
                ),
            ]
        )
        start_search = time.monotonic()
        dense_task = asyncio.create_task(
            self._search_branch(query_vector_v, DENSE_VECTOR_NAME, query_filter)
        )
        bm25_task = asyncio.create_task(
            self._search_branch(
                bm25_document(cleaned, self._settings),
                SPARSE_VECTOR_NAME,
                query_filter,
            )
        )
        outcomes = await self._await_both(dense_task, bm25_task)
        search_ms = _ms_since(start_search)

        dense_error = self._classify_error(outcomes[0])
        bm25_error = self._classify_error(outcomes[1])
        if dense_error is not None:
            raise dense_error
        if bm25_error is not None:
            raise bm25_error

        dense_hits = self._normalize_branch(
            outcomes[0], "dense", set(ids), index_version_id
        )
        bm25_hits = self._normalize_branch(
            outcomes[1], "bm25", set(ids), index_version_id
        )

        # 4. RRF 融合 + 精确去重 + Fused Top-K 截断（纯函数）
        candidates, dropped, union_count = fuse_branches(
            dense_hits,
            bm25_hits,
            rrf_k=self._settings.rrf_k,
            fused_top_k=self._settings.fused_top_k,
        )
        deduplicated_count = union_count - sum(
            1
            for d in dropped
            if d.drop_reason == "EXACT_CONTENT_DUPLICATE"
        )
        return RetrievalResult(
            retrieval_config_version=retrieval_config_version(self._settings),
            index_version_id=index_version_id,
            knowledge_base_id=ids[0],
            dense_hit_count=len(dense_hits),
            bm25_hit_count=len(bm25_hits),
            union_count=union_count,
            deduplicated_count=deduplicated_count,
            candidates=candidates,
            dropped=dropped,
            timing_ms={
                "embed_ms": embed_ms,
                "search_ms": search_ms,
                "total_ms": _ms_since(start_total),
            },
            usage=usage,
        )

    async def probe_dense(
        self,
        knowledge_base_ids: Sequence[str],
        query_vector: list[float],
        *,
        per_kb: int = 5,
    ) -> dict[str, float]:
        """Lightweight per-knowledge-base Dense probe for routing.

        Runs ONE Dense query across all candidate knowledge bases (joint
        ``knowledge_base_id IN (...)`` filter) and returns the top Dense
        similarity per knowledge base. Never calls the Embedding or Qwen API —
        the caller supplies ``query_vector`` (generated once and reused).
        """
        ids = tuple(dict.fromkeys(knowledge_base_ids))
        if not ids:
            return {}
        async with self._factory() as session:
            active = await IndexVersionRepository(session).get_active()
        if active is None or active.status != "ACTIVE":
            return {}
        query_filter = Filter(
            must=[
                FieldCondition(
                    key="knowledge_base_id",
                    match=MatchAny(any=list(ids)),
                ),
                FieldCondition(
                    key="index_version_id",
                    match=MatchValue(value=active.id),
                ),
            ]
        )
        points = await self._store.search(
            query=list(query_vector),
            using=DENSE_VECTOR_NAME,
            query_filter=query_filter,
            limit=per_kb * len(ids),
            payload_fields=QUERY_PAYLOAD_FIELDS,
        )
        best: dict[str, float] = {}
        for point in points:
            payload = getattr(point, "payload", None) or {}
            kb = payload.get("knowledge_base_id")
            if not isinstance(kb, str) or kb not in ids:
                continue
            score = float(getattr(point, "score", 0.0))
            if score > best.get(kb, -1.0):
                best[kb] = score
        return best

    # ---- branch execution ----

    async def _search_branch(
        self, query: list[float] | Document, using: str, query_filter: Filter
    ) -> list[Any]:
        top_k = (
            self._settings.dense_top_k
            if using == DENSE_VECTOR_NAME
            else self._settings.bm25_top_k
        )
        return await self._store.search(
            query=query,
            using=using,
            query_filter=query_filter,
            limit=top_k,
            payload_fields=QUERY_PAYLOAD_FIELDS,
        )

    @staticmethod
    async def _await_both(
        dense_task: asyncio.Task[Any], bm25_task: asyncio.Task[Any]
    ) -> tuple[Any, Any]:
        """Await both; on the first failure cancel and await the sibling."""
        tasks = (dense_task, bm25_task)
        done, pending = await asyncio.wait(
            set(tasks), return_when=asyncio.FIRST_EXCEPTION
        )
        if pending:
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
        outcomes: list[Any] = []
        for task in tasks:
            try:
                outcomes.append(task.result())
            except BaseException as exc:  # 含 CancelledError：同级失败导致的取消
                outcomes.append(exc)
        return (outcomes[0], outcomes[1])

    @staticmethod
    def _classify_error(outcome: Any) -> RetrievalError | None:
        if not isinstance(outcome, BaseException):
            return None
        if isinstance(outcome, asyncio.CancelledError):
            return None  # 同级分支已失败，取消不是独立错误
        if isinstance(outcome, QdrantIndexError):
            if outcome.retryable:
                return RetrievalError(
                    "RETRIEVAL_DEPENDENCY_UNAVAILABLE",
                    outcome.safe_message,
                    retryable=True,
                )
            if outcome.code == "QDRANT_SCHEMA_MISMATCH":
                return RetrievalError(
                    "RETRIEVAL_INDEX_CORRUPT",
                    outcome.safe_message,
                    retryable=False,
                )
            return RetrievalError(
                "RETRIEVAL_DEPENDENCY_UNAVAILABLE",
                outcome.safe_message,
                retryable=False,
            )
        logger.warning("retrieval branch failure: exception_type=%s", type(outcome).__name__)
        return RetrievalError(
            "RETRIEVAL_DEPENDENCY_UNAVAILABLE",
            "检索依赖暂不可用",
            retryable=True,
        )

    # ---- validation ----

    def _normalize_branch(
        self,
        points: list[Any],
        branch: str,
        knowledge_base_ids: set[str],
        index_version_id: str,
    ) -> list[BranchHit]:
        """Validate every payload against the exact filter; any mismatch is corrupt."""
        # 稳定 1-based rank：score DESC, chunk_id ASC
        ordered = sorted(
            points,
            key=lambda p: (-float(p.score), str(getattr(p, "id", ""))),
        )
        hits: list[BranchHit] = []
        for rank, point in enumerate(ordered, start=1):
            payload = getattr(point, "payload", None) or {}
            validated = self._validate_payload(
                point, payload, knowledge_base_ids, index_version_id
            )
            hits.append(
                BranchHit(
                    chunk_id=validated["chunk_id"],
                    score=float(point.score),
                    rank=rank,
                    branch=branch,
                    content=validated["content"],
                    content_hash=validated["content_hash"],
                    document_id=validated["document_id"],
                    knowledge_base_id=validated["knowledge_base_id"],
                    index_version_id=validated["index_version_id"],
                    chunk_index=validated["chunk_index"],
                    document_name=validated["document_name"],
                    heading=validated["heading"],
                )
            )
        return hits

    @staticmethod
    def _validate_payload(
        point: Any,
        payload: dict[str, Any],
        knowledge_base_ids: set[str],
        index_version_id: str,
    ) -> dict[str, Any]:
        def corrupt() -> RetrievalError:
            return RetrievalError(
                "RETRIEVAL_INDEX_CORRUPT",
                "检索索引数据损坏",
                retryable=False,
            )

        chunk_id = payload.get("chunk_id")
        if not isinstance(chunk_id, str) or str(getattr(point, "id", "")) != chunk_id:
            raise corrupt()
        try:
            uuid.UUID(chunk_id)
        except (ValueError, AttributeError):
            raise corrupt() from None
        document_id = payload.get("document_id")
        payload_kb_id = payload.get("knowledge_base_id")
        if (
            not isinstance(document_id, str)
            or not isinstance(payload_kb_id, str)
            or payload_kb_id not in knowledge_base_ids
            or payload.get("index_version_id") != index_version_id
        ):
            raise corrupt()
        content = payload.get("content")
        content_hash = payload.get("content_hash")
        chunk_index = payload.get("chunk_index")
        if (
            not isinstance(content, str)
            or not isinstance(content_hash, str)
            or not isinstance(chunk_index, int)
        ):
            raise corrupt()
        heading = payload.get("heading")
        if heading is not None and not isinstance(heading, str):
            raise corrupt()
        document_name = payload.get("document_name")
        if not isinstance(document_name, str):
            raise corrupt()
        return {
            "chunk_id": chunk_id,
            "document_id": document_id,
            "knowledge_base_id": payload_kb_id,
            "index_version_id": index_version_id,
            "chunk_index": chunk_index,
            "content": content,
            "content_hash": content_hash,
            "document_name": document_name,
            "heading": heading,
        }


def _ms_since(start: float) -> int:
    return int((time.monotonic() - start) * 1000)
