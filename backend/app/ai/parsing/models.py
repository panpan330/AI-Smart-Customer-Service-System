"""Parsed document data structures shared by TXT/Markdown parsers."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Segment:
    """One structural unit of a parsed document.

    `heading_path` is the current Markdown ATX heading hierarchy joined later
    with " > "; TXT documents always have an empty path.
    """

    segment_type: str  # heading | paragraph | list | quote | code | table | faq
    text: str
    heading_path: tuple[str, ...] = ()
    # 1-based PDF page range this segment came from; None for TXT/Markdown.
    page_start: int | None = None
    page_end: int | None = None


@dataclass(frozen=True)
class ParsedDocument:
    source_type: Literal["txt", "markdown", "pdf"]  # txt | markdown | pdf
    parser_version: str
    segments: tuple[Segment, ...]

    @property
    def text(self) -> str:
        return "\n\n".join(segment.text for segment in self.segments)
