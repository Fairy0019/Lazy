import json
from pathlib import Path

import pytest

from lazyquiz.library import BankImportError, BankLibrary, flatten_questions, load_bank_file
from lazyquiz.settings import AppSettings
from lazyquiz.storage import resolve_data_dir, safe_filename


def bank_data(name: str = "示例题库", subject: str = "测试科目") -> dict:
    return {
        "schema_version": "1.0",
        "bank": {
            "name": name,
            "subject": subject,
            "description": "用于测试",
            "source_file": "source.docx",
            "generator": "lazyquiz 0.2.0",
        },
        "questions": [
            {
                "no": 1,
                "type": "single",
                "stem": "1+1=?",
                "options": [{"key": "A", "text": "1"}, {"key": "B", "text": "2"}],
                "answer": ["B"],
                "analysis": "",
                "chapter": "第一章",
            },
            {
                "no": 2,
                "type": "judge",
                "stem": "地球是圆的",
                "answer": ["A"],
            },
        ],
    }


def write_json(path: Path, data: object) -> Path:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_scan_loads_valid_and_reports_invalid(tmp_path: Path):
    lib = BankLibrary(tmp_path / "banks")
    write_json(lib.banks_dir / "good.json", bank_data("B 题库"))
    write_json(lib.banks_dir / "another.json", bank_data("A 题库", "另一科"))
    (lib.banks_dir / "broken.json").write_text("{not json", encoding="utf-8")
    bad = bank_data("坏题库")
    bad["questions"][0]["answer"] = []
    write_json(lib.banks_dir / "invalid.json", bad)

    banks, invalid = lib.scan()
    assert [bank.name for bank in banks] == ["A 题库", "B 题库"]
    assert banks[0].subject == "另一科"
    assert banks[0].question_count == 2
    assert banks[0].type_counts() == {
        "single": 1,
        "multiple": 0,
        "judge": 1,
        "subjective": 0,
        "translation": 0,
        "cloze": 0,
        "reference": 0,
        "numeric": 0,
    }
    assert {path.name for path, _ in invalid} == {"broken.json", "invalid.json"}


def test_import_json_copies_deduplicates_and_renames_conflicts(tmp_path: Path):
    lib = BankLibrary(tmp_path / "banks")
    outside = tmp_path / "outside"
    outside.mkdir()
    src = write_json(outside / "my.json", bank_data("我的题库"))

    first = lib.import_json(src)
    assert first.parent == lib.banks_dir
    assert first.name == "我的题库.json"
    saved = json.loads(first.read_text(encoding="utf-8"))
    assert saved["bank"]["name"] == "我的题库"
    assert saved["schema_version"] == "1.0"

    # Identical content -> same file, no duplicate.
    assert lib.import_json(src) == first

    # Same name, different content -> numeric suffix, original untouched.
    changed = bank_data("我的题库")
    changed["questions"][0]["stem"] = "修改过的题干"
    src2 = write_json(outside / "changed.json", changed)
    second = lib.import_json(src2)
    assert second.name == "我的题库-2.json"
    assert first.exists()

    # Name override.
    src3 = write_json(outside / "other.json", bank_data("原名"))
    renamed = lib.import_json(src3, name="自定义/名字")
    assert renamed.name == "自定义_名字.json"


def test_import_json_rejects_invalid_and_keeps_library_clean(tmp_path: Path):
    lib = BankLibrary(tmp_path / "banks")
    bad = bank_data("坏题库")
    bad["questions"][0]["options"] = [{"key": "A", "text": "只有一个"}]
    path = write_json(tmp_path / "bad.json", bad)
    with pytest.raises(BankImportError) as excinfo:
        lib.import_json(path)
    assert excinfo.value.issues
    assert list(lib.banks_dir.glob("*.json")) == []

    broken = tmp_path / "broken.json"
    broken.write_text("{oops", encoding="utf-8")
    with pytest.raises(BankImportError):
        lib.import_json(broken)
    with pytest.raises(BankImportError):
        lib.import_json(tmp_path / "missing.json")


def test_remove_only_allows_library_directory(tmp_path: Path):
    lib = BankLibrary(tmp_path / "banks")
    target = lib.import_json(write_json(tmp_path / "x.json", bank_data("X")))
    outside = write_json(tmp_path / "outside.json", bank_data("Y"))
    with pytest.raises(ValueError):
        lib.remove(outside)
    lib.remove(target)
    assert not target.exists()
    assert outside.exists()


def test_load_bank_file_errors(tmp_path: Path):
    path = write_json(tmp_path / "ok.json", bank_data("OK"))
    bank = load_bank_file(path)
    assert bank.name == "OK"
    bad = write_json(tmp_path / "bad.json", {"questions": []})
    with pytest.raises(BankImportError):
        load_bank_file(bad)


def test_flatten_questions_adds_runtime_fields(tmp_path: Path):
    source = bank_data("题库甲")
    bank_file = write_json(tmp_path / "a.json", source)
    bank = load_bank_file(bank_file)
    flat = flatten_questions([bank])
    assert len(flat) == 2
    assert flat[0]["bank_name"] == "题库甲"
    assert flat[0]["bank_file"] == "a.json"
    assert len(flat[0]["qkey"]) == 20
    # judge question gets canonical options for the UI
    assert [(o["key"], o["text"]) for o in flat[1]["options"]] == [("A", "对"), ("B", "错")]
    # original dict is not mutated
    assert "bank_name" not in bank.questions[0]


def test_settings_roundtrip_and_defaults(tmp_path: Path):
    path = tmp_path / "settings.json"
    settings = AppSettings.load(path)
    assert settings.ai_backend == "local"
    assert settings.practice_count == 20
    settings.ai_backend = "online"
    settings.online_api_key = "sk-test"
    settings.practice_count = 50
    settings.theme_mode = "dark"
    settings.save(path)
    loaded = AppSettings.load(path)
    assert loaded.ai_backend == "online"
    assert loaded.online_api_key == "sk-test"
    assert loaded.practice_count == 50
    assert loaded.theme_mode == "dark"
    assert AppSettings.from_dict({"theme_mode": "neon"}).theme_mode == "light"
    active = loaded.active_ai()
    assert active["backend"] == "online"
    assert active["api_key"] == "sk-test"

    # Invalid values are ignored / clamped.
    weird = AppSettings.from_dict(
        {"practice_count": "abc", "exam_count": 0, "exam_minutes": 9999, "ai_backend": "bogus"}
    )
    assert weird.practice_count == 20
    assert weird.exam_count == 1
    assert weird.exam_minutes == 600
    assert weird.ai_backend == "local"


def test_settings_corrupt_file_returns_defaults(tmp_path: Path):
    path = tmp_path / "settings.json"
    path.write_text("{broken", encoding="utf-8")
    assert AppSettings.load(path) == AppSettings()


def test_storage_helpers(tmp_path: Path, monkeypatch):
    explicit = tmp_path / "explicit"
    assert resolve_data_dir(explicit) == explicit
    assert explicit.exists()
    env_dir = tmp_path / "from-env"
    monkeypatch.setenv("LAZYQUIZ_DATA_DIR", str(env_dir))
    assert resolve_data_dir() == env_dir
    assert safe_filename('a/b:c*?"<>|') == "a_b_c______"
    assert safe_filename("   ") == "未命名题库"
    assert safe_filename("x" * 100).__len__() <= 80
