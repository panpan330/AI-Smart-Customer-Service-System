"""OCR provider interface (v1.5).

A provider knows how to turn one rendered page image (RGB ndarray) into text and
a confidence. The concrete engine is hidden behind this Protocol so the pipeline
can be unit-tested with a fake provider and no model download.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass(frozen=True)
class OcrResult:
    text: str
    confidence: float | None
    engine: str
    engine_version: str
    lang: str


class OcrEngine(Protocol):
    """A lazy, reusable OCR engine instance."""

    @property
    def engine(self) -> str:
        """Engine name, e.g. ``"rapidocr"``."""

    @property
    def engine_version(self) -> str:
        """Frozen engine version string (cache key component)."""

    def recognize(self, image: np.ndarray, lang: str) -> OcrResult:
        """Recognize text in a rendered page image; raise OcrError on failure."""
