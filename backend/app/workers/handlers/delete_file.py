"""Real DELETE handler: safely remove the exact stored file (v0.4)."""

from typing import Any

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


class DeleteFileHandler:
    operation = "DELETE"

    def __init__(self, storage: LocalDocumentStorage) -> None:
        self._storage = storage

    async def handle(
        self,
        job: DocumentJob,
        document: Document,
        ctx: Any,
    ) -> HandlerResult:
        # storage_key 只来自数据库；storage.delete 内部验证相对键并在 root 内
        try:
            await self._storage.delete(document.storage_key)
        except StorageValidationError as exc:
            raise PermanentJobError(
                "INVALID_STORAGE_KEY", "非法的存储键"
            ) from exc
        except OSError as exc:
            raise RetryableJobError(
                "STORAGE_IO_ERROR", "存储 IO 暂时失败"
            ) from exc
        # 文件不存在视为成功；不递归删除目录、不使用 glob
        return HandlerResult()
