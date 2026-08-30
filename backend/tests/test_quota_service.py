"""Daily question quota tests: consumption, limit, read-only meta shape."""

import pytest

from app.core.config import Settings
from app.core.errors import DailyQuotaExceededError
from app.db.models.user import utc_now
from app.services.quota_service import QuotaService
from tests.fake_quota_session import FakeQuotaSession

USER = "11111111-1111-1111-1111-111111111111"


def _settings(limit: int = 100) -> Settings:
    return Settings(_env_file=None, daily_question_limit=limit)


class TestQuotaService:
    async def test_first_consume_counts_one(self):
        session = FakeQuotaSession()
        service = QuotaService(_settings(limit=100))
        snap = await service.consume(USER, session)
        assert snap.used == 1
        assert snap.remaining == 99
        assert snap.limit == 100

    async def test_increment_until_limit(self):
        session = FakeQuotaSession()
        service = QuotaService(_settings(limit=3))
        for expected in (1, 2, 3):
            snap = await service.consume(USER, session)
            assert snap.used == expected

    async def test_exceeding_limit_raises(self):
        session = FakeQuotaSession()
        service = QuotaService(_settings(limit=2))
        await service.consume(USER, session)
        await service.consume(USER, session)
        with pytest.raises(DailyQuotaExceededError) as exc:
            await service.consume(USER, session)
        assert exc.value.status_code == 429
        assert exc.value.code == "DAILY_QUOTA_EXCEEDED"
        assert exc.value.details == {"limit": 2, "used": 2}

    async def test_current_is_read_only(self):
        session = FakeQuotaSession()
        service = QuotaService(_settings(limit=100))
        await service.consume(USER, session)
        date = QuotaService.usage_date_of(utc_now())
        before = session.counters[(USER, date)].question_count
        snap = await service.current(USER, session)
        assert snap.used == before
        assert session.counters[(USER, date)].question_count == before

    async def test_current_before_any_consume(self):
        session = FakeQuotaSession()
        service = QuotaService(_settings(limit=100))
        snap = await service.current(USER, session)
        assert snap.used == 0
        assert snap.remaining == 100

    async def test_reset_meta_shape(self):
        session = FakeQuotaSession()
        service = QuotaService(_settings(limit=100))
        snap = await service.consume(USER, session)
        meta = snap.to_meta()
        assert meta["limit"] == 100
        assert meta["used"] == 1
        assert meta["remaining"] == 99
        assert meta["reset_at"].endswith("Z")
