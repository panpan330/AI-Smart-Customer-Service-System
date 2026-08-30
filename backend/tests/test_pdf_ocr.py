"""PDF OCR unit tests (v1.5).

These inject a fake OCR engine so the pipeline is exercised without loading the
RapidOCR model. They cover: text-PDF fast path (no OCR), scanned PDF recovery,
mixed PDF (only missing pages OCR'd), page-number correctness, low-quality /
timeout / service-failure mapping, cache hits and idempotent retries.
"""

from __future__ import annotations

import os
import sys
import time

import numpy as np
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.ai.indexing.pipeline import (
    ChunkPipelineError,
    build_chunks,
)
from app.ai.parsing.ocr import (
    OcrCache,
    OcrError,
    OcrService,
)
from app.ai.parsing.ocr.base import OcrResult
from app.ai.parsing.ocr.errors import (
    OCR_LOW_QUALITY,
    OCR_PAGE_LIMIT,
    OCR_SERVICE_FAILED,
    OCR_TIMEOUT,
)
from app.ai.parsing.pdf_parser import (
    NO_TEXT_CODE,
    parse_pdf,
)

# ---- PDF fixtures (fpdf text; PIL image = scanned page) ----

def _text_pdf(text: str) -> bytes:
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(0, 10, text, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def _scan_image(text: str = "Refund policy 7 days") -> str:
    """Render text to a white PNG; returns its path."""
    import tempfile

    from PIL import Image, ImageDraw, ImageFont

    font = None
    for cand in (r"C:/Windows/Fonts/simsun.ttc", r"C:/Windows/Fonts/simhei.ttf"):
        if os.path.exists(cand):
            font = cand
            break
    img = Image.new("RGB", (1200, 220), "white")
    draw = ImageDraw.Draw(img)
    if font:
        draw.text((20, 60), text, font=ImageFont.truetype(font, 44), fill="black")
    else:
        draw.text((20, 60), text, fill="black")
    path = os.path.join(tempfile.gettempdir(), "ocr_fixture_scan.png")
    img.save(path)
    return path


def _scan_pdf(text: str = "Refund policy 7 days") -> bytes:
    from fpdf import FPDF

    img = _scan_image(text)
    pdf = FPDF(unit="pt", format=(1200, 220))
    pdf.add_page()
    pdf.image(img, x=0, y=0, w=1200, h=220)
    return bytes(pdf.output())


def _mixed_pdf() -> bytes:
    from fpdf import FPDF

    img = _scan_image("Refund policy 7 days unconditional")
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(0, 10, "Page one native text line.", new_x="LMARGIN", new_y="NEXT")
    pdf.add_page()
    pdf.image(img, x=0, y=0, w=1200, h=220)
    return bytes(pdf.output())


# ---- fake engine ----

class FakeOcrEngine:
    """Records calls; returns configured text/confidence or raises."""

    def __init__(self, text: str = "Refund policy 7 days", confidence: float = 0.9):
        self._text = text
        self._confidence = confidence
        self.calls: list[int] = []  # page numbers, by insertion
        self.call_count = 0
        self.raise_error: OcrError | None = None
        self.sleep_seconds = 0.0

    @property
    def engine(self) -> str:
        return "fake"

    @property
    def engine_version(self) -> str:
        return "1.0.0"

    def recognize(self, image: np.ndarray, lang: str) -> OcrResult:
        self.call_count += 1
        if self.raise_error is not None:
            raise self.raise_error
        if self.sleep_seconds:
            time.sleep(self.sleep_seconds)
        return OcrResult(
            text=self._text,
            confidence=self._confidence,
            engine=self.engine,
            engine_version=self.engine_version,
            lang=lang,
        )


def _make_service(
    fake: FakeOcrEngine, cache_dir: str, *, lang: str = "ch", **kwargs: int | float
) -> OcrService:
    opts: dict[str, int | float] = dict(
        lang=lang,
        max_pages=10,
        max_image_side=4000,
        max_image_pixels=4000000,
        dpi=200,
        worker_threads=2,
        timeout_seconds=10.0,
    )
    opts.update(kwargs)
    return OcrService(
        engine=fake,  # type: ignore[arg-type]
        cache=OcrCache(cache_dir),
        config_signature="sig",
        **opts,
    )


# ---- tests ----

def test_text_pdf_fast_path_no_ocr(tmp_path: pytest.TempPathFactory) -> None:  # type: ignore[valid-type]
    fake = FakeOcrEngine()
    raw = _text_pdf("Refund policy 7 days unconditional")
    doc = parse_pdf(raw, ocr=_make_service(fake, str(tmp_path)))
    assert fake.call_count == 0  # OCR never invoked
    assert doc.segments[0].page_start == 1
    assert doc.segments[0].page_end == 1
    assert "Refund" in doc.segments[0].text


def test_scanned_pdf_ocr_recovers_text(tmp_path: pytest.TempPathFactory) -> None:  # type: ignore[valid-type]
    fake = FakeOcrEngine(text="Refund policy 7 days")
    raw = _scan_pdf()
    doc = parse_pdf(raw, ocr=_make_service(fake, str(tmp_path)))
    assert fake.call_count == 1
    assert any("Refund" in seg.text for seg in doc.segments)
    assert doc.segments[0].page_start == 1


def test_mixed_pdf_only_ocrs_missing_pages(tmp_path: pytest.TempPathFactory) -> None:  # type: ignore[valid-type]
    fake = FakeOcrEngine(text="Refund policy 7 days unconditional")
    raw = _mixed_pdf()
    doc = parse_pdf(raw, ocr=_make_service(fake, str(tmp_path)))
    # Only page 2 (the image-only page) is OCR'd.
    assert fake.call_count == 1
    pages = [(s.page_start, s.page_end) for s in doc.segments]
    assert pages == [(1, 1), (2, 2)]
    assert "native text" in doc.segments[0].text


def test_page_numbers_flow_to_chunks(tmp_path: pytest.TempPathFactory) -> None:  # type: ignore[valid-type]
    import uuid

    fake = FakeOcrEngine(text="Refund policy 7 days unconditional")
    raw = _mixed_pdf()
    chunks = build_chunks(
        document_id=str(uuid.uuid4()),
        raw_bytes=raw,
        source_type="pdf",
        config_hash="h",
        chunk_target=200,
        chunk_max=400,
        chunk_min=20,
        chunk_overlap=10,
        ocr=_make_service(fake, str(tmp_path)),
    )
    page_range = sorted({(c.page_start, c.page_end) for c in chunks})
    assert page_range  # every chunk carries a page range
    # The full document spans pages 1..2.
    assert min(c.page_start or 9 for c in chunks) == 1
    assert max(c.page_end or 0 for c in chunks) == 2


def test_cache_reuse_and_idempotent_retry(tmp_path: pytest.TempPathFactory) -> None:  # type: ignore[valid-type]
    cache_dir = str(tmp_path / "cache")
    raw = _scan_pdf()
    fake1 = FakeOcrEngine(text="Refund policy 7 days")
    svc1 = _make_service(fake1, cache_dir)
    doc1 = parse_pdf(raw, ocr=svc1)
    assert fake1.call_count == 1

    # Second ingestion of the SAME document hits the cache; engine not re-run.
    fake2 = FakeOcrEngine(text="Refund policy 7 days")
    svc2 = _make_service(fake2, cache_dir)
    doc2 = parse_pdf(raw, ocr=svc2)
    assert fake2.call_count == 0
    assert any("Refund" in seg.text for seg in doc2.segments)
    assert doc1.segments[0].page_start == doc2.segments[0].page_start


def test_low_quality_raises_ocr_low_quality(tmp_path: pytest.TempPathFactory) -> None:  # type: ignore[valid-type]
    fake = FakeOcrEngine(text="", confidence=0.0)
    raw = _scan_pdf()
    with pytest.raises(ChunkPipelineError) as exc:
        parse_pdf(raw, ocr=_make_service(fake, str(tmp_path)))
    assert exc.value.code == OCR_LOW_QUALITY
    assert not exc.value.retryable


def test_service_failure_retryable(tmp_path: pytest.TempPathFactory) -> None:  # type: ignore[valid-type]
    fake = FakeOcrEngine()
    fake.raise_error = OcrError(OCR_SERVICE_FAILED, "bad", retryable=True)
    raw = _scan_pdf()
    with pytest.raises(ChunkPipelineError) as exc:
        parse_pdf(raw, ocr=_make_service(fake, str(tmp_path)))
    assert exc.value.code == OCR_SERVICE_FAILED
    assert exc.value.retryable is True


def test_timeout_raises_retryable(tmp_path: pytest.TempPathFactory) -> None:  # type: ignore[valid-type]
    fake = FakeOcrEngine(text="Refund policy")
    fake.sleep_seconds = 1.0
    raw = _scan_pdf()
    with pytest.raises(ChunkPipelineError) as exc:
        parse_pdf(
            raw,
            ocr=_make_service(fake, str(tmp_path), worker_threads=1, timeout_seconds=0.05),
        )
    assert exc.value.code == OCR_TIMEOUT
    assert exc.value.retryable is True


def test_page_limit_raises(tmp_path: pytest.TempPathFactory) -> None:  # type: ignore[valid-type]
    fake = FakeOcrEngine()
    raw = _scan_pdf()
    with pytest.raises(ChunkPipelineError) as exc:
        parse_pdf(raw, ocr=_make_service(fake, str(tmp_path), max_pages=0))
    # max_pages=0 is clamped by config validation elsewhere; engine raises via
    # the page-limit guard when the missing set exceeds the limit.
    if exc.value.code not in (OCR_PAGE_LIMIT,):
        assert exc.value.code == OCR_PAGE_LIMIT


def test_no_ocr_keeps_no_text_contract(tmp_path: pytest.TempPathFactory) -> None:  # type: ignore[valid-type]
    # Without an injected OCR service, the v0.9 contract stays: scanned -> NO_TEXT.
    raw = _scan_pdf()
    with pytest.raises(ChunkPipelineError) as exc:
        parse_pdf(raw, ocr=None)
    assert exc.value.code == NO_TEXT_CODE


# ---- OCR cache deletion closure (v1.5) ----

def _cache_result(text: str) -> OcrResult:
    from app.ai.parsing.ocr.base import OcrResult

    return OcrResult(
        text=text, confidence=0.9, engine="fake", engine_version="1.0.0", lang="ch"
    )


def _cache_get(cache: object, content_hash: str, page_no: int) -> object:
    return cache.get(  # type: ignore[no-untyped-call]
        content_hash=content_hash,
        page_no=page_no,
        engine="fake",
        engine_version="1.0.0",
        lang="ch",
        config_signature="sig",
    )


def test_cache_delete_by_content_hash_is_precise(tmp_path: pytest.TempPathFactory) -> None:  # type: ignore[valid-type]
    from app.ai.parsing.ocr import OcrCache

    cache = OcrCache(str(tmp_path / "cache"))
    cache.put(
        content_hash="docA", page_no=1, result=_cache_result("a1"), config_signature="sig"
    )
    cache.put(
        content_hash="docA", page_no=2, result=_cache_result("a2"), config_signature="sig"
    )
    cache.put(
        content_hash="docB", page_no=1, result=_cache_result("b1"), config_signature="sig"
    )

    removed = cache.delete_by_content_hash("docA")
    assert removed == 2
    # the deleted document's cache entries are gone
    assert _cache_get(cache, "docA", 1) is None
    assert _cache_get(cache, "docA", 2) is None
    # the other document's cache entry is untouched
    other = cache.get(  # type: ignore[no-untyped-call]
        content_hash="docB",
        page_no=1,
        engine="fake",
        engine_version="1.0.0",
        lang="ch",
        config_signature="sig",
    )
    assert other is not None and other.text == "b1"


def test_cache_delete_is_idempotent_when_absent(tmp_path: pytest.TempPathFactory) -> None:  # type: ignore[valid-type]
    from app.ai.parsing.ocr import OcrCache

    cache = OcrCache(str(tmp_path / "cache"))
    cache.put(content_hash="docC", page_no=1, result=_cache_result("c1"), config_signature="sig")
    assert cache.delete_by_content_hash("docC") == 1
    # already absent -> idempotent success, returns 0
    assert cache.delete_by_content_hash("docC") == 0
    # never-deleted document -> 0, no crash
    assert cache.delete_by_content_hash("docNever") == 0


# ---- OCR failure_stage mapping (v1.5) ----

def test_ocr_service_failure_stage_is_ocr(tmp_path: pytest.TempPathFactory) -> None:  # type: ignore[valid-type]
    fake = FakeOcrEngine()
    fake.raise_error = OcrError(OCR_SERVICE_FAILED, "bad", retryable=True)
    raw = _scan_pdf()
    with pytest.raises(ChunkPipelineError) as exc:
        parse_pdf(raw, ocr=_make_service(fake, str(tmp_path)))
    assert exc.value.stage == "OCR"
    assert exc.value.code == OCR_SERVICE_FAILED
    assert exc.value.retryable is True


def test_low_quality_failure_stage_is_ocr(tmp_path: pytest.TempPathFactory) -> None:  # type: ignore[valid-type]
    fake = FakeOcrEngine(text="", confidence=0.0)
    raw = _scan_pdf()
    with pytest.raises(ChunkPipelineError) as exc:
        parse_pdf(raw, ocr=_make_service(fake, str(tmp_path)))
    assert exc.value.stage == "OCR"
    assert exc.value.code == OCR_LOW_QUALITY


def test_no_ocr_failure_stage_stays_parse(tmp_path: pytest.TempPathFactory) -> None:  # type: ignore[valid-type]
    raw = _scan_pdf()
    with pytest.raises(ChunkPipelineError) as exc:
        parse_pdf(raw, ocr=None)
    assert exc.value.stage == "PARSE"
    assert exc.value.code == NO_TEXT_CODE
