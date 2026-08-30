"""RAG orchestrator retrieval retry tests (v0.8 §8.2)."""

import pytest

from app.ai.rag.orchestrator import RAGOrchestrator
from app.ai.retrieval.hybrid_retriever import RetrievalError
from app.ai.retrieval.models import Candidate, RetrievalResult
from app.core.config import Settings


def _settings(retrieval_max_retries: int = 1) -> Settings:
    return Settings(
        _env_file=None,
        retrieval_max_retries=retrieval_max_retries,
        rag_dense_min_score=0.35,
        rag_lexical_anchor_coverage=0.40,
        final_evidence_top_k=6,
        final_evidence_per_document=3,
    )


def _candidate(chunk_id: str, content: str) -> Candidate:
    return Candidate(
        chunk_id=chunk_id,
        content=content,
        content_hash=f"hash-{chunk_id}",
        document_id="doc-1",
        knowledge_base_id="kb-1",
        index_version_id="ver-1",
        chunk_index=1,
        document_name="a.txt",
        heading=None,
        dense_score=0.9,
        dense_rank=1,
        bm25_score=None,
        bm25_rank=None,
        rrf_score=0.5,
        fused_rank=1,
        matched_branches=1,
    )


class FlakyRetriever:
    def __init__(self, failures: int) -> None:
        self.failures = failures
        self.calls = 0

    async def retrieve(self, knowledge_base_id: str, query: str) -> RetrievalResult:
        self.calls += 1
        if self.calls <= self.failures:
            raise RetrievalError(
                "RETRIEVAL_DEPENDENCY_UNAVAILABLE", "依赖暂不可用", retryable=True
            )
        return RetrievalResult(
            retrieval_config_version="hybrid-rrf-test",
            index_version_id="ver-1",
            knowledge_base_id=knowledge_base_id,
            dense_hit_count=1,
            bm25_hit_count=0,
            union_count=1,
            deduplicated_count=1,
            candidates=(_candidate("c-1", "型号 X100 保修 24 个月。"),),
            dropped=(),
            timing_ms={"total_ms": 1},
            usage={},
        )


class TestOrchestratorRetrievalRetry:
    async def test_retry_then_succeed(self):
        retriever = FlakyRetriever(failures=1)
        orchestrator = RAGOrchestrator(  # type: ignore[arg-type]
            retriever=retriever,  # type: ignore[arg-type]
            qwen_provider=None,  # type: ignore[arg-type]
            settings=_settings(retrieval_max_retries=1),
        )
        outcome = await orchestrator.retrieve("kb-1", "保修期多久")
        assert retriever.calls == 2  # 1 次失败 + 1 次成功
        assert outcome.answerable is True

    async def test_exhaust_retries_raises(self):
        retriever = FlakyRetriever(failures=99)
        orchestrator = RAGOrchestrator(  # type: ignore[arg-type]
            retriever=retriever,  # type: ignore[arg-type]
            qwen_provider=None,  # type: ignore[arg-type]
            settings=_settings(retrieval_max_retries=1),
        )
        with pytest.raises(RetrievalError):
            await orchestrator.retrieve("kb-1", "保修期多久")
        assert retriever.calls == 2  # 总尝试 = max_retries + 1

    async def test_non_retryable_raises_immediately(self):
        calls = {"n": 0}

        class _R:
            async def retrieve(self, kb_id: str, query: str) -> RetrievalResult:
                calls["n"] += 1
                raise RetrievalError(
                    "RETRIEVAL_INDEX_CORRUPT", "索引损坏", retryable=False
                )

        retriever = _R()
        orchestrator = RAGOrchestrator(  # type: ignore[arg-type]
            retriever=retriever,  # type: ignore[arg-type]
            qwen_provider=None,  # type: ignore[arg-type]
            settings=_settings(retrieval_max_retries=3),
        )
        with pytest.raises(RetrievalError):
            await orchestrator.retrieve("kb-1", "q")
        assert calls["n"] == 1  # 不可重试：只尝试一次
