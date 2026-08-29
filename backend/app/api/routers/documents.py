"""Document admin endpoints: upload, list, detail, retry, idempotent delete."""

from collections.abc import AsyncIterator
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.admin import get_current_admin
from app.core.config import Settings, get_settings
from app.core.request_id import get_request_id
from app.db.models.user import User
from app.db.session import get_session, get_session_factory
from app.schemas.common import SuccessEnvelope
from app.schemas.document import (
    DeleteResponseData,
    DocumentDetail,
    DocumentListData,
    DocumentListEnvelope,
    DocumentListOut,
    RetryResponseData,
    UploadResponseData,
)
from app.services.document_service import DocumentService
from app.storage.local_document_storage import CHUNK_SIZE, LocalDocumentStorage

router = APIRouter(prefix="/api/v1", tags=["documents"])


def _service(
    session: AsyncSession, settings: Settings
) -> DocumentService:
    storage = LocalDocumentStorage(settings.document_storage_root_path)
    return DocumentService(
        session,
        storage,
        session_factory=get_session_factory(settings),
    )


async def _chunks(upload: UploadFile) -> AsyncIterator[bytes]:
    while True:
        chunk = await upload.read(CHUNK_SIZE)
        if not chunk:
            break
        yield chunk


@router.post(
    "/knowledge-bases/{knowledge_base_id}/documents",
    response_model=SuccessEnvelope[UploadResponseData],
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_document(
    knowledge_base_id: UUID,
    request: Request,
    file: UploadFile = File(...),
    admin: User = Depends(get_current_admin),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> SuccessEnvelope[UploadResponseData]:
    service = _service(session, settings)
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    try:
        data = await service.upload(
            admin_user_id=admin.id,
            knowledge_base_id=str(knowledge_base_id),
            filename=file.filename or "",
            chunks=_chunks(file),
            max_bytes=max_bytes,
            max_attempts=settings.document_job_max_attempts,
        )
    finally:
        await file.close()
    return SuccessEnvelope(data=data, request_id=get_request_id(request))


@router.get(
    "/knowledge-bases/{knowledge_base_id}/documents",
    response_model=DocumentListEnvelope,
)
async def list_documents(
    knowledge_base_id: UUID,
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    doc_status: Literal[
        "processing", "ready", "failed", "deleting", "delete_failed"
    ]
    | None = Query(default=None, alias="status"),
    admin: User = Depends(get_current_admin),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> DocumentListEnvelope:
    service = _service(session, settings)
    items: list[DocumentListOut]
    meta: dict[str, Any]
    items, meta = await service.list_documents(
        str(knowledge_base_id),
        page,
        page_size,
        doc_status.upper() if doc_status else None,
    )
    return DocumentListEnvelope(
        data=DocumentListData(items=items),
        meta=meta,
        request_id=get_request_id(request),
    )


@router.get(
    "/documents/{document_id}",
    response_model=SuccessEnvelope[DocumentDetail],
)
async def get_document(
    document_id: UUID,
    request: Request,
    admin: User = Depends(get_current_admin),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> SuccessEnvelope[DocumentDetail]:
    service = _service(session, settings)
    detail = await service.get(str(document_id))
    return SuccessEnvelope(data=detail, request_id=get_request_id(request))


@router.post(
    "/documents/{document_id}/retry",
    response_model=SuccessEnvelope[RetryResponseData],
    status_code=status.HTTP_202_ACCEPTED,
)
async def retry_document(
    document_id: UUID,
    request: Request,
    admin: User = Depends(get_current_admin),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> SuccessEnvelope[RetryResponseData]:
    service = _service(session, settings)
    data = await service.retry(
        str(document_id), settings.document_job_max_attempts
    )
    return SuccessEnvelope(data=data, request_id=get_request_id(request))


@router.delete(
    "/documents/{document_id}",
    response_model=SuccessEnvelope[DeleteResponseData],
)
async def delete_document(
    document_id: UUID,
    request: Request,
    admin: User = Depends(get_current_admin),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> Response:
    service = _service(session, settings)
    data = await service.delete(
        str(document_id), settings.document_job_max_attempts
    )
    if data is None:
        # 已 DELETED：204 无 body，仍带 X-Request-ID
        return Response(
            status_code=status.HTTP_204_NO_CONTENT,
            headers={"X-Request-ID": get_request_id(request)},
        )
    envelope = SuccessEnvelope(data=data, request_id=get_request_id(request))
    return Response(
        content=envelope.model_dump_json(),
        status_code=status.HTTP_202_ACCEPTED,
        media_type="application/json",
    )
