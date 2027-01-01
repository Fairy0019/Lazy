"""Tests for full-data backup and restore."""

from __future__ import annotations

import datetime as dt
import json
import zipfile
from pathlib import Path
from unittest import mock

import pytest

from lazyquiz.backup import (
    BACKUP_FORMAT,
    BACKUP_VERSION,
    BackupError,
    export_backup,
    inspect_backup,
    restore_backup,
    suggested_backup_name,
)
from lazyquiz.cards import SubjectiveDeck
from lazyquiz.gui import settings_page as settings_page_module
from lazyquiz.gui.settings_page import SettingsPageMixin
from lazyquiz.history import HistoryStore
from lazyquiz.schema import Bank, Option, Question
from lazyquiz.study import grade_items


def _make_bank(name: str, stem: str) -> dict:
    return Bank(
        name=name,
        questions=[
            Question(
                1,
                "single",
                stem,
                options=[Option("A", "甲"), Option("B", "乙")],
                answer=["A"],
                chapter="第一章",
            )
        ],
    ).to_dict()


def _write_bank(data_dir: Path, filename: str, payload: dict) -> None:
    banks_dir = data_dir / "banks"
    banks_dir.mkdir(parents=True, exist_ok=True)
    (banks_dir / filename).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _record_attempt(db_path: Path, stem: str, answer: str = "B") -> None:
    store = HistoryStore(db_path)
    try:
        question = {
            "no": 1,
            "type": "single",
            "stem": stem,
            "options": [{"key": "A", "text": "甲"}, {"key": "B", "text": "乙"}],
            "answer": ["A"],
            "analysis": "",
            "chapter": "第一章",
            "bank_name": "备份题库",
            "qkey": "key-1",
        }
        items = grade_items([question], {0: [answer]})
        store.record_attempt(
            "quick",
            ["备份题库"],
            items,
            "2026-12-31T10:00:00",
            "2026-12-31T10:01:00",
            60,
        )
    finally:
        store.close()


def _seed_data_dir(data_dir: Path) -> Path:
    _write_bank(data_dir, "backup_bank.json", _make_bank("备份题库", "备份前的题目"))
    (data_dir / "settings.json").write_text(
        json.dumps(
            {
                "theme_mode": "dark",
                "language": "zh-Hans",
                "online_api_key": "sk-secret-online",
                "local_api_key": "sk-secret-local",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    _record_attempt(data_dir / "history.db", "备份前的题目")
    return data_dir


def test_suggested_backup_name_format():
    assert (
        suggested_backup_name(dt.datetime(2026, 12, 31, 9, 8, 7))
        == "lazyquiz-backup-20261231-090807.zip"
    )


def test_export_backup_contains_manifest_data_and_no_api_keys(tmp_path: Path):
    data_dir = _seed_data_dir(tmp_path / "data")
    out = tmp_path / "out" / "my-backup.zip"
    info = export_backup(data_dir, out, app_version="1.0.5")

    assert info.path == out and info.banks == 1
    assert info.has_history is True and info.has_settings is True
    assert info.app_version == "1.0.5"

    with zipfile.ZipFile(out) as archive:
        names = set(archive.namelist())
        assert {"manifest.json", "settings.json", "banks/backup_bank.json", "history.db"} <= names
        assert not any(name.startswith("backups/") for name in names)
        assert not any("log" in name.lower() for name in names)
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        assert manifest["format"] == BACKUP_FORMAT
        assert manifest["version"] == BACKUP_VERSION
        assert manifest["banks"] == ["backup_bank.json"]
        settings = json.loads(archive.read("settings.json").decode("utf-8"))
        assert settings["theme_mode"] == "dark"
        assert settings["online_api_key"] == ""
        assert settings["local_api_key"] == ""
        assert b"sk-secret" not in archive.read("settings.json")
        assert b"sk-secret" not in archive.read("history.db")

    inspected = inspect_backup(out)
    assert (inspected.banks, inspected.has_history, inspected.has_settings) == (1, True, True)
    assert inspected.app_version == "1.0.5"


def test_restore_backup_replaces_data_and_creates_safety_backup(tmp_path: Path):
    data_dir = _seed_data_dir(tmp_path / "data")
    backup = tmp_path / "backup.zip"
    export_backup(data_dir, backup, app_version="1.0.5")

    # Change everything after the backup.
    _write_bank(data_dir, "backup_bank.json", _make_bank("已修改题库", "备份后的题目"))
    _write_bank(data_dir, "extra_bank.json", _make_bank("额外题库", "额外题目"))
    (data_dir / "settings.json").write_text(
        json.dumps({"theme_mode": "light", "language": "en"}, ensure_ascii=False),
        encoding="utf-8",
    )
    store = HistoryStore(data_dir / "history.db")
    try:
        question = {
            "no": 1,
            "type": "single",
            "stem": "额外题目",
            "options": [{"key": "A", "text": "甲"}, {"key": "B", "text": "乙"}],
            "answer": ["A"],
            "analysis": "",
            "chapter": "第一章",
            "bank_name": "额外题库",
            "qkey": "extra-key",
        }
        items = grade_items([question], {0: ["A"]})
        store.record_attempt(
            "quick", ["额外题库"], items, "2026-12-31T11:00:00", "2026-12-31T11:01:00", 60
        )
    finally:
        store.close()

    result = restore_backup(data_dir, backup, app_version="1.0.5")
    assert result.banks == 1 and result.has_history and result.has_settings
    assert result.safety_backup is not None and result.safety_backup.exists()

    banks = sorted(path.name for path in (data_dir / "banks").glob("*.json"))
    assert banks == ["backup_bank.json"]
    restored_bank = json.loads((data_dir / "banks" / "backup_bank.json").read_text(encoding="utf-8"))
    assert restored_bank["bank"]["name"] == "备份题库"
    assert restored_bank["questions"][0]["stem"] == "备份前的题目"

    restored_settings = json.loads((data_dir / "settings.json").read_text(encoding="utf-8"))
    assert restored_settings["theme_mode"] == "dark"
    assert restored_settings["online_api_key"] == ""
    assert restored_settings["local_api_key"] == ""

    store = HistoryStore(data_dir / "history.db")
    try:
        attempts = store.list_attempts()
        assert len(attempts) == 1
        items = store.get_items(attempts[0]["id"])
        assert items[0]["stem"] == "备份前的题目"
        assert items[0]["is_correct"] is False
    finally:
        store.close()

    # The safety backup contains the state before restore.
    safety_info = inspect_backup(result.safety_backup)
    assert safety_info.banks == 2 and safety_info.has_history and safety_info.has_settings
    with zipfile.ZipFile(result.safety_backup) as archive:
        safety_settings = json.loads(archive.read("settings.json").decode("utf-8"))
        assert safety_settings["theme_mode"] == "light"


def test_restore_without_history_removes_old_database(tmp_path: Path):
    data_dir = _seed_data_dir(tmp_path / "data")
    backup = tmp_path / "no-history.zip"
    export_backup(data_dir, backup)
    # Build a minimal backup without history.db.
    trimmed = tmp_path / "trimmed.zip"
    with zipfile.ZipFile(backup) as src, zipfile.ZipFile(trimmed, "w") as dst:
        for info in src.infolist():
            if info.filename in ("history.db", "manifest.json"):
                continue
            dst.writestr(info, src.read(info.filename))
        manifest = json.loads(src.read("manifest.json").decode("utf-8"))
        manifest["has_history"] = False
        dst.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
    assert (data_dir / "history.db").exists()

    result = restore_backup(data_dir, trimmed, app_version="1.0.5")
    assert result.has_history is False
    assert not (data_dir / "history.db").exists()


@pytest.mark.parametrize(
    "builder",
    [
        lambda path: path.write_text("not a zip", encoding="utf-8"),
        lambda path: _zip_with(path, {"other.txt": b"hello"}),
        lambda path: _zip_with(path, {"manifest.json": b"{bad json"}),
        lambda path: _zip_with(
            path,
            {
                "manifest.json": json.dumps(
                    {"format": BACKUP_FORMAT, "version": BACKUP_VERSION}
                ).encode(),
                "../evil.txt": b"evil",
            },
        ),
        lambda path: _zip_with(
            path,
            {
                "manifest.json": json.dumps(
                    {"format": BACKUP_FORMAT, "version": BACKUP_VERSION}
                ).encode(),
                "history.db": b"not sqlite",
            },
        ),
        lambda path: _zip_with(
            path,
            {
                "manifest.json": json.dumps(
                    {"format": BACKUP_FORMAT, "version": BACKUP_VERSION}
                ).encode(),
                "banks/bad.json": b'{"schema_version": "1.0", "bank": {}, "questions": "nope"}',
            },
        ),
    ],
)
def test_invalid_backups_are_rejected_without_touching_data(tmp_path: Path, builder):
    data_dir = _seed_data_dir(tmp_path / "data")
    original = (data_dir / "settings.json").read_text(encoding="utf-8")
    bad = tmp_path / "bad.zip"
    builder(bad)
    with pytest.raises(BackupError):
        inspect_backup(bad)
    with pytest.raises(BackupError):
        restore_backup(data_dir, bad, app_version="1.0.5")
    assert (data_dir / "settings.json").read_text(encoding="utf-8") == original


def _zip_with(path: Path, files: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        for name, payload in files.items():
            archive.writestr(name, payload)


class _FakeHistoryStore:
    def __init__(self, count: int = 1) -> None:
        self.count = count
        self.clear_calls = 0

    def attempt_count(self) -> int:
        return self.count

    def clear(self) -> None:
        self.clear_calls += 1


class _FakeSubjectiveDeck:
    def __init__(self, progress: dict | None = None) -> None:
        self.progress = {"card-1": {"stage": 0}} if progress is None else progress
        self.clear_calls = 0

    def all_progress(self) -> dict:
        return dict(self.progress)

    def clear(self) -> None:
        self.clear_calls += 1
        self.progress = {}


class _ClearLearningHost(SettingsPageMixin):
    _scanning = False

    def __init__(
        self,
        data_dir: Path,
        *,
        history=None,
        deck=None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.history = history if history is not None else _FakeHistoryStore()
        self.subjective_deck = deck if deck is not None else _FakeSubjectiveDeck()

    def clear_learning_data(self) -> None:
        self._on_clear_learning_data()


def _run_clear_handler(host: _ClearLearningHost):
    with (
        mock.patch(
            "lazyquiz.gui.settings_page.dialogs.ask_yes_no", return_value=True
        ) as confirm,
        mock.patch("lazyquiz.gui.settings_page.dialogs.show_info") as info,
        mock.patch("lazyquiz.gui.settings_page.dialogs.show_error") as error,
    ):
        host.clear_learning_data()
    return confirm, info, error


def test_clear_learning_data_aborts_when_safety_backup_returns_none(tmp_path: Path):
    data_dir = _seed_data_dir(tmp_path / "data")
    host = _ClearLearningHost(data_dir)

    with mock.patch.object(
        settings_page_module, "create_safety_backup", return_value=None
    ):
        confirm, info, error = _run_clear_handler(host)

    assert confirm.called
    assert host.history.clear_calls == 0
    assert host.subjective_deck.clear_calls == 0
    assert error.call_count == 1
    assert info.call_count == 0


def test_clear_learning_data_aborts_when_safety_backup_raises(tmp_path: Path):
    data_dir = _seed_data_dir(tmp_path / "data")
    host = _ClearLearningHost(data_dir)

    with mock.patch.object(
        settings_page_module,
        "create_safety_backup",
        side_effect=PermissionError("backups denied"),
    ):
        confirm, info, error = _run_clear_handler(host)

    assert confirm.called
    assert host.history.clear_calls == 0
    assert host.subjective_deck.clear_calls == 0
    assert error.call_count == 1
    assert info.call_count == 0


@pytest.mark.parametrize("variant", ["corrupt_zip", "missing_history"])
def test_clear_learning_data_aborts_when_safety_backup_is_invalid(
    tmp_path: Path, variant: str
):
    data_dir = _seed_data_dir(tmp_path / "data")
    host = _ClearLearningHost(data_dir)
    safety = tmp_path / f"{variant}.zip"
    if variant == "corrupt_zip":
        safety.write_text("not a zip", encoding="utf-8")
    else:
        _zip_with(
            safety,
            {
                "manifest.json": json.dumps(
                    {
                        "format": BACKUP_FORMAT,
                        "version": BACKUP_VERSION,
                        "has_history": False,
                    }
                ).encode("utf-8")
            },
        )

    with mock.patch.object(
        settings_page_module, "create_safety_backup", return_value=safety
    ):
        _confirm, info, error = _run_clear_handler(host)

    assert (data_dir / "history.db").exists()
    assert host.history.clear_calls == 0
    assert host.subjective_deck.clear_calls == 0
    assert error.call_count == 1
    assert info.call_count == 0


def test_clear_learning_data_aborts_when_history_snapshot_is_missing(tmp_path: Path):
    data_dir = tmp_path / "data"
    _write_bank(data_dir, "backup_bank.json", _make_bank("备份题库", "备份前的题目"))
    (data_dir / "settings.json").write_text(
        json.dumps({"theme_mode": "dark"}), encoding="utf-8"
    )
    # A present but unreadable/corrupt history database makes export_backup
    # succeed without history.db; clearing must still be refused.
    (data_dir / "history.db").write_bytes(b"not a sqlite database")
    host = _ClearLearningHost(data_dir)

    _confirm, info, error = _run_clear_handler(host)

    backups = list((data_dir / "backups").glob("*.zip"))
    assert len(backups) == 1
    assert inspect_backup(backups[0]).has_history is False
    assert host.history.clear_calls == 0
    assert host.subjective_deck.clear_calls == 0
    assert error.call_count == 1
    assert info.call_count == 0


def test_clear_learning_data_requires_backup_for_memory_records_without_history_db(
    tmp_path: Path,
):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    host = _ClearLearningHost(
        data_dir,
        history=_FakeHistoryStore(count=1),
        deck=_FakeSubjectiveDeck(progress={}),
    )

    with mock.patch.object(
        settings_page_module, "create_safety_backup", return_value=None
    ):
        confirm, info, error = _run_clear_handler(host)

    assert confirm.called
    assert host.history.clear_calls == 0
    assert host.subjective_deck.clear_calls == 0
    assert error.call_count == 1
    assert info.call_count == 0


def test_clear_learning_data_without_records_is_noop(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    host = _ClearLearningHost(
        data_dir,
        history=_FakeHistoryStore(count=0),
        deck=_FakeSubjectiveDeck(progress={}),
    )

    confirm, info, error = _run_clear_handler(host)

    assert not confirm.called
    assert host.history.clear_calls == 0
    assert host.subjective_deck.clear_calls == 0
    assert error.call_count == 0
    assert info.call_count == 1
    assert "（无）" not in info.call_args.args[1]
    assert str(data_dir / "backups") not in info.call_args.args[1]
    assert not (data_dir / "backups").exists()


def test_clear_learning_data_backs_up_history_before_clearing(tmp_path: Path):
    data_dir = _seed_data_dir(tmp_path / "data")
    history = HistoryStore(data_dir / "history.db")
    deck = SubjectiveDeck(data_dir / "history.db")
    deck.rate(
        {
            "qkey": "card-1",
            "type": "subjective",
            "stem": "主观题",
            "reference_answer": "参考答案",
        },
        "unknown",
        mode="recall",
        now=dt.datetime(2026, 12, 31, 12, 0, 0),
    )
    host = _ClearLearningHost(data_dir, history=history, deck=deck)
    try:
        with (
            mock.patch.object(history, "clear", wraps=history.clear) as history_clear,
            mock.patch.object(deck, "clear", wraps=deck.clear) as deck_clear,
        ):
            confirm, info, error = _run_clear_handler(host)

        assert confirm.called
        assert history_clear.call_count == 1
        assert deck_clear.call_count == 1
        assert error.call_count == 0
        assert info.call_count == 1
        assert history.attempt_count() == 0
        assert deck.all_progress() == {}

        backups = list((data_dir / "backups").glob("*.zip"))
        assert len(backups) == 1
        safety = backups[0]
        message = info.call_args.args[1]
        assert str(safety) in message
        assert "（无）" not in message
        assert inspect_backup(safety).has_history is True

        restored_db = tmp_path / "restored-history.db"
        with zipfile.ZipFile(safety) as archive:
            assert "history.db" in archive.namelist()
            restored_db.write_bytes(archive.read("history.db"))
        restored_history = HistoryStore(restored_db)
        try:
            assert restored_history.attempt_count() == 1
            attempts = restored_history.list_attempts()
            assert restored_history.get_items(attempts[0]["id"])[0]["stem"] == "备份前的题目"
        finally:
            restored_history.close()
        restored_deck = SubjectiveDeck(restored_db)
        try:
            assert "card-1" in restored_deck.all_progress()
        finally:
            restored_deck.close()

        bank_files = list((data_dir / "banks").glob("*.json"))
        assert [path.name for path in bank_files] == ["backup_bank.json"]
        bank_data = json.loads(bank_files[0].read_text(encoding="utf-8"))
        assert bank_data["questions"][0]["stem"] == "备份前的题目"
        settings_data = json.loads(
            (data_dir / "settings.json").read_text(encoding="utf-8")
        )
        assert settings_data["theme_mode"] == "dark"
    finally:
        history.close()
        deck.close()
