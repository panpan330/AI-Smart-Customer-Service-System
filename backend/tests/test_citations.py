"""Sentence buffer citation validation tests (v0.7 §7.2)."""

import pytest

from app.ai.rag.citations import CitationValidationError, SentenceBuffer
from app.ai.rag.evidence import SelectedEvidence
from app.ai.retrieval.models import Candidate


def _evidence(source_no: int, content: str) -> SelectedEvidence:
    candidate = Candidate(
        chunk_id=f"chunk-{source_no}",
        content=content,
        content_hash=f"hash-{source_no}",
        document_id="doc-1",
        knowledge_base_id="kb-1",
        index_version_id="ver-1",
        chunk_index=source_no,
        document_name="a.txt",
        heading=None,
        dense_score=0.9,
        dense_rank=1,
        bm25_score=None,
        bm25_rank=None,
        rrf_score=0.5,
        fused_rank=source_no,
        matched_branches=1,
    )
    return SelectedEvidence(candidate=candidate, source_no=source_no)


def _buffer(max_chars: int = 600) -> SentenceBuffer:
    evidence = {
        1: _evidence(1, "型号 X100 的保修期为二十四个月，即 24 个月。"),
        2: _evidence(2, "每 100 毫升苹果汁含糖量约为 10 克。"),
    }
    return SentenceBuffer(evidence, max_chars=max_chars)


def _drain(buffer: SentenceBuffer, *deltas: str) -> list[str]:
    """feed 全部 delta 后 finish，返回合并的已校验句段。"""
    emitted: list[str] = []
    for delta in deltas:
        emitted.extend(buffer.feed(delta))
    emitted.extend(buffer.finish())
    return emitted


class TestSentenceBuffer:
    def test_citation_before_boundary(self):
        buffer = _buffer()
        assert _drain(buffer, "X100 保修期是 24 个月[S1]。") == [
            "X100 保修期是 24 个月[S1]。"
        ]

    def test_citation_after_boundary(self):
        buffer = _buffer()
        emitted = buffer.feed("保修期是 24 个月。[S1]")
        assert emitted == []  # 边界后的 [S1] 属于上一句，等待下一个非 citation 内容
        emitted = buffer.feed("下一句内容。")
        assert emitted == ["保修期是 24 个月。[S1]"]  # 无引用句被丢弃
        assert buffer.finish() == []

    def test_multiple_sentences_in_one_delta(self):
        buffer = _buffer()
        emitted = buffer.feed("保修 24 个月。[S1] 苹果汁 10 克。[S2]")
        assert emitted == ["保修 24 个月。[S1]"]
        assert buffer.finish() == ["苹果汁 10 克。[S2]"]

    def test_sentence_without_citation_dropped(self):
        buffer = _buffer()
        assert _drain(buffer, "没有任何引用的句子。有引用的句子 24 个月[S1]。") == [
            "有引用的句子 24 个月[S1]。"
        ]

    def test_unknown_source_id_dropped(self):
        buffer = _buffer()
        # 唯一句段因未知 Source ID 被丢弃：整个流无合法引用 → 终止
        with pytest.raises(CitationValidationError):
            _drain(buffer, "保修 24 个月[S9]。")

    def test_anchor_mismatch_dropped(self):
        buffer = _buffer()
        # 句段声称 25 个月但证据是 24 个月 → 数字错配丢弃，流终止
        with pytest.raises(CitationValidationError):
            _drain(buffer, "保修期是 25 个月[S1]。")

    def test_citation_number_not_an_anchor(self):
        buffer = _buffer()
        # [S1] 中的 1 不参与数字校验；句段只含证据内数字
        assert _drain(buffer, "保修期为 24 个月[S1]。") == ["保修期为 24 个月[S1]。"]

    def test_unbounded_buffer_too_long_terminates(self):
        buffer = _buffer(max_chars=20)
        with pytest.raises(CitationValidationError):
            buffer.feed("这是一个没有边界的超长内容" * 10)

    def test_finish_requires_at_least_one_valid_citation(self):
        buffer = _buffer()
        buffer.feed("没有任何引用的尾巴")
        with pytest.raises(CitationValidationError):
            buffer.finish()

    def test_trailing_fragment_validated_at_finish(self):
        buffer = _buffer()
        assert buffer.finish() == [] if False else _drain(buffer, "保修 24 个月[S1]") == [
            "保修 24 个月[S1]"
        ]

    def test_only_validated_sentences_are_emitted(self):
        buffer = _buffer()
        assert _drain(buffer, "错误数字 99 个月[S1]。正确 24 个月[S1]。") == [
            "正确 24 个月[S1]。"
        ]

    def test_used_source_ids_tracked(self):
        buffer = _buffer()
        _drain(buffer, "保修 24 个月[S1]。苹果汁 10 克[S2]。")
        assert buffer.used_source_ids == {1, 2}

    def test_cross_chunk_citation_supported(self):
        buffer = _buffer()
        assert _drain(buffer, "保修 24 个月且含糖 10 克[S1][S2]。") == [
            "保修 24 个月且含糖 10 克[S1][S2]。"
        ]

    def test_whitespace_insensitive_anchor(self):
        buffer = _buffer()
        # 查询锚点“24个月”（无空格）在证据“24 个月”（有空格）中匹配
        assert _drain(buffer, "保修 24个月[S1]。") == ["保修 24个月[S1]。"]
