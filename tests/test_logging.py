"""Logging and key-path error visibility tests."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import pytest

from lazyquiz.logging_setup import get_logger, log_file_path, setup_logging
from lazyquiz.settings import AppSettings


def _flush_lazyquiz_handlers() -> None:
    for handler in logging.getLogger("lazyquiz").handlers:
        try:
            handler.flush()
        except Exception:
            pass


def test_setup_logging_writes_to_data_dir(tmp_path: Path):
    path = setup_logging(tmp_path, level="DEBUG")
    assert path == tmp_path / "lazyquiz.log"
    logger = get_logger("tests.logging")
    logger.warning("测试日志 %s", 123)
    _flush_lazyquiz_handlers()
    text = path.read_text(encoding="utf-8")
    assert "测试日志 123" in text
    assert "WARNING" in text
    assert log_file_path(tmp_path) == path


def test_setup_logging_replaces_previous_file_handler(tmp_path: Path):
    first = tmp_path / "a"
    second = tmp_path / "b"
    setup_logging(first)
    get_logger("tests.logging").warning("first-dir-message")
    _flush_lazyquiz_handlers()
    setup_logging(second)
    file_handlers = [
        handler
        for handler in logging.getLogger("lazyquiz").handlers
        if getattr(handler, "_lazyquiz_file_handler", False)
    ]
    assert len(file_handlers) == 1
    get_logger("tests.logging").warning("second-dir-message")
    _flush_lazyquiz_handlers()
    assert "first-dir-message" in (first / "lazyquiz.log").read_text(encoding="utf-8")
    assert "second-dir-message" not in (first / "lazyquiz.log").read_text(encoding="utf-8")
    assert "second-dir-message" in (second / "lazyquiz.log").read_text(encoding="utf-8")


def test_corrupt_settings_logs_warning_and_falls_back(tmp_path: Path, caplog):
    broken = tmp_path / "settings.json"
    broken.write_text("{not valid json", encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="lazyquiz"):
        settings = AppSettings.load(broken)
    assert settings == AppSettings()
    assert any("读取设置文件失败" in record.message for record in caplog.records)


def test_invalid_bank_file_logs_warning(tmp_path: Path, caplog):
    from lazyquiz.library import BankImportError, load_bank_file

    bad = tmp_path / "bad.json"
    bad.write_text("{broken", encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="lazyquiz"):
        with pytest.raises(BankImportError):
            load_bank_file(bad)
    assert any("题库 JSON 解析失败" in record.message for record in caplog.records)


def test_ai_invalid_json_logs_warning(monkeypatch, caplog):
    from lazyquiz import ai

    class _Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def read(self):
            return b"not-json"

    monkeypatch.setattr(ai.urllib.request, "urlopen", lambda *_args, **_kwargs: _Response())
    with caplog.at_level(logging.WARNING, logger="lazyquiz"):
        with pytest.raises(ai.AIError):
            ai._post_json("http://127.0.0.1:1/v1/chat/completions", {}, "", 1.0)
    assert any("AI 服务返回非 JSON 内容" in record.message for record in caplog.records)


def test_key_core_paths_have_no_bare_silent_exception_handlers():
    """Storage / parsing / AI modules must not swallow exceptions silently."""

    root = Path(__file__).resolve().parents[1] / "src" / "lazyquiz"
    key_files = [
        root / "settings.py",
        root / "library.py",
        root / "history.py",
        root / "cards.py",
        root / "ai.py",
        root / "llama_runtime.py",
        root / "pipeline.py",
        root / "reference.py",
        root / "documents" / "loader.py",
        root / "documents" / "doc_convert.py",
        root / "documents" / "docx_reader.py",
        root / "documents" / "pdf_reader.py",
        root / "documents" / "ocr.py",
    ]
    silent = re.compile(r"except Exception[^\n]*:\s*\n\s*(pass|continue)\s*(?:\n|$)")
    for path in key_files:
        text = path.read_text(encoding="utf-8")
        assert not silent.search(text), f"{path.name} still has a silent except Exception handler"
