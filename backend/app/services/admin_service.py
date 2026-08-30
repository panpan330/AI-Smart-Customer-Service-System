"""Admin console service (v1.3): masked lists, metrics overview/daily, session detail.

Concurrency/statistics rules:
- All queries go through ``datetime`` bounds already converted from an
  ``Asia/Shanghai`` (fixed UTC+8) day window, so every date bucket is
  consistent regardless of server tz.
- Lists use ``limit+1`` pagination and eager joins (no per-row N+1); the
  feedback list pulls question/answer summaries and citation counts in the
  same query group.
- The metrics never add a stats table: counts aggregate the existing
  ``answer_runs`` / ``message_feedback`` fact rows directly.
- User identifiers are masked before leaving the service.
"""

from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.masking import mask_email, mask_phone
from app.db.models.answer_run import AnswerRun
from app.db.models.chat_session import ChatSession
from app.db.models.message import Message
from app.db.models.message_citation import MessageCitation
from app.db.models.message_feedback import MessageFeedback
from app.db.models.user import User, utc_now
from app.schemas.session import PaginationMeta, build_pagination_meta

# Fixed UTC+8, no DST (project constraint; Windows lacks tzdata).
_SHANGHAI_OFFSET = timedelta(hours=8)

_DEFAULT_DAYS = 30
_MAX_DAYS = 366


class AdminDateBoundary:
    """Resolved Asia/Shanghai day-window bounds."""

    def __init__(self, *,
                 start_utc: datetime,
                 end_utc: datetime,  # exclusive
                 start_date: date,
                 end_date: date,
                 date_list: list[str]) -> None:
        self.start_utc = start_utc
        self.end_utc = end_utc
        self.start_date = start_date
        self.end_date = end_date
        self.date_list = date_list  # ["YYYY-MM-DD", ...] asc, every day filled


def asia_date_range(date_from: date | None, date_to: date | None) -> AdminDateBoundary:
    """Resolve the Asia/Shanghai day window (default: last 30 days, max 366).

    ``date_to`` is inclusive end day; the query spans
    ``[date_from 00:00 +08:00, date_to+1 00:00 +08:00)`` in UTC.
    """
    today = (utc_now() + _SHANGHAI_OFFSET).date()
    if date_to is None:
        date_to = today
    if date_from is None:
        date_from = date_to - timedelta(days=_DEFAULT_DAYS - 1)
    if date_from > date_to:
        raise ValueError("date_from 不能晚于 date_to")
    span = (date_to - date_from).days
    if span > _MAX_DAYS:
        raise ValueError("日期范围最长 366 天")
    # convert a naive Asia/Shanghai YYYY-MM-DD midnight to a naive UTC datetime
    start_utc = datetime(date_from.year, date_from.month, date_from.day) - _SHANGHAI_OFFSET
    end_day = date_to + timedelta(days=1)  # end exclusive = date_to+1 00:00 Asia
    end_utc = datetime(end_day.year, end_day.month, end_day.day) - _SHANGHAI_OFFSET
    date_list = []
    cursor = date_from
    while cursor <= date_to:
        date_list.append(cursor.isoformat())
        cursor += timedelta(days=1)
    return AdminDateBoundary(
        start_utc=start_utc, end_utc=end_utc,
        start_date=date_from, end_date=date_to, date_list=date_list,
    )


def mask_account(user: User) -> str | None:
    """Mask the user's email or phone (email preferred when present)."""
    if user.email:
        return mask_email(user.email)
    return mask_phone(user.phone)


class AdminService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ---- metrics overview ----

    async def metrics_overview(
        self, date_from: date | None, date_to: date | None
    ) -> dict[str, object]:
        b = asia_date_range(date_from, date_to)
        total = await self._run_counts_overview(b.start_utc, b.end_utc)
        fb = await self._run_feedback_counts(b.start_utc, b.end_utc)
        return self._compose_overview(total, fb)

    @staticmethod
    def _compose_overview(total: dict[str, int | float | None],
                          fb: dict[str, int]) -> dict[str, object]:
        """Pure: build overview from raw counts (unit-testable)."""
        completed = int(total.get("completed") or 0)
        fallback = int(total.get("fallback") or 0)
        failed = int(total.get("failed") or 0)
        accepted = int(total.get("accepted") or 0)
        avg_lat: float | None = total.get("avg_latency_ms")
        positive = int(fb.get("positive") or 0)
        negative = int(fb.get("negative") or 0)
        fallback_rate = fallback / accepted if accepted > 0 else 0.0
        avg_ms = int(round(avg_lat)) if avg_lat is not None else 0
        return {
            "accepted_questions": accepted,
            "completed_answers": completed,
            "fallback_answers": fallback,
            "failed_answers": failed,
            "fallback_rate": round(fallback_rate, 6),
            "positive_feedback": positive,
            "negative_feedback": negative,
            "average_first_token_latency_ms": avg_ms,
        }

    async def _run_counts_overview(
        self, start: datetime, end: datetime
    ) -> dict[str, int | float | None]:
        stmt = (
            select(
                func.count().label("accepted"),
                func.sum(
                    case((AnswerRun.status == "COMPLETED", 1), else_=0)
                ).label("completed"),
                func.sum(case((AnswerRun.status == "FALLBACK", 1), else_=0)).label("fallback"),
                func.sum(case((AnswerRun.status == "FAILED", 1), else_=0)).label("failed"),
                func.avg(AnswerRun.first_token_latency_ms).label("avg_latency_ms"),
            )
            .where(AnswerRun.started_at >= start, AnswerRun.started_at < end)
        )
        row = (await self._session.execute(stmt)).one()
        return {
            "accepted": row.accepted,
            "completed": row.completed,
            "fallback": row.fallback,
            "failed": row.failed,
            "avg_latency_ms": row.avg_latency_ms,
        }

    async def _run_feedback_counts(self, start: datetime, end: datetime) -> dict[str, int]:
        stmt = (
            select(
                MessageFeedback.rating,
                func.count().label("cnt"),
            )
            .where(MessageFeedback.created_at >= start, MessageFeedback.created_at < end)
            .group_by(MessageFeedback.rating)
        )
        rows = (await self._session.execute(stmt)).all()
        positive = 0
        negative = 0
        for rating, cnt in rows:
            if rating == 1:
                positive += cnt
            elif rating == -1:
                negative += cnt
        return {"positive": positive, "negative": negative}

    # ---- metrics daily ----

    async def metrics_daily(
        self, date_from: date | None, date_to: date | None
    ) -> dict[str, object]:
        b = asia_date_range(date_from, date_to)
        rows = await self._run_daily_rows(b.start_utc, b.end_utc)
        return {"timezone": "Asia/Shanghai",
                "items": self._fill_daily(b.date_list, rows)}

    @staticmethod
    def _fill_daily(date_list: list[str], rows: list[tuple[str, str]]) -> list[dict[str, object]]:
        """Pure: group raw ``(asia_date, status)`` rows -> per-day counts, fill 0."""
        by_day: dict[str, dict[str, int]] = {
            d: {"accepted_questions": 0, "completed_answers": 0,
                "fallback_answers": 0, "failed_answers": 0} for d in date_list
        }
        for asia_date, status in rows:
            bucket = by_day.get(asia_date)
            if bucket is None:
                continue
            bucket["accepted_questions"] += 1
            if status == "COMPLETED":
                bucket["completed_answers"] += 1
            elif status == "FALLBACK":
                bucket["fallback_answers"] += 1
            elif status == "FAILED":
                bucket["failed_answers"] += 1
        return [
            {"date": d, **by_day[d]} for d in date_list
        ]

    async def _run_daily_rows(self, start: datetime, end: datetime) -> list[tuple[str, str]]:
        # Fetch (asia_day, status) raw rows; group in Python so the bucket is
        # independent of SQL dialect and unit-testable.
        stmt = select(AnswerRun.started_at, AnswerRun.status).where(
            AnswerRun.started_at >= start, AnswerRun.started_at < end
        )
        rows = (await self._session.execute(stmt)).all()
        out = []
        for started_at, status in rows:
            if started_at is None:
                continue
            asia = (started_at + _SHANGHAI_OFFSET).date().isoformat()
            out.append((asia, status))
        return out

    # ---- sessions list ----

    async def list_sessions(
        self,
        *,
        page: int,
        page_size: int,
        date_from: date | None,
        date_to: date | None,
        intent: str | None,
        has_dislike: bool | None,
    ) -> tuple[list[dict[str, object]], PaginationMeta]:
        b = asia_date_range(date_from, date_to)
        # recent-user-message intent (correlated subquery)
        recent_intent = (
            select(Message.intent_code)
            .where(
                Message.session_id == ChatSession.id,
                Message.role == "USER",
            )
            .order_by(Message.sequence_no.desc())
            .limit(1)
            .correlate(ChatSession)
            .scalar_subquery()
        )
        dislike_exists = (
            select(func.count())
            .select_from(MessageFeedback)
            .join(Message, Message.id == MessageFeedback.assistant_message_id)
            .where(
                MessageFeedback.rating == -1,
                Message.session_id == ChatSession.id,
            )
            .correlate(ChatSession)
            .exists()
        )
        filters = [
            ChatSession.created_at >= b.start_utc,
            ChatSession.created_at < b.end_utc,
            ChatSession.status.in_(("ACTIVE", "ARCHIVED")),
        ]
        if intent is not None:
            filters.append(recent_intent == intent)
        if has_dislike is not None:
            filters.append(dislike_exists == has_dislike)
        where = (*filters,)
        total = (await self._session.execute(
            select(func.count(func.distinct(ChatSession.id)))
            .join(User, User.id == ChatSession.user_id)
            .outerjoin(Message, Message.session_id == ChatSession.id)
            .where(*where)
        )).scalar_one()
        stmt = (
            select(
                ChatSession,
                User.id.label("user_id"),
                User.email.label("user_email"),
                User.phone.label("user_phone"),
                func.count(Message.id).label("message_count"),
                recent_intent.label("intent"),
                dislike_exists.label("has_dislike"),
            )
            .join(User, User.id == ChatSession.user_id)
            .outerjoin(Message, Message.session_id == ChatSession.id)
            .where(*where)
            .group_by(ChatSession.id, User.id, User.email, User.phone)
            .order_by(ChatSession.last_message_at.desc(),
                      ChatSession.created_at.desc())
            .limit(page_size + 1)
            .offset((page - 1) * page_size)
        )
        rows = (await self._session.execute(stmt)).all()
        items = [self._session_item(r) for r in rows[:page_size]]
        meta = build_pagination_meta(page, page_size, total)
        return items, meta

    @staticmethod
    def _session_item(row: Any) -> dict[str, object]:
        session, user_id, email, phone, message_count, intent, has_dislike = row
        account = mask_email(email) if email else mask_phone(phone)
        return {
            "id": session.id,
            "title": session.title,
            "status": session.status.lower(),
            "user": {"user_id": user_id, "account": account},
            "message_count": message_count,
            "intent": intent,
            "has_dislike": has_dislike,
            "last_message_at": session.last_message_at,
            "created_at": session.created_at,
        }

    # ---- feedback list ----

    async def list_feedback(
        self,
        *,
        page: int,
        page_size: int,
        rating: str | None,
        date_from: date | None,
        date_to: date | None,
    ) -> tuple[list[dict[str, object]], PaginationMeta]:
        b = asia_date_range(date_from, date_to)
        rating_val = 1 if rating == "like" else (-1 if rating == "dislike" else None)
        # related question/answer content + citation count (batch, avoid N+1)
        assistant_msg = (
            select(Message.id, Message.session_id, Message.content)
            .where(Message.role == "ASSISTANT")
            .subquery()
        )
        user_msg = (
            select(Message.id, Message.session_id, Message.content)
            .where(Message.role == "USER")
            .subquery()
        )
        cite_count = (
            select(func.count())
            .select_from(MessageCitation)
            .where(MessageCitation.assistant_message_id == assistant_msg.c.id)
            .scalar_subquery()
        )
        conds = [
            MessageFeedback.created_at >= b.start_utc,
            MessageFeedback.created_at < b.end_utc,
        ]
        if rating_val is not None:
            conds.append(MessageFeedback.rating == rating_val)
        from_stmt = select(MessageFeedback.id).where(*conds)
        total = (await self._session.execute(
            select(func.count()).select_from(from_stmt.subquery())
        )).scalar_one()
        stmt = (
            select(
                MessageFeedback,
                User.id.label("user_id"),
                User.email.label("user_email"),
                User.phone.label("user_phone"),
                assistant_msg.c.session_id.label("session_id"),
                user_msg.c.content.label("question_content"),
                assistant_msg.c.content.label("answer_content"),
                cite_count.label("citation_count"),
            )
            .join(User, User.id == MessageFeedback.user_id)
            .join(assistant_msg, assistant_msg.c.id == MessageFeedback.assistant_message_id)
            .outerjoin(user_msg, user_msg.c.id == assistant_msg.c.id)
            .where(*conds)
            .order_by(MessageFeedback.created_at.desc())
            .limit(page_size + 1)
            .offset((page - 1) * page_size)
        )
        rows = (await self._session.execute(stmt)).all()
        items = [self._feedback_item(r) for r in rows[:page_size]]
        meta = build_pagination_meta(page, page_size, total)
        return items, meta

    @staticmethod
    def _feedback_item(row: Any) -> dict[str, object]:
        fb, user_id, email, phone, session_id, question, answer, citation_count = row
        account = mask_email(email) if email else mask_phone(phone)
        return {
            "id": fb.id,
            "user": {"user_id": user_id, "account": account},
            "session_id": session_id,
            "rating": "like" if fb.rating == 1 else "dislike",
            "comment": fb.comment,
            "question_summary": question,
            "answer_summary": answer,
            "citation_count": citation_count,
            "created_at": fb.created_at,
        }

    # ---- session detail ----

    async def get_session_detail(self, session_id: str) -> dict[str, object] | None:
        # masked owner + session; messages are returned via get_session_messages.
        stmt = (
            select(
                ChatSession,
                User.id.label("user_id"),
                User.email.label("user_email"),
                User.phone.label("user_phone"),
                func.count(Message.id).label("message_count"),
            )
            .join(User, User.id == ChatSession.user_id)
            .outerjoin(Message, Message.session_id == ChatSession.id)
            .where(ChatSession.id == session_id)
            .group_by(ChatSession.id, User.id, User.email, User.phone)
        )
        row = (await self._session.execute(stmt)).first()
        if row is None:
            return None
        session, user_id, email, phone, message_count = row
        account = mask_email(email) if email else mask_phone(phone)
        return {
            "id": session.id,
            "title": session.title,
            "status": session.status.lower(),
            "user": {"user_id": user_id, "account": account},
            "message_count": message_count,
            "last_message_at": session.last_message_at,
            "created_at": session.created_at,
            "updated_at": session.updated_at,
        }
