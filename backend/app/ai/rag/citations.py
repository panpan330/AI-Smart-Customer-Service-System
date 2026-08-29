"""Incremental citation validation (v0.7 §7.2): sentence buffering and anchors.

Model tokens enter a sentence buffer; candidates for a boundary are
`。！？；.!?;\n`. Whitespace and `[S#]` right after a boundary belong to the
previous sentence, so a sentence is only finalized when the parser sees the
next non-citation content or the stream ends — both `事实[S1]。` and
`事实。[S1]` must work. Every finalized non-empty sentence must carry at
least one citation from the allowed set; unknown/malformed source IDs or
strong-anchor mismatches drop the sentence (never send it). A single
unbounded buffer beyond the max length terminates with
CITATION_VALIDATION_FAILED. Nothing is sent before validation.
"""

import re

from app.ai.rag.evidence import (
    SelectedEvidence,
    extract_strong_anchors,
    strong_anchors_preserved,
)

_SENTENCE_BOUNDARY = re.compile(r"[。！？；.!?;\n]")
_CITATION_RE = re.compile(r"\[S(\d+)\]")
_WHITESPACE = re.compile(r"\s+")


class CitationValidationError(Exception):
    """Stream must terminate; the unvalidated buffer is never sent."""

    def __init__(self, code: str = "CITATION_VALIDATION_FAILED") -> None:
        super().__init__(code)
        self.code = code


class SentenceBuffer:
    def __init__(
        self,
        evidence_by_source: dict[int, SelectedEvidence],
        *,
        max_chars: int,
    ) -> None:
        self._evidence = evidence_by_source
        self._allowed_ids = frozenset(evidence_by_source)
        self._max_chars = max_chars
        self._pending = ""
        self._used_source_ids: set[int] = set()
        self._emitted_count = 0

    @property
    def used_source_ids(self) -> set[int]:
        return set(self._used_source_ids)

    @property
    def emitted_count(self) -> int:
        return self._emitted_count

    def feed(self, delta: str) -> list[str]:
        """Accept one content delta; return validated sentences ready to send."""
        self._pending += delta
        emitted: list[str] = []
        while True:
            sentence = self._try_finalize_one()
            if sentence is None:
                break
            if sentence:
                emitted.append(sentence)
        return emitted

    def finish(self) -> list[str]:
        """Close the stream: finalize remaining buffered content."""
        emitted: list[str] = []
        while True:
            sentence = self._try_finalize_one()
            if sentence is None:
                break
            if sentence:
                emitted.append(sentence)
        remainder = self._pending
        if remainder.strip():
            self._pending = ""
            sentence = self._process_sentence(remainder)
            if sentence:
                emitted.append(sentence)
        if self._emitted_count == 0:
            raise CitationValidationError()
        return emitted

    # ---- internals ----

    def _try_finalize_one(self) -> str | None:
        """Finalize one complete sentence or return None (wait for more input)."""
        boundary = _SENTENCE_BOUNDARY.search(self._pending)
        if boundary is None:
            if len(self._pending) > self._max_chars:
                raise CitationValidationError()
            return None
        end = boundary.end()
        tail = self._pending[end:]
        # 边界后的连续空白与 [S#] 属于上一句；遇到第一个非 Citation 内容才封句
        position = 0
        while position < len(tail):
            if tail[position].isspace():
                position += 1
                continue
            citation = _CITATION_RE.match(tail, position)
            if citation is not None:
                position = citation.end()
                continue
            break
        if position >= len(tail):
            # tail 全部由空白/[S#] 组成：等待更多输入或流结束（finish 处理）
            if len(self._pending) > self._max_chars:
                raise CitationValidationError()
            return None
        sentence = self._pending[: end + position]
        self._pending = self._pending[end + position :]
        return self._process_sentence(sentence)

    def _process_sentence(self, sentence: str) -> str | None:
        """Validate one finalized sentence; None means drop (never send)."""
        citations = _CITATION_RE.findall(sentence)
        if not citations:
            return None
        source_ids = [int(raw) for raw in citations]
        if any(source_id not in self._allowed_ids for source_id in source_ids):
            return None
        # 数字/型号锚点校验：先移除 Citation 标记（序号绝不参与数字校验）
        body = _CITATION_RE.sub("", sentence)
        anchors = extract_strong_anchors(body)
        referenced = [self._evidence[sid] for sid in source_ids]
        for anchor in anchors:
            if not any(
                strong_anchors_preserved({anchor}, evidence.candidate.content)
                for evidence in referenced
            ):
                return None
        self._used_source_ids.update(source_ids)
        self._emitted_count += 1
        return sentence.rstrip()

def collapse_whitespace(text: str) -> str:
    """Collapse runs of whitespace to single spaces (citation snippets)."""
    return _WHITESPACE.sub(" ", text).strip()
