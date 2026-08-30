"""PDF text extraction (v0.9) with OCR recovery for scanned pages (v1.5).

Two distinct safe PARSE failures keep the API contract clear without leaking
any underlying pypdf/OCR exception, traceback or storage path:

- ``PDF_NO_TEXT`` — document read successfully but yields no native text and no
  OCR engine is available (a scanned / image-only PDF).
- ``PDF_PARSE_FAILED`` — document is encrypted, corrupt, or could not be read.

With an :class:`~app.ai.parsing.ocr.OcrService` injected (async worker only),
pages that yield no native text are OCR'd; native-text pages keep the fast path
and never touch the OCR engine. Extraction relies on ``pypdf`` (native text)
and, per missing page, ``pymupdf`` + RapidOCR.

The public entry point ``parse_pdf`` returns a :class:`ParsedDocument` whose
segments carry 1-based ``page_start``/``page_end`` so chunking, Qdrant payload
and chunks table keep the correct page range.
"""

from __future__ import annotations

import hashlib
import io
from typing import Literal

from pypdf import PdfReader

from app.ai.parsing.models import ParsedDocument, Segment
from app.ai.parsing.ocr import OcrError, OcrService
from app.ai.parsing.ocr.errors import OCR_LOW_QUALITY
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

OCR_LOW_QUALITY_MESSAGE = (
    "OCR 未能识别出可用文本（识别质量过低或页面无文字），请检查清晰度后重试"
)


def has_meaningful_text(text: str) -> bool:
    """True only when the normalized text contains at least one character."""
    return bool(normalize_text(text).strip())


def parse_pdf(raw_bytes: bytes, ocr: OcrService | None = None) -> ParsedDocument:
    """Extract per-page text (+ OCR for pages without a text layer).

    ``ocr`` is optional and supplied only by the async index worker; when it is
    ``None`` (unit tests, no OCR) the behaviour stays the v0.9 contract. Native
    text pages are never sent to the OCR engine.
    """
    from app.ai.indexing.pipeline import ChunkPipelineError

    try:
        reader = PdfReader(io.BytesIO(raw_bytes))
        if reader.is_encrypted:
            raise ChunkPipelineError("PARSE", PARSE_FAILED_CODE, PARSE_FAILED_MESSAGE)
        page_texts = [page.extract_text() or "" for page in reader.pages]
    except ChunkPipelineError:
        raise
    except Exception:
        raise ChunkPipelineError("PARSE", PARSE_FAILED_CODE, PARSE_FAILED_MESSAGE) from None

    missing = [
        page_no
        for page_no, text in enumerate(page_texts, 1)
        if not has_meaningful_text(text)
    ]

    if missing and ocr is not None:
        doc_hash = _document_content_hash(raw_bytes)
        page_texts = _apply_ocr(page_texts, missing, raw_bytes, doc_hash, ocr)

    combined = "\n\n".join(page_texts)
    if not has_meaningful_text(combined):
        if missing and ocr is not None:
            # OCR ran but produced no usable text on any page.
            raise ChunkPipelineError(
                "OCR", OCR_LOW_QUALITY, OCR_LOW_QUALITY_MESSAGE
            )
        raise ChunkPipelineError("PARSE", NO_TEXT_CODE, NO_TEXT_MESSAGE)

    segments: list[Segment] = []
    for page_no, page in enumerate(page_texts, 1):
        normalized = normalize_text(page)
        if normalized.strip():
            segments.append(
                Segment(
                    segment_type="paragraph",
                    text=normalized,
                    page_start=page_no,
                    page_end=page_no,
                )
            )
    return ParsedDocument(
        source_type=SOURCE_TYPE,
        parser_version=PARSER_VERSION,
        segments=tuple(segments),
    )


def _apply_ocr(
    page_texts: list[str],
    missing: list[int],
    raw_bytes: bytes,
    doc_hash: str,
    ocr: OcrService,
) -> list[str]:
    try:
        results = ocr.recognize_pages(raw_bytes, missing, doc_hash)
    except OcrError as exc:
        from app.ai.indexing.pipeline import ChunkPipelineError

        raise ChunkPipelineError(
            "OCR", exc.code, exc.safe_message, retryable=exc.retryable
        ) from None

    updated = list(page_texts)
    for page_no, res in results.items():
        if has_meaningful_text(res.text):
            updated[page_no - 1] = res.text
    return updated


def _document_content_hash(raw_bytes: bytes) -> str:
    """Stable document-level hash used as an OCR cache key component."""
    return hashlib.sha256(raw_bytes).hexdigest()
