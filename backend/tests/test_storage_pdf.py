"""Storage PDF sniffing tests (v0.9): magic-header acceptance vs rejection."""

import hashlib
from pathlib import Path

import pytest

from app.storage.local_document_storage import (
    LocalDocumentStorage,
    UnsupportedContentError,
)


def _root(tmp_path: Path) -> Path:
    return tmp_path / "storage" / "documents"


def _chunks(data: bytes, size: int = 70000):
    async def gen():
        for i in range(0, len(data), size):
            yield data[i : i + size]

    return gen()


def _real_pdf_bytes() -> bytes:
    """A tiny real PDF that starts with the %PDF- magic (binary content)."""
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(0, 10, "Refund policy", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


class TestPdfSniffing:
    async def test_pdf_with_magic_accepted(self, tmp_path):
        storage = LocalDocumentStorage(_root(tmp_path))
        data = _real_pdf_bytes()
        assert data.startswith(b"%PDF-")
        received = await storage.receive(
            _chunks(data), 10 * 1024 * 1024, extension=".pdf"
        )
        assert received.file_size == len(data)
        assert received.content_hash == hashlib.sha256(data).hexdigest()

    async def test_pdf_wrong_magic_rejected(self, tmp_path):
        storage = LocalDocumentStorage(_root(tmp_path))
        # 扩展名叫 .pdf，但内容开头不是 %PDF-
        with pytest.raises(UnsupportedContentError):
            await storage.receive(
                _chunks(b"not a pdf at all"), 1024 * 1024, extension=".pdf"
            )

    async def test_pdf_short_header_deferred_then_rejected(self, tmp_path):
        storage = LocalDocumentStorage(_root(tmp_path))
        # 头不足 5 字节时延迟判定；整个流结束仍无 %PDF- → 拒绝
        with pytest.raises(UnsupportedContentError):
            await storage.receive(
                _chunks(b"\x00\x00\x00\x00\x00\x00"), 1024 * 1024, extension=".pdf"
            )

    async def test_pdf_binary_content_not_rejected_for_nul(self, tmp_path):
        storage = LocalDocumentStorage(_root(tmp_path))
        data = b"%PDF-1.7\n" + b"\x00\x01\x02" + b"\nendstream"
        # 合法 %PDF- 头 + 含 NUL/二进制 → 接受（pdf 走宽松二进制流）
        received = await storage.receive(
            _chunks(data), 1024 * 1024, extension=".pdf"
        )
        assert received.file_size == len(data)

    async def test_txt_with_pdf_magic_still_rejected(self, tmp_path):
        storage = LocalDocumentStorage(_root(tmp_path))
        # 默认非 pdf 扩展名 → 仍是二进制签名拒绝（旧行为不变）
        with pytest.raises(UnsupportedContentError):
            await storage.receive(
                _chunks(b"%PDF-1.4\npayload"), 1024 * 1024
            )

    async def test_unknown_extension_text_path_unchanged(self, tmp_path):
        storage = LocalDocumentStorage(_root(tmp_path))
        data = b"plain text"
        received = await storage.receive(_chunks(data), 1024 * 1024)
        assert received.file_size == len(data)
