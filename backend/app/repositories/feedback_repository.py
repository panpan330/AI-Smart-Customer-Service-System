"""Feedback data access with ownership-verified row locking."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.chat_session import ChatSession
from app.db.models.message import Message
from app.db.models.message_feedback import MessageFeedback


class FeedbackRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def lock_feedbackable_message(
        self, user_id: str, message_id: str
    ) -> Message | None:
        """Lock the target message row while verifying the session owner.

        The `user_id -> session -> message` chain is enforced in SQL so a
        non-owner can never see or lock another user's message.
        """
        stmt = (
            select(Message)
            .join(ChatSession, ChatSession.id == Message.session_id)
            .where(
                Message.id == message_id,
                ChatSession.user_id == user_id,
            )
            .with_for_update()
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_feedback(
        self, user_id: str, message_id: str
    ) -> MessageFeedback | None:
        stmt = select(MessageFeedback).where(
            MessageFeedback.user_id == user_id,
            MessageFeedback.assistant_message_id == message_id,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def create_feedback(
        self, user_id: str, message_id: str, rating: int, comment: str | None
    ) -> MessageFeedback:
        feedback = MessageFeedback(
            user_id=user_id,
            assistant_message_id=message_id,
            rating=rating,
            comment=comment,
        )
        self._session.add(feedback)
        await self._session.flush()
        return feedback

    async def update_feedback(
        self, feedback: MessageFeedback, rating: int, comment: str | None
    ) -> None:
        # 更新保留原 id/created_at，只改变 rating/comment/updated_at
        feedback.rating = rating
        feedback.comment = comment
        await self._session.flush()

    async def delete_feedback(self, feedback: MessageFeedback) -> None:
        await self._session.delete(feedback)
        await self._session.flush()
