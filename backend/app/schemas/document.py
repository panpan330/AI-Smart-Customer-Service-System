"""Document and job response schemas (safe summaries; no path/lease/content)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel

from app.db.models.document import Document
from app.db.models.document_job import DocumentJob


class DocumentListOut(BaseModel):
    id: str
    name: str
    file_type: str
    file_size: int
    status: str
    chunk_count: int
    uploaded_at: datetime
    indexed_at: datetime | None
    failure_stage: str | None = None
    error: ErrorSummary | None = None


class ErrorSummary(BaseModel):
    code: str
    message: str


class DocumentJobSummary(BaseModel):
    id: str
    operation: str
    status: str
    attempt_count: int
    max_attempts: int
    available_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    last_error: ErrorSummary | None


class DocumentDetail(BaseModel):
    id: str
    knowledge_base_id: str
    name: str
    file_type: str
    mime_type: str
    file_size: int
    content_hash: str
    status: str
    active_index_version: str | None
    parser_version: str | None
    chunk_count: int
    failure_stage: str | None
    error: ErrorSummary | None
    indexed_at: datetime | None
    deleted_at: datetime | None
    created_at: datetime
    updated_at: datetime
    recent_job: DocumentJobSummary | None


class UploadDocumentOut(BaseModel):
    id: str
    knowledge_base_id: str
    name: str
    file_type: str
    file_size: int
    status: str
    failure_stage: str | None
    error: ErrorSummary | None
    created_at: datetime


class UploadJobOut(BaseModel):
    id: str
    operation: str
    status: str


class UploadResponseData(BaseModel):
    document: UploadDocumentOut
    job: UploadJobOut


class DocumentListData(BaseModel):
    items: list[DocumentListOut]


class DocumentListEnvelope(BaseModel):
    data: DocumentListData
    meta: dict[str, Any]
    request_id: str


class DeleteResponseData(BaseModel):
    document_id: str
    status: str
    job_id: str


class RetryResponseData(BaseModel):
    document: UploadDocumentOut
    job: UploadJobOut


def _utc(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt is not None else None


def _error_summary(doc: Document) -> ErrorSummary | None:
    if doc.error_code is None:
        return None
    return ErrorSummary(code=doc.error_code, message=doc.error_message or "")


def _job_error_summary(job: DocumentJob) -> ErrorSummary | None:
    if job.last_error_code is None:
        return None
    return ErrorSummary(code=job.last_error_code, message=job.last_error_message or "")


def build_document_list_out(doc: Document) -> DocumentListOut:
    return DocumentListOut(
        id=doc.id,
        name=doc.original_name,
        file_type=doc.file_extension.lstrip("."),
        file_size=doc.file_size,
        status=doc.status.lower(),
        chunk_count=doc.chunk_count,
        uploaded_at=_utc(doc.created_at) or datetime.now(UTC),
        indexed_at=_utc(doc.indexed_at),
        failure_stage=doc.failure_stage,
        error=_error_summary(doc),
    )


def build_document_detail(
    doc: Document, recent_job: DocumentJob | None
) -> DocumentDetail:
    return DocumentDetail(
        id=doc.id,
        knowledge_base_id=doc.knowledge_base_id,
        name=doc.original_name,
        file_type=doc.file_extension.lstrip("."),
        mime_type=doc.mime_type,
        file_size=doc.file_size,
        content_hash=doc.content_hash,
        status=doc.status.lower(),
        active_index_version=doc.active_index_version_id,
        parser_version=doc.parser_version,
        chunk_count=doc.chunk_count,
        failure_stage=doc.failure_stage,
        error=_error_summary(doc),
        indexed_at=_utc(doc.indexed_at),
        deleted_at=_utc(doc.deleted_at),
        created_at=_utc(doc.created_at) or datetime.now(UTC),
        updated_at=_utc(doc.updated_at) or datetime.now(UTC),
        recent_job=_build_job_summary(recent_job) if recent_job else None,
    )


def _build_job_summary(job: DocumentJob) -> DocumentJobSummary:
    return DocumentJobSummary(
        id=job.id,
        operation=job.operation.lower(),
        status=job.status.lower(),
        attempt_count=job.attempt_count,
        max_attempts=job.max_attempts,
        available_at=_utc(job.available_at) or datetime.now(UTC),
        started_at=_utc(job.started_at),
        finished_at=_utc(job.finished_at),
        last_error=_job_error_summary(job),
    )


def build_upload_document_out(doc: Document) -> UploadDocumentOut:
    return UploadDocumentOut(
        id=doc.id,
        knowledge_base_id=doc.knowledge_base_id,
        name=doc.original_name,
        file_type=doc.file_extension.lstrip("."),
        file_size=doc.file_size,
        status=doc.status.lower(),
        failure_stage=doc.failure_stage,
        error=_error_summary(doc),
        created_at=_utc(doc.created_at) or datetime.now(UTC),
    )


def build_upload_job_out(job: DocumentJob) -> UploadJobOut:
    return UploadJobOut(
        id=job.id,
        operation=job.operation.lower(),
        status=job.status.lower(),
    )
