"""Answer use cases (v0.7 §4/§5/§9): accept transaction, state machine, SSE stream.

The accept transaction is short and serialized by the session row lock; every
phase/checkpoint after that uses a fresh short session — no MySQL transaction
is ever held during retrieval or generation. Terminal persistence is bounded
with `asyncio.shield` under request cancellation. The stream is an async
generator of SSE events; the router only converts it to a StreamingResponse.
"""

import asyncio
import hashlib
import json
import logging
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.providers.qwen import QwenProviderError
from app.ai.rag.citations import CitationValidationError, collapse_whitespace
from app.ai.rag.evidence_guard import (
    GuardPlan,
    VerificationResult,
    build_guard_plan,
    verify_answer,
)
from app.ai.rag.history import HistoryTurn
from app.ai.rag.intent import classify_and_rewrite
from app.ai.rag.orchestrator import (
    PingToken,
    RAGOrchestrator,
    RetrievalOutcome,
)
from app.ai.rag.prompt import PROMPT_VERSION
from app.ai.rag.query_rewriter import needs_rewrite
from app.ai.rag.suggestion import generate_suggestions
from app.core.config import Settings
from app.core.errors import (
    IdempotencyKeyReusedError,
    IdempotentRequestTerminalError,
    RequestInProgressError,
    SessionBusyError,
    SessionNotFoundError,
)
from app.db.models.answer_run import AnswerRun
from app.db.models.message import Message
from app.db.models.user import utc_now
from app.repositories.answer_repository import AnswerRepository
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.knowledge_base_repository import KnowledgeBaseRepository
from app.services.quota_service import QuotaService

logger = logging.getLogger(__name__)

FALLBACK_TEXT = (
    "抱歉，我在当前知识库中没有找到足够可靠的信息，暂时无法回答这个问题。"
    "你可以换一种问法，或联系人工客服获取帮助。"
)

_ACTIVE_STATUSES = ("ACCEPTED", "RETRIEVING", "GENERATING")
_SNIPPET_MAX_CHARS = 300


class RunNotFoundError(Exception):
    """Safe 404 for an unknown/foreign answer run."""

    def __init__(self) -> None:
        super().__init__("ANSWER_RUN_NOT_FOUND")
        self.code = "ANSWER_RUN_NOT_FOUND"


class ClientDisconnectedError(Exception):
    """The client closed the stream; terminal state must be persisted."""


@dataclass(frozen=True)
class CitationOut:
    source_no: int
    citation_key: str
    document_id: str | None
    document_name: str
    snippet: str
    heading: str | None
    page_start: int | None
    page_end: int | None


@dataclass(frozen=True)
class ReplayData:
    content: str
    finish_reason: str
    citations: tuple[CitationOut, ...]
    suggestions: tuple[str, ...]
    tokens: int | None


@dataclass(frozen=True)
class AcceptOutcome:
    run_id: str
    replay: ReplayData | None = None
    quota: dict[str, object] | None = None
    quota_remaining: int | None = None


@dataclass(frozen=True)
class SSEEvent:
    event: str
    seq: int
    data: dict[str, Any]


class AnswerService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        orchestrator: RAGOrchestrator,
        *,
        aux_provider: Any = None,
    ) -> None:
        self._factory = session_factory
        self._settings = settings
        self._orchestrator = orchestrator
        self._quota = QuotaService(settings)
        self._aux_provider = aux_provider

    # ---- request hashing ----

    @staticmethod
    def request_hash_of(session_id: str, question: str) -> str:
        canonical = json.dumps(
            {"session_id": session_id, "question": question.strip()},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()

    # ---- accept transaction ----

    async def accept(
        self,
        user_id: str,
        session_id: str,
        question: str,
        idempotency_key: str,
        request_hash: str,
    ) -> AcceptOutcome:
        """Short transaction: idempotency, session lock, stale recovery, KB pick."""
        cleaned = question.strip()
        async with self._factory() as session:
            answer_repo = AnswerRepository(session)
            conv_repo = ConversationRepository(session)
            kb_repo = KnowledgeBaseRepository(session)

            existing = await answer_repo.get_by_idempotency(user_id, idempotency_key)
            if existing is not None:
                return await self._handle_existing(session, existing, request_hash)

            locked = await conv_repo.lock_session(user_id, session_id)
            if locked is None or locked.status != "ACTIVE":
                raise SessionNotFoundError()
            # 锁会话后再次查询：并发竞态由会话行锁串行化
            existing = await answer_repo.get_by_idempotency(user_id, idempotency_key)
            if existing is not None:
                return await self._handle_existing(session, existing, request_hash)

            now = utc_now()
            stale_before = now - timedelta(
                seconds=self._settings.answer_run_stale_seconds
            )
            await answer_repo.recover_stale_runs(session_id, stale_before, now)

            active = await answer_repo.get_active_run(session_id)
            if active is not None:
                raise SessionBusyError()

            kb_ids = await kb_repo.list_answerable_ids()
            # v1.2 自动路由：不再返回 KNOWLEDGE_BASE_SELECTION_REQUIRED。
            # 记录候选知识库；实际选中的 1-2 个知识库在检索阶段动态确定并回写。
            routed = list(kb_ids)

            # 原子扣减每日配额（与消息/run 同一事务；超出限额抛 429 并回滚）
            await self._quota.consume(user_id, session)

            max_seq = await conv_repo.max_sequence_no(session_id)
            user_seq = (max_seq or 0) + 1
            user_message = await conv_repo.insert_message(
                session_id=session_id,
                sequence_no=user_seq,
                role="USER",
                content=cleaned,
                status="COMPLETED",
                intent_code=None,
                finish_reason=None,
                created_at=now,
            )
            assistant_message = await conv_repo.insert_message(
                session_id=session_id,
                sequence_no=user_seq + 1,
                role="ASSISTANT",
                content="",
                status="PENDING",
                intent_code=None,
                finish_reason=None,
                created_at=now,
            )
            run = await answer_repo.create_run(
                user_id=user_id,
                session_id=session_id,
                user_message_id=user_message.id,
                assistant_message_id=assistant_message.id,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                prompt_version=PROMPT_VERSION,
                retrieval_query=cleaned,
                routed_knowledge_base_ids=routed,
                started_at=now,
            )
            await conv_repo.touch_session(session_id, now)
            await session.commit()
            return AcceptOutcome(run_id=run.id, replay=None)

    async def _handle_existing(
        self,
        session: AsyncSession,
        existing: AnswerRun,
        request_hash: str,
    ) -> AcceptOutcome:
        if existing.request_hash != request_hash:
            raise IdempotencyKeyReusedError()
        if existing.status in _ACTIVE_STATUSES:
            raise RequestInProgressError(existing.id)
        if existing.status in ("FAILED", "CANCELLED"):
            raise IdempotentRequestTerminalError()
        replay = await self._load_replay(session, existing)
        quota = await self._quota.current(existing.user_id, session)
        return AcceptOutcome(
            run_id=existing.id,
            replay=replay,
            quota=quota.to_meta(),
            quota_remaining=quota.remaining,
        )

    async def _load_replay(
        self, session: AsyncSession, run: AnswerRun
    ) -> ReplayData:
        repo = AnswerRepository(session)
        content = ""
        if run.assistant_message_id is not None:
            message = await session.get(Message, run.assistant_message_id)
            if message is not None:
                content = message.content or ""
        citations = await repo.citations_for_messages(
            [run.assistant_message_id] if run.assistant_message_id else []
        )
        items = tuple(
            _citation_out(c)
            for c in citations.get(run.assistant_message_id or "", [])
        )
        suggestions = await repo.suggestions_for_messages(
            [run.assistant_message_id] if run.assistant_message_id else []
        )
        suggestion_items = tuple(
            s.content
            for s in suggestions.get(run.assistant_message_id or "", [])
        )
        tokens = None
        if run.input_tokens is not None or run.output_tokens is not None:
            tokens = (run.input_tokens or 0) + (run.output_tokens or 0)
        return ReplayData(
            content=content,
            finish_reason="fallback" if run.status == "FALLBACK" else "normal",
            citations=items,
            suggestions=suggestion_items,
            tokens=tokens,
        )

    # ---- streaming execution ----

    async def stream_answer(
        self,
        user_id: str,
        run_id: str,
        *,
        request_id: str,
        is_disconnected: Callable[[], Any],
    ) -> AsyncIterator[SSEEvent]:
        """Drive one answer run and yield SSE events until a single terminator."""
        seq = 0

        def next_event(event: str, data: dict[str, Any]) -> SSEEvent:
            nonlocal seq
            seq += 1
            return SSEEvent(event=event, seq=seq, data=data)

        run = await self._load_run(user_id, run_id)
        if run is None:
            raise RunNotFoundError()
        if run.status in ("COMPLETED", "FALLBACK"):
            async for event in self._replay_events(run, next_event):
                yield event
            return
        if run.status != "ACCEPTED":
            raise RequestInProgressError(run.id)

        quota_meta = await self._quota_snapshot(user_id)
        yield next_event(
            "meta",
            {
                "run_id": run.id,
                "replayed": False,
                "quota": quota_meta.to_meta(),
            },
        )
        yield next_event("status", {"status": "retrieving"})

        # 进入检索前提交 RETRIEVING（短事务，不持有锁等待网络）
        async with self._factory() as session:
            repo = AnswerRepository(session)
            run = await repo.get_run(run_id)
            if run is None or run.status != "ACCEPTED":
                raise RequestInProgressError(run_id)
            await repo.mark_retrieving(
                run, index_version_id=None, retrieval_config_version=None, now=utc_now()
            )
            await session.commit()

        question = run.retrieval_query or ""

        # 读取最近完整已完成轮作为历史（严格按会话隔离），并做意图识别+改写预处理
        history = await self._load_history(run)
        retrieval_query = question
        if self._settings.intent_enabled and self._aux_provider is not None:
            yield next_event(
                "status", {"phase": "classifying", "message": "正在识别问题类型"}
            )
            pre = await classify_and_rewrite(
                question,
                history,
                self._aux_provider.complete,
                max_output_tokens=self._settings.rewrite_max_output_tokens,
                temperature=self._settings.rewrite_temperature,
            )
            # 意图结果持久化到用户消息（失败时 classify_and_rewrite 已回退 unknown）
            await self._persist_message_intent(run.id, pre.intent)
            yield next_event("intent", {"intent": pre.intent})
            rewritten = pre.rewritten_question
            if (
                self._settings.rewrite_enabled
                and needs_rewrite(question)
                and rewritten
                and rewritten != question
            ):
                retrieval_query = rewritten
                await self._persist_retrieval_query(run.id, retrieval_query)

        # v1.2 自动路由 + 联合检索（无事务，query embedding 一次生成复用）
        outcome = None
        route_detail: dict[str, Any] | None = None
        kb_ids: list[str] = []
        name_map: dict[str, str] = {}
        async with self._factory() as session:
            candidate_ids = await KnowledgeBaseRepository(session).list_answerable_ids()
        if not candidate_ids:
            outcome = None
        elif len(candidate_ids) == 1:
            # 单库：走原单库检索路径（不触发 route/probe，避免多余 Embedding 调用）
            kb_ids = [candidate_ids[0]]
            outcome = await self._orchestrator.retrieve(
                candidate_ids[0], retrieval_query
            )
        else:
            # 多库：自动路由 + 联合检索（query embedding 一次生成复用）
            async with self._factory() as session:
                candidate_kbs = await KnowledgeBaseRepository(session).list_answerable()
            name_map = {kb.id: kb.name for kb in candidate_kbs}
            route_data = await self._orchestrator.route(retrieval_query, candidate_kbs)
            kb_ids = list(route_data.decision.knowledge_base_ids)
            if kb_ids:
                outcome = await self._orchestrator.retrieve_selected(
                    kb_ids, retrieval_query, route_data.query_vector
                )
                # 首选库无证据 → 一次受限扩展到第二候选库（避免错误路由静默漏检）
                if not outcome.answerable and len(kb_ids) == 1:
                    second = next(
                        (
                            rid
                            for rid, _score in route_data.ranking
                            if rid != kb_ids[0]
                        ),
                        None,
                    )
                    if second is not None:
                        extended = [kb_ids[0], second]
                        outcome = await self._orchestrator.retrieve_selected(
                            extended, retrieval_query, route_data.query_vector
                        )
                        kb_ids = extended

        if outcome is not None:
            # 最终选中的知识库名称（单库时补查）+ 回写 + route 事件
            if not name_map:
                async with self._factory() as session:
                    name_map = {
                        kb.id: kb.name
                        for kb in await KnowledgeBaseRepository(session).list_by_ids(
                            kb_ids
                        )
                    }
            await self._persist_routed_kb_ids(run.id, kb_ids)
            route_detail = {
                "strategy": "single" if len(kb_ids) == 1 else "auto",
                "knowledge_bases": [
                    {"id": kb_id, "name": name_map.get(kb_id, kb_id)}
                    for kb_id in kb_ids
                ],
            }

        # 写检索状态与门控决策（短事务）
        answerable = outcome is not None and outcome.answerable
        async with self._factory() as session:
            repo = AnswerRepository(session)
            run = await repo.get_run(run_id)
            if run is None or run.status != "RETRIEVING":
                raise RequestInProgressError(run_id)
            if outcome is not None:
                run.index_version_id = outcome.result.index_version_id
                run.retrieval_config_version = outcome.result.retrieval_config_version
                await self._persist_retrieval(session, repo, run, outcome)
            if answerable:
                assert outcome is not None
                await repo.mark_generating(
                    run,
                    llm_provider="dashscope",
                    llm_model=self._settings.qwen_primary_model,
                    retrieved_count=len(outcome.result.candidates),
                    selected_source_count=len(outcome.selection.selected),
                    now=utc_now(),
                )
            await session.commit()

        if route_detail is not None:
            yield next_event("route", route_detail)

        if outcome is None or not outcome.answerable:
            async for event in self._fallback_events(run, next_event):
                yield event
            return

        yield next_event("status", {"status": "generating"})

        # ---- v1.4 Evidence Guard: rewrite candidates into a Guard plan ----
        guard: GuardPlan | None = None
        if self._settings.evidence_guard_enabled and outcome.answerable:
            guard = build_guard_plan(
                list(outcome.selection.selected),
                query=retrieval_query,
                budget_chars=self._settings.evidence_budget_chars,
            )
            if not guard.budget.fit:
                # P1 key-rules cannot fit the budget: cannot answer safely.
                async for event in self._fallback_events(run, next_event):
                    yield event
                return

        # 生成（无事务，逐句段校验后输出 + 轻量检查点）
        partial = ""
        outcome_holder: list[Any] = []
        try:
            async for item in self._orchestrator.generate(
                question,
                outcome.selection,
                run_id=run_id,
                outcome_holder=outcome_holder,
                history=history,
                guard=guard,
            ):
                if isinstance(item, PingToken):
                    yield next_event("ping", {})
                    continue
                if await is_disconnected():
                    raise ClientDisconnectedError()
                # 先追加检查点再输出：断连发生在 yield 点时已持久化该句段
                partial += item
                await self._checkpoint_content(run_id, partial)
                yield next_event("delta", {"content": item})
        except ClientDisconnectedError:
            await self._terminate_cancelled(run_id, partial)
            return
        except asyncio.CancelledError:
            await self._terminate_cancelled(run_id, partial)
            raise
        except GeneratorExit:
            # 客户端中止 fetch：async generator 关闭在 yield 点抛 GeneratorExit
            await self._terminate_cancelled(run_id, partial)
            raise
        except CitationValidationError as exc:
            await self._terminate_failed(run_id, partial, exc.code, "回答引用校验失败")
            yield next_event(
                "error",
                self._error_event(
                    request_id, run_id, "generating", True, exc.code,
                    "回答引用校验失败", False,
                ),
            )
            return
        except QwenProviderError as exc:
            await self._terminate_failed(run_id, partial, exc.code, exc.safe_message)
            yield next_event(
                "error",
                self._error_event(
                    request_id, run_id, "generating", bool(partial),
                    exc.code, exc.safe_message, exc.retryable,
                ),
            )
            return

        generation = outcome_holder[0] if outcome_holder else None
        used_source_ids = generation.used_source_ids if generation else frozenset()
        final_content = partial

        # ---- v1.4: high-risk verification (deterministic; no model call) ----
        high_risk = (
            guard is not None
            and self._settings.guard_verify_enabled
            and (
                guard.observability.key_rule_count > 0
                or guard.observability.conflict_count > 0
            )
        )
        corrections = 0
        verification: VerificationResult | None = None
        if high_risk and final_content.strip():
            assert guard is not None
            verification = verify_answer(
                final_content, guard, frozenset(used_source_ids)
            )
            # one directed correction for missing P1/conflict coverage
            if (
                verification.coverage_gaps
                and corrections < self._settings.guard_verify_max_corrections
                and self._aux_provider is not None
            ):
                corrected = await self._correct_coverage_gaps(
                    final_content, guard, verification.coverage_gaps
                )
                if corrected is not None and corrected != final_content:
                    final_content = corrected
                    corrections += 1
                    verification = verify_answer(
                        corrected, guard, frozenset(used_source_ids)
                    )
            if verification is not None and not verification.ok:
                # cannot send unverified content: no output -> fallback, else
                # terminate as UNCOMPLETED (never append a full fallback).
                if not partial.strip():
                    async for event in self._fallback_events(run, next_event):
                        yield event
                else:
                    await self._terminate_failed(
                        run_id, partial, "VERIFICATION_FAILED",
                        "回答验证未通过",
                    )
                    yield next_event(
                        "error",
                        self._error_event(
                            request_id, run_id, "generating", True,
                            "VERIFICATION_FAILED",
                            "回答验证失败，已保留未完成状态", False,
                        ),
                    )
                return
            # (guard observability emitted after verification, below)

        # Guard observability (corrections now known) — no Answer Plan
        if guard is not None:
            yield next_event(
                "guard",
                {
                    "triggered": guard.observability.guard_triggered,
                    "key_rule_count": guard.observability.key_rule_count,
                    "conflict_count": guard.observability.conflict_count,
                    "budget_trimmed_count": len(
                        guard.observability.budget_trimmed_sources
                    ),
                    "budget_fit": guard.observability.budget_fit,
                    "corrections": corrections,
                },
            )

        # 完成：同一事务写正文、引用、usage、COMPLETED
        completed = await self._complete_run(
            run_id,
            final_content,
            used_source_ids,
            outcome,
            generation,
        )
        quota_later = await self._quota_snapshot(user_id)
        yield next_event(
            "sources",
            {"items": [vars(item) for item in completed.citations]},
        )
        # 追问建议：仅正常完成且引用了证据（有证据）时生成；失败返回空且不改变回答状态
        suggestions: list[str] = []
        suggestions_failed = False
        if completed.citations and self._aux_provider is not None:
            suggestions = await self._generate_and_persist_suggestions(
                run_id, question, final_content, history
            )
            if not suggestions:
                suggestions_failed = True
        if suggestions:
            yield next_event(
                "suggestions",
                {"status": "ready", "items": suggestions},
            )
        else:
            if suggestions_failed:
                yield next_event(
                    "warning",
                    {
                        "code": "SUGGESTIONS_UNAVAILABLE",
                        "message": "追问建议生成失败，已跳过",
                    },
                )
            yield next_event(
                "suggestions",
                {"status": "skipped", "items": []},
            )
        yield next_event(
            "usage",
            {
                "tokens": completed.tokens,
                "quota_remaining": quota_later.remaining,
            },
        )
        yield next_event(
            "done",
            {"status": "completed", "reason": "normal"},
        )

    async def _replay_events(
        self,
        run: AnswerRun,
        next_event: Callable[[str, dict[str, Any]], SSEEvent],
    ) -> AsyncIterator[SSEEvent]:
        async with self._factory() as session:
            replay = await self._load_replay(session, run)
            quota = await self._quota.current(run.user_id, session)
            routed_ids = list(run.routed_knowledge_base_ids or [])
            routed_kbs = await KnowledgeBaseRepository(session).list_by_ids(routed_ids)
            name_by_id = {kb.id: kb.name for kb in routed_kbs}
        yield next_event(
            "meta",
            {"run_id": run.id, "replayed": True, "quota": quota.to_meta()},
        )
        if routed_ids:
            yield next_event(
                "route",
                {
                    "strategy": "auto",
                    "knowledge_bases": [
                        {"id": kb_id, "name": name_by_id.get(kb_id, kb_id)}
                        for kb_id in routed_ids
                    ],
                },
            )
        yield next_event("delta", {"content": replay.content})
        yield next_event(
            "sources",
            {"items": [vars(item) for item in replay.citations]},
        )
        if replay.suggestions:
            yield next_event(
                "suggestions",
                {"status": "ready", "items": list(replay.suggestions)},
            )
        else:
            yield next_event(
                "suggestions",
                {"status": "skipped", "items": []},
            )
        yield next_event(
            "usage",
            {"tokens": replay.tokens, "quota_remaining": quota.remaining},
        )
        yield next_event(
            "done",
            {
                "status": "fallback" if run.status == "FALLBACK" else "completed",
                "reason": replay.finish_reason,
            },
        )

    async def _fallback_events(
        self,
        run: AnswerRun,
        next_event: Callable[[str, dict[str, Any]], SSEEvent],
    ) -> AsyncIterator[SSEEvent]:
        await self._persist_fallback(run.id)
        async with self._factory() as session:
            quota = await self._quota.current(run.user_id, session)
        yield next_event("delta", {"content": FALLBACK_TEXT})
        yield next_event("sources", {"items": []})
        yield next_event(
            "suggestions",
            {"items": [], "status": "skipped"},
        )
        yield next_event(
            "usage",
            {"tokens": 0, "quota_remaining": quota.remaining},
        )
        yield next_event(
            "done",
            {"status": "fallback", "reason": "no_evidence"},
        )

    # ---- persistence helpers ----

    async def _load_run(self, user_id: str, run_id: str) -> AnswerRun | None:
        async with self._factory() as session:
            run = await AnswerRepository(session).get_run(run_id)
        if run is None or run.user_id != user_id:
            return None
        return run

    async def _load_history(self, run: AnswerRun) -> list[HistoryTurn]:
        """Load the most recent complete USER+ASSISTANT turns strictly by session."""
        before = 0
        if run.user_message_id is not None:
            async with self._factory() as session:
                user_message = await session.get(Message, run.user_message_id)
                if user_message is not None:
                    before = user_message.sequence_no
        async with self._factory() as session:
            turns = await ConversationRepository(session).list_recent_completed_turns(
                run.session_id, before, self._settings.history_max_turns
            )
        return turns

    async def _persist_retrieval_query(self, run_id: str, query: str) -> None:
        """Persist the rewritten retrieval query back onto the answer run."""
        async with self._factory() as session:
            run = await AnswerRepository(session).get_run(run_id)
            if run is not None and run.status == "RETRIEVING":
                run.retrieval_query = query
                await session.commit()

    async def _persist_routed_kb_ids(self, run_id: str, kb_ids: list[str]) -> None:
        """Persist the final routed knowledge-base ids back onto the answer run."""
        async with self._factory() as session:
            run = await AnswerRepository(session).get_run(run_id)
            if run is not None and run.status == "RETRIEVING":
                run.routed_knowledge_base_ids = list(kb_ids)
                await session.commit()

    async def _persist_message_intent(self, run_id: str, intent: str) -> None:
        """Persist the detected intent into the run's user message. Best-effort:
        a failed intent result already fell back to ``unknown``; this write is a
        short transaction and never blocks the answer flow."""
        async with self._factory() as session:
            run = await AnswerRepository(session).get_run(run_id)
            if run is None or not intent or run.user_message_id is None:
                return
            user_message = await session.get(Message, run.user_message_id)
            if user_message is not None:
                user_message.intent_code = intent
                await session.commit()

    async def _correct_coverage_gaps(
        self,
        answer: str,
        guard: GuardPlan,
        gaps: tuple[int, ...],
    ) -> str | None:
        """One directed correction: ask the aux model to add a sentence that
        covers the missed must-cover P1/conflict sources, citing only their S#.

        Returns the corrected answer (appended sentence) or ``None`` when the
        provider fails / returns nothing usable. Only ever called once per run
        (the caller bounds it by ``guard_verify_max_corrections``); never logs
        or persists the full answer body.
        """
        if self._aux_provider is None or not gaps:
            return None
        cards = [c for c in guard.cards if c.source_no in gaps]
        if not cards:
            return None
        evidence_text = "\n\n".join(
            f"[S{c.source_no}] {c.content}" for c in cards
        )
        prompt = (
            "<task>\n请针对以下关键规则补一句话，直接书面话述，"
            "引用对应的 [S#]。只输出该句，不要解释。\n</task>\n\n"
            f"<missing_rules>\n{evidence_text}\n</missing_rules>\n"
        )
        try:
            result = await self._aux_provider.complete(
                [{"role": "user", "content": prompt}],
                run_id="guard_correction",
                max_output_tokens=self._settings.rewrite_max_output_tokens,
                temperature=self._settings.rewrite_temperature,
            )
        except Exception:
            return None
        candidate = getattr(result, "content", None) or ""
        sentence = (candidate or "").strip()
        if not sentence:
            return None
        import re as _re

        cited = {int(m) for m in _re.findall(r"\[S(\d+)\]", sentence)}
        allowed = frozenset(c.source_no for c in guard.cards)
        if not cited or not (cited & set(gaps)) or not (cited <= allowed):
            # sentence must cite the missed sources and nothing unauthorized
            return None
        return f"{answer}\n{sentence}"

    async def _generate_and_persist_suggestions(
        self,
        run_id: str,
        question: str,
        answer: str,
        history: list[HistoryTurn],
    ) -> list[str]:
        """Generate + persist 2-3 follow-up suggestions for a completed answer.

        Writes into ``message_suggestions`` under the assistant message. When no
        valid suggestions are produced (provider failure, invalid JSON, or fewer
        than 2), the message is left unchanged and the primary answer status is
        untouched. The caller treats the returned list as the SSE payload and
        falls back to ``skipped`` when it is empty.
        """
        generated = await generate_suggestions(
            question,
            answer,
            history,
            self._aux_provider.complete,
            max_output_tokens=self._settings.rewrite_max_output_tokens,
            temperature=self._settings.rewrite_temperature,
        )
        if not generated:
            return []
        async with self._factory() as session:
            run = await AnswerRepository(session).get_run(run_id)
            if run is None or run.status != "COMPLETED" or run.assistant_message_id is None:
                return []
            await AnswerRepository(session).insert_suggestions(
                [
                    {
                        "assistant_message_id": run.assistant_message_id,
                        "position": position,
                        "content": content,
                    }
                    for position, content in enumerate(generated, start=1)
                ]
            )
            await session.commit()
        return generated

    async def _quota_snapshot(self, user_id: str) -> Any:
        """Read the current daily quota snapshot (read-only, never consumes)."""
        async with self._factory() as session:
            return await self._quota.current(user_id, session)

    async def _persist_retrieval(
        self,
        session: AsyncSession,
        repo: AnswerRepository,
        run: AnswerRun,
        outcome: RetrievalOutcome,
    ) -> None:
        rows: list[dict[str, Any]] = []
        result = outcome.result
        for candidate in result.candidates:
            rows.append(
                {
                    "answer_run_id": run.id,
                    "chunk_id": candidate.chunk_id,
                    "dense_rank": candidate.dense_rank,
                    "dense_score": candidate.dense_score,
                    "bm25_rank": candidate.bm25_rank,
                    "bm25_score": candidate.bm25_score,
                    "rrf_score": candidate.rrf_score,
                    "final_rank": candidate.fused_rank,
                    "decision": "SELECTED",
                    "drop_reason": None,
                }
            )
        for candidate, reason in outcome.selection.dropped:
            rows.append(
                {
                    "answer_run_id": run.id,
                    "chunk_id": candidate.chunk_id,
                    "dense_rank": candidate.dense_rank,
                    "dense_score": candidate.dense_score,
                    "bm25_rank": candidate.bm25_rank,
                    "bm25_score": candidate.bm25_score,
                    "rrf_score": candidate.rrf_score,
                    "final_rank": candidate.fused_rank,
                    "decision": "DROPPED",
                    "drop_reason": reason,
                }
            )
        await repo.insert_retrieval_rows(rows)

    async def _checkpoint_content(self, run_id: str, content: str) -> None:
        """轻量内容检查点：每个已发送句段后追加持久化正文（短事务）。"""
        async with self._factory() as session:
            run = await AnswerRepository(session).get_run(run_id)
            if run is None or run.assistant_message_id is None:
                return
            message = await session.get(Message, run.assistant_message_id)
            if message is not None:
                message.content = content
                await session.commit()

    async def _complete_run(
        self,
        run_id: str,
        content: str,
        used_source_ids: frozenset[int],
        outcome: RetrievalOutcome,
        generation: Any,
    ) -> "CompletedRun":
        async with self._factory() as session:
            repo = AnswerRepository(session)
            run = await repo.get_run(run_id)
            if run is None or run.status != "GENERATING":
                raise RequestInProgressError(run_id)
            now = utc_now()
            if run.assistant_message_id is not None:
                message = await session.get(Message, run.assistant_message_id)
                if message is not None:
                    message.content = content
                    message.status = "COMPLETED"
                    message.finish_reason = "NORMAL"
            # 引用：只建正文实际使用的 Source ID
            used_chunks: list[str] = []
            citation_items: list[CitationOut] = []
            evidence_by_source = {
                item.source_no: item for item in outcome.selection.selected
            }
            for source_no in sorted(used_source_ids):
                evidence = evidence_by_source.get(source_no)
                if evidence is None:
                    continue
                chunk = evidence.candidate
                used_chunks.append(chunk.chunk_id)
                citation_items.append(
                    CitationOut(
                        source_no=source_no,
                        citation_key=f"S{source_no}",
                        document_id=chunk.document_id,
                        document_name=chunk.document_name,
                        snippet=collapse_whitespace(chunk.content)[:_SNIPPET_MAX_CHARS],
                        heading=chunk.heading,
                        page_start=None,
                        page_end=None,
                    )
                )
            if run.assistant_message_id is not None:
                await repo.insert_citations(
                    [
                        {
                            "assistant_message_id": run.assistant_message_id,
                            "document_id": item.document_id,
                            "chunk_id": chunk_id,
                            "source_no": item.source_no,
                            "citation_key": item.citation_key,
                            "document_name_snapshot": item.document_name,
                            "snippet_snapshot": item.snippet,
                            "heading_snapshot": item.heading,
                            "page_start": item.page_start,
                            "page_end": item.page_end,
                        }
                        for item, chunk_id in zip(citation_items, used_chunks, strict=True)
                    ]
                )
            await repo.mark_used(run_id, used_chunks)
            tokens = None
            if generation is not None and generation.result is not None:
                tokens = (generation.result.input_tokens or 0) + (
                    generation.result.output_tokens or 0
                )
                await repo.complete_run(
                    run,
                    status="COMPLETED",
                    now=now,
                    first_token_at=None,
                    input_tokens=generation.result.input_tokens,
                    output_tokens=generation.result.output_tokens,
                    first_token_latency_ms=generation.result.first_token_latency_ms,
                    total_latency_ms=generation.result.total_latency_ms,
                )
            else:
                await repo.complete_run(
                    run, status="COMPLETED", now=now, first_token_at=None,
                    input_tokens=None, output_tokens=None,
                    first_token_latency_ms=None, total_latency_ms=None,
                )
            await session.commit()
            return CompletedRun(citations=tuple(citation_items), tokens=tokens)

    async def _persist_fallback(self, run_id: str) -> None:
        async with self._factory() as session:
            repo = AnswerRepository(session)
            run = await repo.get_run(run_id)
            if run is None or run.status != "RETRIEVING":
                return
            now = utc_now()
            if run.assistant_message_id is not None:
                message = await session.get(Message, run.assistant_message_id)
                if message is not None:
                    message.content = FALLBACK_TEXT
                    message.status = "COMPLETED"
                    message.finish_reason = "FALLBACK"
            await repo.complete_run(
                run,
                status="FALLBACK",
                now=now,
                first_token_at=None,
                input_tokens=None,
                output_tokens=None,
                first_token_latency_ms=None,
                total_latency_ms=None,
            )
            await session.commit()

    async def _terminate_failed(
        self, run_id: str, partial: str, code: str, message: str
    ) -> None:
        async def _persist() -> None:
            async with self._factory() as session:
                repo = AnswerRepository(session)
                run = await repo.get_run(run_id)
                if run is None or run.status not in (
                    "ACCEPTED",
                    "RETRIEVING",
                    "GENERATING",
                ):
                    return
                now = utc_now()
                message: Message | None = None
                if run.assistant_message_id is not None:
                    message = await session.get(Message, run.assistant_message_id)
                    if message is not None:
                        message.content = partial
                        message.status = "FAILED"
                        message.finish_reason = "ERROR"
                await repo.complete_run(
                    run,
                    status="FAILED",
                    now=now,
                    first_token_at=None,
                    input_tokens=None,
                    output_tokens=None,
                    first_token_latency_ms=None,
                    total_latency_ms=None,
                    error_code=code,
                    error_message=(message.content or "")[:1000] if message is not None else None,
                )
                await session.commit()

        await self._shielded(_persist())

    async def _terminate_cancelled(self, run_id: str, partial: str) -> None:
        async def _persist() -> None:
            async with self._factory() as session:
                repo = AnswerRepository(session)
                run = await repo.get_run(run_id)
                if run is None or run.status != "GENERATING":
                    return
                now = utc_now()
                if run.assistant_message_id is not None:
                    message = await session.get(Message, run.assistant_message_id)
                    if message is not None:
                        message.content = partial
                        message.status = "CANCELLED"
                        message.finish_reason = "CLIENT_DISCONNECTED"
                await repo.complete_run(
                    run,
                    status="CANCELLED",
                    now=now,
                    first_token_at=None,
                    input_tokens=None,
                    output_tokens=None,
                    first_token_latency_ms=None,
                    total_latency_ms=None,
                )
                await session.commit()

        await self._shielded(_persist())

    async def _shielded(self, coro: Any) -> None:
        """Bounded terminal persistence that survives request cancellation."""
        try:
            await asyncio.shield(coro)
        except asyncio.CancelledError:
            # 外层取消已尽力完成终态；不再重试
            logger.warning("termination persist interrupted: exception_type=CancelledError")
        except Exception as exc:
            logger.warning(
                "termination persist failed: exception_type=%s", type(exc).__name__
            )

    @staticmethod
    def _error_event(
        request_id: str,
        run_id: str,
        phase: str,
        partial_saved: bool,
        code: str,
        message: str,
        retryable: bool,
    ) -> dict[str, Any]:
        return {
            "request_id": request_id,
            "run_id": run_id,
            "phase": phase,
            "partial_answer_saved": partial_saved,
            "error": {"code": code, "message": message, "retryable": retryable},
        }


@dataclass(frozen=True)
class CompletedRun:
    citations: tuple[CitationOut, ...]
    tokens: int | None


def _citation_out(citation: Any) -> CitationOut:
    return CitationOut(
        source_no=citation.source_no,
        citation_key=citation.citation_key,
        document_id=citation.document_id,
        document_name=citation.document_name_snapshot,
        snippet=citation.snippet_snapshot,
        heading=citation.heading_snapshot,
        page_start=citation.page_start,
        page_end=citation.page_end,
    )
