"""Feedback use cases: create/update and cancel, with row-lock serialization."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import MessageNotFeedbackableError, MessageNotFoundError
from app.db.models.message import Message
from app.db.models.message_feedback import MessageFeedback
from app.repositories.feedback_repository import FeedbackRepository
from app.schemas.feedback import rating_to_db

_DUPLICATE_FEEDBACK_MARKER = "uk_message_feedback_user_message"


class FeedbackService:
    def __init__(self, session: AsyncSession) -> None:
        self._repo = FeedbackRepository(session)
        self._session = session

    async def upsert_feedback(
        self,
        user_id: str,
        message_id: str,
        rating: str,
        comment: str | None,
    ) -> tuple[MessageFeedback, bool]:
        """Create (201) or update (200) the current user's feedback.

        The message row lock serializes concurrent upserts for the same message;
        the unique constraint is the last line of defense and triggers one retry.
        """
        try:
            return await self._upsert_once(user_id, message_id, rating, comment)
        except IntegrityError as exc:
            await self._session.rollback()
            if not self._is_feedback_duplicate(exc):
                raise
            return await self._upsert_once(user_id, message_id, rating, comment)

    async def _upsert_once(
        self,
        user_id: str,
        message_id: str,
        rating: str,
        comment: str | None,
    ) -> tuple[MessageFeedback, bool]:
        message = await self._repo.lock_feedbackable_message(user_id, message_id)
        if message is None:
            raise MessageNotFoundError()
        self._ensure_feedbackable(message)
        feedback = await self._repo.get_feedback(user_id, message_id)
        if feedback is None:
            feedback = await self._repo.create_feedback(
                user_id, message_id, rating_to_db(rating), comment
            )
            created = True
        else:
            await self._repo.update_feedback(feedback, rating_to_db(rating), comment)
            created = False
        await self._session.commit()
        return feedback, created

    async def delete_feedback(self, user_id: str, message_id: str) -> None:
        """Cancel feedback; idempotent 204 whether or not a row exists."""
        message = await self._repo.lock_feedbackable_message(user_id, message_id)
        if message is None:
            raise MessageNotFoundError()
        self._ensure_feedbackable(message)
        feedback = await self._repo.get_feedback(user_id, message_id)
        if feedback is not None:
            await self._repo.delete_feedback(feedback)
        await self._session.commit()

    @staticmethod
    def _ensure_feedbackable(message: Message) -> None:
        if message.role != "ASSISTANT" or message.status != "COMPLETED":
            raise MessageNotFeedbackableError()

    @staticmethod
    def _is_feedback_duplicate(exc: IntegrityError) -> bool:
        orig = exc.orig
        if orig is None:
            return False
        message = str(orig).lower()
        return ("1062" in message or "duplicate" in message) and (
            _DUPLICATE_FEEDBACK_MARKER in message
        )
