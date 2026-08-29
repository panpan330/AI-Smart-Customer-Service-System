"""Evidence gate/selector tests (v0.7 §6): anchors, coverage, thresholds, caps."""

import pytest

from app.ai.rag.evidence import (
    DropReason,
    extract_lexical_anchors,
    extract_strong_anchors,
    gate_candidate,
    lexical_anchor_coverage,
    normalize_text,
    select_evidence,
    strong_anchors_preserved,
)
from app.ai.retrieval.models import Candidate


def _candidate(
    chunk_id: str,
    content: str,
    *,
    dense_score: float | None = None,
    bm25_rank: int | None = None,
    document_id: str = "doc-1",
) -> Candidate:
    return Candidate(
        chunk_id=chunk_id,
        content=content,
        content_hash=f"hash-{chunk_id}",
        document_id=document_id,
        knowledge_base_id="kb-1",
        index_version_id="ver-1",
        chunk_index=0,
        document_name="a.txt",
        heading=None,
        dense_score=dense_score,
        dense_rank=1 if dense_score is not None else None,
        bm25_score=1.0 if bm25_rank is not None else None,
        bm25_rank=bm25_rank,
        rrf_score=0.5,
        fused_rank=1,
        matched_branches=(1 if dense_score is not None else 0)
        + (1 if bm25_rank is not None else 0),
    )


class TestNormalization:
    def test_nfkc_casefold_whitespace(self):
        assert normalize_text("Ｘ１００　保修") == "x100 保修"
        assert normalize_text("  A  B  ") == "a b"

    def test_strong_anchors_extraction(self):
        anchors = extract_strong_anchors("型号 X100 保修 24 个月，延保 199元，1.5天")
        assert "x100" in anchors
        assert "24个月" in anchors
        assert "199元" in anchors
        assert "1.5天" in anchors
        # 纯中文数字不是强锚点
        assert extract_strong_anchors("保修期二十四个月") == set()

    def test_strong_anchors_preserved(self):
        assert strong_anchors_preserved({"x100"}, "型号 X100 的保修期")
        assert not strong_anchors_preserved({"x200"}, "型号 X100 的保修期")
        assert strong_anchors_preserved(set(), "任意内容")

    def test_lexical_anchors_and_stopwords(self):
        anchors = extract_lexical_anchors("请问苹果汁的含糖量是多少")
        assert "苹果" in anchors
        assert "含糖" in anchors
        assert "请问" not in anchors  # 停用词被移除
        assert "的" not in anchors  # 单字不产生二元片段

    def test_lexical_coverage(self):
        query = {"苹果", "含糖", "x100"}
        assert lexical_anchor_coverage(query, "苹果汁含糖量 10 克") == pytest.approx(2 / 3)
        assert lexical_anchor_coverage(set(), "任意") == 0.0


class TestGate:
    def test_dense_threshold_boundary(self):
        query = "保修期多久"
        passed = _candidate("c1", "保修期为二十四个月", dense_score=0.35)
        assert gate_candidate(
            passed, query, dense_min_score=0.35, lexical_anchor_coverage_threshold=0.4
        ).passed
        low = _candidate("c2", "保修期为二十四个月", dense_score=0.349)
        assert not gate_candidate(
            low, query, dense_min_score=0.35, lexical_anchor_coverage_threshold=0.4
        ).passed

    def test_bm25_lexical_path(self):
        query = "苹果汁含糖量是多少"
        candidate = _candidate("c1", "每 100 毫升苹果汁含糖量约为 10 克", bm25_rank=1)
        result = gate_candidate(
            candidate, query, dense_min_score=0.35, lexical_anchor_coverage_threshold=0.4
        )
        assert result.passed
        # 覆盖率不足时即使有 bm25 rank 也不通过
        weak = _candidate("c2", "会员权益说明", bm25_rank=1)
        assert not gate_candidate(
            weak, query, dense_min_score=0.35, lexical_anchor_coverage_threshold=0.4
        ).passed

    def test_strong_anchor_mismatch_rejects(self):
        query = "X100 保修期多久"
        candidate = _candidate("c1", "X200 的保修期为二十四个月", dense_score=0.99)
        result = gate_candidate(
            candidate, query, dense_min_score=0.35, lexical_anchor_coverage_threshold=0.4
        )
        assert not result.passed
        assert result.reason == "STRONG_ANCHOR_MISMATCH"

    def test_rrf_never_a_threshold(self):
        # rrf_score 不参与门控：低 rrf 高 dense 通过；高 rrf 低 dense 不通过
        query = "退款政策"
        strong = _candidate("c1", "七天无理由退货", dense_score=0.9)
        strong = Candidate(
            chunk_id=strong.chunk_id, content=strong.content,
            content_hash=strong.content_hash, document_id=strong.document_id,
            knowledge_base_id=strong.knowledge_base_id,
            index_version_id=strong.index_version_id, chunk_index=0,
            document_name="a", heading=None, dense_score=0.9, dense_rank=1,
            bm25_score=None, bm25_rank=None, rrf_score=0.001, fused_rank=1,
            matched_branches=1,
        )
        assert gate_candidate(
            strong, query, dense_min_score=0.35, lexical_anchor_coverage_threshold=0.4
        ).passed


class TestSelector:
    def _selection(self, candidates, query="保修政策是什么"):
        return select_evidence(
            candidates,
            query,
            dense_min_score=0.35,
            lexical_anchor_coverage_threshold=0.4,
            final_evidence_top_k=6,
            final_evidence_per_document=3,
        )

    def test_per_document_cap_and_top_k(self):
        candidates = [
            _candidate(
                f"c{i}", f"保修政策第 {i} 条，适用于所有产品",
                dense_score=0.9, document_id="doc-a",
            )
            for i in range(5)
        ]
        selection = self._selection(candidates)
        assert len(selection.selected) == 3  # 单文档上限 3
        reasons = {reason for _, reason in selection.dropped}
        assert DropReason.DOCUMENT_CAP in reasons
        assert [item.source_no for item in selection.selected] == [1, 2, 3]

    def test_evidence_top_k_limit(self):
        candidates = [
            _candidate(f"c{i}", f"政策条款 {i} 保修", dense_score=0.9, document_id=f"doc-{i}")
            for i in range(8)
        ]
        selection = self._selection(candidates)
        assert len(selection.selected) == 6
        assert any(
            reason == DropReason.EVIDENCE_TOP_K_LIMIT
            for _, reason in selection.dropped
        )

    def test_fused_order_preserved_sources_assigned(self):
        candidates = [
            _candidate("c1", "A 条款", dense_score=0.9),
            _candidate("c2", "B 条款", dense_score=0.5),
            _candidate("c3", "C 条款", dense_score=0.8),
        ]
        selection = self._selection(candidates)
        assert [item.candidate.chunk_id for item in selection.selected] == ["c1", "c2", "c3"]
        assert [item.source_no for item in selection.selected] == [1, 2, 3]

    def test_gate_failures_recorded(self):
        candidates = [
            _candidate("c1", "完全无关的内容", dense_score=0.1),
            _candidate("c2", "X100 保修", dense_score=0.9),
        ]
        selection = self._selection(candidates, query="X100 保修期")
        assert [item.candidate.chunk_id for item in selection.selected] == ["c2"]
        assert selection.dropped[0][1] in (
            DropReason.LOW_RELEVANCE,
            DropReason.STRONG_ANCHOR_MISMATCH,
        )

    def test_empty_candidates_not_answerable(self):
        selection = self._selection([])
        assert selection.selected == ()
        assert selection.dropped == ()
