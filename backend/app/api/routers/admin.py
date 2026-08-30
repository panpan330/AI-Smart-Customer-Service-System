"""Admin console endpoints (v1.3): sessions/feedback lists, metrics, session detail.

Authorization: every endpoint depends on ``get_current_admin`` which enforces
ADMIN + ACTIVE and returns 403 for any non-admin BEFORE data is queried, so an
ordinary user cannot probe admin data through differential responses.
"""

import logging
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.admin import get_current_admin
from app.core.request_id import get_request_id
from app.db.models.user import User
from app.db.session import get_session
from app.schemas.admin import (
    AdminFeedbackItem,
    AdminFeedbackListData,
    AdminFeedbackListEnvelope,
    AdminMetricsDailyData,
    AdminMetricsDailyEnvelope,
    AdminMetricsOverview,
    AdminMetricsOverviewEnvelope,
    AdminSessionItem,
    AdminSessionListData,
    AdminSessionListEnvelope,
)
from app.schemas.common import SuccessEnvelope
from app.schemas.message import MessagePageData
from app.services.admin_service import AdminService
from app.services.conversation_service import ConversationService

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

logger = logging.getLogger("app.admin")


def _audit(request: Request, user: User, action: str) -> None:
    # Audit log only (no new table); request_id keeps it correlatable and the
    # admin user id is safe to log. Never log payloads / prompts / tokens.
    logger.info("admin_audit action=%s admin=%s request_id=%s",
                action, user.id, get_request_id(request))


@router.get("/sessions", response_model=AdminSessionListEnvelope)
async def list_sessions(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    intent: str | None = Query(default=None),
    has_dislike: bool | None = Query(default=None),
    user: User = Depends(get_current_admin),
    session: AsyncSession = Depends(get_session),
) -> AdminSessionListEnvelope:
    service = AdminService(session)
    items, meta = await service.list_sessions(
        page=page, page_size=page_size, date_from=date_from, date_to=date_to,
        intent=intent, has_dislike=has_dislike,
    )
    _audit(request, user, "list_sessions")
    return AdminSessionListEnvelope(
        data=AdminSessionListData(
            items=[AdminSessionItem.model_validate(it) for it in items],
        ),
        meta=meta,
        request_id=get_request_id(request),
    )


@router.get("/feedback", response_model=AdminFeedbackListEnvelope)
async def list_feedback(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    rating: Literal["like", "dislike"] | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    user: User = Depends(get_current_admin),
    session: AsyncSession = Depends(get_session),
) -> AdminFeedbackListEnvelope:
    service = AdminService(session)
    items, meta = await service.list_feedback(
        page=page, page_size=page_size, rating=rating,
        date_from=date_from, date_to=date_to,
    )
    _audit(request, user, "list_feedback")
    return AdminFeedbackListEnvelope(
        data=AdminFeedbackListData(
            items=[AdminFeedbackItem.model_validate(it) for it in items],
        ),
        meta=meta,
        request_id=get_request_id(request),
    )


@router.get("/metrics/overview", response_model=AdminMetricsOverviewEnvelope)
async def metrics_overview(
    request: Request,
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    user: User = Depends(get_current_admin),
    session: AsyncSession = Depends(get_session),
) -> AdminMetricsOverviewEnvelope:
    service = AdminService(session)
    data = await service.metrics_overview(date_from, date_to)
    _audit(request, user, "metrics_overview")
    return AdminMetricsOverviewEnvelope(
        data=AdminMetricsOverview.model_validate(data),
        request_id=get_request_id(request),
    )


@router.get("/metrics/questions/daily", response_model=AdminMetricsDailyEnvelope)
async def metrics_daily(
    request: Request,
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    user: User = Depends(get_current_admin),
    session: AsyncSession = Depends(get_session),
) -> AdminMetricsDailyEnvelope:
    service = AdminService(session)
    data = await service.metrics_daily(date_from, date_to)
    _audit(request, user, "metrics_daily")
    return AdminMetricsDailyEnvelope(
        data=AdminMetricsDailyData.model_validate(data),
        request_id=get_request_id(request),
    )


@router.get("/sessions/{session_id}", response_model=SuccessEnvelope[dict[str, object]])
async def get_session_detail(
    session_id: str,
    request: Request,
    user: User = Depends(get_current_admin),
    session: AsyncSession = Depends(get_session),
) -> SuccessEnvelope[dict[str, object]]:
    service = AdminService(session)
    detail = await service.get_session_detail(session_id)
    if detail is None:
        from app.core.errors import SessionNotFoundError
        raise SessionNotFoundError()
    _audit(request, user, "session_detail")
    return SuccessEnvelope(data=detail, request_id=get_request_id(request))


@router.get("/sessions/{session_id}/messages", response_model=SuccessEnvelope[MessagePageData])
async def get_session_messages(
    session_id: str,
    request: Request,
    after_sequence_no: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    user: User = Depends(get_current_admin),
    session: AsyncSession = Depends(get_session),
) -> SuccessEnvelope[MessagePageData]:
    service = ConversationService(session)
    page = await service.list_messages_for_admin(session_id, after_sequence_no, limit)
    _audit(request, user, "session_messages")
    return SuccessEnvelope(data=page, request_id=get_request_id(request))
