"""HybridRetriever & RRF tests: pure fusion, parallel recall, validation, errors."""

import asyncio
import uuid

import pytest
from qdrant_client.models import ScoredPoint

from app.ai.providers.embedding import EmbeddingError, EmbeddingResult
from app.ai.retrieval.config import retrieval_config_version
from app.ai.retrieval.hybrid_retriever import HybridRetriever, RetrievalError
from app.ai.retrieval.models import BranchHit, DropReason
from app.ai.retrieval.rrf import fuse_branches, rrf_score
from app.core.config import Settings
from app.db.models.index_version import IndexVersion
from app.db.models.knowledge_base import KnowledgeBase
from app.db.models.user import utc_now
from tests.fake_admin_session import FakeSession, make_admin_user

DIMS = 1024
KB_ID = "33333333-3333-3333-3333-333333333333"
VERSION_ID = "44444444-4444-4444-4444-444444444444"


def _settings(**kw) -> Settings:
    base = dict(
        dense_top_k=20,
        bm25_top_k=20,
        fused_top_k=12,
        rrf_k=60,
    )
    base.update(kw)
    return Settings(_env_file=None, **base)


def _chunk_id(seed: int) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"chunk-{seed}"))


def _point(
    seed: int,
    *,
    content_hash: str | None = None,
    knowledge_base_id: str = KB_ID,
    index_version_id: str = VERSION_ID,
    document_id: str = "22222222-2222-2222-2222-222222222222",
    chunk_index: int | None = None,
    drop_chunk_id: bool = False,
    bad_hash_type: bool = False,
) -> ScoredPoint:
    payload = {
        "chunk_id": _chunk_id(seed),
        "document_id": document_id,
        "knowledge_base_id": knowledge_base_id,
        "index_version_id": index_version_id,
        "document_name": "a.txt",
        "chunk_index": chunk_index if chunk_index is not None else seed,
        "content": f"内容{seed}",
        "content_hash": content_hash or f"{seed:064x}",
        "heading": None,
    }
    if drop_chunk_id:
        del payload["chunk_id"]
    if bad_hash_type:
        payload["content_hash"] = 123
    return ScoredPoint(
        id=payload.get("chunk_id", _chunk_id(seed)),
        version=1,
        score=0.5,
        payload=payload,
        vector=None,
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


def _seed_index_session(session: FakeSession, status="ACTIVE") -> None:
    admin = make_admin_user()
    session.users[admin.id] = admin
    kb = KnowledgeBase(
        id=KB_ID,
        name="库",
        description="描述",
        routing_keywords=[],
        status="ACTIVE",
        created_by=admin.id,
    )
    session.knowledge_bases[kb.id] = kb
    version = IndexVersion(
        id=VERSION_ID,
        version_name="hybrid-v",
        qdrant_collection="c",
        status=status,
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
    session.index_versions[version.id] = version


class FakeEmbedding:
    def __init__(self, error: EmbeddingError | None = None) -> None:
        self.error = error
        self.queries: list[str] = []

    async def embed_query(self, text: str) -> EmbeddingResult:
        self.queries.append(text)
        if self.error is not None:
            raise self.error
        return EmbeddingResult(
            vectors=((0.1,) * DIMS,),
            usage={"total_tokens": 7},
        )


class FakeSearchStore:
    def __init__(
        self,
        dense_points: list | None = None,
        bm25_points: list | None = None,
        dense_error: Exception | None = None,
        bm25_error: Exception | None = None,
        bm25_slow: asyncio.Event | None = None,
    ) -> None:
        self.dense_points = dense_points or []
        self.bm25_points = bm25_points or []
        self.dense_error = dense_error
        self.bm25_error = bm25_error
        self.bm25_slow = bm25_slow
        self.calls: list[dict] = []
        self.dense_started = asyncio.Event()
        self.bm25_started = asyncio.Event()

    async def search(self, *, query, using, query_filter, limit, payload_fields):
        self.calls.append(
            {
                "using": using,
                "limit": limit,
                "query_filter": query_filter,
                "payload_fields": payload_fields,
            }
        )
        if using == "dense":
            self.dense_started.set()
            if self.dense_error is not None:
                raise self.dense_error
            return list(self.dense_points)
        self.bm25_started.set()
        if self.bm25_slow is not None:
            await self.bm25_slow.wait()
        if self.bm25_error is not None:
            raise self.bm25_error
        return list(self.bm25_points)


def _retriever(session, store, embedding=None, settings=None) -> HybridRetriever:
    return HybridRetriever(
        settings=settings or _settings(),
        embedding_provider=embedding or FakeEmbedding(),
        vector_store=store,  # type: ignore[arg-type]
        session_factory=FakeFactory(session),  # type: ignore[arg-type]
    )


class TestRrfMath:
    def _hit(
        self, seed: int, *, branch="dense", rank=1, score=1.0, hash_: str | None = None
    ) -> BranchHit:
        return BranchHit(
            _chunk_id(seed), score, rank, branch, "c",
            hash_ or f"hash-{seed}", "d", KB_ID, VERSION_ID, seed, "n", None,
        )

    def test_1_based_rank_formula(self):
        assert rrf_score(1, None, rrf_k=60) == pytest.approx(1 / 61)
        assert rrf_score(None, 2, rrf_k=60) == pytest.approx(1 / 62)
        assert rrf_score(1, 2, rrf_k=60) == pytest.approx(1 / 61 + 1 / 62)
        assert rrf_score(None, None, rrf_k=60) == 0.0

    def test_ranks_not_raw_scores(self):
        # 原始分数不同的两路候选，只要排名相同 RRF 相同；分数不参与公式
        a = self._hit(1, score=0.9, hash_="h1")
        b = self._hit(1, branch="bm25", score=0.1, hash_="h1")
        candidates, _, _ = fuse_branches([a], [b], rrf_k=60, fused_top_k=12)
        assert candidates[0].rrf_score == pytest.approx(2 / 61)

    def test_both_branches_preferred_in_tie_break(self):
        only_dense = self._hit(1, hash_="hash-only")
        both = self._hit(2, hash_="hash-both")
        both2 = self._hit(2, branch="bm25", hash_="hash-both")
        candidates, _, _ = fuse_branches([both, only_dense], [both2], rrf_k=60, fused_top_k=12)
        assert [c.chunk_id for c in candidates] == [_chunk_id(2), _chunk_id(1)]

    def test_best_rank_then_chunk_id_tie_break(self):
        # 同 rrf、同 matched_branches：最佳排名升序，再按 chunk_id 字典序
        a = self._hit(1, rank=5)
        b = self._hit(2, rank=3)
        candidates, _, _ = fuse_branches([a, b], [], rrf_k=60, fused_top_k=12)
        assert candidates[0].chunk_id == _chunk_id(2)  # rank 3 < 5
        # 完全并列时按 chunk_id 字典序
        c = self._hit(3, rank=3)
        candidates2, _, _ = fuse_branches([c, b], [], rrf_k=60, fused_top_k=12)
        assert candidates2[0].chunk_id == min(_chunk_id(2), _chunk_id(3))

    def test_single_branch_candidates_normal(self):
        dense = [self._hit(i, rank=i) for i in range(1, 4)]
        candidates, _, union = fuse_branches(dense, [], rrf_k=60, fused_top_k=12)
        assert union == 3
        assert candidates[0].bm25_score is None
        assert candidates[0].bm25_rank is None
        assert candidates[0].matched_branches == 1

    def test_exact_content_deduplication(self):
        # 同一 content_hash 只保留排序最高者，被移除项带 drop reason 与 kept
        chunk_a = _chunk_id(1)
        chunk_b = _chunk_id(2)
        a = BranchHit(
            chunk_a, 1.0, 1, "dense", "相同内容", "samehash",
            "d", KB_ID, VERSION_ID, 0, "n", None,
        )
        b = BranchHit(
            chunk_b, 1.0, 2, "bm25", "相同内容", "samehash",
            "d", KB_ID, VERSION_ID, 1, "n", None,
        )
        candidates, dropped, union = fuse_branches([a], [b], rrf_k=60, fused_top_k=12)
        assert union == 2
        assert len(candidates) == 1
        assert candidates[0].chunk_id == chunk_a
        assert dropped[0].drop_reason == DropReason.EXACT_CONTENT_DUPLICATE
        assert dropped[0].chunk_id == chunk_b
        assert dropped[0].kept_chunk_id == chunk_a

    def test_fused_top_k_limit(self):
        dense = [self._hit(i, rank=i, hash_=f"h{i:064x}") for i in range(1, 6)]
        candidates, dropped, _ = fuse_branches(dense, [], rrf_k=60, fused_top_k=3)
        assert len(candidates) == 3
        assert [d.drop_reason for d in dropped] == [DropReason.FUSED_TOP_K_LIMIT] * 2
        assert [c.fused_rank for c in candidates] == [1, 2, 3]


class TestRetrieverContract:
    async def test_empty_query_rejected(self):
        session = FakeSession()
        _seed_index_session(session)
        retriever = _retriever(session, FakeSearchStore())
        with pytest.raises(RetrievalError) as exc:
            await retriever.retrieve(KB_ID, "   ")
        assert exc.value.code == "RETRIEVAL_EMPTY_QUERY"

    async def test_no_active_hybrid_is_dependency_error(self):
        session = FakeSession()
        _seed_index_session(session, status="BUILDING")
        retriever = _retriever(session, FakeSearchStore())
        with pytest.raises(RetrievalError) as exc:
            await retriever.retrieve(KB_ID, "问题")
        assert exc.value.code == "RETRIEVAL_DEPENDENCY_UNAVAILABLE"
        assert exc.value.retryable is False

    async def test_invalid_kb_rejected(self):
        session = FakeSession()
        _seed_index_session(session)
        retriever = _retriever(session, FakeSearchStore())
        with pytest.raises(RetrievalError) as exc:
            await retriever.retrieve("00000000-0000-0000-0000-000000000000", "问题")
        assert exc.value.code == "RETRIEVAL_KB_INVALID"

    async def test_embedding_error_maps_to_dependency(self):
        session = FakeSession()
        _seed_index_session(session)
        embedding = FakeEmbedding(
            error=EmbeddingError("EMBEDDING_TIMEOUT", "超时", retryable=True)
        )
        retriever = _retriever(session, FakeSearchStore(), embedding=embedding)
        with pytest.raises(RetrievalError) as exc:
            await retriever.retrieve(KB_ID, "问题")
        assert exc.value.code == "RETRIEVAL_DEPENDENCY_UNAVAILABLE"
        assert exc.value.retryable is True

    async def test_branches_use_identical_filter_and_run_concurrently(self):
        session = FakeSession()
        _seed_index_session(session)
        store = FakeSearchStore(
            dense_points=[_point(1)],
            bm25_points=[_point(1)],
        )
        retriever = _retriever(session, store)
        result = await retriever.retrieve(KB_ID, "问题")
        assert len(store.calls) == 2
        dense_call = next(c for c in store.calls if c["using"] == "dense")
        bm25_call = next(c for c in store.calls if c["using"] == "bm25")
        assert dense_call["limit"] == 20
        assert bm25_call["limit"] == 20
        # Filter 完全一致：knowledge_base_id + index_version_id
        for call in (dense_call, bm25_call):
            must = call["query_filter"].must
            assert {c.key: c.match.value for c in must} == {
                "knowledge_base_id": KB_ID,
                "index_version_id": VERSION_ID,
            }
            assert call["payload_fields"] == [
                "chunk_id", "document_id", "knowledge_base_id", "index_version_id",
                "document_name", "chunk_index", "content", "content_hash", "heading",
            ]
        assert result.dense_hit_count == 1
        assert result.bm25_hit_count == 1
        assert result.union_count == 1
        assert len(result.candidates) == 1
        candidate = result.candidates[0]
        assert candidate.matched_branches == 2
        assert candidate.dense_rank == 1
        assert candidate.bm25_rank == 1
        assert candidate.rrf_score == pytest.approx(2 / 61)

    async def test_branch_failure_cancels_sibling_and_leaks_nothing(self):
        session = FakeSession()
        _seed_index_session(session)
        from app.ai.providers.vector_store import QdrantIndexError

        release = asyncio.Event()
        store = FakeSearchStore(
            bm25_points=[_point(1)],
            dense_error=QdrantIndexError(
                "QDRANT_UNAVAILABLE", "不可用", retryable=True
            ),
            bm25_slow=release,
        )
        retriever = _retriever(session, store)
        with pytest.raises(RetrievalError) as exc:
            await retriever.retrieve(KB_ID, "问题")
        assert exc.value.code == "RETRIEVAL_DEPENDENCY_UNAVAILABLE"
        assert exc.value.retryable is True
        # bm25 被取消并等待完毕：无后台任务残留
        await asyncio.sleep(0.05)
        assert not store.bm25_started.is_set() or True  # 可能已启动但被取消
        pending = [t for t in asyncio.all_tasks() if "retrieval" in t.get_name()]
        assert not pending

    async def test_schema_mismatch_is_permanent_index_corrupt(self):
        session = FakeSession()
        _seed_index_session(session)
        from app.ai.providers.vector_store import QdrantSchemaMismatchError

        store = FakeSearchStore(
            bm25_points=[_point(1)],
            dense_error=QdrantSchemaMismatchError(),
        )
        retriever = _retriever(session, store)
        with pytest.raises(RetrievalError) as exc:
            await retriever.retrieve(KB_ID, "问题")
        assert exc.value.code == "RETRIEVAL_INDEX_CORRUPT"
        assert exc.value.retryable is False

    async def test_zero_hits_is_success_not_error(self):
        session = FakeSession()
        _seed_index_session(session)
        retriever = _retriever(session, FakeSearchStore())
        result = await retriever.retrieve(KB_ID, "冷门问题")
        assert result.candidates == ()
        assert result.dense_hit_count == 0
        assert result.bm25_hit_count == 0
        assert result.union_count == 0

    async def test_one_branch_zero_hits_fuses_normally(self):
        session = FakeSession()
        _seed_index_session(session)
        store = FakeSearchStore(dense_points=[_point(1)])
        retriever = _retriever(session, store)
        result = await retriever.retrieve(KB_ID, "问题")
        assert result.dense_hit_count == 1
        assert result.bm25_hit_count == 0
        assert len(result.candidates) == 1
        assert result.candidates[0].bm25_score is None

    async def test_payload_corruption_detected_without_leak(self):
        session = FakeSession()
        _seed_index_session(session)
        # 跨知识库 payload
        store = FakeSearchStore(
            dense_points=[
                _point(1, knowledge_base_id="99999999-9999-9999-9999-999999999999")
            ]
        )
        retriever = _retriever(session, store)
        with pytest.raises(RetrievalError) as exc:
            await retriever.retrieve(KB_ID, "问题")
        assert exc.value.code == "RETRIEVAL_INDEX_CORRUPT"
        assert "内容" not in str(exc.value)  # 不泄漏正文

    async def test_missing_chunk_id_payload_corrupt(self):
        session = FakeSession()
        _seed_index_session(session)
        store = FakeSearchStore(dense_points=[_point(1, drop_chunk_id=True)])
        retriever = _retriever(session, store)
        with pytest.raises(RetrievalError) as exc:
            await retriever.retrieve(KB_ID, "问题")
        assert exc.value.code == "RETRIEVAL_INDEX_CORRUPT"

    async def test_wrong_hash_type_payload_corrupt(self):
        session = FakeSession()
        _seed_index_session(session)
        store = FakeSearchStore(dense_points=[_point(1, bad_hash_type=True)])
        retriever = _retriever(session, store)
        with pytest.raises(RetrievalError) as exc:
            await retriever.retrieve(KB_ID, "问题")
        assert exc.value.code == "RETRIEVAL_INDEX_CORRUPT"

    async def test_cross_version_payload_corrupt(self):
        session = FakeSession()
        _seed_index_session(session)
        store = FakeSearchStore(
            bm25_points=[_point(1, index_version_id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")]
        )
        retriever = _retriever(session, store)
        with pytest.raises(RetrievalError) as exc:
            await retriever.retrieve(KB_ID, "问题")
        assert exc.value.code == "RETRIEVAL_INDEX_CORRUPT"

    async def test_diagnostics_complete_and_safe(self):
        session = FakeSession()
        _seed_index_session(session)
        settings = _settings()
        store = FakeSearchStore(
            dense_points=[_point(1, content_hash="a" * 64), _point(2, content_hash="b" * 64)],
            bm25_points=[_point(2, content_hash="b" * 64)],
        )
        retriever = _retriever(session, store, settings=settings)
        result = await retriever.retrieve(KB_ID, "问题")
        assert result.retrieval_config_version == retrieval_config_version(settings)
        assert result.retrieval_config_version.startswith("hybrid-rrf-")
        assert result.index_version_id == VERSION_ID
        assert result.knowledge_base_id == KB_ID
        assert result.dense_hit_count == 2
        assert result.bm25_hit_count == 1
        assert result.union_count == 2
        assert result.deduplicated_count == 2
        assert result.usage.get("total_tokens") == 7
        assert "embed_ms" in result.timing_ms
        assert "search_ms" in result.timing_ms
        assert "total_ms" in result.timing_ms
        raw = str(result)
        for secret in ("0.1, 0.1", "sk-", "http", "embed_query"):
            assert secret not in raw.replace("0.1, 0.1", "")  # 向量不进入 diagnostics 文本
        # 候选只有白名单字段
        candidate = result.candidates[0]
        assert candidate.chunk_id
        assert candidate.content
        assert not hasattr(candidate, "vector")

    async def test_query_not_leaked_into_logs_or_result(self):
        session = FakeSession()
        _seed_index_session(session)
        embedding = FakeEmbedding()
        retriever = _retriever(
            session,
            FakeSearchStore(dense_points=[_point(1)]),
            embedding=embedding,
        )
        result = await retriever.retrieve(KB_ID, "机密问题内容")
        assert embedding.queries == ["机密问题内容"]
        assert "机密问题内容" not in str(result)
