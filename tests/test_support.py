"""Tests for support diagnostics export and secret redaction."""

from __future__ import annotations

import json
from pathlib import Path

from lazyquiz.history import HistoryStore
from lazyquiz.schema import Bank, Option, Question
from lazyquiz.study import grade_items
from lazyquiz.support import (
    collect_diagnostics,
    export_diagnostics,
    redact_sensitive,
    suggested_diagnostics_name,
)


def _write_bank(data_dir: Path) -> None:
    banks = data_dir / "banks"
    banks.mkdir(parents=True, exist_ok=True)
    bank = Bank(
        name="诊断题库",
        questions=[
            Question(
                1,
                "single",
                "诊断题目",
                options=[Option("A", "甲"), Option("B", "乙")],
                answer=["A"],
            )
        ],
    ).to_dict()
    (banks / "diag.json").write_text(
        json.dumps(bank, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def test_redact_sensitive_masks_common_secret_forms():
    secret = "sk-supersecret123456"
    text = "\n".join(
        [
            f"Authorization: Bearer {secret}",
            f'{{"online_api_key": "{secret}", "theme_mode": "dark"}}',
            f"local_api_key={secret}",
            f"request failed for {secret}",
            "normal log line 123",
        ]
    )
    redacted = redact_sensitive(text)
    assert secret not in redacted
    assert "REDACTED" in redacted
    assert "normal log line 123" in redacted
    assert '"theme_mode": "dark"' in redacted


def test_collect_and_export_diagnostics_redacts_logs_and_includes_summary(tmp_path: Path):
    data_dir = tmp_path / "data"
    _write_bank(data_dir)
    (data_dir / "settings.json").write_text(
        json.dumps(
            {
                "theme_mode": "dark",
                "language": "zh-Hans",
                "online_api_key": "",
                "online_model": "deepseek-chat",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    store = HistoryStore(data_dir / "history.db")
    try:
        question = {
            "no": 1,
            "type": "single",
            "stem": "诊断题目",
            "options": [{"key": "A", "text": "甲"}, {"key": "B", "text": "乙"}],
            "answer": ["A"],
            "analysis": "",
            "chapter": "",
            "bank_name": "诊断题库",
            "qkey": "diag-key",
        }
        items = grade_items([question], {0: ["A"]})
        store.record_attempt(
            "quick", ["诊断题库"], items, "2026-12-31T10:00:00", "2026-12-31T10:01:00", 10
        )
    finally:
        store.close()
    secret = "sk-log-secret-987654"
    (data_dir / "lazyquiz.log").write_text(
        f"2026-12-31 INFO normal line\n2026-12-31 WARNING Authorization: Bearer {secret}\n"
        f'{{"online_api_key": "{secret}"}}\n',
        encoding="utf-8",
    )

    info = collect_diagnostics(data_dir, app_version="1.0.5", extra={"ui_language": "zh-Hans"})
    assert info["version"] == 1
    assert info["app_version"] == "1.0.5"
    assert info["library"] == {"banks": 1, "questions": 1, "invalid_files": 0}
    assert info["history"]["present"] is True
    assert info["history"]["attempts"] == 1
    assert info["settings"]["theme_mode"] == "dark"
    assert info["settings"]["has_online_api_key_in_file"] is False
    assert info["extra"] == {"ui_language": "zh-Hans"}
    assert "normal line" in info["recent_log"]
    assert secret not in json.dumps(info, ensure_ascii=False)

    out = tmp_path / "out" / "diagnostics.json"
    returned = export_diagnostics(data_dir, out, app_version="1.0.5")
    assert returned == out and out.exists()
    text = out.read_text(encoding="utf-8")
    assert secret not in text
    parsed = json.loads(text)
    assert parsed["app_version"] == "1.0.5"
    assert parsed["library"]["banks"] == 1


def test_diagnostics_handles_missing_or_corrupt_optional_data(tmp_path: Path):
    data_dir = tmp_path / "empty"
    data_dir.mkdir()
    (data_dir / "settings.json").write_text("not json", encoding="utf-8")
    (data_dir / "history.db").write_text("not sqlite", encoding="utf-8")
    info = collect_diagnostics(data_dir, app_version="x")
    assert info["library"] == {"banks": 0, "questions": 0, "invalid_files": 0}
    assert info["history"]["present"] is True
    assert info["history"]["size_bytes"] > 0
    assert "error" in info["settings"]
    assert info["log_exists"] is False


def test_suggested_diagnostics_name_format():
    import datetime as dt

    assert (
        suggested_diagnostics_name(dt.datetime(2026, 12, 31, 1, 2, 3))
        == "lazyquiz-diagnostics-20261231-010203.json"
    )
