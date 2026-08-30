"""MySQL-persistent document worker: recovery, lease claim, fence-protected state machine.

v0.5 registers the real INDEX and upgraded DELETE handlers. INDEX jobs without
a bound target_index_version_id are never claimed; unbound v0.4 uploads stay
PENDING until `ensure_current_index` binds them at startup.

Every external step (parse/embed/Qdrant/file) happens in a handler; the
worker's final MySQL transaction is the only place chunks are persisted and
the document is marked READY/DELETED — MySQL can never claim success the
handlers did not achieve, and stale workers cannot write success after losing
their lease.
"""

import logging
import uuid
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta

import anyio
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.indexing.pipeline import ParsedChunk
from app.core.config import Settings
from app.db.models.document import Document
from app.db.models.document_chunk import DocumentChunk
from app.db.models.document_job import DocumentJob
from app.db.models.user import utc_now
from app.repositories.document_chunk_repository import DocumentChunkRepository
from app.repositories.document_job_repository import DocumentJobRepository
from app.repositories.document_repository import DocumentRepository
from app.repositories.index_version_repository import IndexVersionRepository
from app.storage.local_document_storage import LocalDocumentStorage
from app.workers.handlers.base import (
    DocumentJobHandler,
    HandlerResult,
    PermanentJobError,
    RetryableJobError,
)

logger = logging.getLogger(__name__)

_DELETING_STATES = ("DELETING", "DELETE_FAILED", "DELETED")
_DELETE_OPERATION = "DELETE"
_STAGE_BY_OPERATION = {"INDEX": "INDEX", "DELETE": "DELETE"}


class DocumentWorker:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        storage: LocalDocumentStorage,
        handlers: Sequence[DocumentJobHandler],
        *,
        clock: Callable[[], datetime] = utc_now,
        worker_id: str | None = None,
    ) -> None:
        self._factory = session_factory
        self._settings = settings
        self._storage = storage
        self._handlers: dict[str, DocumentJobHandler] = {
            handler.operation: handler for handler in handlers
        }
        self._clock = clock
        self._worker_id = worker_id or f"worker-{uuid.uuid4().hex[:8]}"

    async def run_once(self) -> int:
        """One recovery + claim + process round; returns the number of claimed jobs."""
        now = self._clock()
        await self._recover(now)
        jobs = await self._claim(now)
        if jobs:
            async with anyio.create_task_group() as tg:
                for job in jobs:
                    tg.start_soon(self._process_job, job.id, job.lease_owner or "")
        return len(jobs)

    # ---- recovery ----

    async def _recover(self, now: datetime) -> None:
        async with self._factory() as session:
            job_repo = DocumentJobRepository(session)
            doc_repo = DocumentRepository(session)
            await job_repo.promote_due_retries(now)
            expired = await job_repo.recover_expired_running(now)
            for job in expired:
                doc = await doc_repo.get(job.document_id)
                await self._recover_job(job_repo, job, doc, now)
            await session.commit()

    async def _recover_job(
        self,
        job_repo: DocumentJobRepository,
        job: DocumentJob,
        doc: Document | None,
        now: datetime,
    ) -> None:
        # 过期 INDEX 遇到删除中/已删除文档：直接 CANCELLED，绝不倒退文档状态
        if (
            job.operation == "INDEX"
            and doc is not None
            and doc.status in _DELETING_STATES
        ):
            job.status = "CANCELLED"
            job.finished_at = now
            job.lease_owner = None
            job.lease_expires_at = None
            return
        attempt = job.attempt_count or 0
        if attempt < job.max_attempts:
            # 恢复不增加 attempt_count，清空旧租约
            job.status = "PENDING"
            job.lease_owner = None
            job.lease_expires_at = None
            return
        # 达到上限：FAILED 并按 operation 同步文档（终态，不倒退）
        job.status = "FAILED"
        job.finished_at = now
        job.last_error_code = "ATTEMPT_LIMIT"
        job.last_error_message = "达到最大尝试次数"
        job.lease_owner = None
        job.lease_expires_at = None
        if doc is None:
            return
        stage = _STAGE_BY_OPERATION.get(job.operation, "INDEX")
        if job.operation == "INDEX" and doc.status == "PROCESSING":
            doc.status = "FAILED"
            doc.failure_stage = stage
            doc.error_code = "ATTEMPT_LIMIT"
            doc.error_message = "达到最大尝试次数"
        elif job.operation == _DELETE_OPERATION and doc.status == "DELETING":
            doc.status = "DELETE_FAILED"
            doc.failure_stage = stage
            doc.error_code = "ATTEMPT_LIMIT"
            doc.error_message = "达到最大尝试次数"

    # ---- claim ----

    async def _claim(self, now: datetime) -> list[DocumentJob]:
        operations = list(self._handlers.keys())
        if not operations:
            return []
        async with self._factory() as session:
            job_repo = DocumentJobRepository(session)
            claim_uuid = str(uuid.uuid4())
            owner = f"{self._worker_id}-{claim_uuid}"
            lease_expires = now + timedelta(
                seconds=self._settings.document_job_lease_seconds
            )
            jobs = await job_repo.claim_pending_jobs(
                operations,
                now,
                self._settings.document_job_claim_limit,
                owner,
                lease_expires,
            )
            await session.commit()
            return jobs

    # ---- per-job processing ----

    async def _process_job(self, job_id: str, owner: str) -> None:
        # 阶段 1：短事务校验并立即提交，释放 job 行锁——外部步骤（解析/
        # Embedding/Qdrant）可能持续数分钟，期间续租必须能从其他会话更新
        # 同一行，否则产生 MySQL 1205 锁等待。
        async with self._factory() as session:
            job_repo = DocumentJobRepository(session)
            doc_repo = DocumentRepository(session)
            job = await job_repo.lock_job(job_id)
            if (
                job is None
                or job.status != "RUNNING"
                or job.lease_owner != owner
            ):
                return  # 陈旧 worker 不得继续
            doc = await doc_repo.get(job.document_id)
            handler = self._handlers.get(job.operation)
            if doc is None or handler is None:
                # 无 handler 或文档消失：不得执行；CANCELLED（绝不伪造）
                job.status = "CANCELLED"
                job.finished_at = self._clock()
                job.lease_owner = None
                job.lease_expires_at = None
                await session.commit()
                return
            await session.commit()  # 释放行锁后再执行外部步骤

        # 阶段 2：外部步骤（handler 通过 ctx 用独立会话续租/校验 owner）
        try:
            result = await handler.handle(job, doc, self._ctx(job_id, owner))
        except RetryableJobError as exc:
            await self._schedule_retry(
                job_id, owner, doc, exc.code, exc.safe_message, exc.stage
            )
            return
        except PermanentJobError as exc:
            await self._fail(
                job_id, owner, doc, exc.code, exc.safe_message, exc.stage
            )
            return
        except Exception as exc:  # 未预期异常：隔离，不崩溃整批
            logger.error(
                "job unhandled error: job_id=%s exception_type=%s",
                job_id,
                type(exc).__name__,
            )
            await self._schedule_retry(
                job_id, owner, doc, "INTERNAL_ERROR", "任务处理内部错误", "INDEX"
            )
            return

        # 阶段 3：最终事务（重新加锁并校验 owner 后提交）
        async with self._factory() as session:
            try:
                job_repo = DocumentJobRepository(session)
                doc_repo = DocumentRepository(session)
                await self._complete(session, job_repo, doc_repo, job_id, owner, doc, result)
            except OperationalError as exc:
                # 并发最终事务（如 MySQL 1213 死锁）是重试性失败：整个任务
                # 按 RETRY_WAIT 重来，Qdrant/Chunk 幂等保证不重复写入。
                logger.warning(
                    "job final transaction retryable: job_id=%s exception_type=%s",
                    job_id,
                    type(exc).__name__,
                )
                await self._schedule_retry(
                    job_id, owner, doc, "DB_UNAVAILABLE", "数据库事务冲突，任务重试", "INDEX"
                )

    def _ctx(self, job_id: str, owner: str) -> dict[str, object]:
        return {
            "storage": self._storage,
            "settings": self._settings,
            "renew_lease": lambda: self.renew_lease(job_id, owner),
            "check_owner": lambda: self.owns_job(job_id, owner),
            "known_collections": self._known_collections,
        }

    async def _known_collections(self) -> list[str]:
        async with self._factory() as session:
            return await IndexVersionRepository(session).list_collection_names()

    # ---- retry / fail / complete ----

    async def _schedule_retry(
        self,
        job_id: str,
        owner: str,
        doc: Document,
        code: str,
        message: str,
        stage: str,
    ) -> None:
        async with self._factory() as session:
            job_repo = DocumentJobRepository(session)
            doc_repo = DocumentRepository(session)
            now = self._clock()
            job = await job_repo.lock_job(job_id)
            if (
                job is None
                or job.status != "RUNNING"
                or job.lease_owner != owner
            ):
                return
            attempt = job.attempt_count or 0
            if attempt < job.max_attempts:
                job.status = "RETRY_WAIT"
                job.available_at = now + timedelta(seconds=self._backoff_seconds(attempt))
                job.last_error_code = code
                job.last_error_message = message[:500]
                job.lease_owner = None
                job.lease_expires_at = None
            else:
                locked_doc = await doc_repo.get(doc.id)
                await self._finalize_failed(
                    job_repo, job, locked_doc, now, code, message, stage
                )
            await session.commit()

    async def _fail(
        self,
        job_id: str,
        owner: str,
        doc: Document,
        code: str,
        message: str,
        stage: str,
    ) -> None:
        async with self._factory() as session:
            job_repo = DocumentJobRepository(session)
            doc_repo = DocumentRepository(session)
            now = self._clock()
            job = await job_repo.lock_job(job_id)
            if (
                job is None
                or job.status != "RUNNING"
                or job.lease_owner != owner
            ):
                return
            locked_doc = await doc_repo.get(doc.id)
            await self._finalize_failed(
                job_repo, job, locked_doc, now, code, message, stage
            )
            await session.commit()

    async def _finalize_failed(
        self,
        job_repo: DocumentJobRepository,
        job: DocumentJob,
        doc: Document | None,
        now: datetime,
        code: str,
        message: str,
        stage: str,
    ) -> None:
        job.status = "FAILED"
        job.finished_at = now
        job.last_error_code = code
        job.last_error_message = message[:500]
        job.lease_owner = None
        job.lease_expires_at = None
        if doc is None:
            return
        if job.operation == "INDEX" and doc.status == "PROCESSING":
            doc.status = "FAILED"
            doc.failure_stage = stage
            doc.error_code = code
            doc.error_message = message[:500]
        elif job.operation == _DELETE_OPERATION and doc.status == "DELETING":
            doc.status = "DELETE_FAILED"
            doc.failure_stage = stage
            doc.error_code = code
            doc.error_message = message[:500]

    async def _complete(
        self,
        session: AsyncSession,
        job_repo: DocumentJobRepository,
        doc_repo: DocumentRepository,
        job_id: str,
        owner: str,
        doc: Document,
        result: HandlerResult,
    ) -> None:
        now = self._clock()
        job = await job_repo.lock_job(job_id)
        if (
            job is None
            or job.status != "RUNNING"
            or job.lease_owner != owner
        ):
            return
        locked_doc = await doc_repo.lock(doc.id)
        if locked_doc is None:
            job.status = "CANCELLED"
            job.finished_at = now
            job.lease_owner = None
            job.lease_expires_at = None
            await session.commit()
            return
        if job.operation == "INDEX":
            await self._complete_index(
                session, job_repo, job, locked_doc, result, now
            )
        else:
            await self._complete_delete(
                session, job_repo, job, locked_doc, now
            )
        was_delete_success = (
            job.operation != "INDEX" and locked_doc.status == "DELETED"
        )
        content_hash = locked_doc.content_hash if was_delete_success else None
        await session.commit()
        # 提交成功后按 content_hash 精确清理 OCR 缓存（幂等、不阻断、不影响他文档）
        if was_delete_success and content_hash:
            self._cleanup_ocr_cache(content_hash)

    def _cleanup_ocr_cache(self, content_hash: str) -> None:
        try:
            from app.ai.parsing.ocr import OcrCache

            OcrCache(self._settings.ocr_cache_dir).delete_by_content_hash(content_hash)
        except Exception:
            # 失败不阻断；仅记录类型，不泄漏 content_hash
            logger.warning("ocr cache cleanup failed: exception_type=%s", type(Exception).__name__)

    async def _complete_index(
        self,
        session: AsyncSession,
        job_repo: DocumentJobRepository,
        job: DocumentJob,
        doc: Document,
        result: HandlerResult,
        now: datetime,
    ) -> None:
        # 删除竞态：任务 CANCELLED，绝不能把文档改回 READY
        if doc.status in _DELETING_STATES:
            job.status = "CANCELLED"
            job.finished_at = now
            job.lease_owner = None
            job.lease_expires_at = None
            return
        # 结果校验：target 匹配、chunk>0、parser 非空、indexed_at 非空，否则不得推进
        target_id = result.index_version_id
        if (
            target_id is None
            or target_id != job.target_index_version_id
            or result.chunk_count is None
            or result.chunk_count < 1
            or not result.parser_version
            or result.indexed_at is None
            or len(result.chunks) != result.chunk_count
        ):
            await self._finalize_failed(
                job_repo, job, doc, now, "INVALID_RESULT", "索引结果无效", "INDEX"
            )
            return
        # v0.6 混合重建期：target 版本仍是 BUILDING 时只持久化 Chunk 并置
        # SUCCEEDED，不提前变更文档状态/active 版本/chunk_count/indexed_at；
        # READY 文档重建期间继续由旧 ACTIVE 服务，PROCESSING 文档在激活时才 READY。
        target_version = await IndexVersionRepository(session).get(target_id)
        if target_version is not None and target_version.status == "BUILDING":
            chunk_repo = DocumentChunkRepository(session)
            await chunk_repo.replace_document_chunks(
                [_chunk_row(doc.id, target_id, chunk) for chunk in result.chunks]
            )
            job.status = "SUCCEEDED"
            job.finished_at = now
            job.last_error_code = None
            job.last_error_message = None
            job.lease_owner = None
            job.lease_expires_at = None
            return
        if doc.status != "PROCESSING":
            await self._finalize_failed(
                job_repo, job, doc, now, "INVALID_STATE", "文档状态不允许索引完成", "INDEX"
            )
            return
        # 最终事务：批量替换 Chunk + 文档 READY + job SUCCEEDED
        chunk_repo = DocumentChunkRepository(session)
        await chunk_repo.replace_document_chunks(
            [_chunk_row(doc.id, target_id, chunk) for chunk in result.chunks]
        )
        doc.status = "READY"
        doc.active_index_version_id = target_id
        doc.parser_version = result.parser_version
        doc.chunk_count = result.chunk_count
        doc.indexed_at = result.indexed_at
        doc.failure_stage = None
        doc.error_code = None
        doc.error_message = None
        job.status = "SUCCEEDED"
        job.finished_at = now
        job.last_error_code = None
        job.last_error_message = None
        job.lease_owner = None
        job.lease_expires_at = None

    async def _complete_delete(
        self,
        session: AsyncSession,
        job_repo: DocumentJobRepository,
        job: DocumentJob,
        doc: Document,
        now: datetime,
    ) -> None:
        if doc.status == "DELETED":
            # 幂等收敛
            job.status = "SUCCEEDED"
            job.finished_at = now
            job.last_error_code = None
            job.last_error_message = None
            job.lease_owner = None
            job.lease_expires_at = None
            return
        if doc.status == "DELETING":
            # handler 已确认 Qdrant/文件清理成功；同一事务删除 Chunk 并置 DELETED
            chunk_repo = DocumentChunkRepository(session)
            await chunk_repo.delete_document_chunks(doc.id)
            doc.status = "DELETED"
            doc.deleted_at = now
            doc.active_index_version_id = None
            doc.chunk_count = 0
            doc.failure_stage = None
            doc.error_code = None
            doc.error_message = None
            job.status = "SUCCEEDED"
            job.finished_at = now
            job.last_error_code = None
            job.last_error_message = None
            job.lease_owner = None
            job.lease_expires_at = None
            return
        # 不相容状态：受控失败，不倒退文档状态
        await self._finalize_failed(
            job_repo, job, doc, now, "INVALID_STATE", "文档状态不允许删除完成", "DELETE"
        )

    # ---- lease / ownership ----

    async def renew_lease(self, job_id: str, owner: str) -> bool:
        """Extend a lease; only the current RUNNING owner may do so."""
        async with self._factory() as session:
            job_repo = DocumentJobRepository(session)
            now = self._clock()
            ok = await job_repo.renew_lease(
                job_id,
                owner,
                now + timedelta(seconds=self._settings.document_job_lease_seconds),
                now,
            )
            await session.commit()
            return ok

    async def owns_job(self, job_id: str, owner: str) -> bool:
        """True only while the job is still RUNNING and owned by this worker."""
        async with self._factory() as session:
            job = await DocumentJobRepository(session).get_job(job_id)
            return (
                job is not None
                and job.status == "RUNNING"
                and job.lease_owner == owner
            )

    # ---- helpers ----

    def _backoff_seconds(self, attempt: int) -> float:
        base = float(self._settings.document_job_retry_base_seconds)
        cap = float(self._settings.document_job_retry_max_seconds)
        delay = min(base * (2 ** max(attempt - 1, 0)), cap)
        jitter = (uuid.uuid4().int % 100) / 100.0 * delay * 0.2 - delay * 0.1
        return float(max(0.1, delay + jitter))


def _chunk_row(
    document_id: str, index_version_id: str, chunk: ParsedChunk
) -> DocumentChunk:
    return DocumentChunk(
        id=chunk.id,
        document_id=document_id,
        index_version_id=index_version_id,
        chunk_index=chunk.chunk_index,
        heading=chunk.heading,
        page_start=chunk.page_start,
        page_end=chunk.page_end,
        content=chunk.content,
        content_hash=chunk.content_hash,
        char_count=chunk.char_count,
        token_count=None,
        metadata_json=chunk.metadata_json,
    )
