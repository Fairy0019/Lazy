"""Shared diagnostics model.

Everything user-facing that can go wrong during extraction or validation is
represented as an :class:`Issue` instead of an exception, so the CLI / GUI can
show every problem at once and let the user fix the draft.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal

Severity = Literal["info", "warning", "error"]


@dataclass(slots=True)
class Issue:
    """A single problem found while extracting or validating a bank."""

    code: str
    message: str
    severity: Severity = "warning"
    question_no: int | None = None
    page: int | None = None

    def to_dict(self) -> dict:
        data = asdict(self)
        return {key: value for key, value in data.items() if value is not None}


def is_blocking(issues: list[Issue]) -> bool:
    """True when at least one issue prevents the bank from being used as-is."""

    return any(issue.severity in ("warning", "error") for issue in issues)
