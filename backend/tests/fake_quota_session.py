"""In-memory fake session for v0.8 daily-quota tests.

Handles the two SQL shapes the UsageCounterRepository emits: the MySQL
`INSERT ... ON DUPLICATE KEY UPDATE` no-op (ensure_row) and the
`SELECT ... FROM daily_usage_counters ... FOR UPDATE` (lock_and_increment).
Rows are keyed by (user_id, usage_date). Concurrency/locking evidence comes
from real MySQL integration.
"""

import uuid

from app.db.models.daily_usage_counter import DailyUsageCounter
from app.db.models.user import utc_now
from tests.fake_conversation_session import FakeResult, FakeSession


class FakeQuotaSession(FakeSession):
    def __init__(self) -> None:
        super().__init__()
        # key = (user_id, usage_date)
        self.counters: dict[tuple[str, str], DailyUsageCounter] = {}

    async def execute(self, statement, params: dict | None = None):
        from sqlalchemy.dialects import mysql

        compiled = statement.compile(dialect=mysql.dialect())
        sql = str(compiled)
        compiled_params = dict(compiled.params)
        if params:
            compiled_params.update(params)
        params = compiled_params

        upper = sql.strip().upper()
        if upper.startswith("INSERT INTO DAILY_USAGE_COUNTERS"):
            return self._ensure_row(params)
        if "FROM DAILY_USAGE_COUNTERS" in upper:
            return self._select_counter(params)
        return await super().execute(statement)

    def _ensure_row(self, params: dict) -> FakeResult:
        user_id = next(v for k, v in params.items() if "user_id" in k)
        usage_date = next(v for k, v in params.items() if "usage_date" in k)
        key = (user_id, usage_date)
        if key not in self.counters:
            self.counters[key] = DailyUsageCounter(
                user_id=user_id,
                usage_date=usage_date,
                question_count=0,
                updated_at=utc_now(),
            )
        return FakeResult([])

    def _select_counter(self, params: dict) -> FakeResult:
        user_id = next(v for k, v in params.items() if "user_id" in k)
        usage_date = next(v for k, v in params.items() if "usage_date" in k)
        row = self.counters.get((user_id, usage_date))
        return FakeResult([row] if row is not None else [])

    async def flush(self) -> None:
        if self.flush_error is not None:
            error = self.flush_error
            self.flush_error = None
            raise error
        for obj in self.added:
            if obj.id is None:
                obj.id = str(uuid.uuid4())
            now = utc_now()
            if getattr(obj, "created_at", None) is None:
                obj.created_at = now
            if getattr(obj, "updated_at", None) is None:
                obj.updated_at = now
            if isinstance(obj, DailyUsageCounter):
                self.counters[(obj.user_id, obj.usage_date)] = obj
        self.added.clear()

    async def commit(self) -> None:
        self.committed += 1

    async def rollback(self) -> None:
        self.rolled_back += 1
