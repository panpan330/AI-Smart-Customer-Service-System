"""Worker CLI: one-shot and polling loop modes (v0.5/v0.6).

    python -m app.workers.main --once
    python -m app.workers.main [--poll-interval <seconds>]

The whole process runs inside a single `asyncio.run()`; the polling loop uses
`await asyncio.sleep()` and never creates a new event loop per round. Startup
ensures the current hybrid index version (fresh install, idempotent reuse or
the guarded v0.5 -> v0.6 rebuild) before recovery/claim, and every round
tries the guarded BUILDING -> ACTIVE switch once its reconciliation passes.
Production registers the real hybrid INDEX handler and the upgraded DELETE
handler. Output is limited to safe counts; never prints storage paths, file
names, content, keys or database URLs.
"""

import argparse
import asyncio
import sys

from app.ai.indexing.config import (
    build_index_config,
    config_hash_of,
    qdrant_collection_name,
)
from app.ai.providers.embedding import DashScopeEmbeddingProvider
from app.ai.providers.vector_store import QdrantVectorStore
from app.core.config import Settings, get_settings
from app.db.session import dispose_engine, get_session_factory
from app.services.index_version_service import IndexVersionService
from app.storage.local_document_storage import LocalDocumentStorage
from app.workers.document_worker import DocumentWorker
from app.workers.handlers.base import DocumentJobHandler
from app.workers.handlers.delete_document import DeleteDocumentHandler
from app.workers.handlers.index_document import IndexDocumentHandler


async def _run_worker(settings: Settings, *, once: bool, interval: float) -> None:
    factory = get_session_factory(settings)
    storage = LocalDocumentStorage(settings.document_storage_root_path)

    config = build_index_config(settings)
    config_hash = config_hash_of(config)
    collection = qdrant_collection_name(
        settings.qdrant_collection_prefix, config_hash
    )
    vector_store = QdrantVectorStore(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key.get_secret_value() or None,
        timeout_seconds=settings.qdrant_operation_timeout_seconds,
        collection_name=collection,
        dimensions=settings.embedding_dimensions,
        upsert_batch_size=settings.qdrant_upsert_batch_size,
    )
    embedding = DashScopeEmbeddingProvider(
        api_key=settings.embedding_api_key.get_secret_value(),
        endpoint_url=settings.embedding_endpoint_url,
        model=settings.embedding_model,
        dimensions=settings.embedding_dimensions,
        batch_size=settings.embedding_batch_size,
        timeout_seconds=settings.embedding_timeout_seconds,
        query_instruct=settings.embedding_query_instruct,
    )
    try:
        # 启动先确保索引版本（首次创建、幂等复用或 v0.5->v0.6 受控重建）
        async with factory() as session:
            await IndexVersionService(session, settings, vector_store).ensure_current_index()

        handlers: list[DocumentJobHandler] = [
            IndexDocumentHandler(
                storage=storage,
                settings=settings,
                embedding_provider=embedding,
                vector_store=vector_store,
                config_hash=config_hash,
            ),
            DeleteDocumentHandler(storage, vector_store=vector_store),
        ]
        worker = DocumentWorker(factory, settings, storage, handlers)
        if once:
            count = await worker.run_once()
            print(f"worker: processed {count} jobs")
            # 一轮结束后仍尝试对账激活（零文档或全部就绪时立即切换）
            async with factory() as session:
                service = IndexVersionService(session, settings, vector_store)
                if await service.try_activate_building():
                    print("worker: hybrid index version activated")
            return
        while True:
            count = await worker.run_once()
            if count:
                print(f"worker: processed {count} jobs")
            # 每轮在安全位置尝试对账激活（零文档或全部就绪时立即切换）
            async with factory() as session:
                service = IndexVersionService(session, settings, vector_store)
                if await service.try_activate_building():
                    print("worker: hybrid index version activated")
            await asyncio.sleep(interval)
    finally:
        await embedding.aclose()
        await vector_store.close()
        await dispose_engine()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.workers.main",
        description="Document job worker (v0.6: hybrid INDEX + DELETE handlers).",
    )
    parser.add_argument("--once", action="store_true", help="run one round and exit")
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=None,
        help="override DOCUMENT_JOB_POLL_INTERVAL_SECONDS",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = get_settings()
    interval = args.poll_interval or settings.document_job_poll_interval_seconds
    try:
        asyncio.run(_run_worker(settings, once=args.once, interval=interval))
    except KeyboardInterrupt:
        print("worker: stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
