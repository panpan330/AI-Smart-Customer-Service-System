"""Session endpoints: create, list, detail and cursor message history."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import get_current_user
from app.core.request_id import get_request_id
from app.db.models.user import User
from app.db.session import get_session
from app.schemas.common import SuccessEnvelope
from app.schemas.message import MessagePageData
from app.schemas.session import (
    SessionCreateRequest,
    SessionDetail,
    SessionListData,
    SessionListEnvelope,
)
from app.services.conversation_service import ConversationService

router = APIRouter(prefix="/api/v1/sessions", tags=["sessions"])


@router.post(
    "",
    response_model=SuccessEnvelope[SessionDetail],
    status_code=status.HTTP_201_CREATED,
)
async def create_session(
    body: SessionCreateRequest,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> SuccessEnvelope[SessionDetail]:
    service = ConversationService(session)
    detail = await service.create_session(user.id, body.title)
    return SuccessEnvelope(data=detail, request_id=get_request_id(request))


@router.get("", response_model=SessionListEnvelope)
async def list_sessions(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session_status: Literal["active", "archived"] | None = Query(
        default=None, alias="status"
    ),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> SessionListEnvelope:
    service = ConversationService(session)
    items, meta = await service.list_sessions(
        user.id, page, page_size, session_status.upper() if session_status else None
    )
    return SessionListEnvelope(
        data=SessionListData(items=items),
        meta=meta,
        request_id=get_request_id(request),
    )


@router.get("/{session_id}", response_model=SuccessEnvelope[SessionDetail])
async def get_session_detail(
    session_id: UUID,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> SuccessEnvelope[SessionDetail]:
    service = ConversationService(session)
    detail = await service.get_session(user.id, str(session_id))
    return SuccessEnvelope(data=detail, request_id=get_request_id(request))


@router.get(
    "/{session_id}/messages",
    response_model=SuccessEnvelope[MessagePageData],
)
async def list_messages(
    request: Request,
    session_id: UUID,
    after_sequence_no: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> SuccessEnvelope[MessagePageData]:
    service = ConversationService(session)
    page = await service.list_messages(
        user.id, str(session_id), after_sequence_no, limit
    )
    return SuccessEnvelope(data=page, request_id=get_request_id(request))
