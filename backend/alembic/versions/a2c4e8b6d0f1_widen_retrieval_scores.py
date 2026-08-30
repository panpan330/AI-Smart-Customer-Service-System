"""widen retrieval_results score precision

Revision ID: a2c4e8b6d0f1
Revises: 6f35b071cfd2d5aff0baf29f
Create Date: 2026-08-30 09:10:00.000000

Switch ``dense_score``/``bm25_score``/``rrf_score`` from ``DECIMAL(12,8)`` to
``DOUBLE`` so native float scores are stored without the precision truncation
that ``STRICT_TRANS_TABLES`` reported as "Data truncated" on every retrieval
write. ``DOUBLE`` stores IEEE-754 float values losslessly and matches the
``Mapped[float]`` ORM semantics.
"""
from collections.abc import Sequence

from alembic import op
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = "a2c4e8b6d0f1"
down_revision: str | Sequence[str] | None = "6f35b071cfd2d5aff0baf29f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCORE_COLUMNS = ("dense_score", "bm25_score", "rrf_score")


def upgrade() -> None:
    """Switch the three score columns to DOUBLE."""
    for column in _SCORE_COLUMNS:
        op.alter_column(
            "retrieval_results",
            column,
            existing_type=mysql.DECIMAL(12, 8),
            type_=mysql.DOUBLE,
            existing_nullable=True,
        )


def downgrade() -> None:
    """Restore the previous DECIMAL(12,8) precision."""
    for column in _SCORE_COLUMNS:
        op.alter_column(
            "retrieval_results",
            column,
            existing_type=mysql.DOUBLE,
            type_=mysql.DECIMAL(12, 8),
            existing_nullable=True,
        )
