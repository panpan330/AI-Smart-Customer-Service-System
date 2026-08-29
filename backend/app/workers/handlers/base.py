"""Worker handler contracts: protocol, safe errors and structured results.

v0.5 registers the real INDEX handler and the upgraded DELETE handler in
production. Every safe error carries a stable code, a Chinese safe summary and
a failure stage (PARSE/CHUNK/EMBED/INDEX/DELETE); raw exceptions never leave
the handler.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from app.ai.indexing.pipeline import ParsedChunk
from app.db.models.document import Document
from app.db.models.document_job import DocumentJob


class RetryableJobError(Exception):
    """Temporary failure: schedule RETRY_WAIT with exponential backoff."""

    def __init__(self, code: str, safe_message: str, stage: str = "INDEX") -> None:
        super().__init__(safe_message)
        self.code = code
        self.safe_message = safe_message
        self.stage = stage


class PermanentJobError(Exception):
    """Non-retryable failure: mark the job FAILED and sync the document."""

    def __init__(self, code: str, safe_message: str, stage: str = "INDEX") -> None:
        super().__init__(safe_message)
        self.code = code
        self.safe_message = safe_message
        self.stage = stage


@dataclass
class HandlerResult:
    """Structured success result. INDEX fields are validated by the worker.

    `chunks` carries the parsed chunks (with vectors) so the worker can persist
    the MySQL rows inside the same final transaction that marks the document
    READY — MySQL stays consistent with Qdrant.
    """

    index_version_id: str | None = None
    chunk_count: int | None = None
    parser_version: str | None = None
    indexed_at: datetime | None = None
    chunks: tuple[ParsedChunk, ...] = ()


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
