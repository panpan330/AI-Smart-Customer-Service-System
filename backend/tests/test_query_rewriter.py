"""Query rewrite tests (v0.8 §6): rule gate + aux rewrite + safe fallback."""

from app.ai.rag.history import HistoryTurn
from app.ai.rag.query_rewriter import needs_rewrite, rewrite


class _Result:
    def __init__(self, content: str) -> None:
        self.content = content


class TestNeedsRewrite:
    def test_short_question_needs_rewrite(self):
        assert needs_rewrite("这个呢") is True
        assert needs_rewrite("那价格") is True

    def test_pronoun_triggers(self):
        assert needs_rewrite("那它的保修期是多久") is True
        assert needs_rewrite("上述规则是怎么讲的") is True

    def test_full_self_contained_question_no_rewrite(self):
        assert needs_rewrite("型号 X100 的保修期是多久？") is False
        assert needs_rewrite("退换货政策怎么规定") is False

    def test_empty_false(self):
        assert needs_rewrite("") is False


class TestRewrite:
    async def test_happy_path(self):
        calls = {"n": 0}

        async def provider(messages, *, run_id, max_output_tokens, temperature):
            calls["n"] += 1
            return _Result('{"query": "型号 X100 的保修期是多久"}')

        query = await rewrite(
            "它是多久", [HistoryTurn("user", "型号 X100 保修多久？")], provider
        )
        assert query == "型号 X100 的保修期是多久"
        assert calls["n"] == 1

    async def test_invalid_json_returns_none(self):
        async def provider(messages, *, run_id, max_output_tokens, temperature):
            return _Result("这不是 JSON")

        query = await rewrite("它是多久", [], provider)
        assert query is None

    async def test_empty_query_returns_none(self):
        async def provider(messages, *, run_id, max_output_tokens, temperature):
            return _Result('{"query": ""}')

        query = await rewrite("它是多久", [], provider)
        assert query is None

    async def test_provider_error_returns_none(self):
        async def provider(messages, *, run_id, max_output_tokens, temperature):
            raise RuntimeError("upstream down")

        query = await rewrite("它是多久", [], provider)
        assert query is None

    async def test_provider_respects_params(self):
        captured: dict = {}

        async def provider(messages, *, run_id, max_output_tokens, temperature):
            captured["max"] = max_output_tokens
            captured["temp"] = temperature
            return _Result('{"query": "q"}')

        await rewrite("它是多久", [], provider, max_output_tokens=100, temperature=0.3)
        assert captured["max"] == 100
        assert captured["temp"] == 0.3
