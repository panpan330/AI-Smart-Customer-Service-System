"""v1.4 Evidence Guard pure-function unit tests (no DB / no models).

Locks: card classification P1/P2/P3, fixed trimming order P4->P3->repeated P2
(never deleting P1), P1OverBudget fallback, conflict grouping, Answer Plan
content (points + Source IDs only), and the observable counters.
"""


from app.ai.rag.evidence import SelectedEvidence
from app.ai.rag.evidence_guard import (
    P1,
    P2,
    P3,
    EvidenceCard,
    apply_budget,
    build_answer_plan,
    build_guard_plan,
    detect_conflicts,
    verify_answer,
)


def _sel(
    source_no: int,
    content: str,
    *,
    document_id: str = "doc1",
    document_name: str = "售后政策",
    heading: str | None = "退换货",
    chunk_id: str | None = None,
) -> SelectedEvidence:
    from types import SimpleNamespace

    candidate = SimpleNamespace(
        chunk_id=chunk_id or f"ch{source_no}",
        content=content,
        content_hash=f"hash{source_no}",
        document_id=document_id,
        knowledge_base_id="kb1",
        index_version_id="iv1",
        chunk_index=source_no - 1,
        document_name=document_name,
        heading=heading,
    )
    return SelectedEvidence(candidate=candidate, source_no=source_no)


def _card(source_no: int, content: str, priority: str) -> EvidenceCard:
    return EvidenceCard(
        source_no=source_no, chunk_id=f"ch{source_no}", document_id="doc1",
        document_name="售后政策", heading="退换货", content=content,
        content_hash=f"h{source_no}", priority=priority, signal=None,
    )


class TestClassification:
    def test_amount_time_signals_map_to_p1(self):
        plan = build_guard_plan(
            [_sel(1, "商品须在 7 天内退货")], query="多久能退货",
            budget_chars=5000,
        )
        assert plan.cards[0].priority == P1
        assert plan.cards[0].signal is not None

    def test_prohibit_maps_to_p1(self):
        plan = build_guard_plan(
            [_sel(1, "不得使用第三方支付")], query="支付方式", budget_chars=5000,
        )
        assert plan.cards[0].priority == P1
        assert plan.cards[0].signal == "prohibit"

    def test_plain_fact_maps_to_p2(self):
        # query 的强锚点 "一年" 出现在正文 -> 直接回答事实
        plan = build_guard_plan(
            [_sel(1, "本产品提供一年质保")], query="一年质保多久", budget_chars=5000,
        )
        assert plan.cards[0].priority == P2

    def test_background_maps_to_p3(self):
        # "成立于 2010 年" 是背景年份，不是时长规则 -> P3（非 P1）
        plan = build_guard_plan(
            [_sel(1, "公司成立于 2010 年，位于上海")], query="退款",
            budget_chars=5000,
        )
        assert plan.cards[0].priority == P3


class TestBudget:
    def test_p1_never_trimmed_and_trimming_order(self):
        cards = [
            _card(1, "必须 7 天退货", P1),
            _card(2, "P2短事实", P2),
            _card(3, "P3背景内容" * 30, P3),
            _card(4, "P2短事实2", P2),
        ]
        # budget fits P1 + short P2 but NOT the long P3 -> P3 trimmed, P2 kept
        res = apply_budget(cards, budget_chars=60)
        assert res.fit is True
        kept_ids = [c.source_no for c in res.kept]
        assert 1 in kept_ids  # P1 kept
        assert 3 not in kept_ids  # P3 trimmed first
        assert sorted(c.source_no for c in res.trimmed) == [3]

    def test_p1_over_budget_raises_fallback(self):
        cards = [_card(1, "必须" + "期限规则" * 40, P1)]
        res = apply_budget(cards, budget_chars=10)
        assert res.fit is False
        assert res.kept == ()

    def test_repeated_p2_trimmed_when_p3_gone(self):
        cards = [
            _card(1, "P1规则", P1),
            _card(2, "P2事实A" * 20, P2),
            _card(3, "P2事实B" * 20, P2),
        ]
        res = apply_budget(cards, budget_chars=40)
        assert res.fit is True
        assert [c.source_no for c in res.kept] == [1]


class TestConflict:
    def test_cross_document_conflict_detected(self):
        cards = [
            _card(1, "七天退货期限", P1),
            _card(2, "三十天退货期限", P1),
        ]
        conflicts = detect_conflicts(cards)
        assert len(conflicts) == 1
        assert conflicts[0].dimension == "time"
        assert [c.source_no for c in conflicts[0].cards] == [1, 2]


class TestAnswerPlan:
    def test_plan_covers_p1_and_conflict(self):
        cards = [
            _card(1, "必须 7 天退货", P1),
            _card(2, "三十天退货", P1),
            _card(3, "直接事实", P2),
        ]
        conflicts = detect_conflicts(cards)
        plan = build_answer_plan(cards, conflicts)
        ids = plan.source_ids()
        assert 1 in ids and 2 in ids  # P1 + conflict sources
        assert 3 in ids  # key facts
        assert all(p.source_ids for p in plan.points)
        assert len(plan.points) >= 2


class TestGuardPlan:
    def test_source_numbers_stable_across_reorder(self):
        plan = build_guard_plan(
            [
                _sel(1, "补充背景", heading="h1"),
                _sel(2, "必须 7 天退货", heading="h1"),
            ],
            query="退货期限", budget_chars=5000,
        )
        # P1 (source 2) presented before P3 (source 1), but both keep own S#
        assert [c.source_no for c in plan.cards] == [2, 1]
        assert plan.observability.guard_triggered is True
        assert plan.observability.key_rule_count == 1
        assert plan.observability.conflict_count == 0
        assert plan.observability.budget_fit is True

    def test_high_overlap_neighbour_dedup(self):
        content = "商品必须在 7 天内退货，逾期不予受理。"
        plan = build_guard_plan(
            [
                _sel(1, content, heading="h1"),
                _sel(2, content, heading="h1"),
            ],
            query="退货期限", budget_chars=5000,
        )
        # identical neighbours -> deduped to one card
        assert len(plan.cards) == 1


class TestVerifyAnswer:
    def test_ok_when_all_citations_allowed_and_plan_covered(self):
        plan = build_guard_plan(
            [_sel(1, "必须 7 天退货", heading="h1")],
            query="退货期限", budget_chars=5000,
        )
        content = "需 7 天内退货[S1]。"
        res = verify_answer(content, plan, frozenset({1}))
        assert res.ok is True

    def test_fail_on_cited_source_not_in_evidence(self):
        plan = build_guard_plan(
            [_sel(1, "必须 7 天退货", heading="h1")],
            query="退货期限", budget_chars=5000,
        )
        # cites S2 which was never provided
        res = verify_answer("7 天退货[S2]。", plan, frozenset({1}))
        assert res.ok is False
        assert any(r.startswith("CITED_WITHOUT_EVIDENCE") for r in res.reasons)

    def test_p1_not_covered_is_observability_not_failure(self):
        plan = build_guard_plan(
            [_sel(1, "必须 7 天退货", heading="h1"),
             _sel(2, "另需发票", heading="h2")],
            query="退货", budget_chars=5000,
        )
        # only covers S1, misses P1 on S2 -> reported as coverage_gaps, NOT a
        # blocking failure (ok stays True because every cited S# is allowed)
        res = verify_answer("7 天退货[S1]。", plan, frozenset({1}))
        assert res.ok is True
        assert res.coverage_gaps == (2,)
