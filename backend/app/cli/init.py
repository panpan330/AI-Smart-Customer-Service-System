"""Idempotent seed initialization (v0.9).

    python -m app.cli.init --admin-user-id <uuid> [--seed-dir seed]

Ensures the built-in seed knowledge base exists and that every seed document
is uploaded/recovered, then runs the real worker once so the documents reach
``READY``. Repeat runs never create a duplicate knowledge base, document, job,
chunk or vector point:

- same ``content_hash`` and ``READY``  -> skipped
- same ``content_hash`` and ``PROCESSING`` -> reused and awaited
- same ``content_hash`` and ``FAILED`` -> re-queued via the existing retry flow

Only the seed documents are processed/awaited; other users' tasks are never
counted as an initialization result, and existing user data is never modified
or deleted. Output is limited to safe counts and ids — never content, storage
paths, keys or database URLs.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import subprocess
import sys
import time
from collections.abc import AsyncIterator, Sequence
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.db.session import dispose_engine, get_session_factory
from app.repositories.document_repository import DocumentRepository
from app.repositories.knowledge_base_repository import KnowledgeBaseRepository
from app.services.document_service import DocumentService
from app.services.knowledge_base_service import KnowledgeBaseService
from app.storage.local_document_storage import LocalDocumentStorage

SEED_KB_NAME = "客服知识库（示例）"
SEED_FILES = ("refund_policy.md", "warranty_policy.md", "shipping_policy.md")
WAIT_TIMEOUT_SECONDS = 300.0
POLL_INTERVAL_SECONDS = 1.0

_DEFAULT_SEED_DIR = Path(__file__).resolve().parents[2] / "seed"


def _seed_path(seed_dir: Path, name: str) -> Path:
    return seed_dir / name


def content_hash_of_file(path: Path) -> str:
    """Deterministic whole-file SHA-256, identical to the storage layer."""
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


async def ensure_seed_knowledge_base(
    session: AsyncSession,
    *,
    created_by: str,
    name: str = SEED_KB_NAME,
) -> str:
    """Return the id of the seed knowledge base, creating it only if absent."""
    kb_repo = KnowledgeBaseRepository(session)
    existing = await kb_repo.get_by_name(name)
    if existing is not None:
        return existing.id
    service = KnowledgeBaseService(session)
    kb = await service.create(
        created_by=created_by,
        name=name,
        description="内置示例知识库（v0.9 seed）",
        routing_keywords=["退换货", "保修", "物流", "发货"],
    )
    return kb.id


async def ensure_seed_documents(
    session: AsyncSession,
    *,
    storage: LocalDocumentStorage,
    settings: Settings,
    admin_user_id: str,
    knowledge_base_id: str,
    seed_dir: Path,
    seed_files: Sequence[str] = SEED_FILES,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> list[str]:
    """Upload (or reuse/re-queue) every seed document; return involved ids.

    The caller owns the transaction; this helper only resolves the document
    states (skip/reuse/requeue/create) and returns the ids to await.
    """
    doc_repo = DocumentRepository(session)
    doc_service = DocumentService(
        session,
        storage,
        session_factory=session_factory,
    )
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    max_attempts = settings.document_job_max_attempts
    involved: list[str] = []
    for name in seed_files:
        path = _seed_path(seed_dir, name)
        content_hash = content_hash_of_file(path)
        existing = await doc_repo.get_by_active_hash(
            knowledge_base_id, content_hash
        )
        if existing is None:
            upload = await doc_service.upload(
                admin_user_id=admin_user_id,
                knowledge_base_id=knowledge_base_id,
                filename=name,
                chunks=_iter_file_chunks(path),
                max_bytes=max_bytes,
                max_attempts=max_attempts,
            )
            involved.append(upload.document.id)
        elif existing.status == "READY":
            continue  # 已初始化，无新任务
        elif existing.status == "PROCESSING":
            involved.append(existing.id)
        elif existing.status == "FAILED":
            retry = await doc_service.retry(existing.id, max_attempts)
            involved.append(retry.document.id)
        else:
            involved.append(existing.id)
    return involved


async def wait_documents_readys(
    factory: async_sessionmaker[AsyncSession],
    document_ids: Sequence[str],
    *,
    deadline_seconds: float = WAIT_TIMEOUT_SECONDS,
    poll: float = POLL_INTERVAL_SECONDS,
) -> dict[str, str]:
    """Poll the exact seed document ids until all are READY."""
    deadline = time.monotonic() + deadline_seconds
    statuses: dict[str, str] = {}
    while True:
        async with factory() as session:
            repo = DocumentRepository(session)
            for doc_id in document_ids:
                doc = await repo.get(doc_id)
                statuses[doc_id] = doc.status if doc is not None else "MISSING"
        if all(status == "READY" for status in statuses.values()):
            return statuses
        if time.monotonic() >= deadline:
            return statuses
        await asyncio.sleep(poll)


async def _iter_file_chunks(
    path: Path,
    size: int = 64 * 1024,
) -> AsyncIterator[bytes]:
    """Yield a file's bytes in fixed-size chunks (streaming read)."""
    with path.open("rb") as f:
        while True:
            chunk = f.read(size)
            if not chunk:
                break
            yield chunk


def _run_worker_once() -> int:
    """Trigger the real worker once to process the enqueued INDEX jobs."""
    proc = subprocess.run(
        [sys.executable, "-m", "app.workers.main", "--once"],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        print(f"worker exited rc={proc.returncode}")
        print((proc.stderr or "").strip()[:200])
        return proc.returncode
    print((proc.stdout or "").strip()[:200])
    return 0


async def _run(
    *,
    settings: Settings,
    admin_user_id: str,
    seed_dir: Path,
    run_worker: bool,
) -> int:
    factory = get_session_factory(settings)
    storage = LocalDocumentStorage(settings.document_storage_root_path)
    async with factory() as session:
        kb_id = await ensure_seed_knowledge_base(session, created_by=admin_user_id)
        doc_ids = await ensure_seed_documents(
            session,
            storage=storage,
            settings=settings,
            admin_user_id=admin_user_id,
            knowledge_base_id=kb_id,
            seed_dir=seed_dir,
            session_factory=factory,
        )
    if run_worker and doc_ids:
        rc = await asyncio.to_thread(_run_worker_once)
        if rc != 0:
            raise SystemExit(f"worker 索引失败 rc={rc}")
    statuses = await wait_documents_readys(factory, doc_ids) if doc_ids else {}
    ready = sum(1 for s in statuses.values() if s == "READY")
    print(f"seed 知识库: {kb_id}")
    for doc_id in doc_ids:
        print(f"  document {doc_id}: {statuses.get(doc_id, 'MISSING')}")
    print(f"seed 文档 READY: {ready}/{len(doc_ids)}")
    if ready != len(doc_ids):
        print("有 seed 文档未达到 READY，请检查日志")
        return 1
    return 0


async def _async_main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli.init",
        description="Idempotent seed knowledge-base/document initialization.",
    )
    parser.add_argument(
        "--admin-user-id", required=True, help="initiating admin user UUID"
    )
    parser.add_argument(
        "--seed-dir", default=str(_DEFAULT_SEED_DIR), help="seed documents directory"
    )
    parser.add_argument(
        "--no-worker",
        action="store_true",
        help="do not run the worker (useful for unit tests)",
    )
    args = parser.parse_args(argv)
    settings = get_settings()
    try:
        return await _run(
            settings=settings,
            admin_user_id=args.admin_user_id,
            seed_dir=Path(args.seed_dir),
            run_worker=not args.no_worker,
        )
    finally:
        await dispose_engine()


def main(argv: Sequence[str] | None = None) -> int:
    return asyncio.run(_async_main(argv or sys.argv[1:]))


if __name__ == "__main__":
    sys.exit(main())
