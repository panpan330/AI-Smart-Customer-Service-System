"""RAG orchestration (v0.7 §5/§6/§7): retrieve -> gate/select -> generate.

The orchestrator never builds SQL and never touches HTTP directly beyond the
injected retriever/provider. Each phase is invoked from the answer service
with its own short session; no MySQL transaction is held during network
calls. While waiting for the upstream model, a heartbeat token is emitted
every `sse_heartbeat_seconds` without cancelling the pending `anext()` task;
the service converts it to an SSE comment frame.
"""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass

from app.ai.providers.qwen import QwenChatProvider, QwenStreamResult
from app.ai.rag.citations import SentenceBuffer
from app.ai.rag.evidence import EvidenceSelection, SelectedEvidence, select_evidence
from app.ai.rag.history import HistoryTurn
from app.ai.rag.prompt import SYSTEM_PROMPT_V1, build_user_prompt
from app.ai.retrieval.hybrid_retriever import HybridRetriever
from app.ai.retrieval.models import RetrievalResult
from app.core.config import Settings

PING = "__ping__"


class PingToken:
    """Heartbeat marker; the service converts it to an SSE comment frame."""

    def __init__(self) -> None:
        self.token = PING


@dataclass(frozen=True)
class RetrievalOutcome:
    result: RetrievalResult
    selection: EvidenceSelection

    @property
    def answerable(self) -> bool:
        return len(self.selection.selected) > 0


@dataclass(frozen=True)
class GenerationOutcome:
    result: QwenStreamResult | None
    used_source_ids: frozenset[int]
    emitted_count: int


class RAGOrchestrator:
    def __init__(
        self,
        *,
        retriever: HybridRetriever,
        qwen_provider: QwenChatProvider,
        settings: Settings,
    ) -> None:
        self._retriever = retriever
        self._qwen = qwen_provider
        self._settings = settings

    async def retrieve(
        self, knowledge_base_id: str, question: str
    ) -> RetrievalOutcome:
        """Run hybrid retrieval and the evidence gate/selector.

        Retries a retryable retrieval failure up to `retrieval_max_retries`
        extra attempts; exhausting retries re-raises so the run fails rather
        than silently presenting an empty retrieval as an answer.
        """
        from app.ai.retrieval.hybrid_retriever import RetrievalError

        attempts = self._settings.retrieval_max_retries + 1
        result = None
        for attempt in range(attempts):
            try:
                result = await self._retriever.retrieve(knowledge_base_id, question)
                break
            except RetrievalError as exc:
                if not exc.retryable or attempt >= attempts - 1:
                    raise
        assert result is not None
        selection = select_evidence(
            list(result.candidates),
            question,
            dense_min_score=self._settings.rag_dense_min_score,
            lexical_anchor_coverage_threshold=(
                self._settings.rag_lexical_anchor_coverage
            ),
            final_evidence_top_k=self._settings.final_evidence_top_k,
            final_evidence_per_document=self._settings.final_evidence_per_document,
        )
        return RetrievalOutcome(result=result, selection=selection)

    async def generate(
        self,
        question: str,
        selection: EvidenceSelection,
        *,
        run_id: str,
        outcome_holder: list[GenerationOutcome],
        history: list[HistoryTurn] | None = None,
    ) -> AsyncIterator[str | PingToken]:
        """Stream validated answer sentences; fill `outcome_holder[0]` at the end.

        Raises QwenProviderError on model failure or CitationValidationError
        when the stream cannot be validated; unvalidated content is never
        yielded. Emits PingToken every `sse_heartbeat_seconds` while the
        upstream is silent.
        """
        evidence_by_source = {
            item.source_no: item for item in selection.selected
        }
        buffer = SentenceBuffer(
            evidence_by_source,
            max_chars=self._settings.rag_sentence_buffer_max_chars,
        )
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT_V1},
            {
                "role": "user",
                "content": build_user_prompt(
                    question,
                    list(selection.selected),
                    history=history or [],
                    token_budget=self._settings.history_token_budget,
                ),
            },
        ]
        qwen_result_holder: list[QwenStreamResult] = []
        try:
            iterator = self._qwen.stream_chat(
                messages,
                run_id=run_id,
                result_holder=qwen_result_holder,
            )
            pending = asyncio.ensure_future(anext(iterator))
            heartbeat = self._settings.sse_heartbeat_seconds
            while True:
                done, _ = await asyncio.wait({pending}, timeout=heartbeat)
                if not done:
                    yield PingToken()
                    continue
                try:
                    delta = pending.result()
                except StopAsyncIteration:
                    break
                pending = asyncio.ensure_future(anext(iterator))
                for sentence in buffer.feed(delta):
                    yield sentence
            for sentence in buffer.finish():
                yield sentence
        finally:
            outcome_holder.append(
                GenerationOutcome(
                    result=qwen_result_holder[0] if qwen_result_holder else None,
                    used_source_ids=frozenset(buffer.used_source_ids),
                    emitted_count=buffer.emitted_count,
                )
            )


def evidence_of(selection: EvidenceSelection, source_no: int) -> SelectedEvidence | None:
    for item in selection.selected:
        if item.source_no == source_no:
            return item
    return None
