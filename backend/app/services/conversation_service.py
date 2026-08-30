"""Conversation use cases: sessions, cursor history, internal message persistence."""

import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import SessionNotFoundError
from app.db.models.message import Message
from app.db.models.user import utc_now
from app.repositories.conversation_repository import ConversationRepository
from app.schemas.feedback import build_feedback_out
from app.schemas.message import MessagePageData, build_message_out
from app.schemas.session import (
    DEFAULT_SESSION_TITLE,
    PaginationMeta,
    SessionDetail,
    SessionListItem,
    build_pagination_meta,
    build_session_detail,
    build_session_list_item,
)

_PREVIEW_MAX = 120
_USER_ROLES = {"USER", "ASSISTANT"}
_MESSAGE_STATUSES = {"PENDING", "STREAMING", "COMPLETED", "FAILED", "CANCELLED"}
_FINISH_REASONS = {"NORMAL", "FALLBACK", "ERROR", "CLIENT_DISCONNECTED"}


def _make_preview(content: str) -> str:
    """Collapse runs of whitespace to one space, cap at 120 Unicode chars."""
    collapsed = re.sub(r"\s+", " ", content).strip()
    if len(collapsed) <= _PREVIEW_MAX:
        return collapsed
    return collapsed[: _PREVIEW_MAX - 1] + "…"


class ConversationService:
    def __init__(self, session: AsyncSession) -> None:
        self._repo = ConversationRepository(session)
        self._session = session

    # ---- session use cases ----

    async def create_session(self, user_id: str, title: str | None) -> SessionDetail:
        normalized = (title or "").strip() or DEFAULT_SESSION_TITLE
        created = await self._repo.create_session(user_id, normalized)
        await self._session.commit()
        return build_session_detail(
            id=created.id,
            title=created.title,
            status=created.status,
            message_count=0,
            last_message_at=None,
            created_at=created.created_at,
            updated_at=created.updated_at,
        )

    async def list_sessions(
        self, user_id: str, page: int, page_size: int, status: str | None
    ) -> tuple[list[SessionListItem], PaginationMeta]:
        total = await self._repo.count_sessions(user_id, status)
        sessions = await self._repo.list_sessions_page(
            user_id, status, page_size, (page - 1) * page_size
        )
        session_ids = [s.id for s in sessions]
        counts = await self._repo.message_counts_for_sessions(session_ids)
        lasts = await self._repo.last_messages_for_sessions(session_ids)
        items: list[SessionListItem] = []
        for s in sessions:
            last = lasts.get(s.id)
            preview = _make_preview(last[0]) if last is not None else None
            items.append(
                build_session_list_item(
                    id=s.id,
                    title=s.title,
                    status=s.status,
                    message_count=counts.get(s.id, 0),
                    last_message_preview=preview,
                    last_message_at=last[1] if last is not None else None,
                    created_at=s.created_at,
                )
            )
        meta = build_pagination_meta(page, page_size, total)
        return items, meta

    async def get_session(self, user_id: str, session_id: str) -> SessionDetail:
        session = await self._repo.get_session(user_id, session_id)
        if session is None:
            raise SessionNotFoundError()
        count = await self._repo.count_messages(session.id)
        return build_session_detail(
            id=session.id,
            title=session.title,
            status=session.status,
            message_count=count,
            last_message_at=session.last_message_at,
            created_at=session.created_at,
            updated_at=session.updated_at,
        )

    # ---- cursor history ----

    async def list_messages(
        self, user_id: str, session_id: str, after_sequence_no: int, limit: int
    ) -> MessagePageData:
        session = await self._repo.get_session(user_id, session_id)
        if session is None:
            raise SessionNotFoundError()
        return await self._page_messages(
            session_id, after_sequence_no, limit, feedback_user_id=user_id
        )

    async def list_messages_for_admin(
        self, session_id: str, after_sequence_no: int, limit: int
    ) -> MessagePageData:
        """Admin branch: no per-user ownership check (access is already gated
        by the ``get_current_admin`` dependency)."""
        return await self._page_messages(
            session_id, after_sequence_no, limit, feedback_user_id=None
        )

    async def _page_messages(
        self,
        session_id: str,
        after_sequence_no: int,
        limit: int,
        *,
        feedback_user_id: str | None,
    ) -> MessagePageData:
        rows = await self._repo.list_messages_after(
            session_id, after_sequence_no, limit + 1
        )
        has_more = len(rows) > limit
        page_rows = rows[:limit]
        if feedback_user_id is not None:
            feedbacks = await self._repo.feedback_for_messages(
                feedback_user_id, [m.id for m in page_rows]
            )
        else:
            feedbacks = await self._repo.feedback_for_messages_any(
                [m.id for m in page_rows]
            )
        assistant_ids = [m.id for m in page_rows if m.role == "ASSISTANT"]
        from app.repositories.answer_repository import AnswerRepository

        answer_repo = AnswerRepository(self._session)
        citation_groups = await answer_repo.citations_for_messages(assistant_ids)
        suggestion_groups = await answer_repo.suggestions_for_messages(assistant_ids)
        items = [
            build_message_out(
                id=m.id,
                sequence_no=m.sequence_no,
                role=m.role,
                content=m.content,
                status=m.status,
                intent_code=m.intent_code,
                finish_reason=m.finish_reason,
                created_at=m.created_at,
                feedback=(
                    build_feedback_out(feedbacks[m.id])
                    if m.id in feedbacks
                    else None
                ),
                citations=_citation_outs(citation_groups.get(m.id, [])),
                suggestions=[
                    s.content for s in suggestion_groups.get(m.id, [])
                ],
            )
            for m in page_rows
        ]
        next_seq = page_rows[-1].sequence_no if page_rows else after_sequence_no
        return MessagePageData(
            items=items,
            has_more=has_more,
            next_after_sequence_no=next_seq,
        )

    # ---- internal message persistence (never exposed as a route) ----

    async def append_message(
        self,
        user_id: str,
        session_id: str,
        *,
        role: str,
        content: str,
        status: str,
        finish_reason: str | None = None,
        intent_code: str | None = None,
    ) -> Message:
        """Append one message inside a transaction, strictly incrementing sequence.

        Row-locks the session so concurrent appends to the same session receive
        unique, strictly increasing sequence numbers.
        """
        self._validate_message_inputs(role, content, status, finish_reason)
        locked = await self._repo.lock_session(user_id, session_id)
        if locked is None:
            raise SessionNotFoundError()
        max_seq = await self._repo.max_sequence_no(session_id)
        next_seq = (max_seq or 0) + 1
        now = utc_now()
        message = await self._repo.insert_message(
            session_id=session_id,
            sequence_no=next_seq,
            role=role,
            content=content,
            status=status,
            intent_code=intent_code,
            finish_reason=finish_reason,
            created_at=now,
        )
        await self._repo.touch_session(session_id, now)
        await self._session.commit()
        return message

    @staticmethod
    def _validate_message_inputs(
        role: str, content: str, status: str, finish_reason: str | None
    ) -> None:
        if role not in _USER_ROLES:
            raise ValueError("role 必须是 USER 或 ASSISTANT")
        if status not in _MESSAGE_STATUSES:
            raise ValueError("status 非法")
        if finish_reason is not None and finish_reason not in _FINISH_REASONS:
            raise ValueError("finish_reason 非法")
        if role == "USER":
            if status != "COMPLETED" or finish_reason is not None:
                raise ValueError("USER 消息必须为 COMPLETED 且 finish_reason 为空")
            return
        # v0.7 状态-完成原因约束：COMPLETED 只允许 NORMAL/FALLBACK；
        # FAILED 必须 ERROR；CANCELLED 必须 CLIENT_DISCONNECTED；
        # PENDING/STREAMING 无 finish reason。
        if status == "COMPLETED":
            if not content:
                raise ValueError("COMPLETED AI 消息正文不能为空")
            if finish_reason not in ("NORMAL", "FALLBACK"):
                raise ValueError("COMPLETED AI 消息只允许 NORMAL/FALLBACK 完成原因")
        elif status == "FAILED":
            if finish_reason != "ERROR":
                raise ValueError("FAILED AI 消息必须携带 ERROR 完成原因")
        elif status == "CANCELLED":
            if finish_reason != "CLIENT_DISCONNECTED":
                raise ValueError("CANCELLED AI 消息必须携带 CLIENT_DISCONNECTED 完成原因")
        elif finish_reason is not None:
            raise ValueError("PENDING/STREAMING 消息不应携带 finish_reason")


def _citation_outs(citations: list[Any]) -> list[Any]:
    from app.schemas.message import CitationOut

    return [
        CitationOut(
            source_no=citation.source_no,
            citation_key=citation.citation_key,
            document_id=citation.document_id,
            document_name=citation.document_name_snapshot,
            snippet=citation.snippet_snapshot,
            heading=citation.heading_snapshot,
            page_start=citation.page_start,
            page_end=citation.page_end,
        )
        for citation in citations
    ]
