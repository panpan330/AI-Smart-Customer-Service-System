"""Local index operations (v0.6): read-only status and precise retry.

Usage (from backend/):
    python -m app.cli.indexes status
    python -m app.cli.indexes retry-failed --version-id <uuid>

`status` only prints version ids, names, statuses, sparse algorithm and safe
MySQL chunk counts — never collection addresses, document names or content.
`retry-failed` accepts exactly one BUILDING hybrid version and resets only
its FAILED INDEX jobs whose documents are not deleting/deleted; any other
target or state is rejected without writing.
"""

import argparse
import asyncio
import sys
import uuid as uuid_mod

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models.document_chunk import DocumentChunk
from app.db.models.index_version import IndexVersion
from app.db.models.user import utc_now
from app.db.session import dispose_engine, get_session_factory

_RETRY_FAILED_SQL = """
UPDATE document_jobs j
JOIN documents d ON d.id = j.document_id
SET j.status = 'PENDING',
    j.attempt_count = 0,
    j.lease_owner = NULL,
    j.lease_expires_at = NULL,
    j.last_error_code = NULL,
    j.last_error_message = NULL,
    j.finished_at = NULL,
    j.available_at = :now,
    j.updated_at = :now
WHERE j.target_index_version_id = :version_id
  AND j.operation = 'INDEX'
  AND j.status = 'FAILED'
  AND d.status NOT IN ('DELETING', 'DELETE_FAILED', 'DELETED')
"""


def _valid_uuid(value: str) -> bool:
    try:
        uuid_mod.UUID(value)
        return True
    except (ValueError, TypeError):
        return False


async def _status() -> int:
    settings = get_settings()
    factory = get_session_factory(settings)
    try:
        async with factory() as session:
            stmt = select(IndexVersion).order_by(
                IndexVersion.created_at.asc(), IndexVersion.id.asc()
            )
            result = await session.execute(stmt)
            versions = list(result.scalars().all())
            if not versions:
                print("indexes: none")
                return 0
            for version in versions:
                chunk_count = await _chunk_count(session, version.id)
                print(
                    f"index {version.id}: name={version.version_name} "
                    f"status={version.status} sparse={version.sparse_algorithm} "
                    f"chunks={chunk_count}"
                )
            return 0
    finally:
        await dispose_engine()


async def _chunk_count(session: AsyncSession, version_id: str) -> int:
    from sqlalchemy import func

    result = await session.execute(
        select(func.count())
        .select_from(DocumentChunk)
        .where(DocumentChunk.index_version_id == version_id)
    )
    return int(result.scalar_one())


async def _retry_failed(version_id: str) -> int:
    settings = get_settings()
    factory = get_session_factory(settings)
    try:
        async with factory() as session:
            version = await session.get(IndexVersion, version_id)
            if version is None:
                print(f"index {version_id}: NOT_FOUND")
                return 1
            if version.status != "BUILDING" or version.sparse_algorithm != "QDRANT_BM25":
                print(f"index {version_id}: NOT_RESETTABLE")
                return 1
            result = await session.execute(
                text(_RETRY_FAILED_SQL),
                {"version_id": version_id, "now": utc_now()},
            )
            await session.commit()
            count = int(getattr(result, "rowcount", 0) or 0)
            print(f"index {version_id}: retried {count} FAILED INDEX job(s)")
            return 0
    finally:
        await dispose_engine()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli.indexes",
        description="Local index version operations (status / retry-failed).",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="read-only version status and safe counts")
    retry = sub.add_parser(
        "retry-failed", help="reset FAILED INDEX jobs of one BUILDING hybrid version"
    )
    retry.add_argument("--version-id", required=True, help="exact version UUID")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "status":
        return asyncio.run(_status())
    if args.command == "retry-failed":
        if not _valid_uuid(args.version_id):
            print(f"index {args.version_id}: INVALID_UUID")
            return 2
        return asyncio.run(_retry_failed(args.version_id))
    return 2


if __name__ == "__main__":
    sys.exit(main())
