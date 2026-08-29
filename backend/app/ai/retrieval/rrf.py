"""Deterministic RRF fusion and exact deduplication (v0.6 §6.4).

Pure functions, no IO. RRF uses 1-based ranks only — raw Dense/BM25 scores
are never summed or normalized. Missing branches contribute nothing. Stable
tie-break order: RRF score desc, both-branch candidates first, best branch
rank asc, chunk_id asc. Deduplication keeps only the highest-ranked chunk per
content_hash (EXACT_CONTENT_DUPLICATE) and the fused Top-K limit is applied
last (FUSED_TOP_K_LIMIT). RRF never acts as a relevance threshold.
"""

from collections.abc import Sequence

from app.ai.retrieval.models import (
    BranchHit,
    Candidate,
    DroppedHit,
    DropReason,
)


def rrf_score(
    dense_rank: int | None,
    bm25_rank: int | None,
    *,
    rrf_k: int,
    dense_weight: float = 1.0,
    bm25_weight: float = 1.0,
) -> float:
    """1-based rank RRF; a missing branch contributes nothing."""
    total = 0.0
    if dense_rank is not None:
        total += dense_weight / (rrf_k + dense_rank)
    if bm25_rank is not None:
        total += bm25_weight / (rrf_k + bm25_rank)
    return total


def _sort_key(candidate: Candidate) -> tuple[float, int, int, str]:
    ranks = [
        r for r in (candidate.dense_rank, candidate.bm25_rank) if r is not None
    ]
    best_rank = min(ranks) if ranks else 0
    return (
        -candidate.rrf_score,
        -candidate.matched_branches,
        best_rank,
        candidate.chunk_id,
    )


def fuse_branches(
    dense_hits: Sequence[BranchHit],
    bm25_hits: Sequence[BranchHit],
    *,
    rrf_k: int,
    fused_top_k: int,
) -> tuple[tuple[Candidate, ...], tuple[DroppedHit, ...], int]:
    """Merge both branches by chunk_id, rank, dedupe and truncate.

    Returns (candidates, dropped, union_count). Candidates are ordered by the
    stable tie-break; `fused_rank` is 1-based in that order.
    """
    union_count = len({h.chunk_id for h in dense_hits} | {h.chunk_id for h in bm25_hits})
    dense_by_id = {h.chunk_id: h for h in dense_hits}
    bm25_by_id = {h.chunk_id: h for h in bm25_hits}
    merged: list[Candidate] = []
    for chunk_id in dense_by_id.keys() | bm25_by_id.keys():
        dense = dense_by_id.get(chunk_id)
        bm25 = bm25_by_id.get(chunk_id)
        source = dense or bm25
        assert source is not None
        merged.append(
            Candidate(
                chunk_id=chunk_id,
                content=source.content,
                content_hash=source.content_hash,
                document_id=source.document_id,
                knowledge_base_id=source.knowledge_base_id,
                index_version_id=source.index_version_id,
                chunk_index=source.chunk_index,
                document_name=source.document_name,
                heading=source.heading,
                dense_score=dense.score if dense else None,
                dense_rank=dense.rank if dense else None,
                bm25_score=bm25.score if bm25 else None,
                bm25_rank=bm25.rank if bm25 else None,
                rrf_score=rrf_score(
                    dense.rank if dense else None,
                    bm25.rank if bm25 else None,
                    rrf_k=rrf_k,
                ),
                fused_rank=0,
                matched_branches=(1 if dense else 0) + (1 if bm25 else 0),
            )
        )
    merged.sort(key=_sort_key)

    dropped: list[DroppedHit] = []
    kept_by_hash: dict[str, str] = {}
    deduped: list[Candidate] = []
    for candidate in merged:
        first = kept_by_hash.get(candidate.content_hash)
        if first is not None and first != candidate.chunk_id:
            dropped.append(
                DroppedHit(
                    chunk_id=candidate.chunk_id,
                    drop_reason=DropReason.EXACT_CONTENT_DUPLICATE,
                    kept_chunk_id=first,
                )
            )
            continue
        kept_by_hash[candidate.content_hash] = candidate.chunk_id
        deduped.append(candidate)

    selected = deduped[:fused_top_k]
    for candidate in deduped[fused_top_k:]:
        dropped.append(
            DroppedHit(
                chunk_id=candidate.chunk_id,
                drop_reason=DropReason.FUSED_TOP_K_LIMIT,
            )
        )

    final = tuple(
        Candidate(
            chunk_id=candidate.chunk_id,
            content=candidate.content,
            content_hash=candidate.content_hash,
            document_id=candidate.document_id,
            knowledge_base_id=candidate.knowledge_base_id,
            index_version_id=candidate.index_version_id,
            chunk_index=candidate.chunk_index,
            document_name=candidate.document_name,
            heading=candidate.heading,
            dense_score=candidate.dense_score,
            dense_rank=candidate.dense_rank,
            bm25_score=candidate.bm25_score,
            bm25_rank=candidate.bm25_rank,
            rrf_score=candidate.rrf_score,
            fused_rank=rank,
            matched_branches=candidate.matched_branches,
        )
        for rank, candidate in enumerate(selected, start=1)
    )
    return final, tuple(dropped), union_count
