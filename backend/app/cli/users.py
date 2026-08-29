"""Local, trusted-terminal role management commands.

Usage (from backend/):
    python -m app.cli.users set-role --user-id <uuid> --role admin
    python -m app.cli.users set-role --user-id <uuid> --role user

Only accepts a strict UUID and admin/user; the target user must already
exist. Output is limited to UUID, old/new role and result - never email,
phone, token, hash or connection details.
"""

import argparse
import asyncio
import sys
import uuid as uuid_mod

from sqlalchemy import text

from app.core.config import get_settings
from app.db.models.user import utc_now
from app.db.session import dispose_engine, get_engine

_ROLE_MAP = {"admin": "ADMIN", "user": "USER"}


def _valid_uuid(value: str) -> bool:
    try:
        uuid_mod.UUID(value)
        return True
    except (ValueError, TypeError):
        return False


async def _set_role(user_id: str, role: str) -> int:
    settings = get_settings()
    engine = get_engine(settings)
    try:
        async with engine.begin() as conn:
            row = (
                await conn.execute(
                    text("SELECT role FROM users WHERE id = :uid"),
                    {"uid": user_id},
                )
            ).first()
            if row is None:
                print(f"user {user_id}: NOT_FOUND")
                return 1
            old_role = row[0]
            new_role = _ROLE_MAP[role]
            if old_role != new_role:
                # 固定参数化 UPDATE，无用户输入拼接、无批量提权
                await conn.execute(
                    text(
                        "UPDATE users SET role = :role, updated_at = :at "
                        "WHERE id = :uid"
                    ),
                    {"role": new_role, "at": utc_now(), "uid": user_id},
                )
            print(
                f"user {user_id}: role {old_role.lower()} -> {new_role.lower()} (OK)"
            )
            return 0
    finally:
        await dispose_engine()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli.users",
        description="Manage local user roles by exact UUID (admin/user).",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    set_role = sub.add_parser("set-role", help="Set an existing user's role")
    set_role.add_argument("--user-id", required=True, help="exact user UUID")
    set_role.add_argument(
        "--role", required=True, choices=("admin", "user"), help="target role"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "set-role":
        if not _valid_uuid(args.user_id):
            print(f"user {args.user_id}: INVALID_UUID")
            return 2
        return asyncio.run(_set_role(args.user_id, args.role))
    return 2


if __name__ == "__main__":
    sys.exit(main())
