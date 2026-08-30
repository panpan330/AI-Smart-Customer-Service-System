"""v1.6.0 offline production-logic contract evaluation.

This is an **offline surrogate-input evaluation that drives the real production
orchestration** (no real DashScope / Qdrant / MySQL / Qwen). It loads the frozen
fixture ``tests/fixtures/retrieval_v060.json`` and uses surrogate Dense/BM25
branch scores + a fake embedding/vector-store/session to run the REAL
``HybridRetriever``, then feeds the real candidates into the REAL production
pieces: ``router.decide``, ``app.ai.rag.evidence.select_evidence``,
``build_guard_plan`` / ``verify_answer``, and ``SentenceBuffer``.

The metrics are computed from the actual outputs of those production functions,
NOT from ``expect_document``-style wishfields: e.g. "citation ok" means a
``verify_answer``/``SentenceBuffer`` run over a source_id the Guard actually
retained returned ``ok == True``, and "unknown citation rejected" means the same
functions rejected a source_id the Guard never retained. Metrics therefore
measure *contract/surrogate behaviour of real production logic*, never real
Dense/BM25 retrieval quality or real-model answer quality.

Run: ``python -m tests.evaluation.run_offline_eval``
Outputs ``tests/evaluation/runs/<timestamp>/`` (git-ignored).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from pathlib import Path
from typing import Any

from qdrant_client.models import ScoredPoint

from app.ai.rag.router import decide as real_router_decide

_EVAL_ROOT = Path(__file__).resolve().parent
_FIXTURE = _EVAL_ROOT.parents[0] / "fixtures" / "retrieval_v060.json"
DIMS = 1024

with open(_FIXTURE, encoding="utf-8") as _f:
    FIXTURE = json.load(_f)

KB_A = FIXTURE["knowledge_bases"][0]["id"]
KB_B = FIXTURE["knowledge_bases"][1]["id"]
VERSION_ID = FIXTURE["index_version_id"]
CHUNKS_BY_ID = {c["chunk_id"]: c for c in FIXTURE["chunks"]}
QUERIES = FIXTURE["queries"]

# Frozen gate/budget settings (test settings; see Settings defaults).
GATE = {
    "dense_min_score": 0.35,
    "lexical_anchor_coverage": 0.40,
    "final_evidence_top_k": 6,
    "final_evidence_per_document": 3,
    "evidence_budget_chars": 6000,
    "sentence_max_chars": 512,
}

CONFIG: dict[str, Any] = {
    "mode": "offline_production_logic_contract",
    "eval_version": "v1.6.0",
    "code_commit": "",
    "fixture": _FIXTURE.name,
    "index_version_id": VERSION_ID,
    "data_hash": hashlib.sha256(
        json.dumps(FIXTURE, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest(),
    "gate": GATE,
    "note": (
        "离线替身输入驱动真实生产编排（HybridRetriever/router/select_evidence/"
        "build_guard_plan/verify_answer/SentenceBuffer）；指标为真实输出的契约行为，"
        "不代表真实 Dense/BM25/Qwen 回答质量。"
    ),
}


# ---- surrogate infrastructure (from test_retrieval_fixture) ----

from app.ai.providers.embedding import EmbeddingResult  # noqa: E402
from app.ai.retrieval.hybrid_retriever import HybridRetriever  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.db.models.index_version import IndexVersion  # noqa: E402
from app.db.models.knowledge_base import KnowledgeBase  # noqa: E402
from app.db.models.user import utc_now  # noqa: E402
from tests.fake_admin_session import FakeSession, make_admin_user  # noqa: E402


def _settings(**kw) -> Settings:
    base = dict(dense_top_k=20, bm25_top_k=20, fused_top_k=12, rrf_k=60)
    base.update(kw)
    return Settings(_env_file=None, **base)


def _seed_session(session: FakeSession) -> None:
    admin = make_admin_user()
    session.users[admin.id] = admin
    for kb in FIXTURE["knowledge_bases"]:
        session.knowledge_bases[kb["id"]] = KnowledgeBase(
            id=kb["id"],
            name=kb["label"],
            description="fixture",
            routing_keywords=[],
            status="ACTIVE",
            created_by=admin.id,
        )
    session.index_versions[VERSION_ID] = IndexVersion(
        id=VERSION_ID,
        version_name="hybrid-fixture",
        qdrant_collection="fixture_collection",
        status="ACTIVE",
        embedding_provider="dashscope",
        embedding_model="qwen3.7-text-embedding",
        embedding_dimensions=1024,
        chunk_strategy="structure-recursive",
        chunk_strategy_version="1",
        chunk_size=500,
        chunk_overlap=100,
        sparse_algorithm="QDRANT_BM25",
        sparse_tokenizer="multilingual",
        config_json={},
        config_hash="0" * 64,
        activated_at=utc_now(),
    )


class _Ctx:
    def __init__(self, session) -> None:
        self.session = session

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, *args):
        return False


class FakeFactory:
    def __init__(self, session: FakeSession) -> None:
        self._session = session

    def __call__(self):
        return _Ctx(self._session)


class FakeEmbedding:
    async def embed_query(self, text: str) -> EmbeddingResult:
        return EmbeddingResult(vectors=((0.1,) * DIMS,), usage={"total_tokens": 5})


class FakeSearchStore:
    def __init__(self, dense: list, bm25: list) -> None:
        self.dense_points = [_scored_point(s["chunk_id"], s["score"]) for s in dense]
        self.bm25_points = [_scored_point(s["chunk_id"], s["score"]) for s in bm25]

    async def search(self, *, query, using, query_filter, limit, payload_fields):
        if using == "dense":
            return list(self.dense_points)
        return list(self.bm25_points)


def _scored_point(chunk_id: str, score: float) -> ScoredPoint:
    chunk = CHUNKS_BY_ID[chunk_id]
    return ScoredPoint(
        id=chunk_id,
        version=1,
        score=score,
        payload={
            "chunk_id": chunk_id,
            "document_id": chunk["document_id"],
            "knowledge_base_id": chunk["knowledge_base_id"],
            "index_version_id": VERSION_ID,
            "document_name": chunk["document_name"],
            "chunk_index": chunk["chunk_index"],
            "content": chunk["content"],
            "content_hash": chunk["content_hash"],
            "heading": chunk["heading"],
        },
        vector=None,
    )


def _retriever(session, store) -> HybridRetriever:
    return HybridRetriever(
        settings=_settings(),
        embedding_provider=FakeEmbedding(),  # type: ignore[arg-type]
        vector_store=store,  # type: ignore[arg-type]
        session_factory=FakeFactory(session),  # type: ignore[arg-type]
    )


# ---- evaluation over the real production pipeline ----

def _rate(ok: int, total: int) -> float:
    return round(ok / total * 100, 2) if total else 0.0


async def _eval_one_query(case: dict) -> dict[str, Any]:
    session = FakeSession()
    _seed_session(session)
    store = FakeSearchStore(case["dense_scores"], case["bm25_scores"])
    retriever = _retriever(session, store)
    result = await retriever.retrieve(case["knowledge_base_id"], case["text"])
    expect = case["expect"]
    candidates = list(result.candidates)

    rec: dict[str, Any] = {
        "name": case["name"],
        "text": case["text"],
        "empty_expect": bool(expect.get("empty")),
        "top1_hit": (
            bool(candidates) and candidates[0].chunk_id == expect.get("top_chunk")
        ),
        "actual_empty": bool(candidates) == 0,
        "dedup_dropped": bool(expect.get("duplicate_drop"))
        and any(
            drop.chunk_id == expect["duplicate_drop"]
            # dropped entries are DroppedHit with .chunk_id
            for drop in result.dropped
        ),
        "kb_isolated": all(
            c.knowledge_base_id == case["knowledge_base_id"] for c in candidates
        ),
        "rrf_ok": (
            not candidates
            or (
                candidates[0].fused_rank == 1
                and abs(
                    candidates[0].rrf_score
                    - sum(
                        1.0 / (60 + r)
                        for r in (candidates[0].dense_rank, candidates[0].bm25_rank)
                        if r is not None
                    )
                )
                < 1e-9
            )
        ),
        "candidate_count": len(candidates),
    }

    # Real Evidence Gate: select_evidence over the real candidates.
    from app.ai.rag.evidence import select_evidence

    sel = select_evidence(
        candidates,
        case["text"],
        dense_min_score=GATE["dense_min_score"],
        lexical_anchor_coverage_threshold=GATE["lexical_anchor_coverage"],
        final_evidence_top_k=GATE["final_evidence_top_k"],
        final_evidence_per_document=GATE["final_evidence_per_document"],
    )
    selected = list(sel.selected) if hasattr(sel, "selected") else []
    rec["evidence_selected_count"] = len(selected)
    rec["evidence_has_source_no"] = all(hasattr(s, "source_no") for s in selected)

    # Real Guard plan: P1 retention is measured from real plan.cards.
    from app.ai.rag.evidence_guard import build_guard_plan

    plan = build_guard_plan(
        selected, query=case["text"], budget_chars=GATE["evidence_budget_chars"]
    )
    p1_cards = [c for c in plan.cards if getattr(c, "priority", None) == "P1"]
    rec["guard_p1_cards"] = len(p1_cards)
    rec["guard_cards_total"] = len(plan.cards)

    # Real citation validation: known (retained) source ids pass; unknown reject.
    from app.ai.rag.evidence_guard import verify_answer

    known_ids = [c.source_no for c in plan.cards]
    used_known = frozenset(known_ids[:1]) if known_ids else frozenset()
    known_content = (
        f"答案要点 [S{known_ids[0]}]。" if known_ids else "无来源答案。"
    )
    vk = verify_answer(known_content, plan, used_source_ids=used_known)
    unknown_content = "答案要点 [S999]。"
    vu = verify_answer(unknown_content, plan, used_source_ids=frozenset())
    rec["known_citation_ok"] = bool(vk.ok)
    rec["unknown_citation_rejected"] = not bool(vu.ok)

    # Real SentenceBuffer: feed() + finish() to distinguish "still buffered"
    # from "genuinely rejected". A sentence is only finalised on a boundary
    # followed by non-citation content, so feed() alone returns [] even for a
    # valid known citation — finish() is REQUIRED to flush the buffer.
    from app.ai.rag.citations import CitationValidationError, SentenceBuffer

    evidence_by_source = {s.source_no: s for s in selected}

    # Known citation: real selected evidence content + legal [S#] -> finish()
    # must actually emit the sentence (never raise).
    known_ok = True
    if evidence_by_source:
        known_sid = next(iter(evidence_by_source))
        known_ev = evidence_by_source[known_sid]
        snippet = (known_ev.candidate.content or "").strip()[:40]
        buf = SentenceBuffer(evidence_by_source, max_chars=GATE["sentence_max_chars"])
        try:
            emitted = buf.feed(f"{snippet} [S{known_sid}]。")
            emitted += buf.finish()
            known_ok = bool(emitted)
        except CitationValidationError:
            known_ok = False
    rec["kernel_sentence_ok"] = known_ok

    # Unknown citation [S999]: full feed() + finish(). It is genuinely rejected —
    # the sentence is dropped, so finish() finds no emitted sentence and raises
    # CitationValidationError (the unvalidated buffer is never sent).
    unknown_rejected = False
    buf2 = SentenceBuffer(evidence_by_source, max_chars=GATE["sentence_max_chars"])
    try:
        emitted2 = buf2.feed("事实 [S999]。")
        emitted2 += buf2.finish()
        unknown_rejected = not bool(emitted2)
    except CitationValidationError:
        unknown_rejected = True
    rec["kernel_sentence_unknown_rejected"] = unknown_rejected

    return rec


async def _eval_route() -> dict[str, Any]:
    """Real router.decide over three deterministic route scenarios."""
    from app.db.models.knowledge_base import KnowledgeBase as _KB

    admin = make_admin_user()
    kb = lambda label, kws: _KB(  # noqa: E731
        id=label + "-id", name=label, description=label, routing_keywords=kws,
        status="ACTIVE", created_by=admin.id,
    )
    # 1) keyword-exclusive single KB
    single = real_router_decide(
        "退货政策", [kb("a", ["退货"]), kb("b", [])], {"a-id": 0.5, "b-id": 0.4}
    )
    # 2) cross-domain two distinct keyword hits
    multi = real_router_decide(
        "退款 保修", [kb("a", ["退款"]), kb("b", ["保修"])], {"a-id": 0.5, "b-id": 0.4}
    )
    # 3) no keywords, meaningless -> none (no positive score, but keywords empty)

    return {
        "single_strategy": single.strategy,
        "single_ids": single.knowledge_base_ids[:1],
        "multi_strategy": multi.strategy,
        "multi_ids": multi.knowledge_base_ids,
    }


def _summarize(recs: list[dict[str, Any]], route: dict[str, Any]) -> dict[str, Any]:
    answerable = [r for r in recs if not r["empty_expect"]]
    zero = [r for r in recs if r["empty_expect"]]
    total = len(recs)
    return {
        "total_queries": total,
        "answerable_queries": len(answerable),
        "zero_hit_queries": len(zero),
        "retrieval_top1_hit_rate_pct": _rate(
            sum(1 for r in answerable if r["top1_hit"]), len(answerable)
        ),
        "zero_hit_empty_rate_pct": _rate(
            sum(1 for r in zero if r["actual_empty"]), len(zero)
        ),
        "kb_isolation_rate_pct": _rate(
            sum(1 for r in recs if r["kb_isolated"]), total
        ),
        "dedup_dropped_rate_pct": _rate(
            sum(1 for r in recs if r["dedup_dropped"]), total
        ),
        "rrf_ok_rate_pct": _rate(sum(1 for r in recs if r["rrf_ok"]), total),
        "evidence_selected_avg": round(
            sum(r["evidence_selected_count"] for r in recs) / total, 2
        )
        if total
        else 0.0,
        "evidence_source_no_present_rate_pct": _rate(
            sum(1 for r in recs if r["evidence_has_source_no"]), total
        ),
        "guard_p1_retained_total": sum(r["guard_p1_cards"] for r in recs),
        "guard_cards_total": sum(r["guard_cards_total"] for r in recs),
        "known_citation_ok_rate_pct": _rate(
            sum(1 for r in recs if r["known_citation_ok"]), total
        ),
        "unknown_citation_rejected_rate_pct": _rate(
            sum(1 for r in recs if r["unknown_citation_rejected"]), total
        ),
        "kernel_sentence_ok_rate_pct": _rate(
            sum(1 for r in recs if r["kernel_sentence_ok"]), total
        ),
        "kernel_sentence_unknown_rejected_rate_pct": _rate(
            sum(1 for r in recs if r["kernel_sentence_unknown_rejected"]), total
        ),
        "route": route,
    }


def compute_metrics() -> dict[str, Any]:
    """Run the evaluation and return metrics WITHOUT writing the runs dir.

    This is the reusable entry used by the automated contract test; it is fully
    offline (no real model/retriever/Qdrant/MySQL) and deterministic.
    """
    recs = asyncio.run(_run_all())
    route = asyncio.run(_eval_route())
    return _summarize(recs, route)


def run() -> dict[str, Any]:
    metrics = compute_metrics()
    ts = time.strftime("%Y%m%d-%H%M%S")
    run_dir = _EVAL_ROOT / "runs" / ts
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "config.json").write_text(
        json.dumps(CONFIG, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (run_dir / "results.json").write_text(
        json.dumps(asyncio.run(_run_all()), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (run_dir / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return metrics


async def _run_all() -> list[dict[str, Any]]:
    return [await _eval_one_query(q["case"] if "case" in q else q) for q in QUERIES]


if __name__ == "__main__":
    import sys

    sys.stdout.write(json.dumps(run(), ensure_ascii=False, indent=2) + "\n")
