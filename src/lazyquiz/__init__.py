"""LazyQuiz — offline-first question bank extractor and study assistant."""

__version__ = "1.0.3"

from .diagnostics import Issue  # noqa: E402
from .pipeline import ExtractionResult, extract_document, extract_file  # noqa: E402
from .schema import (  # noqa: E402
    TYPE_LABELS,
    TYPES,
    Bank,
    Option,
    Question,
    question_key,
    validate_bank,
)

__all__ = [
    "TYPE_LABELS",
    "TYPES",
    "Bank",
    "ExtractionResult",
    "Issue",
    "Option",
    "Question",
    "__version__",
    "extract_document",
    "extract_file",
    "question_key",
    "validate_bank",
]
