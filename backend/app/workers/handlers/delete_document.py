"""Real DELETE handler (v0.5): Qdrant fan-out cleanup + exact file delete.

Frozen order: (1) read every known project collection from MySQL; (2) for each
collection, precisely filter-delete the document's points (missing collection
or zero points are idempotent success; schema/connection errors are never
silent); (3) delete the exact stored file (missing file = success). The
worker's final MySQL transaction deletes document_chunks and marks the
document DELETED only after all external steps succeeded.

Long multi-collection cleanup is protected by the same wall-clock
`LeaseHeartbeat` as INDEX: the lease is renewed every `lease_seconds / 4`
seconds, and ownership loss stops the fan-out before the next collection.
"""

import logging
from typing import Any

from app.ai.providers.vector_store import QdrantIndexError, QdrantVectorStore
from app.core.config import Settings
from app.db.models.document import Document
from app.db.models.document_job import DocumentJob
from app.storage.local_document_storage import (
    LocalDocumentStorage,
    StorageValidationError,
)
from app.workers.handlers.base import (
    HandlerResult,
    PermanentJobError,
    RetryableJobError,
)
from app.workers.heartbeat import LeaseHeartbeat

logger = logging.getLogger(__name__)


class DeleteDocumentHandler:
    operation = "DELETE"

    def __init__(
        self,
        storage: LocalDocumentStorage,
        *,
        vector_store: QdrantVectorStore,
        heartbeat_interval: float | None = None,
    ) -> None:
        self._storage = storage
        self._store = vector_store
        self._heartbeat_interval = heartbeat_interval

    async def handle(
        self,
        job: DocumentJob,
        document: Document,
        ctx: Any,
    ) -> HandlerResult:
        settings = ctx.get("settings")
        interval = self._heartbeat_interval
        if interval is None:
            lease_seconds = (
                settings.document_job_lease_seconds
                if isinstance(settings, Settings)
                else 60.0
            )
            interval = lease_seconds / 4.0
        renew = ctx.get("renew_lease")
        heartbeat = LeaseHeartbeat(
            renew if callable(renew) else _never_renew, interval
        )
        await heartbeat.start()
        try:
            known_collections = ctx.get("known_collections")
            collections: list[str] = []
            if callable(known_collections):
                try:
                    collections = await known_collections()
                except Exception as exc:
                    logger.warning(
                        "delete collection lookup failed: exception_type=%s",
                        type(exc).__name__,
                    )
                    raise RetryableJobError(
                        "DB_UNAVAILABLE", "数据库暂不可用", stage="DELETE"
                    ) from exc

            for collection in collections:
                if heartbeat.lost:
                    raise RetryableJobError(
                        "LEASE_LOST", "任务租约已失效", stage="DELETE"
                    )
                await self._clean_collection(document.id, collection)

            # 精确删除原文件（不存在视为成功）
            try:
                await self._storage.delete(document.storage_key)
            except StorageValidationError as exc:
                raise PermanentJobError(
                    exc.code, "非法的存储键", stage="DELETE"
                ) from exc
            except OSError as exc:
                raise RetryableJobError(
                    "STORAGE_IO_ERROR", "存储 IO 暂时失败", stage="DELETE"
                ) from exc
            return HandlerResult()
        finally:
            await heartbeat.stop()

    async def _clean_collection(self, document_id: str, collection: str) -> None:
        """Precise filter delete per collection; verify zero points remain."""
        try:
            if not await self._store.collection_exists(collection):
                # 不存在的 Collection 视为已清理（幂等）
                return
            await self._store.delete_document_points(document_id, collection)
            remaining = await self._store.count_document_points(
                document_id, collection
            )
        except QdrantIndexError as exc:
            if exc.retryable:
                raise RetryableJobError(
                    exc.code, exc.safe_message, stage="DELETE"
                ) from exc
            raise PermanentJobError(
                exc.code, exc.safe_message, stage="DELETE"
            ) from exc
        if remaining > 0:
            raise RetryableJobError(
                "QDRANT_DELETE_INCOMPLETE", "Qdrant 删除未完成", stage="DELETE"
            )


async def _never_renew() -> bool:
    return False
