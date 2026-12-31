"""High-level extraction pipeline: file -> Document IR -> Bank + diagnostics."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .diagnostics import Issue
from .documents import Document, load_document
from .logging_setup import get_logger
from .parser import parse_document
from .schema import Bank, Question

logger = get_logger(__name__)


@dataclass
class ExtractionResult:
    bank: Bank
    issues: list[Issue] = field(default_factory=list)
    stats: dict[str, int] = field(default_factory=dict)
    source_path: str = ""
    format: str = ""

    def bank_dict(self) -> dict:
        return self.bank.to_dict()

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.bank_dict(), ensure_ascii=False, indent=indent)

    def has_problems(self) -> bool:
        return any(issue.severity in ("warning", "error") for issue in self.issues)

    @property
    def questions(self) -> list[Question]:
        return self.bank.questions


def extract_document(document: Document, *, bank_name: str | None = None) -> ExtractionResult:
    """Extract a question bank from an already-loaded :class:`Document`."""

    parsed = parse_document(document)

    issues: list[Issue] = [
        Issue(code="reader_warning", message=warning, severity="warning")
        for warning in document.warnings
    ]
    issues.extend(parsed.issues)

    source_name = Path(document.source_path).name if document.source_path else ""
    name = bank_name or (Path(source_name).stem if source_name else "未命名题库")
    bank = Bank(
        name=name,
        questions=parsed.questions,
        source_file=source_name,
    )
    stats = dict(parsed.stats)
    stats["warnings"] = sum(1 for issue in issues if issue.severity == "warning")
    stats["errors"] = sum(1 for issue in issues if issue.severity == "error")
    for page_count_key in ("pages",):
        if page_count_key in document.metadata:
            stats[page_count_key] = int(document.metadata[page_count_key])  # type: ignore[arg-type]

    return ExtractionResult(
        bank=bank,
        issues=issues,
        stats=stats,
        source_path=document.source_path,
        format=document.format,
    )


def extract_file(
    path: str | Path,
    *,
    bank_name: str | None = None,
    ocr: bool | str = "auto",
) -> ExtractionResult:
    """Load a ``.docx`` / ``.doc`` / ``.pdf`` file and extract its questions."""

    try:
        document = load_document(path, ocr=ocr)
    except Exception:
        logger.exception("读取文档失败：%s", path)
        raise
    try:
        result = extract_document(document, bank_name=bank_name)
    except Exception:
        logger.exception("解析文档失败：%s", path)
        raise
    logger.info(
        "解析文档完成：%s -> %d 题（客观 %d / 对照卡片 %d），提示 %d 条",
        Path(path).name,
        len(result.questions),
        result.stats.get("objective_total", 0),
        result.stats.get("reference_total", 0),
        len(result.issues),
    )
    return result
