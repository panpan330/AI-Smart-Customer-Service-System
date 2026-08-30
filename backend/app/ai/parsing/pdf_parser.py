"""PDF text extraction (v0.9).

Two distinct safe PARSE failures keep the API contract clear without leaking
any underlying pypdf exception, traceback or storage path:

- ``PDF_NO_TEXT`` — the document was read successfully but yields no
  meaningful extractable text (a scanned / image-only PDF).
- ``PDF_PARSE_FAILED`` — the document is encrypted, corrupt, or could not be
  read/decoded at all.

Both map to ``failure_stage="PARSE"``. Extraction relies on the pure-Python
``pypdf`` reader; no OCR, no multimodal, no RAG framework.

The public entry point ``parse_pdf`` returns a :class:`~app.ai.parsing.models.ParsedDocument`
whose ``source_type`` is ``"pdf"``. ``has_meaningful_text`` decides whether a
PDF carries extractable text after the same ``normalize_text`` pass used by
TXT/Markdown.
"""

from __future__ import annotations

import io
from typing import Literal

from pypdf import PdfReader

from app.ai.parsing.models import ParsedDocument, Segment
from app.ai.parsing.text_parser import normalize_text

PARSER_VERSION = "pdf-v1"
SOURCE_TYPE: Literal["pdf"] = "pdf"

NO_TEXT_CODE = "PDF_NO_TEXT"
NO_TEXT_MESSAGE = (
    "该 PDF 未包含可提取的文本内容（可能为扫描件或纯图片），"
    "暂不支持，如需解析请提供文档版或联系 OCR 处理"
)

PARSE_FAILED_CODE = "PDF_PARSE_FAILED"
PARSE_FAILED_MESSAGE = "该 PDF 无法读取或解析（可能已加密或损坏），请更换文件后重试"


def has_meaningful_text(text: str) -> bool:
    """True only when the normalized text contains at least one character."""
    return bool(normalize_text(text).strip())


def parse_pdf(raw_bytes: bytes) -> ParsedDocument:
    """Extract per-page text; raise ``ChunkPipelineError`` on any failure.

    ``pypdf`` is imported lazily on the first call. Reads that fail to open or
    decode the document (encrypted / corrupt / structural error) map to
    ``PDF_PARSE_FAILED``; a successfully-read document with no meaningful text
    maps to ``PDF_NO_TEXT``. The caller never sees the underlying library
    error message.
    """
    from app.ai.indexing.pipeline import ChunkPipelineError

    try:
        reader = PdfReader(io.BytesIO(raw_bytes))
        if reader.is_encrypted:
            raise ChunkPipelineError("PARSE", PARSE_FAILED_CODE, PARSE_FAILED_MESSAGE)
        pages = [page.extract_text() or "" for page in reader.pages]
    except ChunkPipelineError:
        raise
    except Exception:
        # 加密/损坏/解码/结构错误：无法读取文档本体 → 安全的解析失败
        raise ChunkPipelineError(
            "PARSE", PARSE_FAILED_CODE, PARSE_FAILED_MESSAGE
        ) from None

    combined = "\n\n".join(pages)
    if not has_meaningful_text(combined):
        # 读取成功但无有意义文本：扫描型/纯图片 PDF
        raise ChunkPipelineError("PARSE", NO_TEXT_CODE, NO_TEXT_MESSAGE)

    segments = tuple(
        Segment(segment_type="paragraph", text=part)
        for part in (normalize_text(page) for page in pages)
        if part.strip()
    )
    return ParsedDocument(
        source_type=SOURCE_TYPE,
        parser_version=PARSER_VERSION,
        segments=segments,
    )
