"""PDF parser unit tests (v0.9): extraction + safe PARSE failures."""

import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.ai.indexing.pipeline import ChunkPipelineError
from app.ai.parsing.pdf_parser import (
    NO_TEXT_CODE,
    NO_TEXT_MESSAGE,
    PARSE_FAILED_CODE,
    PARSE_FAILED_MESSAGE,
    has_meaningful_text,
    parse_pdf,
)


def _text_pdf(text: str) -> bytes:
    """Build a 1-page text PDF via fpdf2 (Helvetica is ASCII-only)."""
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(0, 10, text, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def _blank_pdf() -> bytes:
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    return bytes(pdf.output())


def _encrypted_pdf(password: str) -> bytes:
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(0, 10, "Content", new_x="LMARGIN", new_y="NEXT")
    raw = bytes(pdf.output())
    import io

    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.append(io.BytesIO(raw))
    writer.encrypt(password)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _corrupt_pdf() -> bytes:
    return b"%PDF-1.7\nthis is not a real pdf"


def test_text_pdf_extracts_segments():
    doc = parse_pdf(_text_pdf("Refund policy 7 days unconditional return"))
    assert doc.source_type == "pdf"
    assert doc.parser_version == "pdf-v1"
    assert doc.text.strip()


def test_has_meaningful_text_whitespace():
    assert not has_meaningful_text("   ")
    assert not has_meaningful_text("\n\t")
    assert has_meaningful_text("退款政策")


def test_blank_pdf_raises_no_text():
    with pytest.raises(ChunkPipelineError) as exc:
        parse_pdf(_blank_pdf())
    assert exc.value.stage == "PARSE"
    assert exc.value.code == NO_TEXT_CODE
    assert exc.value.safe_message == NO_TEXT_MESSAGE


def test_corrupt_pdf_raises_parse_failed():
    with pytest.raises(ChunkPipelineError) as exc:
        parse_pdf(_corrupt_pdf())
    assert exc.value.stage == "PARSE"
    assert exc.value.code == PARSE_FAILED_CODE
    assert exc.value.safe_message == PARSE_FAILED_MESSAGE


def test_encrypted_pdf_raises_parse_failed():
    with pytest.raises(ChunkPipelineError) as exc:
        parse_pdf(_encrypted_pdf("secret"))
    assert exc.value.stage == "PARSE"
    assert exc.value.code == PARSE_FAILED_CODE


def test_pdf_through_pipeline_builds_chunks():
    import uuid

    from app.ai.indexing.pipeline import SOURCE_TYPE_BY_EXTENSION, build_chunks

    assert SOURCE_TYPE_BY_EXTENSION[".pdf"] == "pdf"
    chunks = build_chunks(
        document_id=str(uuid.uuid4()),
        raw_bytes=_text_pdf("Refund policy 7 days unconditional return"),
        source_type="pdf",
        config_hash="h",
        chunk_target=200,
        chunk_max=300,
        chunk_min=20,
        chunk_overlap=10,
    )
    assert chunks
    assert chunks[0].content.strip()


def test_pdf_parse_document_text_routes_pdf():
    from app.ai.indexing.pipeline import parse_document_text

    doc = parse_document_text(
        _text_pdf("Warranty covers 24 months"), "pdf"
    )
    assert doc.source_type == "pdf"
    assert doc.text.strip()


def test_failure_does_not_leak_bottom():
    for data in (_blank_pdf(), _corrupt_pdf(), _encrypted_pdf("x")):
        with pytest.raises(ChunkPipelineError) as exc:
            parse_pdf(data)
        message = str(exc.value)
        assert "Traceback" not in message
        assert "\\tmp\\" not in message
        assert "/tmp/" not in message
        assert "File " not in message
