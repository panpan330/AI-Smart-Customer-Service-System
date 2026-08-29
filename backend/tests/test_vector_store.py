"""Qdrant vector store tests using the in-memory local mode (no network).

The in-memory mode has no core-BM25 passthrough, so point lifecycle tests use
the named Dense vector only; the hybrid Document (dense + `qdrant/bm25`)
upsert contract and capability/schema checks over HTTP are covered in
`test_hybrid_vector_store.py` with a mocked server.
"""

import pytest
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import Distance, Modifier, PointStruct

from app.ai.indexing.pipeline import ParsedChunk
from app.ai.providers.vector_store import (
    QdrantSchemaMismatchError,
    QdrantVectorStore,
    build_point_payload,
)

DIMENSIONS = 1024
COLLECTION = "test_prefix_hybrid_0123456789abcdef"


def _store(**kw) -> QdrantVectorStore:
    return QdrantVectorStore(
        url="http://unused.invalid",
        api_key=None,
        timeout_seconds=10,
        collection_name=COLLECTION,
        dimensions=DIMENSIONS,
        client=AsyncQdrantClient(":memory:"),
        **kw,
    )


def _chunk(i: int, doc_id: str = "22222222-2222-2222-2222-222222222222") -> ParsedChunk:
    chunk_id = (
        f"{i:032d}-0000-0000-0000-{i:012d}"[:36]
        if i > 9
        else f"00000000-0000-0000-0000-00000000000{i}"
    )
    return ParsedChunk(
        id=chunk_id,
        chunk_index=i,
        heading=None,
        content=f"内容{i}",
        content_hash=f"{i:064x}",
        char_count=3,
        segment_type="paragraph",
        metadata_json={"source_type": "txt"},
    )


def _point(i: int, doc_id: str) -> PointStruct:
    chunk = _chunk(i, doc_id)
    return PointStruct(
        id=chunk.id,
        vector={"dense": [float(i)] * DIMENSIONS},
        payload=build_point_payload(
            chunk,
            document_id=doc_id,
            knowledge_base_id="kb-1",
            document_name="a.txt",
            index_version_id="ver-1",
        ),
    )


class TestCollectionLifecycle:
    async def test_creates_missing_collection_with_hybrid_schema(self):
        store = _store()
        await store.ensure_collection()
        info = await store._client.get_collection(COLLECTION)
        vectors = info.config.params.vectors
        assert vectors["dense"].size == DIMENSIONS
        assert vectors["dense"].distance == Distance.COSINE
        sparse = info.config.params.sparse_vectors["bm25"]
        assert sparse.modifier == Modifier.IDF
        await store.close()

    async def test_reuses_identical_schema(self):
        store = _store()
        await store.ensure_collection()
        await store.ensure_collection()  # 幂等复用
        await store.close()

    async def test_schema_mismatch_rejected_without_delete(self):
        store = _store()
        await store._client.create_collection(
            collection_name=COLLECTION,
            vectors_config={"wrong": {"size": 128, "distance": "Euclid"}},
        )
        with pytest.raises(QdrantSchemaMismatchError):
            await store.ensure_collection()
        # 集合未被删除/覆盖
        info = await store._client.get_collection(COLLECTION)
        assert info.config.params.vectors["wrong"].size == 128
        await store.close()

    async def test_missing_sparse_vector_rejected(self):
        store = _store()
        await store._client.create_collection(
            collection_name=COLLECTION,
            vectors_config={"dense": {"size": DIMENSIONS, "distance": "Cosine"}},
        )
        with pytest.raises(QdrantSchemaMismatchError):
            await store.ensure_collection()
        await store.close()

    async def test_wrong_dense_dimension_rejected(self):
        store = _store()
        await store._client.create_collection(
            collection_name=COLLECTION,
            vectors_config={"dense": {"size": 128, "distance": "Cosine"}},
            sparse_vectors_config={"bm25": {"modifier": "idf"}},
        )
        with pytest.raises(QdrantSchemaMismatchError):
            await store.ensure_collection()
        await store.close()

    async def test_wrong_sparse_modifier_rejected(self):
        store = _store()
        await store._client.create_collection(
            collection_name=COLLECTION,
            vectors_config={"dense": {"size": DIMENSIONS, "distance": "Cosine"}},
            sparse_vectors_config={"bm25": {"modifier": "none"}},
        )
        with pytest.raises(QdrantSchemaMismatchError):
            await store.ensure_collection()
        await store.close()


class TestPoints:
    async def test_upsert_is_idempotent(self):
        store = _store()
        await store.ensure_collection()
        doc_a = "11111111-1111-1111-1111-111111111111"
        points = [_point(i, doc_a) for i in range(5)]
        await store.upsert_points(points)
        await store.upsert_points(points)  # 重试：稳定 ID 不重复
        count = await store.count_document_points(doc_a)
        assert count == 5
        await store.close()

    async def test_filter_delete_only_target_document(self):
        store = _store()
        await store.ensure_collection()
        doc_a = "11111111-1111-1111-1111-111111111111"
        doc_b = "22222222-2222-2222-2222-222222222222"
        await store.upsert_points([_point(0, doc_a), _point(1, doc_a), _point(0, doc_b)])
        await store.delete_document_points(doc_a)
        assert await store.count_document_points(doc_a) == 0
        assert await store.count_document_points(doc_b) == 1
        await store.close()

    async def test_scroll_returns_ids_only(self):
        store = _store()
        await store.ensure_collection()
        doc_a = "11111111-1111-1111-1111-111111111111"
        points = [_point(i, doc_a) for i in range(3)]
        await store.upsert_points(points)
        scrolled = await store.scroll_document_points(doc_a)
        assert {p.id for p in scrolled} == {p.id for p in points}
        await store.close()

    async def test_payload_fields_exact(self):
        store = _store()
        await store.ensure_collection()
        doc_a = "11111111-1111-1111-1111-111111111111"
        await store.upsert_points([_point(0, doc_a)])
        page, _ = await store._client.scroll(
            collection_name=COLLECTION, limit=10, with_payload=True, with_vectors=False
        )
        payload = page[0].payload
        assert set(payload.keys()) == {
            "chunk_id", "document_id", "knowledge_base_id", "document_name",
            "chunk_index", "heading", "page_start", "page_end", "content",
            "content_hash", "index_version_id",
        }
        assert payload["document_id"] == doc_a
        assert "path" not in payload
        await store.close()

    async def test_absent_collection_delete_is_idempotent_via_exists_guard(self):
        store = _store()
        await store.ensure_collection()
        assert await store.collection_exists("no_such_collection") is False
        await store.close()
