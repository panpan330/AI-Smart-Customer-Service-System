"""Worker CLI: one-shot and polling loop modes.

    python -m app.workers.main --once
    python -m app.workers.main [--poll-interval <seconds>]

Production registers only the DELETE handler, so unbound INDEX jobs (v0.4
uploads) are never claimed. Never prints storage paths, file names, content or
database URLs.
"""

import argparse
import asyncio
import sys
import time

from app.core.config import Settings, get_settings
from app.db.session import dispose_engine, get_session_factory
from app.storage.local_document_storage import LocalDocumentStorage
from app.workers.document_worker import DocumentWorker
from app.workers.handlers.delete_file import DeleteFileHandler


async def _run_once(settings: Settings) -> int:
    factory = get_session_factory(settings)
    storage = LocalDocumentStorage(settings.document_storage_root_path)
    worker = DocumentWorker(
        factory,
        settings,
        storage,
        [DeleteFileHandler(storage)],
    )
    return await worker.run_once()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.workers.main",
        description="Document job worker (v0.4: DELETE handler only).",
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
    if args.once:
        count = asyncio.run(_run_once(settings))
        print(f"worker: processed {count} jobs")
        asyncio.run(dispose_engine())
        return 0
    try:
        while True:
            count = asyncio.run(_run_once(settings))
            if count:
                print(f"worker: processed {count} jobs")
            time.sleep(interval)
    except KeyboardInterrupt:
        print("worker: stopped")
    finally:
        asyncio.run(dispose_engine())
    return 0


if __name__ == "__main__":
    sys.exit(main())
