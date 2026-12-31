"""Application logging setup.

All modules use the standard :mod:`logging` module under the ``lazyquiz``
hierarchy.  :func:`setup_logging` attaches a rotating file handler at
``<data_dir>/lazyquiz.log`` (1 MB x 4 files) so failures that are intentionally
tolerated in key paths (storage, parsing, AI) are recorded with context instead
of disappearing silently.
"""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOGGER_NAME = "lazyquiz"
LOG_FILENAME = "lazyquiz.log"
_MAX_BYTES = 1_000_000
_BACKUP_COUNT = 3


def _resolve_log_level(level: object) -> int:
    if isinstance(level, int):
        return level
    text = str(level or os.environ.get("LAZYQUIZ_LOG_LEVEL") or "INFO").strip().upper()
    return getattr(logging, text, logging.INFO)


def get_logger(name: str | None = None) -> logging.Logger:
    """Return a logger inside the ``lazyquiz`` namespace."""

    if not name:
        return logging.getLogger(LOGGER_NAME)
    if name == LOGGER_NAME or name.startswith(LOGGER_NAME + "."):
        return logging.getLogger(name)
    return logging.getLogger(f"{LOGGER_NAME}.{name}")


def setup_logging(data_dir: str | Path | None = None, *, level: object = None) -> Path:
    """Attach/refresh the rotating file handler and return the log path.

    Safe to call multiple times (e.g. when rebuilding the UI or in tests with a
    different data directory); the previous LazyQuiz file handler is replaced.
    """

    if data_dir is None:
        from .storage import resolve_data_dir

        base = resolve_data_dir()
    else:
        base = Path(data_dir)
    path = base / LOG_FILENAME
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(_resolve_log_level(level))
    for handler in list(logger.handlers):
        if getattr(handler, "_lazyquiz_file_handler", False):
            logger.removeHandler(handler)
            try:
                handler.close()
            except Exception:
                pass
    handler: logging.Handler
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            path,
            maxBytes=_MAX_BYTES,
            backupCount=_BACKUP_COUNT,
            encoding="utf-8",
        )
    except OSError:
        handler = logging.NullHandler()
    handler._lazyquiz_file_handler = True
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    logger.addHandler(handler)
    return path


def log_file_path(data_dir: str | Path | None = None) -> Path:
    if data_dir is None:
        from .storage import resolve_data_dir

        base = resolve_data_dir()
    else:
        base = Path(data_dir)
    return base / LOG_FILENAME


__all__ = ["LOG_FILENAME", "LOGGER_NAME", "get_logger", "log_file_path", "setup_logging"]
