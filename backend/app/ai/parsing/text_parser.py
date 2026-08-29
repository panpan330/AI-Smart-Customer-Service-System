"""TXT parsing, strict decoding and line-level normalization (v0.5).

Decode order is frozen: strict utf-8-sig, then strict gb18030 with quality
checks. `errors="ignore"` / `errors="replace"` are forbidden. Normalization
keeps structure (blank lines separate blocks) and never alters business
symbols; only ordinary intra-line whitespace is collapsed later per segment
type by the chunker.
"""

import re
import unicodedata
from dataclasses import dataclass

from app.ai.parsing.models import ParsedDocument, Segment

TEXT_DECODE_FAILED = "TEXT_DECODE_FAILED"
EMPTY_DOCUMENT_TEXT = "EMPTY_DOCUMENT_TEXT"

PARSER_VERSION = "text-structure-v1"

_GB_CONTROL_RATIO_LIMIT = 0.05
_GB_PRINTABLE_RATIO_MIN = 0.60
_BLANK_LINE_RE = re.compile(r"[ \t\f\v]*\n")
_LEADING_LIST_RE = re.compile(r"^\s*(?:[-*+]|\d{1,3}[.、])\s+")
_FAQ_QUESTION_RE = re.compile(r"^\s*(?:Q|问)\s*[:：]\s*(.+)$")
_FAQ_ANSWER_RE = re.compile(r"^\s*(?:A|答)\s*[:：]\s*(.+)$")


@dataclass(frozen=True)
class ParseError(Exception):
    """Permanent parse failure mapped to the PARSE failure stage."""

    code: str
    safe_message: str


def decode_document_bytes(raw: bytes) -> str:
    """Strict UTF-8 (BOM aware) then strict GB18030 with quality checks."""
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    text = _decode_gb18030_checked(raw)
    if text is None:
        raise ParseError(TEXT_DECODE_FAILED, "文档编码无法可靠识别")
    return text


def _decode_gb18030_checked(raw: bytes) -> str | None:
    try:
        text = raw.decode("gb18030")
    except UnicodeDecodeError:
        return None
    if "\ufffd" in text:
        return None
    if not text.strip():
        return text
    forbidden = 0
    printable = 0
    total = 0
    for ch in text:
        if ch in "\t\n\r":
            continue
        total += 1
        if ord(ch) < 0x20 or ord(ch) == 0x7F:
            forbidden += 1
        elif ch.isprintable():
            printable += 1
    if total and forbidden / total > _GB_CONTROL_RATIO_LIMIT:
        return None
    if total and printable / total < _GB_PRINTABLE_RATIO_MIN:
        return None
    return text


def normalize_text(text: str) -> str:
    """NFC + line endings + full-width space + trailing/blank-line cleanup.

    NFKC is intentionally NOT used: it would change the semantics of some
    business symbols (e.g. superscripts, composite forms).
    """
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u3000", " ")
    lines = [line.rstrip() for line in text.split("\n")]
    # 连续空行折叠为一个（保持段落边界）
    collapsed: list[str] = []
    pending_blank = False
    for line in lines:
        if not line.strip():
            pending_blank = True
            continue
        if pending_blank and collapsed and collapsed[-1] != "":
            collapsed.append("")
        pending_blank = False
        collapsed.append(line)
    if pending_blank and collapsed and collapsed[-1] != "":
        collapsed.append("")
    return "\n".join(collapsed).strip()


def _collapse_inline(text: str) -> str:
    return re.sub(r"[ \t]+", " ", text).strip()


def parse_txt(normalized: str, parser_version: str = PARSER_VERSION) -> ParsedDocument:
    """Split normalized TXT into paragraph/list/FAQ segments."""
    segments: list[Segment] = []
    blocks = [b.strip() for b in re.split(r"\n\s*\n", normalized) if b.strip()]
    for block in blocks:
        lines = block.split("\n")
        first = lines[0]
        q_match = _FAQ_QUESTION_RE.match(first)
        if q_match and len(lines) >= 2:
            segments.append(_faq_segment(lines))
            continue
        if _LEADING_LIST_RE.match(first) or any(
            _LEADING_LIST_RE.match(line) for line in lines[1:]
        ):
            segments.append(Segment("list", _collapse_inline(block)))
            continue
        segments.append(Segment("paragraph", _collapse_inline(block)))
    return ParsedDocument(
        source_type="txt", parser_version=parser_version, segments=tuple(segments)
    )


def _faq_segment(lines: list[str]) -> Segment:
    question = _FAQ_QUESTION_RE.match(lines[0]).group(1)  # type: ignore[union-attr]
    answer_lines: list[str] = []
    for line in lines[1:]:
        if _FAQ_ANSWER_RE.match(line) or line.strip():
            answer_lines.append(line)
    answer = _collapse_inline("\n".join(answer_lines))
    return Segment("faq", f"Q: {question}\nA: {answer}")
