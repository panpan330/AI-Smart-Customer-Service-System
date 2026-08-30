"""In-memory fake session for v0.4 knowledge base / document / job tests.

Implements just enough AsyncSession semantics (execute dispatch by compiled
SQL shape, add/flush/commit/rollback/get) to drive the v0.4 repositories and
services without a real database. Real locking/concurrency evidence comes from
MySQL integration (section 14.3).
"""

import uuid
from datetime import datetime

from app.db.models.document import Document
from app.db.models.document_chunk import DocumentChunk
from app.db.models.document_job import DocumentJob
from app.db.models.index_version import IndexVersion
from app.db.models.knowledge_base import KnowledgeBase
from app.db.models.user import User, utc_now


class FakeScalars:
    def __init__(self, rows: list) -> None:
        self._rows = rows

    def all(self) -> list:
        return self._rows

    def first(self):
        return self._rows[0] if self._rows else None


class FakeResult:
    def __init__(self, rows: list, rowcount: int = 0) -> None:
        self._rows = rows
        self.rowcount = rowcount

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
        self.knowledge_bases: dict[str, KnowledgeBase] = {}
        self.documents: dict[str, Document] = {}
        self.jobs: dict[str, DocumentJob] = {}
        self.index_versions: dict[str, IndexVersion] = {}
        self.chunks: dict[str, DocumentChunk] = {}
        self.flush_error: BaseException | None = None
        self.committed = 0
        self.rolled_back = 0
        self.added: list = []
        self._last_flush_time: datetime | None = None

    # ---- helpers ----

    def _jobs_of(self, document_id: str) -> list[DocumentJob]:
        return [j for j in self.jobs.values() if j.document_id == document_id]

    # ---- execute dispatch ----

    async def execute(self, statement, params: dict | None = None):
        from sqlalchemy.dialects import mysql

        compiled = statement.compile(dialect=mysql.dialect())
        sql = str(compiled)
        compiled_params = dict(compiled.params)
        if params:
            compiled_params.update(params)
        params = compiled_params
        upper = sql.strip().upper()

        if upper.startswith("INSERT INTO DOCUMENT_JOBS"):
            return self._insert_rebuild_jobs(sql, params)
        if upper.startswith("UPDATE"):
            return self._update(sql, params)

        if "FROM users" in sql:
            for key, value in params.items():
                if key.startswith("email"):
                    return FakeResult(
                        [u for u in self.users.values() if u.email == value]
                    )
                if key.startswith("phone"):
                    return FakeResult(
                        [u for u in self.users.values() if u.phone == value]
                    )
            return FakeResult([])

        if "FROM knowledge_bases" in sql:
            return self._knowledge_bases(sql, params)
        if "FROM documents" in sql:
            return self._documents(sql, params)
        if "FROM document_jobs" in sql:
            return self._document_jobs(sql, params)
        if "FROM index_versions" in sql:
            return self._index_versions(sql, params)
        if "FROM document_chunks" in sql:
            return self._document_chunks(sql, params)
        return FakeResult([])

    # ---- knowledge bases ----

    def _knowledge_bases(self, sql: str, params: dict) -> FakeResult:
        if "count(*) AS count_1" in sql:
            status = params.get("status_1")
            rows = [
                kb
                for kb in self.knowledge_bases.values()
                if status is None or kb.status == status
            ]
            return FakeResult([len(rows)])
        if "ORDER BY knowledge_bases.created_at DESC" in sql:
            status = params.get("status_1")
            rows = [
                kb
                for kb in self.knowledge_bases.values()
                if status is None or kb.status == status
            ]
            rows.sort(key=lambda kb: (kb.created_at, kb.id), reverse=True)
            # mysql dialect: LIMIT %s, %s → param_1=offset, param_2=limit
            offset = params.get("param_1", 0) or 0
            limit = params.get("param_2", 20) or 20
            return FakeResult(rows[offset : offset + limit])
        if "name = " in sql or "name =" in sql:
            name = params.get("name_1")
            return FakeResult(
                [kb for kb in self.knowledge_bases.values() if kb.name == name]
            )
        if "id IN" in sql:
            ids = params.get("id_1")
            if isinstance(ids, list):
                id_set = set(ids)
            else:
                # in_ 可能展开为多个 param
                id_set = set(
                    v for k, v in params.items() if k.startswith("id_")
                )
            return FakeResult(
                [
                    kb
                    for kb in self.knowledge_bases.values()
                    if kb.id in id_set
                ]
            )
        kb = self.knowledge_bases.get(params.get("id_1"))
        return FakeResult([kb] if kb else [])

    # ---- documents ----

    def _documents(self, sql: str, params: dict) -> FakeResult:
        if "EXISTS (SELECT document_chunks.id" in sql:
            # v0.6 对账：READY 但缺少目标版本 Chunk 的文档数
            status = params.get("status_1")
            version_id = params.get("index_version_id_1")
            rows = [
                d
                for d in self.documents.values()
                if d.status == status
                and not any(
                    c.document_id == d.id and c.index_version_id == version_id
                    for c in self.chunks.values()
                )
            ]
            return FakeResult([len(rows)])
        if "EXISTS (SELECT document_jobs.id" in sql:
            # v0.6 对账：target SUCCEEDED 但缺 Chunk 的 PROCESSING 文档数
            version_id = params.get("index_version_id_1")
            rows = [
                d
                for d in self.documents.values()
                if d.status == "PROCESSING"
                and any(
                    j.document_id == d.id
                    and j.target_index_version_id == version_id
                    and j.operation == "INDEX"
                    and j.status == "SUCCEEDED"
                    for j in self.jobs.values()
                )
                and not any(
                    c.document_id == d.id and c.index_version_id == version_id
                    for c in self.chunks.values()
                )
            ]
            return FakeResult([len(rows)])
        if "GROUP BY" in sql and "count(" in sql:
            # counts_for: per knowledge base (total, ready)
            ids = self._in_values(params)
            from types import SimpleNamespace

            rows = []
            for kb_id in sorted(ids):
                docs = [
                    d
                    for d in self.documents.values()
                    if d.knowledge_base_id == kb_id and d.status != "DELETED"
                ]
                ready = sum(1 for d in docs if d.status == "READY")
                if docs:
                    rows.append(
                        SimpleNamespace(
                            knowledge_base_id=kb_id, total=len(docs), ready=ready
                        )
                    )
            return FakeResult(rows)
        if "count(*) AS total" in sql:
            # count_documents: (total, ready) for one knowledge base
            from types import SimpleNamespace

            kb_id = params.get("knowledge_base_id_1")
            docs = [
                d
                for d in self.documents.values()
                if d.knowledge_base_id == kb_id and d.status != "DELETED"
            ]
            ready = sum(1 for d in docs if d.status == "READY")
            return FakeResult([SimpleNamespace(total=len(docs), ready=ready)])
        if "count(*) AS count_1" in sql:
            kb_id = params.get("knowledge_base_id_1")
            status = params.get("status_1")
            docs = [d for d in self.documents.values() if d.knowledge_base_id == kb_id]
            if status is not None:
                docs = [d for d in docs if d.status == status]
            else:
                docs = [d for d in docs if d.status != "DELETED"]
            return FakeResult([len(docs)])
        if "ORDER BY documents.created_at DESC" in sql:
            kb_id = params.get("knowledge_base_id_1")
            status = params.get("status_1")
            docs = [d for d in self.documents.values() if d.knowledge_base_id == kb_id]
            if status is not None:
                docs = [d for d in docs if d.status == status]
            else:
                docs = [d for d in docs if d.status != "DELETED"]
            docs.sort(key=lambda d: (d.created_at, d.id), reverse=True)
            offset = params.get("param_1", 0) or 0
            limit = params.get("param_2", 20) or 20
            return FakeResult(docs[offset : offset + limit])
        if "WHERE documents.active_content_hash" in sql:
            kb_id = params.get("knowledge_base_id_1")
            h = params.get("active_content_hash_1")
            return FakeResult(
                [
                    d
                    for d in self.documents.values()
                    if d.knowledge_base_id == kb_id and d.active_content_hash == h
                ]
            )
        doc = self.documents.get(params.get("id_1"))
        return FakeResult([doc] if doc else [])

    # ---- document jobs ----

    def _insert_rebuild_jobs(self, sql: str, params: dict) -> FakeResult:
        """INSERT..SELECT rebuild jobs for READY docs without target chunks/jobs."""
        version_id = params.get("version_id")
        created = 0
        for doc in self.documents.values():
            if doc.status != "READY":
                continue
            if any(
                c.document_id == doc.id and c.index_version_id == version_id
                for c in self.chunks.values()
            ):
                continue
            if any(
                j.document_id == doc.id and j.target_index_version_id == version_id
                for j in self.jobs.values()
            ):
                continue
            job = DocumentJob(
                id=str(uuid.uuid4()),
                document_id=doc.id,
                target_index_version_id=version_id,
                operation="INDEX",
                status="PENDING",
                idempotency_key=f"rebuild:{version_id}:{doc.id}",
                attempt_count=0,
                max_attempts=params.get("max_attempts", 3),
                available_at=params.get("available_at"),
                created_at=params.get("now"),
                updated_at=params.get("now"),
            )
            self.jobs[job.id] = job
            created += 1
        return FakeResult([created], rowcount=created)

    def _document_jobs(self, sql: str, params: dict) -> FakeResult:
        if "lease_expires_at >" in sql and params.get("status_1") == "RUNNING":
            # has_live_running_index_jobs（须先于通用版本统计分支）
            now = params.get("lease_expires_at_1")
            version_id = params.get("target_index_version_id_1")
            rows = [
                j
                for j in self.jobs.values()
                if j.operation == "INDEX"
                and j.status == "RUNNING"
                and j.target_index_version_id == version_id
                and j.lease_expires_at is not None
                and j.lease_expires_at > now
            ]
            return FakeResult([len(rows)])
        if "count(*) AS count_1" in sql and params.get("target_index_version_id_1"):
            # v0.6 对账/激活门槛：按 target 版本统计未收敛 INDEX 任务
            statuses = self._in_values(params)
            version_id = params.get("target_index_version_id_1")
            operation = params.get("operation_1")
            rows = [
                j
                for j in self.jobs.values()
                if j.target_index_version_id == version_id
                and (operation is None or j.operation == operation)
                and (not statuses or j.status in statuses)
            ]
            return FakeResult([len(rows)])
        if ("count(*) AS count_1" in sql
                and "or document_jobs.target_index_version_id is null" in sql):
            # count_unfinished_legacy_index_jobs：target=旧 ACTIVE 或 NULL
            old_version_id = params.get("old_version_id")
            rows = [
                j
                for j in self.jobs.values()
                if j.operation == "INDEX"
                and j.status in ("PENDING", "RUNNING", "RETRY_WAIT")
                and (
                    j.target_index_version_id == old_version_id
                    or j.target_index_version_id is None
                )
            ]
            return FakeResult([len(rows)])
        if "FOR UPDATE SKIP LOCKED" in sql:
            return self._claim(sql, params)
        if "FOR UPDATE" in sql and "lease_expires_at <" in sql:
            # recover: RUNNING + lease expired
            now = params.get("lease_expires_at_1")
            rows = [
                j
                for j in self.jobs.values()
                if j.status == "RUNNING"
                and j.lease_expires_at is not None
                and j.lease_expires_at < now
            ]
            rows.sort(key=lambda j: j.lease_expires_at)
            return FakeResult(rows)
        if "LIMIT" in sql and params.get("document_id_1"):
            doc_id = params.get("document_id_1")
            descending = "DESC" in sql
            rows = sorted(
                self._jobs_of(doc_id),
                key=lambda j: (j.created_at, j.id),
                reverse=descending,
            )
            if "POSTCOMPILE" in sql:
                # active_delete_job: operation 参数化 + status IN 列表
                op = params.get("operation_1")
                active_statuses = set(self._in_values(params) or [])
                if op == "DELETE":
                    rows = [
                        j
                        for j in rows
                        if j.operation == "DELETE"
                        and (not active_statuses or j.status in active_statuses)
                    ]
            elif "FAILED" in sql:
                # last_failed_job
                op = params.get("operation_1")
                rows = [
                    j
                    for j in rows
                    if j.operation == op and j.status == "FAILED"
                ]
            return FakeResult(rows[:1])
        if "count(*) AS count_1" in sql:
            doc_id = params.get("document_id_1")
            operation = params.get("operation_1")
            rows = [
                j
                for j in self._jobs_of(doc_id)
                if j.operation == operation
            ]
            return FakeResult([len(rows)])
        job = self.jobs.get(params.get("id_1"))
        return FakeResult([job] if job else [])

    def _claim(self, sql: str, params: dict) -> FakeResult:
        now = params.get("available_at_1")
        limit = params.get("param_1", 5)
        operations = self._in_values(params)
        rows = [
            j
            for j in self.jobs.values()
            if j.status == "PENDING"
            and j.available_at <= now
            and (j.attempt_count or 0) < j.max_attempts
            and j.operation in operations
            and (j.operation != "INDEX" or j.target_index_version_id is not None)
        ]
        rows.sort(key=lambda j: (j.available_at, j.created_at, j.id))
        claimed = rows[:limit]
        for job in claimed:
            job.status = "RUNNING"
            job.attempt_count = (job.attempt_count or 0) + 1
            if job.started_at is None:
                job.started_at = now
            job.lease_owner = params.get("lease_owner_1")
            job.lease_expires_at = params.get("lease_expires_at_1")
        return FakeResult(claimed)

    def _update(self, sql: str, params: dict) -> FakeResult:
        changed = 0
        if "UPDATE index_versions" in sql and params.get("status") == "ACTIVE":
            # guarded activation：无其他 ACTIVE 时生效
            version = self.index_versions.get(params.get("id_1"))
            if version is not None and version.status != "ACTIVE":
                version.status = "ACTIVE"
                version.activated_at = params.get("activated_at")
                changed = 1
        elif "UPDATE index_versions" in sql and params.get("status") == "RETIRED":
            version = self.index_versions.get(params.get("id_1"))
            if version is not None and version.status == "ACTIVE":
                version.status = "RETIRED"
                changed = 1
        elif "UPDATE documents" in sql and "active_index_version_id" in sql:
            # 激活切换：READY/PROCESSING 且拥有 target Chunk 的文档原子切换
            version_id = params.get("version_id")
            for doc in self.documents.values():
                if doc.status not in ("READY", "PROCESSING"):
                    continue
                if not any(
                    c.document_id == doc.id and c.index_version_id == version_id
                    for c in self.chunks.values()
                ):
                    continue
                doc.active_index_version_id = version_id
                doc.chunk_count = sum(
                    1
                    for c in self.chunks.values()
                    if c.document_id == doc.id and c.index_version_id == version_id
                )
                doc.status = "READY"
                doc.parser_version = params.get("parser_version")
                doc.indexed_at = params.get("now")
                doc.failure_stage = None
                doc.error_code = None
                doc.error_message = None
                changed += 1
        elif "attempt_count = 0" in sql and "last_error_code" in sql:
            # CLI indexes retry-failed：重置精确 target FAILED INDEX job
            version_id = params.get("version_id")
            for job in self.jobs.values():
                if (
                    job.target_index_version_id != version_id
                    or job.operation != "INDEX"
                    or job.status != "FAILED"
                ):
                    continue
                doc = self.documents.get(job.document_id)
                if doc is None or doc.status in ("DELETING", "DELETE_FAILED", "DELETED"):
                    continue
                job.status = "PENDING"
                job.attempt_count = 0
                job.lease_owner = None
                job.lease_expires_at = None
                job.last_error_code = None
                job.last_error_message = None
                job.finished_at = None
                job.available_at = params.get("now")
                changed += 1
        elif "JOIN documents d" in sql and "target_index_version_id" in sql:
            # 改绑遗留 INDEX 任务（REBIND_LEGACY / BIND_UNBOUND）：先收集再统一改绑
            target = params.get("target_version_id") or params.get("version_id")
            old = params.get("old_version_id")
            pending_rebind = []
            for job in self.jobs.values():
                if job.operation != "INDEX" or job.status not in (
                    "PENDING",
                    "RETRY_WAIT",
                ):
                    continue
                doc = self.documents.get(job.document_id)
                if doc is None or doc.status != "PROCESSING":
                    continue
                if not (
                    job.target_index_version_id is None
                    or (old is not None and job.target_index_version_id == old)
                ):
                    continue
                pending_rebind.append(job)
            pending_ids = {id(j) for j in pending_rebind}
            for job in pending_rebind:
                if any(
                    j.document_id == job.document_id
                    and j.target_index_version_id == target
                    and j.status in ("PENDING", "RUNNING", "RETRY_WAIT")
                    for j in self.jobs.values()
                    if id(j) not in pending_ids
                ):
                    continue
                job.target_index_version_id = target
                changed += 1
        elif params.get("status") == "CANCELLED":
            now = params.get("finished_at") or params.get("now")
            doc_id = params.get("document_id_1")
            for job in self.jobs.values():
                if job.document_id == doc_id and job.status in ("PENDING", "RETRY_WAIT"):
                    job.status = "CANCELLED"
                    job.finished_at = now
                    job.lease_owner = None
                    job.lease_expires_at = None
                    changed += 1
        elif "RETRY_WAIT" in sql and "PENDING" in sql:
            now = params.get("now")
            for job in self.jobs.values():
                if job.status == "RETRY_WAIT" and job.available_at <= now:
                    job.status = "PENDING"
                    job.lease_owner = None
                    job.lease_expires_at = None
                    changed += 1
        elif "lease_expires_at" in sql and "lease_owner" in sql:
            # renew lease
            job = self.jobs.get(params.get("id_1"))
            if (
                job is not None
                and job.status == "RUNNING"
                and job.lease_owner == params.get("lease_owner_1")
            ):
                job.lease_expires_at = params.get("lease_expires_at")
                changed = 1
        return FakeResult([changed], rowcount=changed)

    @staticmethod
    def _in_values(params: dict) -> list:
        for value in params.values():
            if isinstance(value, (list, tuple, set)):
                return list(value)
        return []

    # ---- index versions ----

    def _index_versions(self, sql: str, params: dict) -> FakeResult:
        if "ORDER BY index_versions.created_at ASC" in sql:
            rows = sorted(
                self.index_versions.values(),
                key=lambda v: (v.created_at, v.id),
            )
            return FakeResult(rows)
        if "config_hash = " in sql:
            h = params.get("config_hash_1")
            return FakeResult(
                [v for v in self.index_versions.values() if v.config_hash == h]
            )
        if "status = " in sql:
            status = params.get("status_1")
            return FakeResult(
                [v for v in self.index_versions.values() if v.status == status]
            )
        version = self.index_versions.get(params.get("id_1"))
        return FakeResult([version] if version else [])

    # ---- document chunks ----

    def _document_chunks(self, sql: str, params: dict) -> FakeResult:
        if sql.upper().startswith("DELETE FROM DOCUMENT_CHUNKS"):
            doc_id = params.get("document_id_1")
            removed = [
                cid
                for cid, c in self.chunks.items()
                if c.document_id == doc_id
            ]
            for cid in removed:
                del self.chunks[cid]
            return FakeResult([], rowcount=len(removed))
        if "count(*) AS count_1" in sql and params.get("index_version_id_1"):
            # count_by_version：目标版本 Chunk 总数（激活对账）
            version_id = params.get("index_version_id_1")
            rows = [c for c in self.chunks.values() if c.index_version_id == version_id]
            return FakeResult([len(rows)])
        if "count(*) AS count_1" in sql:
            doc_id = params.get("document_id_1")
            rows = [c for c in self.chunks.values() if c.document_id == doc_id]
            return FakeResult([len(rows)])
        doc_id = params.get("document_id_1")
        rows = [
            c
            for c in self.chunks.values()
            if c.document_id == doc_id
        ]
        rows.sort(key=lambda c: c.chunk_index)
        return FakeResult(rows)

    # ---- lifecycle ----

    async def get(self, model, ident):
        if model is User:
            return self.users.get(ident)
        if model is KnowledgeBase:
            return self.knowledge_bases.get(ident)
        if model is Document:
            return self.documents.get(ident)
        if model is DocumentJob:
            return self.jobs.get(ident)
        if model is IndexVersion:
            return self.index_versions.get(ident)
        if model is DocumentChunk:
            return self.chunks.get(ident)
        return None

    def add(self, obj) -> None:
        self.added.append(obj)

    def add_all(self, objects: list) -> None:
        self.added.extend(objects)

    async def flush(self) -> None:
        if self.flush_error is not None:
            error = self.flush_error
            self.flush_error = None
            raise error
        for obj in self.added:
            if obj.id is None:
                obj.id = str(uuid.uuid4())
            now = utc_now()
            # 保证单调递增的 created_at/updated_at（避免微秒碰撞破坏排序测试）
            if self._last_flush_time is not None and now <= self._last_flush_time:
                from datetime import timedelta

                now = self._last_flush_time + timedelta(microseconds=1)
            self._last_flush_time = now
            if getattr(obj, "created_at", None) is None:
                obj.created_at = now
            if getattr(obj, "updated_at", None) is None:
                obj.updated_at = now
            if isinstance(obj, User):
                self.users[obj.id] = obj
            elif isinstance(obj, KnowledgeBase):
                self.knowledge_bases[obj.id] = obj
            elif isinstance(obj, Document):
                self.documents[obj.id] = obj
            elif isinstance(obj, DocumentJob):
                self.jobs[obj.id] = obj
            elif isinstance(obj, IndexVersion):
                self.index_versions[obj.id] = obj
            elif isinstance(obj, DocumentChunk):
                self.chunks[obj.id] = obj
        self.added.clear()

    async def commit(self) -> None:
        self.committed += 1

    async def rollback(self) -> None:
        self.rolled_back += 1


def make_admin_user(user_id: str = "11111111-1111-1111-1111-111111111111") -> User:
    return User(
        id=user_id,
        email=f"admin-{user_id[:8]}@example.com",
        phone=None,
        password_hash="hash",
        role="ADMIN",
        status="ACTIVE",
        created_at=utc_now(),
        updated_at=utc_now(),
    )
