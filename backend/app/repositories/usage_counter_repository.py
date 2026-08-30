"""Daily usage counter data access (v0.8 daily question quota).

All methods participate in the caller's transaction; the repository never
commits. Concurrency-safe row creation uses a MySQL `INSERT ... ON DUPLICATE KEY
UPDATE` no-op so the row always exists, followed by a `SELECT ... FOR UPDATE`
that serializes same-user increments across sessions. No outer
`IntegrityError` catch-and-reuse of the session.
"""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DailyQuotaExceededError
from app.db.models.daily_usage_counter import DailyUsageCounter
from app.db.models.user import utc_now


class UsageCounterRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def ensure_row(self, user_id: str, usage_date: str) -> None:
        """Create the counter row if absent; never resets an existing count."""
        stmt = (
            mysql_insert(DailyUsageCounter)
            .values(user_id=user_id, usage_date=usage_date, question_count=0)
            .on_duplicate_key_update(
                question_count=DailyUsageCounter.question_count,
                updated_at=utc_now(),
            )
        )
        await self._session.execute(stmt)
        await self._session.flush()

    async def lock_and_increment(
        self, user_id: str, usage_date: str, limit: int
    ) -> int:
        """Row-lock the counter, enforce the limit and increment atomically."""
        stmt = (
            select(DailyUsageCounter)
            .where(
                DailyUsageCounter.user_id == user_id,
                DailyUsageCounter.usage_date == usage_date,
            )
            .with_for_update()
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        used = row.question_count if row is not None else 0
        if used >= limit:
            raise DailyQuotaExceededError(limit, used)
        used += 1
        now = utc_now()
        if row is None:
            self._session.add(
                DailyUsageCounter(
                    user_id=user_id,
                    usage_date=usage_date,
                    question_count=used,
                    updated_at=now,
                )
            )
        else:
            row.question_count = used
            row.updated_at = now
        await self._session.flush()
        return used

    async def get_counter(
        self, user_id: str, usage_date: str
    ) -> DailyUsageCounter | None:
        stmt = select(DailyUsageCounter).where(
            DailyUsageCounter.user_id == user_id,
            DailyUsageCounter.usage_date == usage_date,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    @staticmethod
    def touch_updated_at(row: DailyUsageCounter, at: datetime) -> None:
        row.updated_at = at
