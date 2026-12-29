"""Format-independent intermediate representation of an uploaded document."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class TextBlock:
    """A paragraph or visual text block in reading order."""

    text: str
    style: str = ""
    page: int | None = None
    source: str = ""


@dataclass(slots=True)
class TableBlock:
    """A table with rows of raw cell texts."""

    rows: list[list[str]] = field(default_factory=list)
    page: int | None = None
    style: str = ""
    source: str = ""


Block = TextBlock | TableBlock


@dataclass(slots=True)
class Document:
    blocks: list[Block] = field(default_factory=list)
    source_path: str = ""
    format: str = ""
    warnings: list[str] = field(default_factory=list)
    metadata: dict[str, object] = field(default_factory=dict)
