"""Document use cases: streaming upload with compensation, list/detail, retry, idempotent delete."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Callable
from datetime import datetime
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import (
    DocumentNotFoundError,
    DocumentNotRetryableError,
    DuplicateDocumentError,
    InvalidResourceStateError,
    KnowledgeBaseNotFoundError,
    StorageUnavailableError,
    UnsupportedFileTypeError,
)
from app.db.models.user import utc_now
from app.repositories.document_job_repository import DocumentJobRepository
from app.repositories.document_repository import DocumentRepository
from app.repositories.knowledge_base_repository import KnowledgeBaseRepository
from app.schemas.document import (
    DeleteResponseData,
    DocumentDetail,
    DocumentListOut,
    RetryResponseData,
    UploadResponseData,
    build_document_detail,
    build_document_list_out,
    build_upload_document_out,
    build_upload_job_out,
)
from app.storage.local_document_storage import (
    ALLOWED_EXTENSIONS,
    MIME_BY_EXT,
    EmptyFileError,
    LocalDocumentStorage,
    StorageValidationError,
    UnsupportedContentError,
    sanitize_display_name,
    storage_key_for,
)
from app.storage.local_document_storage import (
    FileTooLargeError as StorageFileTooLargeError,
)

_DUPLICATE_DOCUMENT_MARKER = "uk_documents_kb_active_hash"


def normalize_extension(filename: str) -> str:
    """Return the normalized lower-case dotted extension or raise 415."""
    lower = filename.lower()
    for ext in ALLOWED_EXTENSIONS:
        if lower.endswith(ext):
            return ext
    raise UnsupportedFileTypeError()


def _is_duplicate_document(exc: IntegrityError) -> bool:
    orig = exc.orig
    if orig is None:
        return False
    message = str(orig).lower()
    return ("1062" in message or "duplicate" in message) and (
        _DUPLICATE_DOCUMENT_MARKER in message
    )


def _idempotency_key(
    document_id: str, operation: str, target_id: str | None, generation: int
) -> str:
    target = target_id or "unbound"
    return f"document:{document_id}:{operation}:{target}:run:{generation}"


class DocumentService:
    def __init__(
        self,
        session: AsyncSession,
        storage: LocalDocumentStorage,
        *,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._session = session
        self._storage = storage
        self._kb_repo = KnowledgeBaseRepository(session)
        self._doc_repo = DocumentRepository(session)
        self._job_repo = DocumentJobRepository(session)
        self._session_factory = session_factory
        self._clock = clock

    # ---- upload ----

    async def upload(
        self,
        *,
        admin_user_id: str,
        knowledge_base_id: str,
        filename: str,
        chunks: AsyncIterator[bytes],
        max_bytes: int,
        max_attempts: int,
    ) -> UploadResponseData:
        extension = normalize_extension(filename)
        # 预检（不持有长事务）
        kb = await self._kb_repo.get(knowledge_base_id)
        if kb is None:
            raise KnowledgeBaseNotFoundError()
        if kb.status != "ACTIVE":
            raise InvalidResourceStateError()
        try:
            received = await self._storage.receive(chunks, max_bytes, extension=extension)
        except StorageValidationError as exc:
            mapped = self._map_storage_error(exc)
            raise mapped from exc

        document_id = str(uuid.uuid4())
        storage_key = storage_key_for(knowledge_base_id, document_id, extension)
        display_name = sanitize_display_name(filename, extension)
        mime_type = MIME_BY_EXT[extension]
        now = self._clock()
        first_key = _idempotency_key(document_id, "index", None, 1)

        # 事务：锁定知识库并复核 ACTIVE
        locked = await self._kb_repo.lock(knowledge_base_id)
        if locked is None or locked.status != "ACTIVE":
            await self._session.rollback()
            await self._storage.cleanup_temp(received.temp_path)
            if locked is None:
                raise KnowledgeBaseNotFoundError()
            raise InvalidResourceStateError()

        try:
            doc = await self._doc_repo.create(
                document_id=document_id,
                knowledge_base_id=knowledge_base_id,
                uploaded_by=admin_user_id,
                original_name=display_name,
                file_extension=extension,
                mime_type=mime_type,
                file_size=received.file_size,
                storage_key=storage_key,
                content_hash=received.content_hash,
            )
            job = await self._job_repo.create_job(
                document_id=doc.id,
                operation="INDEX",
                idempotency_key=first_key,
                max_attempts=max_attempts,
                target_index_version_id=None,
                available_at=now,
            )
            await self._session.flush()  # 哈希唯一约束验证点（移动前）
        except IntegrityError as exc:
            await self._session.rollback()
            await self._storage.cleanup_temp(received.temp_path)
            if _is_duplicate_document(exc):
                raise DuplicateDocumentError() from exc
            raise

        # 原子移动 + 提交
        try:
            await self._storage.commit(received.temp_path, storage_key)
            await self._session.commit()
        except BaseException as exc:
            await self._reconcile_after_commit_failure(
                exc, document_id, storage_key, received.temp_path
            )
        return UploadResponseData(
            document=build_upload_document_out(doc),
            job=build_upload_job_out(job),
        )

    async def _reconcile_after_commit_failure(
        self,
        exc: BaseException,
        document_id: str,
        storage_key: str,
        temp_path: object,
    ) -> None:
        """6.4.7: never delete a possibly-committed final file blindly."""
        try:
            await self._session.rollback()
        except Exception:
            pass
        await self._storage.cleanup_temp(temp_path)  # type: ignore[arg-type]
        if self._session_factory is None:
            # 无法复核：保留现场并安全失败
            raise StorageUnavailableError() from exc
        try:
            async with self._session_factory() as new_session:
                doc = await DocumentRepository(new_session).get(document_id)
                final_exists = await self._storage.exists(storage_key)
        except Exception:
            raise StorageUnavailableError() from exc
        if doc is None:
            # 明确未提交：清理本次正式文件
            await self._storage.delete(storage_key)
            raise exc
        if final_exists and doc.status == "PROCESSING" and doc.storage_key == storage_key:
            # 已提交且文件一致：按已接收处理（保留现场）；
            # 取消不得被吞掉，但须在完成受控补偿/结果确认后再重新抛出
            if isinstance(exc, asyncio.CancelledError):
                raise exc
            return
        # 记录存在但字段/文件不一致，或无法确认：保留现场并安全失败
        raise StorageUnavailableError() from exc

    def _map_storage_error(self, exc: StorageValidationError) -> Exception:
        from app.core.errors import AppError, FileTooLargeError

        if isinstance(exc, StorageFileTooLargeError):
            return FileTooLargeError()
        if isinstance(exc, UnsupportedContentError):
            return UnsupportedFileTypeError()
        if isinstance(exc, EmptyFileError):
            # 空文件 → 422 VALIDATION_ERROR（field 指向 file）
            return AppError(
                "VALIDATION_ERROR",
                "文件内容为空",
                status_code=422,
                retryable=False,
                details={"fields": [{"field": "file", "reason": "empty_file"}]},
            )
        return StorageUnavailableError()

    # ---- query ----

    async def list_documents(
        self, knowledge_base_id: str, page: int, page_size: int, status: str | None
    ) -> tuple[list[DocumentListOut], dict[str, Any]]:
        kb = await self._kb_repo.get(knowledge_base_id)
        if kb is None:
            raise KnowledgeBaseNotFoundError()
        total = await self._doc_repo.count(knowledge_base_id, status)
        docs = await self._doc_repo.list_page(
            knowledge_base_id, status, page_size, (page - 1) * page_size
        )
        items = [build_document_list_out(d) for d in docs]
        total_pages = (total + page_size - 1) // page_size if total > 0 else 0
        meta = {
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": total_pages,
        }
        return items, meta

    async def get(self, document_id: str) -> DocumentDetail:
        doc = await self._doc_repo.get(document_id)
        if doc is None:
            raise DocumentNotFoundError()
        recent_job = await self._doc_repo.recent_job(document_id)
        return build_document_detail(doc, recent_job)

    # ---- retry ----

    async def retry(
        self, document_id: str, max_attempts: int
    ) -> RetryResponseData:
        doc = await self._doc_repo.lock(document_id)
        if doc is None:
            await self._session.rollback()
            raise DocumentNotFoundError()
        now = self._clock()
        if doc.status == "FAILED":
            target = await self._last_failed_target(document_id)
            generation = (
                await self._job_repo.count_jobs(document_id, "INDEX") + 1
            )
            doc.status = "PROCESSING"
            doc.failure_stage = None
            doc.error_code = None
            doc.error_message = None
            job = await self._job_repo.create_job(
                document_id=document_id,
                operation="INDEX",
                idempotency_key=_idempotency_key(
                    document_id, "index", target, generation
                ),
                max_attempts=max_attempts,
                target_index_version_id=target,
                available_at=now,
            )
        elif doc.status == "DELETE_FAILED":
            generation = (
                await self._job_repo.count_jobs(document_id, "DELETE") + 1
            )
            doc.status = "DELETING"
            doc.failure_stage = None
            doc.error_code = None
            doc.error_message = None
            job = await self._job_repo.create_job(
                document_id=document_id,
                operation="DELETE",
                idempotency_key=_idempotency_key(
                    document_id, "delete", None, generation
                ),
                max_attempts=max_attempts,
                target_index_version_id=None,
                available_at=now,
            )
        else:
            await self._session.rollback()
            raise DocumentNotRetryableError()
        await self._session.commit()
        return RetryResponseData(
            document=build_upload_document_out(doc),
            job=build_upload_job_out(job),
        )

    async def _last_failed_target(self, document_id: str) -> str | None:
        job = await self._job_repo.last_failed_job(document_id, "INDEX")
        return job.target_index_version_id if job is not None else None

    # ---- idempotent delete ----

    async def delete(
        self, document_id: str, max_attempts: int
    ) -> DeleteResponseData | None:
        """Returns None when the document is already DELETED (204)."""
        doc = await self._doc_repo.lock(document_id)
        if doc is None:
            await self._session.rollback()
            raise DocumentNotFoundError()
        now = self._clock()
        if doc.status == "DELETED":
            await self._session.rollback()
            return None
        if doc.status == "DELETE_FAILED":
            await self._session.rollback()
            raise DocumentNotRetryableError()
        if doc.status == "DELETING":
            job = await self._job_repo.active_delete_job(document_id)
            if job is None:
                generation = (
                    await self._job_repo.count_jobs(document_id, "DELETE") + 1
                )
                job = await self._job_repo.create_job(
                    document_id=document_id,
                    operation="DELETE",
                    idempotency_key=_idempotency_key(
                        document_id, "delete", None, generation
                    ),
                    max_attempts=max_attempts,
                    target_index_version_id=None,
                    available_at=now,
                )
            await self._session.commit()
            return DeleteResponseData(
                document_id=document_id, status="deleting", job_id=job.id
            )
        # PROCESSING / READY / FAILED -> DELETING
        await self._job_repo.cancel_pending_jobs(document_id, now)
        generation = await self._job_repo.count_jobs(document_id, "DELETE") + 1
        doc.status = "DELETING"
        job = await self._job_repo.create_job(
            document_id=document_id,
            operation="DELETE",
            idempotency_key=_idempotency_key(
                document_id, "delete", None, generation
            ),
            max_attempts=max_attempts,
            target_index_version_id=None,
            available_at=now,
        )
        await self._session.commit()
        return DeleteResponseData(
            document_id=document_id, status="deleting", job_id=job.id
        )
