"""MySQL-persistent document worker: recovery, lease claim, fence-protected state machine.

The worker core is decoupled from FastAPI routes. INDEX jobs without a bound
target_index_version_id are never claimed; unbound uploads stay PENDING until a
real index version exists (v0.5). Production registers only the DELETE handler.
"""

import logging
import uuid
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta

import anyio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.db.models.document import Document
from app.db.models.document_job import DocumentJob
from app.db.models.user import utc_now
from app.repositories.document_job_repository import DocumentJobRepository
from app.repositories.document_repository import DocumentRepository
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
        if job.operation == "INDEX" and doc.status == "PROCESSING":
            doc.status = "FAILED"
            doc.failure_stage = "INDEX"
            doc.error_code = "ATTEMPT_LIMIT"
            doc.error_message = "达到最大尝试次数"
        elif job.operation == _DELETE_OPERATION and doc.status == "DELETING":
            doc.status = "DELETE_FAILED"
            doc.failure_stage = "DELETE"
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

    # ---- per-job processing (independent session per task) ----

    async def _process_job(self, job_id: str, owner: str) -> None:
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
            try:
                result = await handler.handle(job, doc, self._ctx())
            except RetryableJobError as exc:
                await self._schedule_retry(
                    session, job_repo, doc_repo, job_id, owner, doc,
                    exc.code, exc.safe_message,
                )
                return
            except PermanentJobError as exc:
                await self._fail(
                    session, job_repo, doc_repo, job_id, owner, doc,
                    exc.code, exc.safe_message,
                )
                return
            except Exception as exc:  # 未预期异常：隔离，不崩溃整批
                logger.error(
                    "job unhandled error: job_id=%s exception_type=%s",
                    job_id,
                    type(exc).__name__,
                )
                await self._schedule_retry(
                    session, job_repo, doc_repo, job_id, owner, doc,
                    "INTERNAL_ERROR", "任务处理内部错误",
                )
                return
            await self._complete(session, job_repo, doc_repo, job_id, owner, doc, result)

    def _ctx(self) -> dict[str, object]:
        return {"storage": self._storage, "settings": self._settings}

    # ---- retry / fail / complete ----

    async def _schedule_retry(
        self,
        session: AsyncSession,
        job_repo: DocumentJobRepository,
        doc_repo: DocumentRepository,
        job_id: str,
        owner: str,
        doc: Document,
        code: str,
        message: str,
    ) -> None:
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
            await self._finalize_failed(job_repo, job, doc, now, code, message)
        await session.commit()

    async def _fail(
        self,
        session: AsyncSession,
        job_repo: DocumentJobRepository,
        doc_repo: DocumentRepository,
        job_id: str,
        owner: str,
        doc: Document,
        code: str,
        message: str,
    ) -> None:
        now = self._clock()
        job = await job_repo.lock_job(job_id)
        if (
            job is None
            or job.status != "RUNNING"
            or job.lease_owner != owner
        ):
            return
        await self._finalize_failed(job_repo, job, doc, now, code, message)
        await session.commit()

    async def _finalize_failed(
        self,
        job_repo: DocumentJobRepository,
        job: DocumentJob,
        doc: Document,
        now: datetime,
        code: str,
        message: str,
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
            doc.failure_stage = "INDEX"
            doc.error_code = code
            doc.error_message = message[:500]
        elif job.operation == _DELETE_OPERATION and doc.status == "DELETING":
            doc.status = "DELETE_FAILED"
            doc.failure_stage = "DELETE"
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
            await self._complete_index(job_repo, job, locked_doc, result, now)
        else:
            await self._complete_delete(job_repo, job, locked_doc, now)
        await session.commit()

    async def _complete_index(
        self,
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
        if doc.status != "PROCESSING":
            await self._finalize_failed(
                job_repo, job, doc, now, "INVALID_STATE", "文档状态不允许索引完成"
            )
            return
        # 结果校验：target 匹配、chunk>0、parser 非空、indexed_at 非空，否则不得进入 READY
        if (
            result.index_version_id != job.target_index_version_id
            or result.chunk_count is None
            or result.chunk_count < 1
            or not result.parser_version
            or result.indexed_at is None
        ):
            await self._finalize_failed(
                job_repo, job, doc, now, "INVALID_RESULT", "索引结果无效"
            )
            return
        doc.status = "READY"
        doc.active_index_version_id = result.index_version_id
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
            # handler 已确认文件不存在；保留审计元数据（name/hash/indexed/parser）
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
            job_repo, job, doc, now, "INVALID_STATE", "文档状态不允许删除完成"
        )

    # ---- lease renewal ----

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

    # ---- helpers ----

    def _backoff_seconds(self, attempt: int) -> float:
        base = float(self._settings.document_job_retry_base_seconds)
        cap = float(self._settings.document_job_retry_max_seconds)
        delay = min(base * (2 ** max(attempt - 1, 0)), cap)
        jitter = (uuid.uuid4().int % 100) / 100.0 * delay * 0.2 - delay * 0.1
        return float(max(0.1, delay + jitter))
