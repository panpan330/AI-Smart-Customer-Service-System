"""Line-based Markdown structure parser (v0.5).

Recognizes ATX headings (with heading path), paragraphs, lists, blockquotes,
fenced code blocks, pipe tables and FAQ pairs. Raw HTML is treated as plain
untrusted document text — never executed, rendered or interpreted as
instructions.
"""

import re

from app.ai.parsing.models import ParsedDocument, Segment
from app.ai.parsing.text_parser import PARSER_VERSION, _collapse_inline

_ATX_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_QUOTE_RE = re.compile(r"^\s*>\s?(.*)$")
_LIST_RE = re.compile(r"^\s*(?:[-*+]|\d{1,3}[.、])(?:\[[ xX]\])?\s+")
_TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_SEPARATOR_RE = re.compile(r"^\s*\|?[\s:|-]+\|?\s*$")
_FAQ_QUESTION_RE = re.compile(r"^\s*(?:Q|问)\s*[:：]\s*(.+)$")
_FAQ_ANSWER_RE = re.compile(r"^\s*(?:A|答)\s*[:：]\s*(.+)$")


def parse_markdown(normalized: str, parser_version: str = PARSER_VERSION) -> ParsedDocument:
    lines = normalized.split("\n")
    segments: list[Segment] = []
    heading_path: list[str] = []
    trailing_heading: tuple[str, ...] | None = None
    trailing_heading_text = ""

    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]

        # 围栏代码块：原样保留（含空行），不做行内折叠
        fence = _FENCE_RE.match(line)
        if fence:
            code_lines: list[str] = []
            i += 1
            while i < n and not _FENCE_RE.match(lines[i]):
                code_lines.append(lines[i])
                i += 1
            i += 1  # 跳过闭合围栏（或 EOF）
            segments.append(
                Segment("code", "\n".join(code_lines), tuple(heading_path))
            )
            continue

        # ATX 标题：更新 heading path（标题文本只作为上下文，不单独成段）
        heading = _ATX_HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            text = heading.group(2).strip()
            heading_path = heading_path[: level - 1] + [text]
            trailing_heading = tuple(heading_path)
            trailing_heading_text = text
            i += 1
            continue

        if not line.strip():
            trailing_heading = None
            i += 1
            continue

        # 表格：表头行 + 分隔行 + 数据行
        if _TABLE_ROW_RE.match(line) and i + 1 < n and _TABLE_SEPARATOR_RE.match(lines[i + 1]):
            header = line.strip()
            i += 2
            rows = [header]
            while i < n and _TABLE_ROW_RE.match(lines[i]) and lines[i].strip():
                rows.append(lines[i].strip())
                i += 1
            segments.append(
                Segment("table", "\n".join(rows), tuple(heading_path))
            )
            continue

        # 引用块
        if _QUOTE_RE.match(line):
            quote_lines: list[str] = []
            while i < n and _QUOTE_RE.match(lines[i]):
                quote_lines.append(_QUOTE_RE.match(lines[i]).group(1))  # type: ignore[union-attr]
                i += 1
            segments.append(
                Segment("quote", _collapse_inline("\n".join(quote_lines)), tuple(heading_path))
            )
            continue

        # 列表：连续列表行（含缩进续行）
        if _LIST_RE.match(line):
            list_lines = [line.strip()]
            i += 1
            while i < n and lines[i].strip():
                if _LIST_RE.match(lines[i]) or re.match(r"^\s{2,}\S", lines[i]):
                    list_lines.append(lines[i].strip())
                    i += 1
                else:
                    break
            segments.append(
                Segment("list", _collapse_inline("\n".join(list_lines)), tuple(heading_path))
            )
            continue

        # FAQ 对：Q 行 + A 行（尽量保持为一个语义单元）
        q_match = _FAQ_QUESTION_RE.match(line)
        if q_match:
            question = q_match.group(1).strip()
            i += 1
            answer_lines: list[str] = []
            while i < n and lines[i].strip():
                if _FAQ_ANSWER_RE.match(lines[i]):
                    answer_lines.append(_FAQ_ANSWER_RE.match(lines[i]).group(1).strip())  # type: ignore[union-attr]
                elif _FAQ_QUESTION_RE.match(lines[i]):
                    break
                else:
                    answer_lines.append(lines[i].strip())
                i += 1
            segments.append(
                Segment(
                    "faq",
                    f"Q: {_collapse_inline(question)}\n"
                    f"A: {_collapse_inline(' '.join(answer_lines))}",
                    tuple(heading_path),
                )
            )
            continue

        # 普通段落：连续非特殊行
        para_lines = [line.strip()]
        i += 1
        while i < n and lines[i].strip():
            table_start = (
                _TABLE_ROW_RE.match(lines[i])
                and i + 1 < n
                and _TABLE_SEPARATOR_RE.match(lines[i + 1])
            )
            if (
                _ATX_HEADING_RE.match(lines[i])
                or _FENCE_RE.match(lines[i])
                or _QUOTE_RE.match(lines[i])
                or _LIST_RE.match(lines[i])
                or _FAQ_QUESTION_RE.match(lines[i])
                or table_start
            ):
                break
            para_lines.append(lines[i].strip())
            i += 1
        segments.append(
            Segment("paragraph", _collapse_inline(" ".join(para_lines)), tuple(heading_path))
        )
        continue

    # 文档以标题结尾且无正文时，标题文本本身作为段落保留
    if trailing_heading and not segments:
        segments.append(
            Segment("paragraph", _collapse_inline(trailing_heading_text), trailing_heading)
        )
    return ParsedDocument(
        source_type="markdown", parser_version=parser_version, segments=tuple(segments)
    )
