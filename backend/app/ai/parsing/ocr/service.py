"""OCR orchestration service (v1.5).

This service is the only caller of the OCR engine during indexing. It:

- renders only the PDF pages that lack a native text layer (see the parser);
- runs recognition on a **bounded** thread pool (``worker_threads``) with a
  per-page timeout, so a hostile/large/slow document cannot exhaust resources;
- enforces page-count and rendered-image size limits;
- consults and populates the on-disk cache keyed on content hash + page +
  engine + version + language + config signature;
- reports stable codes via :class:`OcrError` without leaking internals.

Recognition itself runs in this synchronous service; the async worker wraps the
whole PDF parse in ``asyncio.to_thread`` so the event loop is never blocked.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from typing import Any

import numpy as np

from app.ai.parsing.ocr import (
    OCR_IMAGE_LIMIT,
    OCR_PAGE_CORRUPT,
    OCR_PAGE_LIMIT,
    OCR_TIMEOUT,
)
from app.ai.parsing.ocr.base import OcrEngine
from app.ai.parsing.ocr.cache import OcrCache
from app.ai.parsing.ocr.errors import OcrError

_IMAGE_LIMIT_MESSAGE = "PDF 页面图像尺寸超出 OCR 限制"
_PAGE_LIMIT_MESSAGE = "PDF 页数超出 OCR 处理上限"
_PAGE_CORRUPT_MESSAGE = "PDF 页面无法渲染（可能已损坏）"
_TIMEOUT_MESSAGE = "OCR 识别超时，请稍后重试"


@dataclass(frozen=True)
class OcrPageResult:
    """One page's final text derived from OCR."""

    page_no: int  # 1-based
    text: str
    confidence: float | None
    engine: str
    engine_version: str
    used_cache: bool


class OcrService:
    def __init__(
        self,
        engine: OcrEngine,
        cache: OcrCache,
        *,
        lang: str,
        max_pages: int,
        max_image_side: int,
        max_image_pixels: int,
        dpi: int,
        worker_threads: int,
        timeout_seconds: float,
        config_signature: str,
    ) -> None:
        self._engine = engine
        self._cache = cache
        self._lang = lang
        self._max_pages = max_pages
        self._max_image_side = max_image_side
        self._max_image_pixels = max_image_pixels
        self._dpi = dpi
        self._timeout = timeout_seconds
        self._config_signature = config_signature
        self._max_workers = max(1, worker_threads)

    # ---- public API ----

    def recognize_pages(
        self, pdf_bytes: bytes, page_numbers: list[int], content_hash: str
    ) -> dict[int, OcrPageResult]:
        """OCR the given 1-based pages; returns results keyed by page number.

        Raises :class:`OcrError` for limit / corrupt / timeout conditions.
        """
        if len(page_numbers) > self._max_pages:
            raise OcrError(OCR_PAGE_LIMIT, _PAGE_LIMIT_MESSAGE, retryable=False)

        results: dict[int, OcrPageResult] = {}
        pending: dict[int, Any] = {}
        with ThreadPoolExecutor(max_workers=self._max_workers) as pool:
            for page_no in page_numbers:
                cached = self._cache.get(
                    content_hash=content_hash,
                    page_no=page_no,
                    engine=self._engine.engine,
                    engine_version=self._engine.engine_version,
                    lang=self._lang,
                    config_signature=self._config_signature,
                )
                if cached is not None:
                    results[page_no] = OcrPageResult(
                        page_no=page_no,
                        text=cached.text,
                        confidence=cached.confidence,
                        engine=cached.engine,
                        engine_version=cached.engine_version,
                        used_cache=True,
                    )
                    continue
                future = pool.submit(
                    self._recognize_one, pdf_bytes, page_no, content_hash
                )
                pending[page_no] = future

            for page_no, future in pending.items():
                try:
                    page_result = future.result(timeout=self._timeout)
                except FutureTimeout:
                    raise OcrError(OCR_TIMEOUT, _TIMEOUT_MESSAGE, retryable=True) from None
                except OcrError:
                    raise
                results[page_no] = page_result

        return results

    # ---- internals ----

    def _recognize_one(
        self, pdf_bytes: bytes, page_no: int, content_hash: str
    ) -> OcrPageResult:
        rendered = _render_page(pdf_bytes, page_no, self._dpi)
        if rendered is None:
            raise OcrError(OCR_PAGE_CORRUPT, _PAGE_CORRUPT_MESSAGE, retryable=False)
        image = _fit_image(
            rendered,
            max_side=self._max_image_side,
            max_pixels=self._max_image_pixels,
        )
        if image is None:
            raise OcrError(OCR_IMAGE_LIMIT, _IMAGE_LIMIT_MESSAGE, retryable=False)

        result = self._engine.recognize(image, self._lang)
        self._cache.put(
            content_hash=content_hash,
            page_no=page_no,
            result=result,
            config_signature=self._config_signature,
        )
        return OcrPageResult(
            page_no=page_no,
            text=result.text,
            confidence=result.confidence,
            engine=result.engine,
            engine_version=result.engine_version,
            used_cache=False,
        )


def _render_page(pdf_bytes: bytes, page_no: int, dpi: int) -> np.ndarray | None:
    """Render one PDF page (0-based internally) to an RGB ndarray."""
    try:
        import pymupdf

        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")  # type: ignore[no-untyped-call]
        page = doc[page_no - 1]
        pix = page.get_pixmap(dpi=dpi)
        if pix.n == 1:
            img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
                pix.height, pix.width
            )
            img = np.stack([img, img, img], axis=-1)
        else:
            img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
                pix.height, pix.width, pix.n
            )[:, :, :3]
        return img
    except Exception:
        return None


def _fit_image(
    image: np.ndarray, *, max_side: int, max_pixels: int
) -> np.ndarray | None:
    """Downscale a page image to the configured limits; None if impossible."""
    h, w = image.shape[:2]
    if h <= 0 or w <= 0:
        return None
    scale = 1.0
    if w > max_side or h > max_side:
        scale = min(scale, max_side / max(w, h))
    if w * h > max_pixels:
        scale = min(scale, (max_pixels / (w * h)) ** 0.5)
    if scale >= 1.0:
        return image
    from PIL import Image

    resized = Image.fromarray(image).resize((max(1, int(w * scale)), max(1, int(h * scale))))
    return np.asarray(resized)
