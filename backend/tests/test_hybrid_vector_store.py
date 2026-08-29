"""Qdrant hybrid HTTP contract tests via a mocked server (no network).

Verifies the real HTTP-mode wiring: capability check against the server
version, the hybrid collection create/validate requests, the `qdrant/bm25`
Document passthrough (dense + bm25 in one point), the exact query filter /
payload whitelist / with_vectors=false contract, and precise version-scoped
deletes/counts. The mock never computes vectors — it asserts request shapes
and answers with scripted responses.
"""

import json
from typing import Any

import httpx
import pytest
from qdrant_client import AsyncQdrantClient

from app.ai.indexing.config import bm25_document, build_bm25_options
from app.ai.providers.vector_store import (
    QdrantBm25UnsupportedError,
    QdrantSchemaMismatchError,
    QdrantVectorStore,
)
from app.core.config import Settings

COLLECTION = "prefix_hybrid_0123456789abcdef"
DIMENSIONS = 1024


def _settings(**kw) -> Settings:
    base = dict(
        qdrant_bm25_k=1.2,
        qdrant_bm25_b=0.75,
        qdrant_bm25_avg_len=256,
    )
    base.update(kw)
    return Settings(_env_file=None, **base)


class MockQdrantServer:
    """Scripted server: logs every request and applies simple filters."""

    def __init__(self, version: str = "1.18.2") -> None:
        self.version = version
        self.collections: dict[str, dict[str, Any]] = {}
        self.requests: list[tuple[str, str, dict]] = []

    # ---- request log helpers ----

    def last(self, method: str, fragment: str) -> dict:
        for req_method, path, body in reversed(self.requests):
            if req_method == method and fragment in path:
                return body
        raise AssertionError(f"no request {method} {fragment}")

    # ---- httpx handler ----

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        body: dict = {}
        if request.content:
            try:
                body = json.loads(request.content)
            except ValueError:
                pass
        self.requests.append((method, path, body))

        if path == "/":
            return self._json(
                {"title": "qdrant", "version": self.version, "commit": "mock"}
            )
        parts = [p for p in path.split("/") if p]
        if not parts or parts[0] != "collections":
            return self._json({"result": True})
        name = parts[1]
        action = parts[2] if len(parts) > 2 else None

        if action is None and method == "GET":
            return self._json({"result": self._info(name)})
        if action is None and method == "PUT":
            # qdrant-client 将 vectors_config/sparse_vectors_config 序列化为 vectors/sparse_vectors
            vectors = body.get("vectors") or {}
            sparse = body.get("sparse_vectors") or {}
            self.collections[name] = {
                "vectors": dict(vectors),
                "sparse": dict(sparse),
                "payload_schema": {},
                "points": {},
            }
            return self._json({"result": True})
        if action == "exists":
            return self._json({"result": {"exists": name in self.collections}})
        if action == "index":
            field = body.get("field_name")
            schema = (body.get("field_schema") or {}).get("type", "keyword")
            if name in self.collections:
                self.collections[name]["payload_schema"][field] = schema
            return self._json(
                {"result": {"operation_id": 1, "status": "completed"}}
            )
        if action == "points" and method == "PUT":
            for point in body.get("points", []):
                self.collections[name]["points"][point["id"]] = point
            return self._json(
                {"result": {"operation_id": 1, "status": "completed"}}
            )
        if action == "points" and len(parts) > 3:
            sub = parts[3]
            if sub == "delete":
                removed = self._filtered_ids(name, body.get("filter"))
                for pid in removed:
                    self.collections[name]["points"].pop(pid, None)
                return self._json(
                    {"result": {"operation_id": 1, "status": "completed"}}
                )
            if sub == "count":
                count = len(self._filtered_ids(name, body.get("filter")))
                return self._json({"result": {"count": count}})
            if sub == "scroll":
                page = [
                    {"id": pid, "payload": p["payload"], "vector": None}
                    for pid, p in self.collections[name]["points"].items()
                ]
                return self._json({"result": {"points": page, "next_page_offset": None}})
            if sub == "query":
                ids = self._filtered_ids(name, body.get("filter"))
                limit = body.get("limit", 10)
                return self._json(
                    {
                        "result": {
                            "points": [
                                {
                                    "id": pid,
                                    "version": 1,
                                    "score": float(1 / (i + 1)),
                                    "payload": self.collections[name]["points"][pid]["payload"],
                                    "vector": None,
                                }
                                for i, pid in enumerate(ids[:limit])
                            ]
                        }
                    }
                )
        return self._json({"result": True})

    # ---- internals ----

    def _info(self, name: str) -> dict[str, Any]:
        from qdrant_client.models import (
            CollectionConfig,
            CollectionInfo,
            CollectionParams,
            HnswConfig,
            OptimizersConfig,
            PayloadIndexInfo,
            PayloadSchemaType,
            SparseVectorParams,
            VectorParams,
        )

        entry = self.collections.get(name)
        if entry is None:
            params = CollectionParams(vectors={}, sparse_vectors={})
            payload_schema: dict[str, Any] = {}
        else:
            vectors = {
                key: VectorParams.model_validate(value)
                for key, value in entry["vectors"].items()
            }
            sparse = {
                key: SparseVectorParams.model_validate(value)
                for key, value in entry["sparse"].items()
            }
            params = CollectionParams(vectors=vectors, sparse_vectors=sparse)
            payload_schema = {
                field: PayloadIndexInfo(
                    data_type=(
                        PayloadSchemaType.KEYWORD
                        if schema == "keyword"
                        else PayloadSchemaType.TEXT
                    ),
                    points=0,
                )
                for field, schema in entry["payload_schema"].items()
            }
        config = CollectionConfig(
            params=params,
            hnsw_config=HnswConfig(
                m=16,
                ef_construct=100,
                full_scan_threshold=10000,
                max_indexing_threads=0,
                on_disk=False,
            ),
            optimizer_config=OptimizersConfig(
                deleted_threshold=0.2,
                vacuum_min_vector_number=1000,
                default_segment_number=0,
                indexing_threshold=20000,
                flush_interval_sec=5,
            ),
        )
        info = CollectionInfo(
            status="green",
            optimizer_status="ok",
            segments_count=1,
            config=config,
            payload_schema=payload_schema,
            points_count=len(entry["points"]) if entry else 0,
        )
        return json.loads(info.model_dump_json(exclude_none=True))

    def _filtered_ids(self, name: str, filter_: Any) -> list[Any]:
        if name not in self.collections:
            return []
        must = (filter_ or {}).get("must", [])
        result = []
        for pid, point in self.collections[name]["points"].items():
            payload = point.get("payload") or {}
            matches = True
            for condition in must:
                key = condition.get("key")
                value = (condition.get("match") or {}).get("value")
                if payload.get(key) != value:
                    matches = False
                    break
            if matches:
                result.append(pid)
        return result

    @staticmethod
    def _json(data: dict) -> httpx.Response:
        return httpx.Response(200, json=data)


def _store(server: MockQdrantServer, **kw) -> QdrantVectorStore:
    transport = httpx.MockTransport(server.handler)
    client = AsyncQdrantClient(
        url="http://qdrant.test.invalid",
        prefer_grpc=False,
        cloud_inference=False,
        transport=transport,
    )
    return QdrantVectorStore(
        url="http://qdrant.test.invalid",
        api_key=None,
        timeout_seconds=10,
        collection_name=COLLECTION,
        dimensions=DIMENSIONS,
        client=client,
        **kw,
    )


class TestCapabilityCheck:
    async def test_old_server_rejected(self):
        server = MockQdrantServer(version="1.15.0")
        store = _store(server)
        with pytest.raises(QdrantBm25UnsupportedError):
            await store.ensure_collection()
        await store.close()

    async def test_1_18_2_accepted(self):
        server = MockQdrantServer(version="1.18.2")
        store = _store(server)
        await store.ensure_collection()
        await store.close()


class TestHybridSchema:
    async def test_create_request_has_named_dense_and_bm25_idf(self):
        server = MockQdrantServer()
        store = _store(server)
        await store.ensure_collection()
        create = next(
            body
            for method, path, body in reversed(server.requests)
            if method == "PUT" and "vectors" in body and "sparse_vectors" in body
        )
        vectors = create["vectors"]
        assert vectors["dense"]["size"] == DIMENSIONS
        assert vectors["dense"]["distance"] == "Cosine"
        sparse = create["sparse_vectors"]
        assert sparse["bm25"]["modifier"] == "idf"
        await store.close()

    async def test_payload_indexes_created_idempotently(self):
        server = MockQdrantServer()
        store = _store(server)
        await store.ensure_collection()
        await store.ensure_collection()
        created = [
            req
            for req in server.requests
            if req[1].endswith("/index") and req[0] == "PUT"
        ]
        fields = [body["field_name"] for _, _, body in created]
        assert fields == ["knowledge_base_id", "index_version_id", "document_id"]
        await store.close()

    async def test_wrong_payload_index_type_rejected(self):
        server = MockQdrantServer()
        store = _store(server)
        await store.ensure_collection()
        # 篡改为错误的索引类型后重新验证必须拒绝
        server.collections[COLLECTION]["payload_schema"]["knowledge_base_id"] = "text"
        with pytest.raises(QdrantSchemaMismatchError):
            await store.ensure_collection()
        await store.close()

    async def test_existing_matching_schema_reused(self):
        server = MockQdrantServer()
        store = _store(server)
        await store.ensure_collection()
        await store.ensure_collection()  # 完全匹配：复用不重建
        puts = [
            req
            for req in server.requests
            if req[1].endswith("/collections/" + COLLECTION) and req[0] == "PUT"
        ]
        assert len(puts) == 1
        await store.close()


class TestHybridPoints:
    async def test_point_upsert_carries_dense_and_bm25_document(self):
        server = MockQdrantServer()
        store = _store(server)
        await store.ensure_collection()
        settings = _settings()
        from qdrant_client.models import PointStruct

        point = PointStruct(
            id="00000000-0000-0000-0000-000000000001",
            vector={
                "dense": [0.1] * DIMENSIONS,
                "bm25": bm25_document("机密型号 X100 文本", settings),
            },
        )
        await store.upsert_points([point])
        body = server.last("PUT", "/points")
        vector = body["points"][0]["vector"]
        assert len(vector["dense"]) == DIMENSIONS
        bm25 = vector["bm25"]
        assert bm25["model"] == "qdrant/bm25"
        assert bm25["text"] == "机密型号 X100 文本"
        options = bm25["options"]
        assert options["tokenizer"] == "multilingual"
        assert options["lowercase"] is True
        assert options["ascii_folding"] is False
        # 服务端 1.18.2 语言中立禁用形式（新式 stemmer {"type":"none"} 被 1.18.2 拒绝）
        assert options["language"] == "none"
        assert "stemmer" not in options
        assert options["stopwords"] == {"languages": [], "custom": []}
        assert options["k"] == 1.2
        assert options["b"] == 0.75
        assert options["avg_len"] == 256
        await store.close()

    async def test_query_contract_exact(self):
        server = MockQdrantServer()
        store = _store(server)
        await store.ensure_collection()
        settings = _settings()
        from qdrant_client.models import FieldCondition, Filter, MatchValue

        query_filter = Filter(
            must=[
                FieldCondition(key="knowledge_base_id", match=MatchValue(value="kb-1")),
                FieldCondition(key="index_version_id", match=MatchValue(value="ver-1")),
            ]
        )
        result = await store.search(
            query=bm25_document("苹果 X100", settings),
            using="bm25",
            query_filter=query_filter,
            limit=5,
            payload_fields=["chunk_id", "content"],
        )
        body = server.last("POST", "/query")
        assert body["using"] == "bm25"
        assert body["limit"] == 5
        assert body["with_payload"] == ["chunk_id", "content"]
        assert body["with_vector"] is False
        assert body["query"]["nearest"]["model"] == "qdrant/bm25"
        must = body["filter"]["must"]
        assert {"knowledge_base_id": "kb-1"} == {
            must[0]["key"]: must[0]["match"]["value"]
        }
        assert {"index_version_id": "ver-1"} == {
            must[1]["key"]: must[1]["match"]["value"]
        }
        assert len(result) == 0  # mock 返回空点集
        await store.close()

    async def test_dense_query_uses_named_vector(self):
        server = MockQdrantServer()
        store = _store(server)
        await store.ensure_collection()
        from qdrant_client.models import Filter

        await store.search(
            query=[0.1] * DIMENSIONS,
            using="dense",
            query_filter=Filter(),
            limit=3,
            payload_fields=["chunk_id"],
        )
        body = server.last("POST", "/query")
        assert body["using"] == "dense"
        assert len(body["query"]["nearest"]) == DIMENSIONS
        await store.close()

    async def test_version_scoped_delete_does_not_touch_other_versions(self):
        server = MockQdrantServer()
        store = _store(server)
        await store.ensure_collection()
        points = [
            {
                "id": f"00000000-0000-0000-0000-00000000000{i}",
                "payload": {"document_id": "doc-1", "index_version_id": version},
            }
            for i, version in enumerate(("ver-1", "ver-2"))
        ]
        server.collections[COLLECTION]["points"] = {p["id"]: p for p in points}
        await store.delete_document_points("doc-1", index_version_id="ver-2")
        body = server.last("POST", "/delete")
        must = body["filter"]["must"]
        assert {c["key"]: c["match"]["value"] for c in must} == {
            "document_id": "doc-1",
            "index_version_id": "ver-2",
        }
        remaining = await store.count_document_points("doc-1")
        assert remaining == 1  # ver-1 点不受影响
        await store.close()

    async def test_count_version_points_exact_filter(self):
        server = MockQdrantServer()
        store = _store(server)
        await store.ensure_collection()
        server.collections[COLLECTION]["points"] = {
            "00000000-0000-0000-0000-000000000001": {
                "id": 1,
                "payload": {"index_version_id": "ver-1"},
            },
            "00000000-0000-0000-0000-000000000002": {
                "id": 2,
                "payload": {"index_version_id": "ver-2"},
            },
        }
        assert await store.count_version_points("ver-1") == 1
        body = server.last("POST", "/count")
        assert body["filter"]["must"][0] == {
            "key": "index_version_id",
            "match": {"value": "ver-1"},
        }
        await store.close()


class TestBm25OptionsFrozen:
    def test_options_identical_across_calls(self):
        settings = _settings()
        first = build_bm25_options(settings)
        second = build_bm25_options(settings)
        assert first == second
        assert first["k"] == 1.2
        assert first["b"] == 0.75
        assert first["avg_len"] == 256
        assert first["tokenizer"] == "multilingual"
        assert first["language"] == "none"
