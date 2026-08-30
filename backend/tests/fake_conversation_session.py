"""Shared in-memory fake session for v0.3 conversation/feedback tests.

Implements just enough SQLAlchemy AsyncSession semantics (execute dispatch by
compiled SQL shape, add/flush/commit/rollback/get/delete) to drive the
Conversation/Feedback repositories and services without a real database.
Concurrency/locking evidence comes from real MySQL integration (section 11).
"""

import uuid
from types import SimpleNamespace

from app.db.models.chat_session import ChatSession
from app.db.models.message import Message
from app.db.models.message_feedback import MessageFeedback
from app.db.models.user import User, utc_now


class FakeScalars:
    def __init__(self, rows: list) -> None:
        self._rows = rows

    def all(self) -> list:
        return self._rows

    def first(self):
        return self._rows[0] if self._rows else None


class FakeResult:
    def __init__(self, rows: list) -> None:
        self._rows = rows

    def scalar_one_or_none(self):
        return self._rows[0] if self._rows else None

    def scalar_one(self):
        return self._rows[0]

    def scalar(self):
        return self._rows[0] if self._rows else None

    def first(self):
        return self._rows[0] if self._rows else None

    def scalars(self) -> FakeScalars:
        return FakeScalars(self._rows)

    def all(self) -> list:
        return self._rows

    def __iter__(self):
        return iter(self._rows)


class FakeSession:
    def __init__(self) -> None:
        self.users: dict[str, User] = {}
        self.sessions: dict[str, ChatSession] = {}
        self.messages: dict[str, Message] = {}
        self.feedbacks: dict[str, MessageFeedback] = {}
        self.flush_error: BaseException | None = None
        self.committed = 0
        self.rolled_back = 0
        self.added: list = []

    # ---- user lookups (auth paths) ----

    def _by_email(self, email: str) -> User | None:
        return next((u for u in self.users.values() if u.email == email), None)

    def _by_phone(self, phone: str) -> User | None:
        return next((u for u in self.users.values() if u.phone == phone), None)

    # ---- session helpers ----

    def _sessions_of(self, user_id: str) -> list[ChatSession]:
        return [s for s in self.sessions.values() if s.user_id == user_id]

    def _messages_of(self, session_ids: list[str]) -> list[Message]:
        return [m for m in self.messages.values() if m.session_id in session_ids]

    # ---- execute dispatch ----

    async def execute(self, statement):
        compiled = statement.compile()
        sql = str(compiled)
        params = dict(compiled.params)

        if "FOR UPDATE" in sql:
            return self._lock(sql, params)
        if "max_seq" in sql and "GROUP BY" in sql:
            return self._last_messages(params)
        if "FROM messages" in sql and "GROUP BY" in sql:
            return self._message_counts(params)
        if "max(messages.sequence_no)" in sql:
            return self._max_sequence(params)
        if "FROM messages" in sql and "count(*) AS count_1" in sql:
            return self._count_messages(params)
        if "ORDER BY messages.sequence_no DESC" in sql:
            return self._recent_completed_turns(params)
        if "ORDER BY messages.sequence_no" in sql:
            return self._list_messages_after(params)
        if "FROM message_feedback" in sql:
            return self._feedback_for_messages(params)
        if "FROM chat_sessions" in sql and "count(*) AS count_1" in sql:
            return self._count_sessions(params)
        if "ORDER BY chat_sessions.last_message_at" in sql:
            return self._list_sessions_page(params)
        if "FROM chat_sessions" in sql:
            return self._get_session(params)

        if any("email" in key for key in params):
            value = next(v for k, v in params.items() if "email" in k)
            return FakeResult([self._by_email(value)] if self._by_email(value) else [])
        if any("phone" in key for key in params):
            value = next(v for k, v in params.items() if "phone" in k)
            return FakeResult([self._by_phone(value)] if self._by_phone(value) else [])
        return FakeResult([])

    def _lock(self, sql: str, params: dict) -> FakeResult:
        if "FROM messages" in sql:
            message = self.messages.get(params.get("id_1"))
            if message is None:
                return FakeResult([])
            session = self.sessions.get(message.session_id)
            if session is None or session.user_id != params.get("user_id_1"):
                return FakeResult([])
            return FakeResult([message])
        session = self.sessions.get(params.get("id_1"))
        if session is None or session.user_id != params.get("user_id_1"):
            return FakeResult([])
        return FakeResult([session])

    def _count_sessions(self, params: dict) -> FakeResult:
        user_id = params.get("user_id_1")
        status = params.get("status_1")
        rows = [
            s
            for s in self._sessions_of(user_id)
            if status is None or s.status == status
        ]
        return FakeResult([len(rows)])

    def _list_sessions_page(self, params: dict) -> FakeResult:
        user_id = params.get("user_id_1")
        status = params.get("status_1")
        limit = params.get("param_1", 20)
        offset = params.get("param_2", 0)
        rows = [
            s
            for s in self._sessions_of(user_id)
            if status is None or s.status == status
        ]
        rows.sort(
            key=lambda s: (
                s.last_message_at is not None,
                s.last_message_at or utc_now(),
                s.id,
            ),
            reverse=True,
        )
        return FakeResult(rows[offset : offset + limit])

    def _get_session(self, params: dict) -> FakeResult:
        session = self.sessions.get(params.get("id_1"))
        if session is None or session.user_id != params.get("user_id_1"):
            return FakeResult([])
        return FakeResult([session])

    def _message_counts(self, params: dict) -> FakeResult:
        ids = self._in_values(params)
        rows = []
        for sid in sorted(ids):
            count = len([m for m in self.messages.values() if m.session_id == sid])
            if count:
                rows.append(SimpleNamespace(session_id=sid, cnt=count))
        return FakeResult(rows)

    def _last_messages(self, params: dict) -> FakeResult:
        ids = self._in_values(params)
        rows = []
        for sid in ids:
            msgs = sorted(
                (m for m in self.messages.values() if m.session_id == sid),
                key=lambda m: m.sequence_no,
            )
            if msgs:
                last = msgs[-1]
                rows.append(
                    SimpleNamespace(
                        session_id=sid, content=last.content, created_at=last.created_at
                    )
                )
        return FakeResult(rows)

    def _count_messages(self, params: dict) -> FakeResult:
        session_id = params.get("session_id_1")
        count = len(
            [m for m in self.messages.values() if m.session_id == session_id]
        )
        return FakeResult([count])

    def _max_sequence(self, params: dict) -> FakeResult:
        session_id = params.get("session_id_1")
        seqs = [
            m.sequence_no for m in self.messages.values() if m.session_id == session_id
        ]
        return FakeResult([max(seqs)] if seqs else [])

    def _list_messages_after(self, params: dict) -> FakeResult:
        session_id = params.get("session_id_1")
        after = params.get("sequence_no_1", 0)
        limit = params.get("param_1", 100)
        rows = sorted(
            (
                m
                for m in self.messages.values()
                if m.session_id == session_id and m.sequence_no > after
            ),
            key=lambda m: m.sequence_no,
        )
        return FakeResult(rows[:limit])

    def _recent_completed_turns(self, params: dict) -> FakeResult:
        session_id = params.get("session_id_1")
        before = params.get("sequence_no_1", 0)
        limit = params.get("param_1", 100)
        # 真实 SQL 为 ORDER BY sequence_no DESC LIMIT N：取最近 N 条，降序返回
        rows = sorted(
            (
                m
                for m in self.messages.values()
                if m.session_id == session_id
                and m.sequence_no < before
                and m.status == "COMPLETED"
            ),
            key=lambda m: m.sequence_no,
            reverse=True,
        )
        return FakeResult(rows[:limit])

    def _feedback_for_messages(self, params: dict) -> FakeResult:
        user_id = params.get("user_id_1")
        ids = self._in_values(params)
        if not ids:
            # 标量查询（get_feedback）：按 assistant_message_id 精确匹配
            mid = params.get("assistant_message_id_1")
            ids = [mid] if mid else []
        rows = [
            fb
            for fb in self.feedbacks.values()
            if fb.user_id == user_id and fb.assistant_message_id in ids
        ]
        return FakeResult(rows)

    @staticmethod
    def _in_values(params: dict) -> list:
        """Extract the IN-list value (compiled as individual keys or a tuple)."""
        for _, value in params.items():
            if isinstance(value, (list, tuple, set)):
                return list(value)
        return []

    # ---- session lifecycle ----

    async def get(self, model, ident):
        if model is User:
            return self.users.get(ident)
        if model is ChatSession:
            return self.sessions.get(ident)
        if model is Message:
            return self.messages.get(ident)
        if model is MessageFeedback:
            return self.feedbacks.get(ident)
        return None

    def add(self, obj) -> None:
        self.added.append(obj)

    async def delete(self, obj) -> None:
        if isinstance(obj, MessageFeedback):
            self.feedbacks.pop(obj.id, None)
        elif isinstance(obj, Message):
            self.messages.pop(obj.id, None)
        elif isinstance(obj, ChatSession):
            self.sessions.pop(obj.id, None)
        elif isinstance(obj, User):
            self.users.pop(obj.id, None)

    async def flush(self) -> None:
        if self.flush_error is not None:
            # 一次性错误：模拟某次 flush 的唯一约束竞争，重试时不再抛
            error = self.flush_error
            self.flush_error = None
            raise error
        for obj in self.added:
            if obj.id is None:
                obj.id = str(uuid.uuid4())
            now = utc_now()
            if getattr(obj, "created_at", None) is None:
                obj.created_at = now
            if getattr(obj, "updated_at", None) is None:
                obj.updated_at = now
            if isinstance(obj, ChatSession):
                self.sessions[obj.id] = obj
            elif isinstance(obj, Message):
                self.messages[obj.id] = obj
            elif isinstance(obj, MessageFeedback):
                self.feedbacks[obj.id] = obj
            elif isinstance(obj, User):
                self.users[obj.id] = obj
        self.added.clear()

    async def commit(self) -> None:
        self.committed += 1

    async def rollback(self) -> None:
        self.rolled_back += 1


def make_user(user_id: str = "11111111-1111-1111-1111-111111111111") -> User:
    return User(
        id=user_id,
        email=f"user-{user_id[:8]}@example.com",
        phone=None,
        password_hash="hash",
        role="USER",
        status="ACTIVE",
        created_at=utc_now(),
        updated_at=utc_now(),
    )
