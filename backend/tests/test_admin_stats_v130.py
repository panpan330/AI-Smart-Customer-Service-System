"""v1.3 admin console: masking, date boundary, metrics formulas (pure unit tests).

These tests exercise the deterministic pure helpers of ``admin_service`` and
``core.masking`` without a database. The live SQL aggregation paths (lists,
overview/daily against MySQL) are covered by the minimal real integration run.
"""

from datetime import date

import pytest

from app.core.masking import mask_email, mask_phone
from app.services.admin_service import (
    AdminService,
    asia_date_range,
)

# ---- masking ----

class TestMasking:
    def test_mask_email_keeps_first_char_and_domain(self):
        assert mask_email("abc@example.com") == "a***@example.com"

    def test_mask_email_empty_returns_none(self):
        assert mask_email(None) is None

    def test_mask_email_no_domain(self):
        assert mask_email("abc") == "a***"

    def test_mask_phone_keeps_first3_last2(self):
        assert mask_phone("13812341234") == "138****34"

    def test_mask_phone_short(self):
        assert mask_phone("12345") == "****"

    def test_mask_phone_empty(self):
        assert mask_phone(None) is None


# ---- date boundary ----

class TestDateBoundary:
    def test_defaults_to_30_days(self):
        b = asia_date_range(None, date(2026, 8, 31))
        assert len(b.date_list) == 30
        assert b.date_list[0] == "2026-08-02"
        assert b.date_list[-1] == "2026-08-31"
        # start = 2026-08-02 00:00 Asia = 2026-08-01 16:00 UTC
        assert b.start_utc.isoformat() == "2026-08-01T16:00:00"
        # end exclusive = 2026-09-01 00:00 Asia = 2026-08-31 16:00 UTC
        assert b.end_utc.isoformat() == "2026-08-31T16:00:00"

    def test_span_more_than_366_days_rejected(self):
        with pytest.raises(ValueError):
            asia_date_range(date(2025, 1, 1), date(2026, 6, 1))

    def test_date_from_after_date_to_rejected(self):
        with pytest.raises(ValueError):
            asia_date_range(date(2026, 9, 1), date(2026, 8, 1))

    def test_explicit_range_fills_every_day(self):
        b = asia_date_range(date(2026, 8, 27), date(2026, 8, 31))
        assert b.date_list == [
            "2026-08-27", "2026-08-28", "2026-08-29",
            "2026-08-30", "2026-08-31",
        ]


# ---- metrics overview formula ----

class TestOverviewFormula:
    def test_fallback_rate_uses_accepted_denominator(self):
        total = {
            "accepted": 1260, "completed": 1180,
            "fallback": 52, "failed": 28, "avg_latency_ms": 890.4,
        }
        fb = {"positive": 186, "negative": 24}
        out = AdminService._compose_overview(total, fb)
        assert out["accepted_questions"] == 1260
        assert out["completed_answers"] == 1180
        assert out["fallback_answers"] == 52
        assert out["failed_answers"] == 28
        assert out["fallback_rate"] == pytest.approx(0.04127, abs=1e-6)
        assert out["positive_feedback"] == 186
        assert out["negative_feedback"] == 24
        assert out["average_first_token_latency_ms"] == 890

    def test_empty_data_returns_zero_and_zero_rate(self):
        total = {"accepted": 0, "completed": 0,
                 "fallback": 0, "failed": 0, "avg_latency_ms": None}
        fb = {"positive": 0, "negative": 0}
        out = AdminService._compose_overview(total, fb)
        assert out == {
            "accepted_questions": 0, "completed_answers": 0,
            "fallback_answers": 0, "failed_answers": 0,
            "fallback_rate": 0.0, "positive_feedback": 0,
            "negative_feedback": 0, "average_first_token_latency_ms": 0,
        }

    def test_no_latency_returns_zero(self):
        total = {"accepted": 1, "completed": 1,
                 "fallback": 0, "failed": 0, "avg_latency_ms": None}
        out = AdminService._compose_overview(total, {"positive": 0, "negative": 0})
        assert out["average_first_token_latency_ms"] == 0


# ---- daily fill (line-chart data) ----

class TestDailyFill:
    def test_fills_missing_days_with_zero(self):
        date_list = ["2026-08-27", "2026-08-28", "2026-08-29"]
        rows = [("2026-08-27", "COMPLETED"), ("2026-08-27", "FALLBACK"),
                ("2026-08-29", "FAILED")]
        out = AdminService._fill_daily(date_list, rows)
        assert out == [
            {"date": "2026-08-27", "accepted_questions": 2,
             "completed_answers": 1, "fallback_answers": 1, "failed_answers": 0},
            {"date": "2026-08-28", "accepted_questions": 0,
             "completed_answers": 0, "fallback_answers": 0, "failed_answers": 0},
            {"date": "2026-08-29", "accepted_questions": 1,
             "completed_answers": 0, "fallback_answers": 0, "failed_answers": 1},
        ]

    def test_empty_rows_all_zero(self):
        date_list = ["2026-08-27", "2026-08-28"]
        out = AdminService._fill_daily(date_list, [])
        assert all(v["accepted_questions"] == 0 for v in out)
        assert len(out) == 2


# ---- item assembly (masked identifiers + field mapping) ----

class TestItemAssembly:
    def test_session_item_masks_account(self):
        from types import SimpleNamespace

        session = SimpleNamespace(
            id="s1", title="t", status="ACTIVE",
            last_message_at=None, created_at=None,
        )
        row = (session, "u1", "abc@example.com", None, 5, "complaint", True)
        item = AdminService._session_item(row)
        assert item["user"] == {"user_id": "u1", "account": "a***@example.com"}
        assert item["status"] == "active"
        assert item["message_count"] == 5
        assert item["intent"] == "complaint"
        assert item["has_dislike"] is True

    def test_session_item_uses_phone_when_no_email(self):
        from types import SimpleNamespace

        session = SimpleNamespace(
            id="s2", title="t", status="ARCHIVED",
            last_message_at=None, created_at=None,
        )
        row = (session, "u2", None, "13812341234", 0, None, False)
        item = AdminService._session_item(row)
        assert item["user"]["account"] == "138****34"

    def test_feedback_item_masks_and_maps_rating(self):
        from types import SimpleNamespace

        fb = SimpleNamespace(id="f1", rating=-1, comment="bad",
                             created_at=None)
        row = (fb, "u3", None, "13800001111", "sess-1",
               "发货时效?", "回答内容", 3)
        item = AdminService._feedback_item(row)
        assert item["user"]["account"] == "138****11"
        assert item["rating"] == "dislike"
        assert item["question_summary"] == "发货时效?"
        assert item["citation_count"] == 3
        assert item["session_id"] == "sess-1"

