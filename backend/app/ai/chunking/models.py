"""Chunk data structures (v0.5)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ChunkSpec:
    """A final chunk before stable-ID assignment.

    `segment_no` is an internal ordering key used only for merge
    compatibility; it is never persisted.
    """

    index: int
    content: str
    heading: str | None
    segment_type: str
    heading_path: tuple[str, ...]
    segment_no: int = 0
    # 1-based PDF page range covered by this chunk; None for TXT/Markdown.
    page_start: int | None = None
    page_end: int | None = None
