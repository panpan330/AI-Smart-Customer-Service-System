"""Conversation data access (sessions + messages) with N+1-free aggregates."""

from datetime import datetime

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.chat_session import ChatSession
from app.db.models.message import Message
from app.db.models.message_feedback import MessageFeedback
from app.db.models.user import utc_now


class ConversationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ---- sessions ----

    async def create_session(self, user_id: str, title: str) -> ChatSession:
        session = ChatSession(user_id=user_id, title=title, status="ACTIVE")
        self._session.add(session)
        await self._session.flush()
        return session

    async def count_sessions(self, user_id: str, status: str | None) -> int:
        stmt = select(func.count()).select_from(ChatSession).where(
            ChatSession.user_id == user_id
        )
        if status is not None:
            stmt = stmt.where(ChatSession.status == status)
        result = await self._session.execute(stmt)
        return int(result.scalar_one())

    async def list_sessions_page(
        self, user_id: str, status: str | None, limit: int, offset: int
    ) -> list[ChatSession]:
        stmt = (
            select(ChatSession)
            .where(ChatSession.user_id == user_id)
            .order_by(ChatSession.last_message_at.desc(), ChatSession.id.desc())
            .limit(limit)
            .offset(offset)
        )
        if status is not None:
            stmt = stmt.where(ChatSession.status == status)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def message_counts_for_sessions(
        self, session_ids: list[str]
    ) -> dict[str, int]:
        """One GROUP BY query for all message counts; no per-session queries."""
        if not session_ids:
            return {}
        stmt = (
            select(Message.session_id, func.count().label("cnt"))
            .where(Message.session_id.in_(session_ids))
            .group_by(Message.session_id)
        )
        result = await self._session.execute(stmt)
        return {row.session_id: int(row.cnt) for row in result}

    async def last_messages_for_sessions(
        self, session_ids: list[str]
    ) -> dict[str, tuple[str, datetime]]:
        """One self-join query returning the highest-sequence message per session."""
        if not session_ids:
            return {}
        max_seq = (
            select(Message.session_id, func.max(Message.sequence_no).label("max_seq"))
            .where(Message.session_id.in_(session_ids))
            .group_by(Message.session_id)
            .subquery()
        )
        stmt = (
            select(Message.session_id, Message.content, Message.created_at)
            .join(
                max_seq,
                and_(
                    Message.session_id == max_seq.c.session_id,
                    Message.sequence_no == max_seq.c.max_seq,
                ),
            )
            .order_by(Message.session_id)
        )
        result = await self._session.execute(stmt)
        return {row.session_id: (row.content, row.created_at) for row in result}

    async def get_session(self, user_id: str, session_id: str) -> ChatSession | None:
        stmt = select(ChatSession).where(
            ChatSession.id == session_id, ChatSession.user_id == user_id
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def count_messages(self, session_id: str) -> int:
        stmt = (
            select(func.count())
            .select_from(Message)
            .where(Message.session_id == session_id)
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one())

    # ---- internal message persistence (not exposed as a route) ----

    async def lock_session(
        self, user_id: str, session_id: str
    ) -> ChatSession | None:
        """Row-lock the session to serialize sequence allocation for one session."""
        stmt = (
            select(ChatSession)
            .where(ChatSession.id == session_id, ChatSession.user_id == user_id)
            .with_for_update()
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def max_sequence_no(self, session_id: str) -> int | None:
        stmt = select(func.max(Message.sequence_no)).where(
            Message.session_id == session_id
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def insert_message(
        self,
        *,
        session_id: str,
        sequence_no: int,
        role: str,
        content: str,
        status: str,
        intent_code: str | None,
        finish_reason: str | None,
        created_at: datetime,
    ) -> Message:
        message = Message(
            session_id=session_id,
            sequence_no=sequence_no,
            role=role,
            content=content,
            status=status,
            intent_code=intent_code,
            finish_reason=finish_reason,
            created_at=created_at,
            updated_at=created_at,
        )
        self._session.add(message)
        await self._session.flush()
        return message

    async def touch_session(self, session_id: str, at: datetime) -> None:
        session = await self._session.get(ChatSession, session_id)
        if session is not None:
            session.last_message_at = at
            session.updated_at = utc_now()
            await self._session.flush()

    # ---- message history reads ----

    async def list_messages_after(
        self, session_id: str, after_sequence_no: int, limit_plus_one: int
    ) -> list[Message]:
        stmt = (
            select(Message)
            .where(
                Message.session_id == session_id,
                Message.sequence_no > after_sequence_no,
            )
            .order_by(Message.sequence_no.asc())
            .limit(limit_plus_one)
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def feedback_for_messages(
        self, user_id: str, message_ids: list[str]
    ) -> dict[str, MessageFeedback]:
        """Only the current user's feedback is ever joined into history reads."""
        if not message_ids:
            return {}
        stmt = select(MessageFeedback).where(
            MessageFeedback.user_id == user_id,
            MessageFeedback.assistant_message_id.in_(message_ids),
        )
        result = await self._session.execute(stmt)
        return {
            fb.assistant_message_id: fb
            for fb in result.scalars().all()
        }
