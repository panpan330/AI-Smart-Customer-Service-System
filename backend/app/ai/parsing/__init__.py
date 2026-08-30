"""Strict decoding, normalization and structure parsing for TXT/Markdown.

No third-party document/RAG framework is used; everything here is standard
library code so every step of the ingestion chain stays explainable.
"""

from app.ai.parsing.markdown_parser import parse_markdown
from app.ai.parsing.models import ParsedDocument, Segment
from app.ai.parsing.pdf_parser import has_meaningful_text, parse_pdf
from app.ai.parsing.text_parser import (
    EMPTY_DOCUMENT_TEXT,
    TEXT_DECODE_FAILED,
    ParseError,
    decode_document_bytes,
    normalize_text,
    parse_txt,
)

__all__ = [
    "EMPTY_DOCUMENT_TEXT",
    "ParsedDocument",
    "ParseError",
    "Segment",
    "TEXT_DECODE_FAILED",
    "decode_document_bytes",
    "has_meaningful_text",
    "normalize_text",
    "parse_markdown",
    "parse_pdf",
    "parse_txt",
]
