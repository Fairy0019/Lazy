"""Support diagnostics export with automatic secret redaction.

The exported JSON contains version / platform information, local data
statistics and a sanitized tail of ``lazyquiz.log``.  API keys and
Authorization headers are redacted before anything is written, so users can
safely attach the file to an issue report.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import platform
import re
import sqlite3
import sys
from pathlib import Path

from .logging_setup import LOG_FILENAME, get_logger

logger = get_logger(__name__)

_MAX_LOG_BYTES = 64 * 1024
_SENSITIVE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r'(?i)((?:online_api_key|local_api_key|api_key)["\']?\s*[:=]\s*["\']?)([^"\'\s,;}]+)'
        ),
        r"\1[REDACTED]",
    ),
    (
        re.compile(r"(?i)(Authorization\s*[:=]\s*Bearer\s+)([^\s,;\"']+)"),
        r"\1[REDACTED]",
    ),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{6,}"), "Bearer [REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{6,}\b"), "[REDACTED]"),
)


class DiagnosticsError(ValueError):
    """Raised when diagnostics cannot be collected or written."""


def redact_sensitive(text: str) -> str:
    """Remove API keys / bearer tokens from log or diagnostic text."""

    result = str(text or "")
    for pattern, replacement in _SENSITIVE_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def _tail_text(path: Path, max_bytes: int = _MAX_LOG_BYTES) -> str:
    try:
        with path.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - max_bytes))
            raw = handle.read()
        return raw.decode("utf-8", errors="replace")
    except OSError as exc:
        logger.debug("读取日志文件失败 %s：%s", path, exc)
        return ""


def _library_stats(data_dir: Path) -> dict:
    banks_dir = data_dir / "banks"
    if not banks_dir.is_dir():
        return {"banks": 0, "questions": 0, "invalid_files": 0}
    try:
        from .library import BankLibrary

        valid, invalid = BankLibrary(banks_dir).scan()
    except Exception as exc:
        logger.warning("诊断：统计题库失败：%s", exc)
        return {"error": f"{type(exc).__name__}: {exc}"}
    return {
        "banks": len(valid),
        "questions": sum(bank.question_count for bank in valid),
        "invalid_files": len(invalid),
    }


def _history_stats(data_dir: Path) -> dict:
    db_path = data_dir / "history.db"
    if not db_path.is_file():
        return {"present": False}
    try:
        conn = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)
    except Exception as exc:
        logger.warning("诊断：打开历史数据库失败：%s", exc)
        return {"present": True, "error": f"{type(exc).__name__}: {exc}"}
    try:
        result: dict = {"present": True, "size_bytes": db_path.stat().st_size}
        try:
            row = conn.execute("SELECT COUNT(*) FROM attempts").fetchone()
            result["attempts"] = int(row[0]) if row else 0
        except sqlite3.Error as exc:
            result["attempts_error"] = str(exc)
        try:
            row = conn.execute("SELECT COUNT(*) FROM reference_cards").fetchone()
            result["reference_cards"] = int(row[0]) if row else 0
        except sqlite3.Error:
            pass
        return result
    finally:
        conn.close()


def _safe_settings_summary(data_dir: Path) -> dict:
    path = data_dir / "settings.json"
    if not path.is_file():
        return {"present": False}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        logger.warning("诊断：读取设置摘要失败：%s", exc)
        return {"present": True, "error": str(exc)}
    if not isinstance(data, dict):
        return {"present": True, "error": "settings root is not an object"}
    keys = (
        "ai_backend",
        "local_base_url",
        "local_model",
        "online_base_url",
        "online_model",
        "theme_mode",
        "language",
        "font_family",
        "font_scale",
        "subjective_cram",
        "practice_count",
        "exam_count",
        "exam_minutes",
    )
    summary = {key: data[key] for key in keys if key in data}
    summary["present"] = True
    summary["has_online_api_key_in_file"] = bool(str(data.get("online_api_key") or "").strip())
    return summary


def collect_diagnostics(
    data_dir: str | Path,
    *,
    app_version: str = "",
    extra: dict | None = None,
) -> dict:
    """Collect a support-friendly diagnostics dictionary (no secrets)."""

    data = Path(data_dir)
    log_path = data / LOG_FILENAME
    log_text = redact_sensitive(_tail_text(log_path))
    info: dict = {
        "format": "lazyquiz-diagnostics",
        "version": 1,
        "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "app_version": str(app_version or ""),
        "frozen": bool(getattr(sys, "frozen", False)),
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "data_dir": str(data),
        "log_file": str(log_path),
        "log_exists": log_path.is_file(),
        "library": _library_stats(data),
        "history": _history_stats(data),
        "settings": _safe_settings_summary(data),
        "recent_log": log_text,
    }
    if extra:
        info["extra"] = extra
    return info


def suggested_diagnostics_name(now: _dt.datetime | None = None) -> str:
    stamp = (now or _dt.datetime.now()).strftime("%Y%m%d-%H%M%S")
    return f"lazyquiz-diagnostics-{stamp}.json"


def export_diagnostics(
    data_dir: str | Path,
    destination: str | Path,
    *,
    app_version: str = "",
    extra: dict | None = None,
) -> Path:
    """Write a sanitized diagnostics JSON file atomically."""

    target = Path(destination)
    try:
        info = collect_diagnostics(data_dir, app_version=app_version, extra=extra)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(target.name + ".tmp")
        temp.write_text(
            json.dumps(info, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temp.replace(target)
    except OSError as exc:
        raise DiagnosticsError(f"无法写入诊断文件：{exc}") from exc
    logger.info("已导出诊断信息：%s", target.name)
    return target


__all__ = [
    "DiagnosticsError",
    "collect_diagnostics",
    "export_diagnostics",
    "redact_sensitive",
    "suggested_diagnostics_name",
]
