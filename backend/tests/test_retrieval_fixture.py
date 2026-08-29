"""v0.6 固定离线检索 fixture 参数化测试（无真实 DashScope/Qdrant/MySQL）。

从 `tests/fixtures/retrieval_v060.json` 加载虚构内容，用替身 Dense/BM25
分支分数驱动真实 HybridRetriever 编排（替身 embedding/store），验证：
预期目标候选、1-based RRF 与稳定排序、EXACT_CONTENT_DUPLICATE、
知识库隔离、零命中成功空结果。
"""

import json
from pathlib import Path

import pytest
from qdrant_client.models import ScoredPoint

from app.ai.providers.embedding import EmbeddingResult
from app.ai.retrieval.hybrid_retriever import HybridRetriever
from app.ai.retrieval.models import DropReason
from app.core.config import Settings
from app.db.models.index_version import IndexVersion
from app.db.models.knowledge_base import KnowledgeBase
from app.db.models.user import utc_now
from tests.fake_admin_session import FakeSession, make_admin_user

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "retrieval_v060.json"
DIMS = 1024

with open(FIXTURE_PATH, encoding="utf-8") as _f:
    FIXTURE = json.load(_f)

KB_A = FIXTURE["knowledge_bases"][0]["id"]
KB_B = FIXTURE["knowledge_bases"][1]["id"]
VERSION_ID = FIXTURE["index_version_id"]
CHUNKS_BY_ID = {c["chunk_id"]: c for c in FIXTURE["chunks"]}


def _settings(**kw) -> Settings:
    base = dict(
        dense_top_k=20,
        bm25_top_k=20,
        fused_top_k=12,
        rrf_k=60,
    )
    base.update(kw)
    return Settings(_env_file=None, **base)


def _seed_session(session: FakeSession) -> None:
    admin = make_admin_user()
    session.users[admin.id] = admin
    for kb in FIXTURE["knowledge_bases"]:
        session.knowledge_bases[kb["id"]] = KnowledgeBase(
            id=kb["id"],
            name=kb["label"],
            description="fixture",
            routing_keywords=[],
            status="ACTIVE",
            created_by=admin.id,
        )
    session.index_versions[VERSION_ID] = IndexVersion(
        id=VERSION_ID,
        version_name="hybrid-fixture",
        qdrant_collection="fixture_collection",
        status="ACTIVE",
        embedding_provider="dashscope",
        embedding_model="qwen3.7-text-embedding",
        embedding_dimensions=1024,
        chunk_strategy="structure-recursive",
        chunk_strategy_version="1",
        chunk_size=500,
        chunk_overlap=100,
        sparse_algorithm="QDRANT_BM25",
        sparse_tokenizer="multilingual",
        config_json={},
        config_hash="0" * 64,
        activated_at=utc_now(),
    )


class _Ctx:
    def __init__(self, session) -> None:
        self.session = session

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, *args):
        return False


class FakeFactory:
    def __init__(self, session: FakeSession) -> None:
        self._session = session

    def __call__(self):
        return _Ctx(self._session)


class FakeEmbedding:
    async def embed_query(self, text: str) -> EmbeddingResult:
        return EmbeddingResult(
            vectors=((0.1,) * DIMS,),
            usage={"total_tokens": 5},
        )


class FakeSearchStore:
    def __init__(self, dense: list, bm25: list) -> None:
        self.dense_points = [
            _scored_point(s["chunk_id"], s["score"]) for s in dense
        ]
        self.bm25_points = [
            _scored_point(s["chunk_id"], s["score"]) for s in bm25
        ]
        self.calls: list[dict] = []

    async def search(self, *, query, using, query_filter, limit, payload_fields):
        self.calls.append({"using": using, "limit": limit})
        if using == "dense":
            return list(self.dense_points)
        return list(self.bm25_points)


def _scored_point(chunk_id: str, score: float) -> ScoredPoint:
    chunk = CHUNKS_BY_ID[chunk_id]
    return ScoredPoint(
        id=chunk_id,
        version=1,
        score=score,
        payload={
            "chunk_id": chunk_id,
            "document_id": chunk["document_id"],
            "knowledge_base_id": chunk["knowledge_base_id"],
            "index_version_id": VERSION_ID,
            "document_name": chunk["document_name"],
            "chunk_index": chunk["chunk_index"],
            "content": chunk["content"],
            "content_hash": chunk["content_hash"],
            "heading": chunk["heading"],
        },
        vector=None,
    )


def _retriever(session, store) -> HybridRetriever:
    return HybridRetriever(
        settings=_settings(),
        embedding_provider=FakeEmbedding(),  # type: ignore[arg-type]
        vector_store=store,  # type: ignore[arg-type]
        session_factory=FakeFactory(session),  # type: ignore[arg-type]
    )


def _query_cases():
    return [(q["name"], q) for q in FIXTURE["queries"]]


@pytest.mark.parametrize("name,case", _query_cases(), ids=[n for n, _ in _query_cases()])
async def test_fixture_query(name: str, case: dict) -> None:
    session = FakeSession()
    _seed_session(session)
    store = FakeSearchStore(case["dense_scores"], case["bm25_scores"])
    retriever = _retriever(session, store)
    result = await retriever.retrieve(case["knowledge_base_id"], case["text"])
    expect = case["expect"]

    # 零命中：成功返回空结果（不是错误）
    if expect.get("empty"):
        assert result.candidates == ()
        assert result.dense_hit_count == 0
        assert result.bm25_hit_count == 0
        assert result.union_count == 0
        return

    # 两路替身分数真实进入候选：预期目标在 top1
    assert result.candidates, f"{name}: 不应为空"
    top = result.candidates[0]
    assert top.chunk_id == expect["top_chunk"], f"{name}: top1 未命中预期目标"
    assert top.fused_rank == 1

    # 1-based RRF：目标候选分数与手算公式一致（等权 k=60）
    expected_rrf = 0.0
    if top.dense_rank is not None:
        expected_rrf += 1.0 / (60 + top.dense_rank)
    if top.bm25_rank is not None:
        expected_rrf += 1.0 / (60 + top.bm25_rank)
    assert top.rrf_score == pytest.approx(expected_rrf)
    # 目标候选至少一路 rank=1（两路都命中时两路都应为 1）
    assert top.dense_rank == 1 or top.bm25_rank == 1

    # 稳定排序：fused_rank 连续且按 rrf 降序
    assert [c.fused_rank for c in result.candidates] == list(
        range(1, len(result.candidates) + 1)
    )
    rrf_list = [c.rrf_score for c in result.candidates]
    assert rrf_list == sorted(rrf_list, reverse=True)

    # 知识库隔离：不返回其它知识库 chunk
    exclude_kb = expect.get("exclude_kb")
    if exclude_kb:
        assert all(
            c.knowledge_base_id == case["knowledge_base_id"]
            for c in result.candidates
        )
        assert not any(
            CHUNKS_BY_ID[c.chunk_id]["knowledge_base_id"] == exclude_kb
            for c in result.candidates
        )

    # 重复正文：EXACT_CONTENT_DUPLICATE 且只保留排序最高者
    duplicate_drop = expect.get("duplicate_drop")
    if duplicate_drop:
        dropped = [d for d in result.dropped if d.drop_reason == DropReason.EXACT_CONTENT_DUPLICATE]
        assert any(d.chunk_id == duplicate_drop for d in dropped)
        assert all(c.chunk_id != duplicate_drop for c in result.candidates)
        kept = CHUNKS_BY_ID[duplicate_drop]["content_hash"]
        assert CHUNKS_BY_ID[result.candidates[0].chunk_id]["content_hash"] == kept
        assert result.deduplicated_count == result.union_count - len(dropped)


def test_fixture_itself_is_safe_and_offline() -> None:
    """fixture 只含虚构内容：无密钥、无真实地址、无向量、无 API 响应字段。"""
    raw = json.dumps(FIXTURE, ensure_ascii=False)
    for secret in (
        "sk-",
        "http://",
        "https://",
        "Bearer",
        "api_key",
        "embedding",
        "usage",
        "request_id",
    ):
        assert secret not in raw, f"fixture 泄漏敏感字段: {secret}"
    for chunk in FIXTURE["chunks"]:
        assert len(chunk["content_hash"]) == 64
        assert len(chunk["chunk_id"]) == 36
    assert len(FIXTURE["queries"]) >= 7
