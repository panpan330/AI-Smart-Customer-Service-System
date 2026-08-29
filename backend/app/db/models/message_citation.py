"""message_citations table ORM model (v0.7 structured answer citations)."""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.user import utc_now


class MessageCitation(Base):
    __tablename__ = "message_citations"
    __table_args__ = (
        UniqueConstraint(
            "assistant_message_id",
            "source_no",
            name="uk_message_citations_message_source",
        ),
        Index("ix_message_citations_chunk", "chunk_id"),
        CheckConstraint(
            "source_no > 0",
            name="ck_message_citations_source_positive",
        ),
    )

    id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True
    )
    assistant_message_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey(
            "messages.id", name="fk_message_citations_message", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    document_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey(
            "documents.id", name="fk_message_citations_document", ondelete="SET NULL"
        ),
        nullable=True,
    )
    chunk_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey(
            "document_chunks.id", name="fk_message_citations_chunk", ondelete="SET NULL"
        ),
        nullable=True,
    )
    source_no: Mapped[int] = mapped_column(
        mysql.SMALLINT(unsigned=True), nullable=False
    )
    citation_key: Mapped[str] = mapped_column(String(20), nullable=False)
    document_name_snapshot: Mapped[str] = mapped_column(String(255), nullable=False)
    snippet_snapshot: Mapped[str] = mapped_column(mysql.TEXT, nullable=False)
    heading_snapshot: Mapped[str | None] = mapped_column(String(500), nullable=True)
    page_start: Mapped[int | None] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=True
    )
    page_end: Mapped[int | None] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now
    )
