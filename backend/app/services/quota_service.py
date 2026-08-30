"""Daily question quota service (v0.8).

The quota is enforced at accept time inside the same short transaction as the
message/run creation. The `usage_date` boundary is `Asia/Shanghai` (fixed
UTC+8, no DST) computed from the current UTC time; crossing midnight naturally
starts a fresh daily row. Rewrite/aux internal calls do NOT consume quota.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.models.user import utc_now
from app.repositories.usage_counter_repository import UsageCounterRepository

# Asia/Shanghai is fixed UTC+8 (no DST). Windows lacks tzdata so we use a
# constant offset instead of zoneinfo; validated in Settings.
_SHANGHAI_OFFSET = timedelta(hours=8)


@dataclass(frozen=True)
class QuotaSnapshot:
    limit: int
    used: int
    remaining: int
    reset_at: datetime

    def to_meta(self) -> dict[str, object]:
        return {
            "limit": self.limit,
            "used": self.used,
            "remaining": self.remaining,
            "reset_at": self.reset_at.isoformat(timespec="seconds") + "Z",
        }


class QuotaService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @staticmethod
    def usage_date_of(now: datetime) -> str:
        """Convert a naive UTC datetime to Asia/Shanghai calendar date."""
        local = now + _SHANGHAI_OFFSET
        return local.strftime("%Y-%m-%d")

    @staticmethod
    def reset_at_of(now: datetime) -> datetime:
        """Next Asia/Shanghai midnight, expressed as a naive UTC datetime."""
        local_now = now + _SHANGHAI_OFFSET
        next_local_midnight = (
            local_now.replace(hour=0, minute=0, second=0, microsecond=0)
            + timedelta(days=1)
        )
        return next_local_midnight - _SHANGHAI_OFFSET

    async def consume(self, user_id: str, session: AsyncSession) -> QuotaSnapshot:
        """Atomically ensure + lock + increment the counter within the caller txn."""
        repo = UsageCounterRepository(session)
        now = utc_now()
        date = self.usage_date_of(now)
        await repo.ensure_row(user_id, date)
        used = await repo.lock_and_increment(
            user_id, date, self._settings.daily_question_limit
        )
        return self._snapshot(used, now)

    async def current(self, user_id: str, session: AsyncSession) -> QuotaSnapshot:
        """Read the counter without consuming (used for replay/metadata display)."""
        repo = UsageCounterRepository(session)
        now = utc_now()
        date = self.usage_date_of(now)
        row = await repo.get_counter(user_id, date)
        used = row.question_count if row is not None else 0
        return self._snapshot(used, now)

    def _snapshot(self, used: int, now: datetime) -> QuotaSnapshot:
        limit = self._settings.daily_question_limit
        return QuotaSnapshot(
            limit=limit,
            used=used,
            remaining=max(limit - used, 0),
            reset_at=self.reset_at_of(now),
        )
