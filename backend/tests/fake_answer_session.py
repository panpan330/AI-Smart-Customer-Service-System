"""In-memory fake session for v0.7 answer tests (accept/idempotency/replay).

Extends the conversation fake with documents/knowledge bases/index versions,
answer runs, retrieval result rows and message citations. Locking evidence
comes from real MySQL integration.
"""

import uuid

from app.db.models.answer_run import AnswerRun
from app.db.models.chat_session import ChatSession
from app.db.models.daily_usage_counter import DailyUsageCounter
from app.db.models.document import Document
from app.db.models.index_version import IndexVersion
from app.db.models.knowledge_base import KnowledgeBase
from app.db.models.message import Message
from app.db.models.message_citation import MessageCitation
from app.db.models.message_feedback import MessageFeedback
from app.db.models.message_suggestion import MessageSuggestion
from app.db.models.retrieval_result import RetrievalResultRow
from app.db.models.user import User, utc_now
from tests.fake_conversation_session import (
    FakeResult as BaseFakeResult,
)
from tests.fake_conversation_session import (
    FakeSession as BaseFakeSession,
)


class FakeResult(BaseFakeResult):
    def __init__(self, rows: list, rowcount: int = 0) -> None:
        super().__init__(rows)
        self.rowcount = rowcount


class FakeSession(BaseFakeSession):
    def __init__(self) -> None:
        super().__init__()
        self.documents: dict[str, Document] = {}
        self.knowledge_bases: dict[str, KnowledgeBase] = {}
        self.index_versions: dict[str, IndexVersion] = {}
        self.answer_runs: dict[str, AnswerRun] = {}
        self.retrieval_rows: list[RetrievalResultRow] = []
        self.citations: list[MessageCitation] = []
        self.suggestions: list[MessageSuggestion] = []
        self.counters: dict[tuple[str, str], DailyUsageCounter] = {}

    # ---- execute dispatch (extended) ----

    async def execute(self, statement, params: dict | None = None):
        from sqlalchemy.dialects import mysql

        compiled = statement.compile(dialect=mysql.dialect())
        sql = str(compiled)
        compiled_params = dict(compiled.params)
        if params:
            compiled_params.update(params)
        params = compiled_params

        upper = sql.strip().upper()
        if upper.startswith("UPDATE ANSWER_RUNS"):
            return self._update_answer_runs(sql, params)
        if upper.startswith("UPDATE RETRIEVAL_RESULTS"):
            return self._update_retrieval_rows(sql, params)
        if "FROM ANSWER_RUNS" in upper:
            return self._answer_runs(sql, params)
        if "FROM MESSAGE_CITATIONS" in upper:
            return self._citations(params)
        if "FROM MESSAGE_SUGGESTIONS" in upper:
            return self._suggestions(params)
        if "FROM KNOWLEDGE_BASES" in upper and "EXISTS" in upper:
            return self._answerable_kbs(entities="KNOWLEDGE_BASES.ID," in upper)
        if "FROM KNOWLEDGE_BASES" in upper and "ID IN" in upper:
            return self._kbs_by_ids(params)
        if upper.startswith("INSERT INTO DAILY_USAGE_COUNTERS"):
            return self._ensure_counter(params)
        if "FROM DAILY_USAGE_COUNTERS" in upper:
            return self._select_counter(params)
        return await super().execute(statement)

    # ---- answer runs ----

    def _answer_runs(self, sql: str, params: dict):

        if "idempotency_key =" in sql:
            user_id = params.get("user_id_1")
            key = params.get("idempotency_key_1")
            rows = [
                r
                for r in self.answer_runs.values()
                if r.user_id == user_id and r.idempotency_key == key
            ]
            rows.sort(key=lambda r: (r.created_at, r.id), reverse=True)
            return FakeResult(rows[:1])
        if "session_id =" in sql:
            session_id = params.get("session_id_1")
            statuses = self._in_values(params)
            rows = [
                r
                for r in self.answer_runs.values()
                if r.session_id == session_id
                and (not statuses or r.status in statuses)
            ]
            rows.sort(key=lambda r: (r.created_at, r.id), reverse=True)
            return FakeResult(rows[:1])
        return FakeResult([])

    def _update_answer_runs(self, sql: str, params: dict):

        changed = 0
        if "stale" in sql.lower():
            session_id = params.get("session_id")
            stale_before = params.get("stale_before")
            now = params.get("now")
            for run in self.answer_runs.values():
                if (
                    run.session_id == session_id
                    and run.status in ("ACCEPTED", "RETRIEVING", "GENERATING")
                    and run.started_at < stale_before
                ):
                    run.status = "FAILED"
                    run.error_code = "STALE_RUN_RECOVERED"
                    run.error_message = "运行超时被回收"
                    run.completed_at = now
                    if run.assistant_message_id in self.messages:
                        message = self.messages[run.assistant_message_id]
                        message.status = "FAILED"
                        message.finish_reason = "ERROR"
                    changed += 1
            return FakeResult([changed], rowcount=changed)
        if "DECISION" in sql and "SELECTED" in sql:
            # mark_used：仅将 SELECTED 且命中 chunk 的行置 USED
            run_id = params.get("answer_run_id_1") or params.get("run_id")
            chunk_ids = self._in_values(params)
            for row in self.retrieval_rows:
                if (
                    row.answer_run_id == run_id
                    and row.chunk_id in chunk_ids
                    and row.decision == "SELECTED"
                ):
                    row.decision = "USED"
                    changed += 1
            return FakeResult([changed], rowcount=changed)
        return FakeResult([0], rowcount=0)

    def _update_retrieval_rows(self, sql: str, params: dict):
        changed = 0
        run_id = params.get("answer_run_id_1") or params.get("run_id")
        chunk_ids = self._in_values(params)
        for row in self.retrieval_rows:
            if (
                row.answer_run_id == run_id
                and row.chunk_id in chunk_ids
                and row.decision == "SELECTED"
            ):
                row.decision = "USED"
                changed += 1
        return FakeResult([changed], rowcount=changed)

    def _citations(self, params: dict):

        ids = self._in_values(params)
        if not ids:
            mid = params.get("assistant_message_id_1")
            ids = [mid] if mid else []
        rows = [c for c in self.citations if c.assistant_message_id in ids]
        rows.sort(key=lambda c: (c.assistant_message_id, c.source_no))
        return FakeResult(rows)

    def _suggestions(self, params: dict):

        ids = self._in_values(params)
        if not ids:
            mid = params.get("assistant_message_id_1")
            ids = [mid] if mid else []
        rows = [s for s in self.suggestions if s.assistant_message_id in ids]
        rows.sort(key=lambda s: (s.assistant_message_id, s.position))
        return FakeResult(rows)

    def _answerable_kbs(self, *, entities: bool = False):

        rows = [
            kb
            for kb in sorted(
                self.knowledge_bases.values(), key=lambda kb: (kb.created_at, kb.id)
            )
            if kb.status == "ACTIVE"
            and any(
                d.status == "READY" and d.knowledge_base_id == kb.id
                for d in self.documents.values()
            )
        ]
        if entities:
            return FakeResult(rows)
        return FakeResult([kb.id for kb in rows])

    def _kbs_by_ids(self, params: dict) -> FakeResult:

        ids = set(self._in_values(params))
        rows = [
            kb
            for kb in sorted(
                self.knowledge_bases.values(), key=lambda kb: (kb.created_at, kb.id)
            )
            if kb.id in ids
        ]
        return FakeResult(rows)

    def _ensure_counter(self, params: dict) -> FakeResult:
        user_id = next(v for k, v in params.items() if "user_id" in k)
        usage_date = next(v for k, v in params.items() if "usage_date" in k)
        key = (user_id, usage_date)
        if key not in self.counters:
            self.counters[key] = DailyUsageCounter(
                user_id=user_id,
                usage_date=usage_date,
                question_count=0,
                updated_at=utc_now(),
            )
        return FakeResult([])

    def _select_counter(self, params: dict) -> FakeResult:
        user_id = next(v for k, v in params.items() if "user_id" in k)
        usage_date = next(v for k, v in params.items() if "usage_date" in k)
        row = self.counters.get((user_id, usage_date))
        return FakeResult([row] if row is not None else [])

    # ---- lifecycle ----

    async def get(self, model, ident):
        if model is AnswerRun:
            return self.answer_runs.get(ident)
        if model is Document:
            return self.documents.get(ident)
        if model is KnowledgeBase:
            return self.knowledge_bases.get(ident)
        if model is IndexVersion:
            return self.index_versions.get(ident)
        return await super().get(model, ident)

    async def flush(self) -> None:
        if self.flush_error is not None:
            error = self.flush_error
            self.flush_error = None
            raise error
        for obj in self.added:
            if isinstance(obj, DailyUsageCounter):
                self.counters[(obj.user_id, obj.usage_date)] = obj
                continue
            if obj.id is None:
                obj.id = str(uuid.uuid4())
            now = utc_now()
            if getattr(obj, "created_at", None) is None:
                obj.created_at = now
            if getattr(obj, "updated_at", None) is None:
                obj.updated_at = now
            if isinstance(obj, AnswerRun):
                self.answer_runs[obj.id] = obj
            elif isinstance(obj, Document):
                self.documents[obj.id] = obj
            elif isinstance(obj, KnowledgeBase):
                self.knowledge_bases[obj.id] = obj
            elif isinstance(obj, IndexVersion):
                self.index_versions[obj.id] = obj
            elif isinstance(obj, RetrievalResultRow):
                self.retrieval_rows.append(obj)
            elif isinstance(obj, MessageCitation):
                self.citations.append(obj)
            elif isinstance(obj, MessageSuggestion):
                self.suggestions.append(obj)
            elif isinstance(obj, ChatSession):
                self.sessions[obj.id] = obj
            elif isinstance(obj, Message):
                self.messages[obj.id] = obj
            elif isinstance(obj, MessageFeedback):
                self.feedbacks[obj.id] = obj
            elif isinstance(obj, User):
                self.users[obj.id] = obj
        self.added.clear()
