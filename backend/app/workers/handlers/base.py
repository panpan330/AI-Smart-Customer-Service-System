"""Worker handler contracts: protocol, safe errors and structured results.

v0.4 registers only DELETE in production. INDEX handlers exist solely in tests
or disposable integration scripts and are injected; the production package
never ships a fake/no-op index handler.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from app.db.models.document import Document
from app.db.models.document_job import DocumentJob


class RetryableJobError(Exception):
    """Temporary failure: schedule RETRY_WAIT with exponential backoff."""

    def __init__(self, code: str, safe_message: str) -> None:
        super().__init__(safe_message)
        self.code = code
        self.safe_message = safe_message


class PermanentJobError(Exception):
    """Non-retryable failure: mark the job FAILED and sync the document."""

    def __init__(self, code: str, safe_message: str) -> None:
        super().__init__(safe_message)
        self.code = code
        self.safe_message = safe_message


@dataclass
class HandlerResult:
    """Structured success result. INDEX fields are validated by the worker."""

    index_version_id: str | None = None
    chunk_count: int | None = None
    parser_version: str | None = None
    indexed_at: datetime | None = None


class DocumentJobHandler(Protocol):
    operation: str

    async def handle(
        self,
        job: DocumentJob,
        document: Document,
        ctx: Any,
    ) -> HandlerResult:
        """Process one claimed job; raise Retryable/PermanentJobError on failure."""
        ...
