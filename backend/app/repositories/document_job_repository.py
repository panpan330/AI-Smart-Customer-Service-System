"""Document job queue repository: claim, lease recovery, retry promotion, finalize."""

from datetime import datetime

from sqlalchemy import and_, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.document_job import DocumentJob

_RETRY_PROMOTION_SQL = """
UPDATE document_jobs
SET status = 'PENDING', lease_owner = NULL, lease_expires_at = NULL,
    available_at = :now
WHERE status = 'RETRY_WAIT' AND available_at <= :now
"""

_REBUILD_JOB_SQL = """
INSERT INTO document_jobs
    (id, document_id, target_index_version_id, operation, status,
     idempotency_key, attempt_count, max_attempts, available_at,
     created_at, updated_at)
SELECT UUID(), d.id, :version_id, 'INDEX', 'PENDING',
       CONCAT('rebuild:', :version_id, ':', d.id), 0, :max_attempts,
       :available_at, :now, :now
FROM documents d
WHERE d.status = 'READY'
  AND NOT EXISTS (
    SELECT 1 FROM document_chunks c
    WHERE c.document_id = d.id AND c.index_version_id = :version_id
  )
  AND NOT EXISTS (
    SELECT 1 FROM document_jobs j
    WHERE j.document_id = d.id AND j.target_index_version_id = :version_id
  )
"""


class DocumentJobRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def promote_due_retries(self, now: datetime) -> int:
        result = await self._session.execute(
            text(_RETRY_PROMOTION_SQL),
            {"now": now},
        )
        await self._session.flush()
        return int(getattr(result, "rowcount", 0) or 0)

    async def recover_expired_running(self, now: datetime) -> list[DocumentJob]:
        """Lock and return RUNNING jobs whose lease expired (worker decides state)."""
        stmt = (
            select(DocumentJob)
            .where(
                DocumentJob.status == "RUNNING",
                DocumentJob.lease_expires_at.isnot(None),
                DocumentJob.lease_expires_at < now,
            )
            .order_by(DocumentJob.lease_expires_at.asc())
            .with_for_update()
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def claim_pending_jobs(
        self,
        operations: list[str],
        now: datetime,
        limit: int,
        lease_owner: str,
        lease_expires_at: datetime,
    ) -> list[DocumentJob]:
        """Claim due PENDING jobs with a registered handler.

        INDEX jobs additionally require a bound target_index_version_id so
        unbound v0.4 uploads stay PENDING. Uses FOR UPDATE SKIP LOCKED and
        returns the claimed (RUNNING) jobs.
        """
        bound_index = and_(
            DocumentJob.operation == "INDEX",
            DocumentJob.target_index_version_id.isnot(None),
        )
        claimable = or_(bound_index, DocumentJob.operation != "INDEX")
        stmt = (
            select(DocumentJob)
            .where(
                DocumentJob.status == "PENDING",
                DocumentJob.available_at <= now,
                DocumentJob.attempt_count < DocumentJob.max_attempts,
                DocumentJob.operation.in_(operations),
                claimable,
            )
            .order_by(
                DocumentJob.available_at.asc(),
                DocumentJob.created_at.asc(),
                DocumentJob.id.asc(),
            )
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        result = await self._session.execute(stmt)
        jobs = list(result.scalars().all())
        for job in jobs:
            job.status = "RUNNING"
            job.attempt_count = (job.attempt_count or 0) + 1
            if job.started_at is None:
                job.started_at = now
            job.lease_owner = lease_owner
            job.lease_expires_at = lease_expires_at
            job.available_at = now
        await self._session.flush()
        return jobs

    async def get_job(self, job_id: str) -> DocumentJob | None:
        return await self._session.get(DocumentJob, job_id)

    async def lock_job(self, job_id: str) -> DocumentJob | None:
        stmt = (
            select(DocumentJob)
            .where(DocumentJob.id == job_id)
            .with_for_update()
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def renew_lease(
        self, job_id: str, owner: str, new_expires_at: datetime, now: datetime
    ) -> bool:
        """Extend the lease; only the current RUNNING owner may do so."""
        result = await self._session.execute(
            update(DocumentJob)
            .where(
                DocumentJob.id == job_id,
                DocumentJob.status == "RUNNING",
                DocumentJob.lease_owner == owner,
            )
            .values(lease_expires_at=new_expires_at, updated_at=now)
        )
        await self._session.flush()
        return (int(getattr(result, "rowcount", 0) or 0)) > 0

    async def set_status(
        self,
        job: DocumentJob,
        status: str,
        *,
        finished_at: datetime | None = None,
        last_error_code: str | None = None,
        last_error_message: str | None = None,
        available_at: datetime | None = None,
        clear_lease: bool = False,
    ) -> None:
        job.status = status
        job.last_error_code = last_error_code
        job.last_error_message = last_error_message
        if finished_at is not None:
            job.finished_at = finished_at
        if available_at is not None:
            job.available_at = available_at
        if clear_lease:
            job.lease_owner = None
            job.lease_expires_at = None
        await self._session.flush()

    async def create_job(
        self,
        *,
        document_id: str,
        operation: str,
        idempotency_key: str,
        max_attempts: int,
        target_index_version_id: str | None,
        available_at: datetime,
    ) -> DocumentJob:
        job = DocumentJob(
            document_id=document_id,
            target_index_version_id=target_index_version_id,
            operation=operation,
            status="PENDING",
            idempotency_key=idempotency_key,
            attempt_count=0,
            max_attempts=max_attempts,
            available_at=available_at,
        )
        self._session.add(job)
        await self._session.flush()
        return job

    async def cancel_pending_jobs(self, document_id: str, now: datetime) -> int:
        """Cancel PENDING/RETRY_WAIT jobs of a document (delete flow)."""
        result = await self._session.execute(
            update(DocumentJob)
            .where(
                DocumentJob.document_id == document_id,
                DocumentJob.status.in_(("PENDING", "RETRY_WAIT")),
            )
            .values(
                status="CANCELLED",
                finished_at=now,
                lease_owner=None,
                lease_expires_at=None,
            )
        )
        await self._session.flush()
        return int(getattr(result, "rowcount", 0) or 0)

    async def active_delete_job(self, document_id: str) -> DocumentJob | None:
        stmt = (
            select(DocumentJob)
            .where(
                DocumentJob.document_id == document_id,
                DocumentJob.operation == "DELETE",
                DocumentJob.status.in_(("PENDING", "RUNNING", "RETRY_WAIT")),
            )
            .order_by(DocumentJob.created_at.asc(), DocumentJob.id.asc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def count_jobs(self, document_id: str, operation: str) -> int:
        from sqlalchemy import func

        stmt = (
            select(func.count())
            .select_from(DocumentJob)
            .where(
                DocumentJob.document_id == document_id,
                DocumentJob.operation == operation,
            )
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one())

    async def last_failed_job(
        self, document_id: str, operation: str
    ) -> DocumentJob | None:
        stmt = (
            select(DocumentJob)
            .where(
                DocumentJob.document_id == document_id,
                DocumentJob.operation == operation,
                DocumentJob.status == "FAILED",
            )
            .order_by(DocumentJob.created_at.desc(), DocumentJob.id.desc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    # ---- v0.6 hybrid rebuild convergence ----

    async def has_live_running_index_jobs(self, version_id: str, now: datetime) -> bool:
        """True while any RUNNING INDEX job of a version still holds a live lease."""
        from sqlalchemy import func

        stmt = (
            select(func.count())
            .select_from(DocumentJob)
            .where(
                DocumentJob.operation == "INDEX",
                DocumentJob.status == "RUNNING",
                DocumentJob.target_index_version_id == version_id,
                DocumentJob.lease_expires_at.isnot(None),
                DocumentJob.lease_expires_at > now,
            )
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one()) > 0

    async def count_unfinished_index_jobs(
        self, version_id: str, *, include_failed: bool = False
    ) -> int:
        """Non-terminal INDEX jobs targeting one version (activation gate)."""
        from sqlalchemy import func

        statuses = ["PENDING", "RUNNING", "RETRY_WAIT"]
        if include_failed:
            statuses.append("FAILED")
        stmt = (
            select(func.count())
            .select_from(DocumentJob)
            .where(
                DocumentJob.operation == "INDEX",
                DocumentJob.target_index_version_id == version_id,
                DocumentJob.status.in_(statuses),
            )
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one())

    async def count_unfinished_legacy_index_jobs(
        self, old_version_id: str
    ) -> int:
        """Non-terminal INDEX jobs still targeting the old ACTIVE or nothing.

        Lease-expired RUNNING rows are converged by the worker recovery pass
        before activation; any remaining row blocks the switch.
        """
        from sqlalchemy import func

        stmt = (
            select(func.count())
            .select_from(DocumentJob)
            .where(
                DocumentJob.operation == "INDEX",
                DocumentJob.status.in_(("PENDING", "RUNNING", "RETRY_WAIT")),
                or_(
                    DocumentJob.target_index_version_id == old_version_id,
                    DocumentJob.target_index_version_id.is_(None),
                ),
            )
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one())

    async def create_rebuild_jobs(
        self,
        version_id: str,
        *,
        max_attempts: int,
        available_at: datetime,
        now: datetime,
    ) -> int:
        """One atomic INSERT..SELECT creating rebuild INDEX jobs for READY docs.

        Only READY documents without target-version chunks and without an
        active target job are selected; the deterministic idempotency key
        `rebuild:<version>:<document>` plus the unique constraint make every
        call safe to repeat.
        """
        result = await self._session.execute(
            text(_REBUILD_JOB_SQL),
            {
                "version_id": version_id,
                "max_attempts": max_attempts,
                "available_at": available_at,
                "now": now,
            },
        )
        await self._session.flush()
        return int(getattr(result, "rowcount", 0) or 0)

    async def has_active_target_job(
        self, document_id: str, version_id: str
    ) -> bool:
        stmt = (
            select(DocumentJob.id)
            .where(
                DocumentJob.document_id == document_id,
                DocumentJob.target_index_version_id == version_id,
                DocumentJob.status.in_(("PENDING", "RUNNING", "RETRY_WAIT")),
            )
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.first() is not None
