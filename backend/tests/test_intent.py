"""Intent detection + rewrite tests (v1.1): single aux call + safe fallback."""

from app.ai.rag.history import HistoryTurn
from app.ai.rag.intent import classify_and_rewrite


class _Result:
    def __init__(self, content: str) -> None:
        self.content = content


class TestClassifyAndRewrite:
    async def test_happy_path_classifies_and_rewrites(self):
        calls = {"n": 0}

        async def provider(messages, *, run_id, max_output_tokens, temperature):
            calls["n"] += 1
            return _Result(
                '{"intent": "after_sales", "rewritten_question": "型号 X100 保修期多久"}'
            )

        result = await classify_and_rewrite(
            "那保修多久",
            [HistoryTurn("user", "型号 X100 坏了怎么办？")],
            provider,
        )
        assert result.intent == "after_sales"
        assert result.rewritten_question == "型号 X100 保修期多久"
        assert calls["n"] == 1

    async def test_repeats_original_question_when_no_rewrite(self):
        async def provider(messages, *, run_id, max_output_tokens, temperature):
            return _Result(
                '{"intent": "product_consultation", '
                '"rewritten_question": "型号 X100 的保修期是多久？"}'
            )

        result = await classify_and_rewrite("型号 X100 的保修期是多久？", [], provider)
        assert result.intent == "product_consultation"
        assert result.rewritten_question == "型号 X100 的保修期是多久？"

    async def test_unknown_intent_normalized(self):
        async def provider(messages, *, run_id, max_output_tokens, temperature):
            return _Result('{"intent": "gossip", "rewritten_question": "q"}')

        result = await classify_and_rewrite("随便聊聊", [], provider)
        assert result.intent == "unknown"

    async def test_invalid_json_falls_back_to_unknown_and_original(self):
        async def provider(messages, *, run_id, max_output_tokens, temperature):
            return _Result("这不是 JSON")

        result = await classify_and_rewrite("它怎么样", [], provider)
        assert result.intent == "unknown"
        assert result.rewritten_question == "它怎么样"

    async def test_provider_error_falls_back(self):
        async def provider(messages, *, run_id, max_output_tokens, temperature):
            raise RuntimeError("upstream down")

        result = await classify_and_rewrite("它怎么样", [], provider)
        assert result.intent == "unknown"
        assert result.rewritten_question == "它怎么样"

    async def test_empty_rewritten_question_keeps_original(self):
        async def provider(messages, *, run_id, max_output_tokens, temperature):
            return _Result('{"intent": "complaint", "rewritten_question": ""}')

        result = await classify_and_rewrite("太慢了", [], provider)
        assert result.intent == "complaint"
        assert result.rewritten_question == "太慢了"


class TestIntentPromptBoundaries:
    """Lock the frozen intent boundary wording so it is not accidentally dropped."""

    async def test_prompt_declares_each_boundary(self):
        captured: dict = {}

        async def provider(messages, *, run_id, max_output_tokens, temperature):
            captured["system"] = messages[0]["content"]
            # 返回 unknown，避免扰动仅用于捕捉 prompt 的调用
            return _Result('{"intent": "unknown", "rewritten_question": "q"}')

        await classify_and_rewrite("样例", [], provider)
        system = captured["system"]
        # 各边界必须显式写入 prompt
        assert "product_consultation=购买前对产品功能" in system
        assert "after_sales=退货、退款、换货、保修、维修" in system
        assert "complaint=明确表达不满" in system
        assert "chitchat=闲聊" in system
        assert "unknown=确实无法判断" in system


class TestIntentSamples:
    """Fixed classification samples (fake aux): each typical question -> its intent."""

    async def test_return_policy_maps_to_after_sales(self):
        async def provider(messages, *, run_id, max_output_tokens, temperature):
            return _Result(
                '{"intent": "after_sales", '
                '"rewritten_question": "退货政策是怎么规定的？"}'
            )

        result = await classify_and_rewrite(
            "退货政策是怎么规定的？", [], provider
        )
        assert result.intent == "after_sales"
        assert result.rewritten_question == "退货政策是怎么规定的？"

    async def test_warranty_repair_maps_to_after_sales(self):
        async def provider(messages, *, run_id, max_output_tokens, temperature):
            return _Result(
                '{"intent": "after_sales", "rewritten_question": "保修多久"}'
            )

        result = await classify_and_rewrite("保修多久修理要钱吗", [], provider)
        assert result.intent == "after_sales"

    async def test_pre_purchase_spec_maps_to_product_consultation(self):
        async def provider(messages, *, run_id, max_output_tokens, temperature):
            return _Result(
                '{"intent": "product_consultation", "rewritten_question": "q"}'
            )

        result = await classify_and_rewrite("X100 和 X200 的区别是什么", [], provider)
        assert result.intent == "product_consultation"

    async def test_explicit_complaint_maps_to_complaint(self):
        async def provider(messages, *, run_id, max_output_tokens, temperature):
            return _Result('{"intent": "complaint", "rewritten_question": "q"}')

        result = await classify_and_rewrite("太差劲了我要投诉你们", [], provider)
        assert result.intent == "complaint"

    async def test_chitchat_maps_to_chitchat(self):
        async def provider(messages, *, run_id, max_output_tokens, temperature):
            return _Result('{"intent": "chitchat", "rewritten_question": "q"}')

        result = await classify_and_rewrite("今天天气不错啊", [], provider)
        assert result.intent == "chitchat"
