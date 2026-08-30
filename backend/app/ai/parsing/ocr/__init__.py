"""PDF OCR sub-package (v1.5).

Public surface:
- stable error codes + :class:`OcrError` (``errors``)
- :class:`OcrEngine` protocol + :class:`OcrResult` (``base``)
- :class:`RapidOcrEngine` offline loader (``rapidocr_engine``)
- :class:`OcrCache` (``cache``)
- :class:`OcrPageResult` / :class:`OcrService` (``service``)
"""

from __future__ import annotations

from app.ai.parsing.ocr.base import OcrEngine, OcrResult
from app.ai.parsing.ocr.cache import OcrCache
from app.ai.parsing.ocr.errors import (
    OCR_IMAGE_LIMIT,
    OCR_LOW_QUALITY,
    OCR_NO_TEXT,
    OCR_PAGE_CORRUPT,
    OCR_PAGE_LIMIT,
    OCR_SERVICE_FAILED,
    OCR_TIMEOUT,
    OCR_UNAVAILABLE,
    OcrError,
)
from app.ai.parsing.ocr.rapidocr_engine import RapidOcrEngine
from app.ai.parsing.ocr.service import OcrPageResult, OcrService

__all__ = [
    "OCR_IMAGE_LIMIT",
    "OCR_LOW_QUALITY",
    "OCR_NO_TEXT",
    "OCR_PAGE_CORRUPT",
    "OCR_PAGE_LIMIT",
    "OCR_SERVICE_FAILED",
    "OCR_TIMEOUT",
    "OCR_UNAVAILABLE",
    "OcrError",
    "OcrEngine",
    "OcrResult",
    "OcrPageResult",
    "OcrService",
    "RapidOcrEngine",
    "OcrCache",
]
