"""Document ingestion pipeline: raw bytes -> stable parsed chunks (v0.5).

Decode -> normalize -> structure parse -> chunk -> stable IDs. Pure and
deterministic: the same input bytes and configuration always produce the same
chunk texts, hashes and Point IDs. No network, no secrets, no document text
logging here.
"""

from dataclasses import dataclass, field
from typing import Any

from app.ai.chunking.structure_aware import chunk_document
from app.ai.indexing.config import (
    CHUNK_STRATEGY,
    CHUNK_STRATEGY_VERSION,
    PARSER_VERSION,
    chunk_content_hash,
    chunk_point_id,
)
from app.ai.parsing import (
    EMPTY_DOCUMENT_TEXT,
    ParsedDocument,
    ParseError,
    decode_document_bytes,
    normalize_text,
    parse_markdown,
    parse_pdf,
    parse_txt,
)
from app.ai.parsing.ocr import OcrService

SOURCE_TYPE_BY_EXTENSION = {".txt": "txt", ".md": "markdown", ".pdf": "pdf"}


class ChunkPipelineError(Exception):
    """Pipeline failure carrying a safe failure stage/code.

    ``retryable`` marks transient OCR/engine conditions so the worker can retry
    the job instead of failing it permanently. Defaults to False (permanent).
    """

    def __init__(
        self, stage: str, code: str, safe_message: str, retryable: bool = False
    ) -> None:
        super().__init__(safe_message)
        self.stage = stage
        self.code = code
        self.safe_message = safe_message
        self.retryable = retryable


@dataclass(frozen=True)
class ParsedChunk:
    id: str
    chunk_index: int
    heading: str | None
    content: str
    content_hash: str
    char_count: int
    segment_type: str
    metadata_json: dict[str, Any]
    vector: list[float] | None = field(default=None, compare=False)
    page_start: int | None = None
    page_end: int | None = None


def _chunk_metadata(
    source_type: str, segment_type: str, heading_path: tuple[str, ...]
) -> dict[str, Any]:
    return {
        "source_type": source_type,
        "segment_type": segment_type,
        "heading_path": list(heading_path),
        "parser_version": PARSER_VERSION,
        "chunk_strategy": CHUNK_STRATEGY,
        "chunk_strategy_version": CHUNK_STRATEGY_VERSION,
    }


def parse_document_text(
    raw_bytes: bytes, source_type: str, ocr: OcrService | None = None
) -> ParsedDocument:
    """Decode + normalize + structure parse; raises ChunkPipelineError(PARSE)."""
    if source_type == "pdf":
        # PDF 为二进制，不走文本 decode；pdf_parser 内部负责 PARSE 失败映射
        return parse_pdf(raw_bytes, ocr=ocr)
    try:
        text = decode_document_bytes(raw_bytes)
    except ParseError as exc:
        raise ChunkPipelineError("PARSE", exc.code, exc.safe_message) from exc
    normalized = normalize_text(text)
    if not normalized.strip():
        raise ChunkPipelineError("PARSE", EMPTY_DOCUMENT_TEXT, "文档内容为空")
    if source_type == "markdown":
        return parse_markdown(normalized)
    return parse_txt(normalized)


def build_chunks(
    *,
    document_id: str,
    raw_bytes: bytes,
    source_type: str,
    config_hash: str,
    chunk_target: int,
    chunk_max: int,
    chunk_min: int,
    chunk_overlap: int,
    ocr: OcrService | None = None,
) -> list[ParsedChunk]:
    """Full deterministic pipeline for one document; stable IDs via UUIDv5."""
    parsed = parse_document_text(raw_bytes, source_type, ocr=ocr)
    specs = chunk_document(
        parsed,
        target=chunk_target,
        maximum=chunk_max,
        minimum=chunk_min,
        overlap=chunk_overlap,
    )
    if not specs:
        raise ChunkPipelineError("CHUNK", "NO_VALID_CHUNKS", "未产生有效的文档片段")
    chunks: list[ParsedChunk] = []
    for spec in specs:
        if not spec.content.strip():
            raise ChunkPipelineError("CHUNK", "EMPTY_CHUNK", "切块结果为空")
        if len(spec.content) > chunk_max:
            raise ChunkPipelineError("CHUNK", "CHUNK_TOO_LONG", "切块长度超出限制")
        content_hash = chunk_content_hash(spec.content)
        point_id = chunk_point_id(document_id, config_hash, spec.index, content_hash)
        chunks.append(
            ParsedChunk(
                id=point_id,
                chunk_index=spec.index,
                heading=spec.heading,
                content=spec.content,
                content_hash=content_hash,
                char_count=len(spec.content),
                segment_type=spec.segment_type,
                metadata_json=_chunk_metadata(
                    source_type, spec.segment_type, spec.heading_path
                ),
                page_start=spec.page_start,
                page_end=spec.page_end,
            )
        )
    return chunks
