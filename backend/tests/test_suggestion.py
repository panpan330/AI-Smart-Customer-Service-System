"""Follow-up suggestion generation tests (v1.1): best-effort, never alters answer."""

from app.ai.rag.history import HistoryTurn
from app.ai.rag.suggestion import generate_suggestions


class _Result:
    def __init__(self, content: str) -> None:
        self.content = content


class TestGenerateSuggestions:
    async def test_happy_path_returns_2_to_3(self):
        async def provider(messages, *, run_id, max_output_tokens, temperature):
            return _Result(
                '{"suggestions": ["延保多少钱一年？", "保修期内修要花钱吗？", "在哪里申请售后？"]}'
            )

        result = await generate_suggestions(
            "X100 保修多久",
            "X100 官方保修 24 个月。",
            [HistoryTurn("user", "X100 保修多久？")],
            provider,
        )
        assert len(result) == 3

    async def test_dedupes_and_truncates(self):
        async def provider(messages, *, run_id, max_output_tokens, temperature):
            return _Result(
                '{"suggestions": ["重复问题", "重复问题", "干净问题", "问题4"]}'
            )

        result = await generate_suggestions("q", "a", [], provider)
        assert result == ["重复问题", "干净问题", "问题4"]

    async def test_less_than_two_returns_empty(self):
        async def provider(messages, *, run_id, max_output_tokens, temperature):
            return _Result('{"suggestions": ["只有一条"]}')

        result = await generate_suggestions("q", "a", [], provider)
        assert result == []

    async def test_invalid_json_returns_empty(self):
        async def provider(messages, *, run_id, max_output_tokens, temperature):
            return _Result("这不是 JSON")

        result = await generate_suggestions("q", "a", [], provider)
        assert result == []

    async def test_provider_error_returns_empty(self):
        async def provider(messages, *, run_id, max_output_tokens, temperature):
            raise RuntimeError("upstream down")

        result = await generate_suggestions("q", "a", [], provider)
        assert result == []
