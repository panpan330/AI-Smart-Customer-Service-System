"""Qdrant Dense vector store operations for v0.5 indexing.

Owns one AsyncQdrantClient (HTTP, prefer_grpc=False). Collection creation is
create-if-missing; an existing collection is validated against the frozen
schema (unnamed Dense vector, size 1024, Cosine) and is reused only when
identical — otherwise a permanent QDRANT_SCHEMA_MISMATCH is raised and the
collection is never deleted, overwritten or rebuilt.

Deletes are always server-side precise filters on `document_id`; there is no
filter-less delete, no collection drop and no user-controlled collection name
anywhere in this module.
"""

import logging
from typing import Any

from qdrant_client import AsyncQdrantClient
from qdrant_client.http.exceptions import ApiException
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    MatchValue,
    PointStruct,
    VectorParams,
)

from app.ai.indexing.pipeline import ParsedChunk

logger = logging.getLogger(__name__)

_RETRYABLE_HTTP_STATUSES = frozenset({408, 429, 500, 502, 503, 504})


class QdrantIndexError(Exception):
    """Safe Qdrant failure carrying a stable code and retry class."""

    def __init__(self, code: str, safe_message: str, *, retryable: bool) -> None:
        super().__init__(safe_message)
        self.code = code
        self.safe_message = safe_message
        self.retryable = retryable


class QdrantSchemaMismatchError(QdrantIndexError):
    def __init__(self) -> None:
        super().__init__(
            "QDRANT_SCHEMA_MISMATCH",
            "Qdrant Collection 结构与当前索引配置不一致",
            retryable=False,
        )


def build_point_payload(
    chunk: ParsedChunk,
    *,
    document_id: str,
    knowledge_base_id: str,
    document_name: str,
    index_version_id: str,
) -> dict[str, Any]:
    """Safe point payload: no paths, credentials, keys or internal URLs."""
    return {
        "chunk_id": chunk.id,
        "document_id": document_id,
        "knowledge_base_id": knowledge_base_id,
        "document_name": document_name,
        "chunk_index": chunk.chunk_index,
        "heading": chunk.heading,
        "page_start": None,
        "page_end": None,
        "content": chunk.content,
        "content_hash": chunk.content_hash,
        "index_version_id": index_version_id,
    }


def _document_filter(document_id: str) -> Filter:
    return Filter(
        must=[FieldCondition(key="document_id", match=MatchValue(value=document_id))]
    )


class QdrantVectorStore:
    def __init__(
        self,
        *,
        url: str,
        api_key: str | None,
        timeout_seconds: float,
        collection_name: str,
        dimensions: int,
        upsert_batch_size: int = 64,
        client: AsyncQdrantClient | None = None,
    ) -> None:
        self._collection = collection_name
        self._dimensions = dimensions
        self._upsert_batch_size = upsert_batch_size
        self._client = client or AsyncQdrantClient(
            url=url,
            api_key=api_key or None,
            timeout=timeout_seconds,  # type: ignore[arg-type]  # qdrant-client 标注为 int，httpx 实际接受 float
            prefer_grpc=False,
        )

    @property
    def collection_name(self) -> str:
        return self._collection

    async def close(self) -> None:
        await self._client.close()

    # ---- collection ----

    async def ensure_collection(self) -> None:
        """Create when missing; validate and reuse an identical schema only."""
        exists = await self._safe_collection_exists()
        if not exists:
            await self._create_collection()
            return
        info = await self._safe_get_collection()
        vectors = info.config.params.vectors
        size = getattr(vectors, "size", None)
        distance = getattr(vectors, "distance", None)
        if size != self._dimensions or distance != Distance.COSINE:
            logger.warning(
                "qdrant schema mismatch: collection=%s size=%s distance=%s",
                self._collection,
                size,
                distance,
            )
            raise QdrantSchemaMismatchError()
        logger.info("qdrant collection reused: collection=%s", self._collection)

    async def _safe_collection_exists(self) -> bool:
        try:
            return await self._client.collection_exists(self._collection)
        except Exception as exc:
            raise self._classify(exc) from exc

    async def _create_collection(self) -> None:
        try:
            await self._client.create_collection(
                collection_name=self._collection,
                vectors_config=VectorParams(
                    size=self._dimensions, distance=Distance.COSINE
                ),
            )
        except Exception as exc:
            raise self._classify(exc) from exc
        logger.info("qdrant collection created: collection=%s", self._collection)

    async def _safe_get_collection(self) -> Any:
        try:
            return await self._client.get_collection(self._collection)
        except Exception as exc:
            raise self._classify(exc) from exc

    # ---- points ----

    async def upsert_points(self, points: list[PointStruct]) -> None:
        """Idempotent upsert in batches with wait=True; stable IDs never duplicate."""
        for start in range(0, len(points), self._upsert_batch_size):
            batch = points[start : start + self._upsert_batch_size]
            try:
                await self._client.upsert(
                    collection_name=self._collection, points=batch, wait=True
                )
            except Exception as exc:
                raise self._classify(exc) from exc

    async def delete_document_points(
        self, document_id: str, collection_name: str | None = None
    ) -> None:
        """Precise filter delete for one document; wait=True.

        `collection_name` overrides the store's own collection (used by the
        DELETE handler to fan out over every known project collection).
        """
        name = collection_name or self._collection
        try:
            await self._client.delete(
                collection_name=name,
                points_selector=FilterSelector(filter=_document_filter(document_id)),
                wait=True,
            )
        except Exception as exc:
            raise self._classify(exc) from exc

    async def count_document_points(
        self, document_id: str, collection_name: str | None = None
    ) -> int:
        name = collection_name or self._collection
        try:
            result = await self._client.count(
                collection_name=name,
                count_filter=_document_filter(document_id),
                exact=True,
            )
        except Exception as exc:
            raise self._classify(exc) from exc
        return int(result.count)

    async def collection_exists(self, collection_name: str) -> bool:
        try:
            return await self._client.collection_exists(collection_name)
        except Exception as exc:
            raise self._classify(exc) from exc

    async def scroll_document_points(
        self, document_id: str, collection_name: str | None = None
    ) -> list[Any]:
        """All points of one document (ids only); used by cleanup/tests."""
        name = collection_name or self._collection
        points: list[Any] = []
        offset: Any = None
        try:
            while True:
                page, offset = await self._client.scroll(
                    collection_name=name,
                    scroll_filter=_document_filter(document_id),
                    limit=100,
                    offset=offset,
                    with_payload=False,
                    with_vectors=False,
                )
                points.extend(page)
                if offset is None:
                    break
        except Exception as exc:
            raise self._classify(exc) from exc
        return points

    # ---- error classification ----

    @staticmethod
    def _classify(exc: Exception) -> QdrantIndexError:
        if isinstance(exc, QdrantIndexError):
            return exc
        status = getattr(exc, "status_code", None)
        if isinstance(exc, ApiException) and status in _RETRYABLE_HTTP_STATUSES:
            return QdrantIndexError(
                "QDRANT_UNAVAILABLE", "Qdrant 服务暂时不可用", retryable=True
            )
        import httpx

        if isinstance(exc, (httpx.TimeoutException, httpx.ConnectError, httpx.ReadError)):
            return QdrantIndexError(
                "QDRANT_UNAVAILABLE", "Qdrant 服务暂不可用", retryable=True
            )
        if isinstance(exc, ApiException) and status in (401, 403):
            return QdrantIndexError(
                "QDRANT_AUTH_FAILED", "Qdrant 认证失败", retryable=False
            )
        logger.warning(
            "qdrant error: exception_type=%s", type(exc).__name__
        )
        return QdrantIndexError(
            "QDRANT_OPERATION_FAILED", "Qdrant 操作失败", retryable=False
        )
