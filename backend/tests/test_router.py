"""Automatic KB routing tests (v1.2): scoring + deterministic decision samples."""

from types import SimpleNamespace

from app.ai.rag.router import (
    decide,
    score_dense,
    score_keywords,
    score_lexical,
)


def _kb(kb_id: str, name: str, description: str = "d", keywords: list[str] | None = None):
    return SimpleNamespace(
        id=kb_id, name=name, description=description, routing_keywords=keywords or [],
    )


class TestScoring:
    def test_keywords_hits(self):
        kb = _kb("a", "售后政策", keywords=["退货", "退款"])
        assert score_keywords("商品可以退货吗", kb) == 1
        assert score_keywords("怎么退款和退货", kb) == 2
        assert score_keywords("保修多久", kb) == 0

    def test_lexical_overlap_bounded(self):
        kb = _kb("a", "退换货政策", "七天无理由退货说明")
        score = score_lexical("退货政策怎么规定", kb)
        assert 0.0 <= score <= 1.0

    def test_dense_clamped_nonnegative(self):
        assert score_dense(0.9) == 0.9
        assert score_dense(None) == 0.0
        assert score_dense(-0.1) == 0.0


class TestDecide:
    def test_single_high_confidence(self):
        # 只有 A 命中关键词（强信号），B 无信号 → 单库 A
        kbs = [
            _kb("A", "保修政策", keywords=["保修"]),
            _kb("B", "闲聊", keywords=[]),
        ]
        decision = decide("X100 保修多久", kbs, {"A": 0.9, "B": 0.85})
        assert decision.strategy == "single"
        assert decision.knowledge_base_ids == ("A",)

    def test_multi_low_confidence(self):
        # 两库分数接近且无强关键词区分 → 2 库
        kbs = [_kb("A", "政策库", keywords=[]), _kb("B", "规则库", keywords=[])]
        decision = decide("具体怎么规定的", kbs, {"A": 0.9, "B": 0.88})
        assert decision.strategy == "multi"
        assert len(decision.knowledge_base_ids) == 2

    def test_multi_cross_domain_keywords(self):
        # 问题同时命中两个库的 routing_keywords → 2 库
        kbs = [
            _kb("A", "退货", keywords=["退货"]),
            _kb("B", "保修", keywords=["保修"]),
        ]
        decision = decide("退货和保修分别怎么弄", kbs, {"A": 0.7, "B": 0.7})
        assert decision.strategy == "multi"
        assert set(decision.knowledge_base_ids) == {"A", "B"}

    def test_exclusive_keyword_return_policy_single(self):
        # “退货政策” → 唯一含“退货”关键词的库（独占关键词，优先于语义分差）
        kbs = [
            _kb("A", "客服知识库", keywords=["退货", "保修"], description="退货与保修政策"),
            _kb("B", "物流政策库", keywords=["物流", "发货", "配送"], description="物流时效"),
        ]
        decision = decide("退货政策是怎么规定的？", kbs, {"A": 0.6, "B": 0.95})
        assert decision.strategy == "single"
        assert decision.knowledge_base_ids == ("A",)

    def test_cross_domain_return_and_shipping_two(self):
        # “退货和发货时效” → 两个对应库（不同业务关键词各自命中）
        kbs = [
            _kb("A", "客服知识库", keywords=["退货", "保修"], description="退货与保修政策"),
            _kb("B", "物流政策库", keywords=["物流", "发货", "配送"], description="物流时效"),
        ]
        decision = decide("退货和发货时效分别怎么规定？", kbs, {"A": 0.6, "B": 0.6})
        assert decision.strategy == "multi"
        assert set(decision.knowledge_base_ids) == {"A", "B"}

    def test_none_when_no_signal(self):
        kbs = [_kb("A", "甲", keywords=[]), _kb("B", "乙", keywords=[])]
        decision = decide("今天天气不错", kbs, {"A": 0.0, "B": 0.0})
        assert decision.strategy == "none"
        assert decision.knowledge_base_ids == ()

    def test_empty_candidates_none(self):
        decision = decide("q", [], {})
        assert decision.strategy == "none"
