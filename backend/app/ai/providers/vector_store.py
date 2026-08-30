"""Qdrant hybrid vector store operations for v0.6 indexing and retrieval.

Owns one AsyncQdrantClient (HTTP, prefer_grpc=False, cloud_inference=False).
The hybrid collection schema is frozen: a named Dense vector `dense`
(1024/Cosine) plus a named Sparse vector `bm25` with the IDF modifier.
Collection creation is create-if-missing; an existing collection is validated
against that exact schema and reused only when identical — otherwise a
permanent QDRANT_SCHEMA_MISMATCH is raised and the collection is never
deleted, overwritten or rebuilt.

The three payload indexes required by this version (`knowledge_base_id`,
`index_version_id`, `document_id`) are created idempotently with keyword
schema; any other schema for those fields is a permanent mismatch.

`qdrant/bm25` Documents are passed through to the server verbatim (Qdrant >=
1.15.3 required); a read-only capability check rejects older servers with
QDRANT_BM25_UNSUPPORTED. No local BM25 implementation or extra embedding
service is involved.

Deletes are always server-side precise filters on `document_id` (optionally
scoped to one `index_version_id`); there is no filter-less delete, no
collection drop and no user-controlled collection name anywhere in this
module.
"""

import logging
from typing import Any

from qdrant_client import AsyncQdrantClient
from qdrant_client.http.exceptions import ApiException
from qdrant_client.models import (
    Distance,
    Document,
    FieldCondition,
    Filter,
    FilterSelector,
    KeywordIndexParams,
    KeywordIndexType,
    MatchValue,
    Modifier,
    PointStruct,
    SparseVectorParams,
    VectorParams,
)

from app.ai.indexing.pipeline import ParsedChunk

logger = logging.getLogger(__name__)

_RETRYABLE_HTTP_STATUSES = frozenset({408, 429, 500, 502, 503, 504})
_QDRANT_BM25_MIN_SERVER_VERSION = (1, 15, 3)
_PAYLOAD_INDEX_FIELDS = ("knowledge_base_id", "index_version_id", "document_id")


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


class QdrantBm25UnsupportedError(QdrantIndexError):
    def __init__(self) -> None:
        super().__init__(
            "QDRANT_BM25_UNSUPPORTED",
            "Qdrant 服务版本过低，不支持原生 BM25 稀疏索引",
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
        "page_start": chunk.page_start,
        "page_end": chunk.page_end,
        "content": chunk.content,
        "content_hash": chunk.content_hash,
        "index_version_id": index_version_id,
    }


def _point_filter(
    document_id: str, index_version_id: str | None = None
) -> Filter:
    conditions: list[Any] = [
        FieldCondition(key="document_id", match=MatchValue(value=document_id))
    ]
    if index_version_id is not None:
        conditions.append(
            FieldCondition(
                key="index_version_id", match=MatchValue(value=index_version_id)
            )
        )
    return Filter(must=conditions)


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
        dense_vector_name: str = "dense",
        sparse_vector_name: str = "bm25",
        sparse_model: str = "qdrant/bm25",
    ) -> None:
        self._collection = collection_name
        self._dimensions = dimensions
        self._upsert_batch_size = upsert_batch_size
        self._dense_vector_name = dense_vector_name
        self._sparse_vector_name = sparse_vector_name
        self._sparse_model = sparse_model
        self._client = client or AsyncQdrantClient(
            url=url,
            api_key=api_key or None,
            timeout=timeout_seconds,  # type: ignore[arg-type]  # qdrant-client 标注为 int，httpx 实际接受 float
            prefer_grpc=False,
            cloud_inference=False,
        )

    @property
    def collection_name(self) -> str:
        return self._collection

    async def close(self) -> None:
        await self._client.close()

    # ---- collection ----

    async def ensure_collection(self) -> None:
        """Read-only capability check, then create/validate the hybrid schema.

        Create when missing; validate and reuse an identical schema only.
        `qdrant/bm25` server-side inference requires Qdrant >= 1.15.3; an
        older server stops with QDRANT_BM25_UNSUPPORTED instead of falling
        back to any local implementation.
        """
        await self._check_bm25_capability()
        exists = await self._safe_collection_exists()
        if not exists:
            await self._create_collection()
        info = await self._safe_get_collection()
        self._validate_schema(info)
        await self._ensure_payload_indexes()

    async def _check_bm25_capability(self) -> None:
        try:
            version = await self._client.info()
            raw = getattr(version, "version", None)
        except Exception as exc:
            raise self._classify(exc) from exc
        if not isinstance(raw, str) or not raw:
            raise QdrantBm25UnsupportedError()
        parts = raw.split(".")[:3]
        parsed = tuple(int(p) for p in parts if p.isdigit())
        if len(parsed) < 2:
            raise QdrantBm25UnsupportedError()
        normalized = (parsed[0], parsed[1], parsed[2] if len(parsed) > 2 else 0)
        if normalized < _QDRANT_BM25_MIN_SERVER_VERSION:
            logger.warning(
                "qdrant bm25 unsupported: server_version=%s", raw
            )
            raise QdrantBm25UnsupportedError()
        logger.info("qdrant server capability ok: version=%s", raw)

    async def _safe_collection_exists(self) -> bool:
        try:
            return await self._client.collection_exists(self._collection)
        except Exception as exc:
            raise self._classify(exc) from exc

    async def _create_collection(self) -> None:
        try:
            await self._client.create_collection(
                collection_name=self._collection,
                vectors_config={
                    self._dense_vector_name: VectorParams(
                        size=self._dimensions, distance=Distance.COSINE
                    )
                },
                sparse_vectors_config={
                    self._sparse_vector_name: SparseVectorParams(
                        modifier=Modifier.IDF
                    )
                },
            )
        except Exception as exc:
            raise self._classify(exc) from exc
        logger.info("qdrant collection created: collection=%s", self._collection)

    async def _safe_get_collection(self) -> Any:
        try:
            return await self._client.get_collection(self._collection)
        except Exception as exc:
            raise self._classify(exc) from exc

    def _validate_schema(self, info: Any) -> None:
        """Reject any mismatch on Dense name/size/distance or Sparse name/IDF."""
        params = info.config.params
        vectors = getattr(params, "vectors", None)
        if not isinstance(vectors, dict) or self._dense_vector_name not in vectors:
            logger.warning(
                "qdrant schema mismatch: collection=%s missing dense vector %s",
                self._collection,
                self._dense_vector_name,
            )
            raise QdrantSchemaMismatchError()
        dense = vectors[self._dense_vector_name]
        size = getattr(dense, "size", None)
        distance = getattr(dense, "distance", None)
        if size != self._dimensions or distance != Distance.COSINE:
            logger.warning(
                "qdrant schema mismatch: collection=%s dense size=%s distance=%s",
                self._collection,
                size,
                distance,
            )
            raise QdrantSchemaMismatchError()

        sparse_vectors = getattr(params, "sparse_vectors", None)
        if not isinstance(sparse_vectors, dict):
            sparse_vectors = {}
        if self._sparse_vector_name not in sparse_vectors:
            logger.warning(
                "qdrant schema mismatch: collection=%s missing sparse vector %s",
                self._collection,
                self._sparse_vector_name,
            )
            raise QdrantSchemaMismatchError()
        sparse = sparse_vectors[self._sparse_vector_name]
        modifier = getattr(sparse, "modifier", None)
        if modifier != Modifier.IDF:
            logger.warning(
                "qdrant schema mismatch: collection=%s bm25 modifier=%s",
                self._collection,
                modifier,
            )
            raise QdrantSchemaMismatchError()
        logger.info("qdrant collection reused: collection=%s", self._collection)

    async def _ensure_payload_indexes(self) -> None:
        """Idempotently create the three required keyword indexes; validate types."""
        info = await self._safe_get_collection()
        payload_schema = getattr(info, "payload_schema", None) or {}
        for field in _PAYLOAD_INDEX_FIELDS:
            existing = payload_schema.get(field)
            data_type = getattr(existing, "data_type", None) if existing else None
            if existing is not None and data_type != "keyword":
                logger.warning(
                    "qdrant payload index mismatch: collection=%s field=%s type=%s",
                    self._collection,
                    field,
                    data_type,
                )
                raise QdrantSchemaMismatchError()
            if existing is None:
                try:
                    await self._client.create_payload_index(
                        collection_name=self._collection,
                        field_name=field,
                        field_schema=KeywordIndexParams(type=KeywordIndexType.KEYWORD),
                    )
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
        self,
        document_id: str,
        collection_name: str | None = None,
        index_version_id: str | None = None,
    ) -> None:
        """Precise filter delete for one document (optionally one version).

        `collection_name` overrides the store's own collection (used by the
        DELETE handler to fan out over every known project collection). The
        filter is always built here from exact values; callers can never pass
        an arbitrary user-constructed Filter.
        """
        name = collection_name or self._collection
        try:
            await self._client.delete(
                collection_name=name,
                points_selector=FilterSelector(
                    filter=_point_filter(document_id, index_version_id)
                ),
                wait=True,
            )
        except Exception as exc:
            raise self._classify(exc) from exc

    async def count_document_points(
        self,
        document_id: str,
        collection_name: str | None = None,
        index_version_id: str | None = None,
    ) -> int:
        name = collection_name or self._collection
        try:
            result = await self._client.count(
                collection_name=name,
                count_filter=_point_filter(document_id, index_version_id),
                exact=True,
            )
        except Exception as exc:
            raise self._classify(exc) from exc
        return int(result.count)

    async def count_version_points(
        self, index_version_id: str, collection_name: str | None = None
    ) -> int:
        """Exact point count of one index version (activation reconciliation)."""
        name = collection_name or self._collection
        try:
            result = await self._client.count(
                collection_name=name,
                count_filter=Filter(
                    must=[
                        FieldCondition(
                            key="index_version_id",
                            match=MatchValue(value=index_version_id),
                        )
                    ]
                ),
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
        self,
        document_id: str,
        collection_name: str | None = None,
        index_version_id: str | None = None,
    ) -> list[Any]:
        """All points of one document (ids only); used by cleanup/tests."""
        name = collection_name or self._collection
        points: list[Any] = []
        offset: Any = None
        try:
            while True:
                page, offset = await self._client.scroll(
                    collection_name=name,
                    scroll_filter=_point_filter(document_id, index_version_id),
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

    # ---- retrieval ----

    async def search(
        self,
        *,
        query: list[float] | Document,
        using: str,
        query_filter: Filter,
        limit: int,
        payload_fields: list[str],
    ) -> list[Any]:
        """One named-vector query; payload limited to an exact whitelist.

        `with_vectors=False` guarantees no vectors leave the server. The
        caller builds the Filter from trusted IDs only.
        """
        try:
            result = await self._client.query_points(
                collection_name=self._collection,
                query=query,
                using=using,
                query_filter=query_filter,
                limit=limit,
                with_payload=payload_fields,
                with_vectors=False,
            )
        except Exception as exc:
            raise self._classify(exc) from exc
        return list(getattr(result, "points", []))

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
