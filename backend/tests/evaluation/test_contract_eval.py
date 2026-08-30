"""Lock the frozen offline production-logic contract evaluation results.

This test asserts the metrics produced by ``run_offline_eval.compute_metrics()``
against fixed expected values. Because the input fixture and the surrogate
infrastructure are deterministic and the production functions are pure, the
metrics are reproducible. If a metric changes, the intent must be reviewed and
the dataset/runner intentionally updated (never silently "tuned until green").
"""

from __future__ import annotations

from tests.evaluation.run_offline_eval import compute_metrics


def test_contract_eval_metrics_are_frozen() -> None:
    m = compute_metrics()

    # Denominator framing must stay honest.
    assert m["total_queries"] == 7
    assert m["answerable_queries"] == 6
    assert m["zero_hit_queries"] == 1

    # Retrieval (real HybridRetriever over surrogate branch scores).
    assert m["retrieval_top1_hit_rate_pct"] == 100.0
    assert m["zero_hit_empty_rate_pct"] == 100.0
    assert m["kb_isolation_rate_pct"] == 100.0
    assert m["rrf_ok_rate_pct"] == 100.0

    # Evidence Gate + Guard (real select_evidence / build_guard_plan).
    assert m["evidence_source_no_present_rate_pct"] == 100.0
    assert m["guard_p1_retained_total"] == 3
    assert m["guard_cards_total"] == 10

    # Citation validation (real verify_answer / SentenceBuffer).
    assert m["known_citation_ok_rate_pct"] == 100.0
    assert m["unknown_citation_rejected_rate_pct"] == 100.0
    assert m["kernel_sentence_ok_rate_pct"] == 100.0
    assert m["kernel_sentence_unknown_rejected_rate_pct"] == 100.0

    # Routing (real router.decide).
    assert m["route"]["single_strategy"] == "single"
    assert m["route"]["multi_strategy"] == "multi"
    assert m["route"]["single_ids"] == ("a-id",)
    assert m["route"]["multi_ids"] == ("a-id", "b-id")
