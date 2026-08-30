"""Structure-aware recursive chunking (v0.5, frozen as `structure-recursive` v1).

Algorithm order: structure segments (heading/FAQ/code/table/paragraph/list) ->
sentence boundaries -> character hard window. Guarantees:

- every chunk is non-empty and its final content stays <= max chars;
- fragments shorter than `minimum` are merged with a compatible neighbour
  (same heading context, text-like types, merged length <= max);
- consecutive long pieces keep ~`overlap` chars of overlap (<= max always);
- chunk order is stable and indexes are consecutive from 0;
- heading paths are joined with " > " and included minimally (first chunk of
  a section only), table headers are preserved in every chunk of that table.
"""

import re
from dataclasses import dataclass

from app.ai.chunking.models import ChunkSpec
from app.ai.parsing.models import ParsedDocument, Segment

_TEXT_LIKE_TYPES = frozenset({"paragraph", "list", "quote", "faq"})
_SENTENCE_BOUNDARY_RE = re.compile(r"[。！？!?；;）)]")
_SENTENCE_START_RE = re.compile(r"[\u3002\uff01\uff1f!?；;]")


@dataclass(frozen=True)
class _Piece:
    segment_no: int
    segment_type: str
    heading_path: tuple[str, ...]
    heading: str | None
    header: str | None
    body: str
    page_start: int | None = None
    page_end: int | None = None


def _split_long_text(text: str, target: int, maximum: int, overlap: int) -> list[str]:
    """Split one long body into pieces of <= maximum with ~overlap continuity."""
    if len(text) <= maximum:
        return [text]
    pieces: list[str] = []
    start = 0
    while start < len(text):
        window_end = min(start + maximum, len(text))
        cut = _sentence_cut(text, start, window_end, target)
        pieces.append(text[start:cut])
        if cut >= len(text):
            break
        next_start = cut - overlap
        if next_start <= start:
            next_start = min(cut + 1, len(text))  # 防死循环；极窄窗口时前进
        start = next_start
    return pieces


def _sentence_cut(text: str, start: int, window_end: int, target: int) -> int:
    """Prefer a sentence boundary near `target`; fall back to the hard window."""
    search_from = max(start + 1, window_end - target)
    best = -1
    for match in _SENTENCE_BOUNDARY_RE.finditer(text, search_from, window_end):
        best = match.end()
    if best > start:
        return best
    # 中文分号/逗号等次级边界
    for idx in range(window_end - 1, search_from - 1, -1):
        if text[idx] in "，、；：":
            return idx + 1
    return window_end


def _compose(
    heading: str | None, header: str | None, body: str, maximum: int
) -> str:
    """Compose content with minimal context, dropping prefixes to stay <= max.

    Drop order is fixed: heading context first, then table header, then raw
    body (the body itself is always <= maximum from splitting).
    """
    if heading is not None:
        candidate = f"{heading}\n{body}"
        if len(candidate) <= maximum:
            if header is None:
                return candidate
            both = f"{heading}\n{header}\n{body}"
            if len(both) <= maximum:
                return both
            with_header = f"{header}\n{body}"
            return with_header if len(with_header) <= maximum else body
        if header is not None:
            with_header = f"{header}\n{body}"
            if len(with_header) <= maximum:
                return with_header
        return body
    if header is not None:
        candidate = f"{header}\n{body}"
        return candidate if len(candidate) <= maximum else body
    return body


def _table_parts(segment: Segment) -> tuple[str | None, str]:
    """Table convention: first line is the header; the rest are data rows."""
    lines = segment.text.split("\n")
    if len(lines) >= 2:
        return lines[0].strip(), "\n".join(lines[1:])
    return None, segment.text


def _pieces_for_segment(
    segment: Segment, segment_no: int, *, target: int, maximum: int, overlap: int
) -> list[_Piece]:
    heading = " > ".join(segment.heading_path) if segment.heading_path else None
    if segment.segment_type == "table":
        header, body = _table_parts(segment)
        body_max = max(1, maximum - (len(header) + 1 if header else 0))
        bodies = _split_long_text(body, min(target, body_max), body_max, overlap)
        return [
            _Piece(
                segment_no,
                "table",
                segment.heading_path,
                heading,
                header,
                b,
                segment.page_start,
                segment.page_end,
            )
            for b in bodies
        ]
    bodies = _split_long_text(segment.text, target, maximum, overlap)
    return [
        _Piece(
            segment_no,
            segment.segment_type,
            segment.heading_path,
            heading,
            None,
            b,
            segment.page_start,
            segment.page_end,
        )
        for b in bodies
    ]


def _merge_compatible(prev: _Piece, current: _Piece, maximum: int) -> bool:
    """Merge only text-like pieces with the same heading context and room."""
    if (
        prev.segment_type not in _TEXT_LIKE_TYPES
        or current.segment_type not in _TEXT_LIKE_TYPES
    ):
        return False
    if prev.heading_path != current.heading_path:
        return False
    composed = _compose(
        prev.heading, prev.header, prev.body + "\n" + current.body, maximum
    )
    return len(composed) <= maximum


def chunk_document(
    parsed: ParsedDocument,
    *,
    target: int,
    maximum: int,
    minimum: int,
    overlap: int,
) -> list[ChunkSpec]:
    """Chunk a parsed document with frozen invariants; stable across retries."""
    pieces: list[_Piece] = []
    for segment_no, segment in enumerate(parsed.segments):
        pieces.extend(
            _pieces_for_segment(
                segment, segment_no, target=target, maximum=maximum, overlap=overlap
            )
        )

    # 合并短片段（< minimum）：只与兼容的前一片段合并
    merged: list[_Piece] = []
    for piece in pieces:
        body_len = len(piece.body)
        if body_len < minimum and merged and _merge_compatible(merged[-1], piece, maximum):
            last = merged[-1]
            merged[-1] = _Piece(
                last.segment_no,
                last.segment_type,
                last.heading_path,
                last.heading,
                last.header,
                last.body + "\n" + piece.body,
                last.page_start if last.page_start is not None else piece.page_start,
                piece.page_end if piece.page_end is not None else last.page_end,
            )
            continue
        merged.append(piece)

    specs: list[ChunkSpec] = []
    for index, piece in enumerate(merged):
        content = _compose(piece.heading, piece.header, piece.body, maximum)
        specs.append(
            ChunkSpec(
                index=index,
                content=content,
                heading=piece.heading,
                segment_type=piece.segment_type,
                heading_path=piece.heading_path,
                segment_no=piece.segment_no,
                page_start=piece.page_start,
                page_end=piece.page_end,
            )
        )
    return specs
