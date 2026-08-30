"""RapidOCR engine wrapper (v1.5).

Loads the bundled ``rapidocr`` (onnxruntime/CPU) engine lazily and reuses a
single process-wide instance across pages. Before the engine is constructed we
verify the bundled ONNX models exist locally; if any is missing we raise
``OCR_UNAVAILABLE`` **without attempting a network download**, so the application
never depends on a best-effort download at runtime.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import numpy as np

from app.ai.parsing.ocr import OCR_SERVICE_FAILED, OCR_UNAVAILABLE
from app.ai.parsing.ocr.base import OcrResult
from app.ai.parsing.ocr.errors import OcrError  # noqa: F401  (re-export)

RAPIDOCR_ENGINE = "rapidocr"
# Frozen against the validated install (model files ship with the wheel).
RAPIDOCR_ENGINE_VERSION = "3.9.2"

_MODEL_FILES = (
    "PP-OCRv6_det_small.onnx",
    "ch_ppocr_mobile_v2.0_cls_mobile.onnx",
    "PP-OCRv6_rec_small.onnx",
)

UNAVAILABLE_MESSAGE = "OCR 引擎无法初始化（识别模型缺失或环境异常），请联系管理员"
SERVICE_FAILED_MESSAGE = "OCR 识别暂时失败，请稍后重试"


def _bundled_model_dir() -> Path:
    import rapidocr

    return Path(rapidocr.__file__).resolve().parent / "models"


class RapidOcrEngine:
    """Lazily built, process-wide singleton RapidOCR engine."""

    _lock = threading.Lock()
    _instance: RapidOcrEngine | None = None

    def __init__(self) -> None:
        # The engine/model is only loaded on the first recognize() call, so a
        # text-only PDF (no missing pages) never pays the OCR init cost.
        self._rapidocr: Any | None = None
        self._model_checked = False
        self._lang = "ch"

    @classmethod
    def instance(cls) -> RapidOcrEngine:
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    @property
    def engine(self) -> str:
        return RAPIDOCR_ENGINE

    @property
    def engine_version(self) -> str:
        return RAPIDOCR_ENGINE_VERSION

    def _ensure_model(self) -> None:
        if not self._model_checked:
            model_dir = _bundled_model_dir()
            missing = [
                name for name in _MODEL_FILES if not (model_dir / name).exists()
            ]
            if missing:
                raise OcrError(
                    OCR_UNAVAILABLE, UNAVAILABLE_MESSAGE, retryable=False
                )
            self._model_checked = True
        if self._rapidocr is None:
            # Import lazily so TXT/MD/text-PDF never pay the import/model cost.
            from rapidocr import RapidOCR

            self._rapidocr = RapidOCR()

    def recognize(self, image: np.ndarray, lang: str) -> OcrResult:
        try:
            self._ensure_model()
            assert self._rapidocr is not None
            output = self._rapidocr(image)
            txts = output.txts
            scores = output.scores
        except OcrError:
            raise
        except Exception:
            # Never leak the underlying engine error or a traceback.
            raise OcrError(
                OCR_SERVICE_FAILED, SERVICE_FAILED_MESSAGE, retryable=True
            ) from None

        text = "\n".join(txts).strip() if txts else ""
        confidence = float(sum(scores) / len(scores)) if scores else None
        return OcrResult(
            text=text,
            confidence=confidence,
            engine=self.engine,
            engine_version=self.engine_version,
            lang=lang,
        )
