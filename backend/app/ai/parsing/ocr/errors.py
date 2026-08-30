"""OCR failure codes and a controlled error type (v1.5).

The codes are stable, safe and never leak the underlying engine, command, path
or service address. Upstream maps them onto :class:`ChunkPipelineError` with
stage=``"PARSE"`` where ``retryable`` decides permanent-vs-retry.
"""

from __future__ import annotations

# ---- stable error codes (public contract) ----
OCR_UNAVAILABLE = "OCR_UNAVAILABLE"  # engine init failed / bundled model missing
OCR_TIMEOUT = "OCR_TIMEOUT"  # a page exceeded the per-page timeout (retryable)
OCR_SERVICE_FAILED = "OCR_SERVICE_FAILED"  # engine raised while recognizing
OCR_PAGE_CORRUPT = "OCR_PAGE_CORRUPT"  # page could not be rendered (permanent)
OCR_PAGE_LIMIT = "OCR_PAGE_LIMIT"  # document exceeds the page-count limit
OCR_IMAGE_LIMIT = "OCR_IMAGE_LIMIT"  # page image exceeds the size limit
OCR_LOW_QUALITY = "OCR_LOW_QUALITY"  # recognition yielded no usable text
OCR_NO_TEXT = "OCR_NO_TEXT"  # document has no native text and OCR empty


class OcrError(Exception):
    """A controlled OCR failure with a stable code and safe message."""

    def __init__(self, code: str, safe_message: str, retryable: bool = False) -> None:
        super().__init__(safe_message)
        self.code = code
        self.safe_message = safe_message
        self.retryable = retryable
