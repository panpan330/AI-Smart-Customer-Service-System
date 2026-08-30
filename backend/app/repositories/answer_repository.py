"""Answer run data access: idempotency, runs, retrieval results, citations.

All methods participate in the caller's transaction; the repository never
commits. The orchestrator uses short sessions per phase and persists each
checkpoint with its own transaction.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.answer_run import AnswerRun
from app.db.models.message_citation import MessageCitation
from app.db.models.message_suggestion import MessageSuggestion
from app.db.models.retrieval_result import RetrievalResultRow

_ACTIVE_STATUSES = ("ACCEPTED", "RETRIEVING", "GENERATING")

_STALE_RECOVERY_SQL = """
UPDATE answer_runs r
JOIN messages am ON am.id = r.assistant_message_id
SET r.status = 'FAILED',
    r.error_code = 'STALE_RUN_RECOVERED',
    r.error_message = '运行超时被回收',
    r.completed_at = :now,
    am.status = 'FAILED',
    am.finish_reason = 'ERROR'
WHERE r.session_id = :session_id
  AND r.status IN ('ACCEPTED', 'RETRIEVING', 'GENERATING')
  AND r.started_at < :stale_before
"""


class AnswerRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ---- runs ----

    async def get_by_idempotency(
        self, user_id: str, idempotency_key: str
    ) -> AnswerRun | None:
        stmt = (
            select(AnswerRun)
            .where(
                AnswerRun.user_id == user_id,
                AnswerRun.idempotency_key == idempotency_key,
            )
            .order_by(AnswerRun.created_at.desc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_active_run(self, session_id: str) -> AnswerRun | None:
        stmt = (
            select(AnswerRun)
            .where(
                AnswerRun.session_id == session_id,
                AnswerRun.status.in_(_ACTIVE_STATUSES),
            )
            .order_by(AnswerRun.created_at.desc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def recover_stale_runs(
        self, session_id: str, stale_before: datetime, now: datetime
    ) -> int:
        """Mark stale active runs and their assistant messages FAILED/ERROR.

        Runs newer than the threshold are never touched; no background
        scheduler is involved.
        """
        result = await self._session.execute(
            text(_STALE_RECOVERY_SQL),
            {"session_id": session_id, "stale_before": stale_before, "now": now},
        )
        await self._session.flush()
        return int(getattr(result, "rowcount", 0) or 0)

    async def create_run(
        self,
        *,
        user_id: str,
        session_id: str,
        user_message_id: str,
        assistant_message_id: str,
        idempotency_key: str,
        request_hash: str,
        prompt_version: str,
        retrieval_query: str,
        routed_knowledge_base_ids: list[str],
        started_at: datetime,
    ) -> AnswerRun:
        run = AnswerRun(
            user_id=user_id,
            session_id=session_id,
            user_message_id=user_message_id,
            assistant_message_id=assistant_message_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            status="ACCEPTED",
            prompt_version=prompt_version,
            retrieval_query=retrieval_query,
            routed_knowledge_base_ids=routed_knowledge_base_ids,
            started_at=started_at,
            created_at=started_at,
        )
        self._session.add(run)
        await self._session.flush()
        return run

    async def get_run(self, run_id: str) -> AnswerRun | None:
        return await self._session.get(AnswerRun, run_id)

    async def set_status(
        self,
        run: AnswerRun,
        status: str,
        *,
        now: datetime,
        completed_at: datetime | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None:
        run.status = status
        run.error_code = error_code
        run.error_message = error_message
        if completed_at is not None:
            run.completed_at = completed_at
        await self._session.flush()

    async def mark_retrieving(
        self,
        run: AnswerRun,
        *,
        index_version_id: str | None,
        retrieval_config_version: str | None,
        now: datetime,
    ) -> None:
        run.status = "RETRIEVING"
        run.index_version_id = index_version_id
        run.retrieval_config_version = retrieval_config_version
        await self._session.flush()

    async def mark_generating(
        self,
        run: AnswerRun,
        *,
        llm_provider: str,
        llm_model: str,
        retrieved_count: int,
        selected_source_count: int,
        now: datetime,
    ) -> None:
        run.status = "GENERATING"
        run.llm_provider = llm_provider
        run.llm_model = llm_model
        run.retrieved_count = retrieved_count
        run.selected_source_count = selected_source_count
        await self._session.flush()

    async def complete_run(
        self,
        run: AnswerRun,
        *,
        status: str,
        now: datetime,
        first_token_at: datetime | None,
        input_tokens: int | None,
        output_tokens: int | None,
        first_token_latency_ms: int | None,
        total_latency_ms: int | None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None:
        run.status = status
        run.completed_at = now
        run.first_token_at = first_token_at
        run.input_tokens = input_tokens
        run.output_tokens = output_tokens
        run.first_token_latency_ms = first_token_latency_ms
        run.total_latency_ms = total_latency_ms
        run.error_code = error_code
        run.error_message = error_message
        await self._session.flush()

    # ---- retrieval results ----

    async def insert_retrieval_rows(
        self,
        rows: list[dict[str, Any]],
    ) -> None:
        for row in rows:
            self._session.add(
                RetrievalResultRow(
                    answer_run_id=row["answer_run_id"],
                    chunk_id=row.get("chunk_id"),
                    dense_rank=row.get("dense_rank"),
                    dense_score=row.get("dense_score"),
                    bm25_rank=row.get("bm25_rank"),
                    bm25_score=row.get("bm25_score"),
                    rrf_score=row.get("rrf_score"),
                    final_rank=row.get("final_rank"),
                    decision=row.get("decision"),
                    drop_reason=row.get("drop_reason"),
                )
            )
        await self._session.flush()

    async def mark_used(self, run_id: str, chunk_ids: list[str]) -> int:
        if not chunk_ids:
            return 0
        result = await self._session.execute(
            update(RetrievalResultRow)
            .where(
                RetrievalResultRow.answer_run_id == run_id,
                RetrievalResultRow.chunk_id.in_(chunk_ids),
                RetrievalResultRow.decision == "SELECTED",
            )
            .values(decision="USED")
        )
        await self._session.flush()
        return int(getattr(result, "rowcount", 0) or 0)

    # ---- citations ----

    async def insert_citations(
        self,
        citations: list[dict[str, Any]],
    ) -> None:
        for item in citations:
            self._session.add(
                MessageCitation(
                    assistant_message_id=item["assistant_message_id"],
                    document_id=item.get("document_id"),
                    chunk_id=item.get("chunk_id"),
                    source_no=item["source_no"],
                    citation_key=item["citation_key"],
                    document_name_snapshot=item["document_name_snapshot"],
                    snippet_snapshot=item["snippet_snapshot"],
                    heading_snapshot=item.get("heading_snapshot"),
                    page_start=item.get("page_start"),
                    page_end=item.get("page_end"),
                )
            )
        await self._session.flush()

    async def citations_for_messages(
        self, message_ids: list[str]
    ) -> dict[str, list[MessageCitation]]:
        """One query for all citations of the given assistant messages."""
        if not message_ids:
            return {}
        stmt = (
            select(MessageCitation)
            .where(MessageCitation.assistant_message_id.in_(message_ids))
            .order_by(
                MessageCitation.assistant_message_id.asc(),
                MessageCitation.source_no.asc(),
            )
        )
        result = await self._session.execute(stmt)
        grouped: dict[str, list[MessageCitation]] = {}
        for citation in result.scalars().all():
            grouped.setdefault(citation.assistant_message_id, []).append(citation)
        return grouped

    # ---- suggestions ----

    async def insert_suggestions(
        self,
        suggestions: list[dict[str, Any]],
    ) -> None:
        """Persist follow-up suggestion rows (assistant_message_id, position, content)."""
        for item in suggestions:
            self._session.add(
                MessageSuggestion(
                    assistant_message_id=item["assistant_message_id"],
                    position=item["position"],
                    content=item["content"],
                )
            )
        await self._session.flush()

    async def suggestions_for_messages(
        self, message_ids: list[str]
    ) -> dict[str, list[MessageSuggestion]]:
        """One query for all suggestion rows of the given assistant messages."""
        if not message_ids:
            return {}
        stmt = (
            select(MessageSuggestion)
            .where(MessageSuggestion.assistant_message_id.in_(message_ids))
            .order_by(
                MessageSuggestion.assistant_message_id.asc(),
                MessageSuggestion.position.asc(),
            )
        )
        result = await self._session.execute(stmt)
        grouped: dict[str, list[MessageSuggestion]] = {}
        for suggestion in result.scalars().all():
            grouped.setdefault(suggestion.assistant_message_id, []).append(suggestion)
        return grouped

    async def count_active_runs(self, session_id: str) -> int:
        stmt = (
            select(func.count())
            .select_from(AnswerRun)
            .where(
                AnswerRun.session_id == session_id,
                AnswerRun.status.in_(_ACTIVE_STATUSES),
            )
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one())
