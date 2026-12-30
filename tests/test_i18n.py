"""Tests for v1.0.0: i18n, font families, subject editing and bank naming."""

from __future__ import annotations

import ast
import json
import re
import shutil
from pathlib import Path

import pytest

from lazyquiz import i18n
from lazyquiz.i18n_en import TRANSLATIONS
from lazyquiz.library import BankImportError, BankLibrary, load_bank_file
from lazyquiz.pipeline import extract_file
from lazyquiz.review import ReviewSession
from lazyquiz.schema import Bank, Question
from lazyquiz.settings import AppSettings


@pytest.fixture(autouse=True)
def _restore_language():
    previous = i18n.get_language()
    try:
        yield
    finally:
        i18n.set_language(previous)


def test_language_normalization_and_templates():
    assert i18n.normalize_language("en") == "en"
    assert i18n.normalize_language("zh-TW") == "zh-Hant"
    assert i18n.normalize_language("zh-CN") == "zh-Hans"
    assert i18n.normalize_language("nonsense") == "zh-Hans"

    assert i18n.set_language("zh-Hans") == "zh-Hans"
    assert i18n.tr("设置") == "设置"
    assert i18n.tr("共 {0} 题", 3) == "共 3 题"

    i18n.set_language("zh-Hant")
    assert i18n.tr("设置") == "設定"
    assert i18n.tr("软件") == "軟體"
    assert i18n.tr("题库") == "題庫"
    assert i18n.tr("文档") == "檔案"
    assert i18n.tr("共 {0} 题", 3) == "共 3 題"

    i18n.set_language("en")
    assert i18n.tr("设置") == "Settings"
    assert i18n.tr("共 {0} 题", 3) == "3 questions"
    assert i18n.tr("unknown source") == "unknown source"


def _tr_keys_from_source(path: Path) -> set[str]:
    def callee(node: ast.Call) -> str:
        if isinstance(node.func, ast.Name):
            return node.func.id
        if isinstance(node.func, ast.Attribute):
            return node.func.attr
        return ""

    keys: set[str] = set()
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and callee(node) == "tr" and node.args:
            arg = node.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                keys.add(arg.value)
            elif isinstance(arg, ast.JoinedStr):
                parts: list[str] = []
                for value in arg.values:
                    if isinstance(value, ast.Constant) and isinstance(value.value, str):
                        parts.append(value.value)
                    else:
                        parts.append("{" + str(len(parts)) + "}")
                keys.add("".join(parts))
    return {key for key in keys if key.strip()}


def test_all_ui_strings_have_english_translations():
    root = Path(__file__).resolve().parents[1] / "src" / "lazyquiz"
    sources = [*sorted((root / "gui").glob("*.py"))]
    sources += [root / name for name in ("study.py", "cards.py", "schema.py", "review.py", "library.py")]
    keys: set[str] = set()
    for path in sources:
        keys |= _tr_keys_from_source(path)

    # Dynamic tr(variable) calls: check every possible value too.
    from lazyquiz import cards, schema, study
    from lazyquiz.gui import app as gui_app
    from lazyquiz.gui import study_pages, subjective_pages, subjective_window, theme

    dynamic: set[str] = set()
    for mapping in (
        schema.TYPE_LABELS,
        study.MODE_LABELS,
        cards.RATING_LABELS,
        cards.STATUS_LABELS,
        theme.FONT_FAMILY_LABELS,
        gui_app.RADIO_TYPE_LABELS,
        subjective_window.MODE_TITLES,
    ):
        dynamic.update(str(value) for value in mapping.values())
    dynamic.update(gui_app.TYPE_FILTERS.keys())
    dynamic.update(subjective_pages.SUBJECTIVE_TYPE_FILTERS.keys())
    dynamic.update(label for _key, label in study_pages.NAV_ITEMS)
    for title, subtitle in study_pages.PAGE_META.values():
        dynamic.update((title, subtitle))
    for _key, title, desc, badge in study_pages.STUDY_MODE_CARDS:
        dynamic.update((title, desc, badge))
    for _scope, label in subjective_pages.SUBJECTIVE_TABS:
        dynamic.add(label)
    for _mode, _badge, title, desc, action in subjective_pages.SUBJECTIVE_MODE_DEFS:
        dynamic.update((title, desc, action))
    for label, _ext, pattern in subjective_pages.EXPORT_FORMATS.values():
        dynamic.update((label, pattern))
    dynamic.update(i18n.COMMON_SUBJECTS)
    dynamic.update(("对", "错", "、", study.ALL_CHAPTERS))
    dynamic = {value for value in dynamic if re.search(r"[\u4e00-\u9fff]", value)}

    missing_static = sorted(key for key in keys if key not in TRANSLATIONS)
    missing_dynamic = sorted(key for key in dynamic if key not in TRANSLATIONS)
    assert not missing_static, f"missing English translations: {missing_static[:10]}"
    assert not missing_dynamic, f"missing dynamic English translations: {missing_dynamic[:10]}"

    fields = re.compile(r"\{[^{}]+\}")
    mismatched = [
        key
        for key, value in TRANSLATIONS.items()
        if set(fields.findall(key)) != set(fields.findall(value))
    ]
    assert not mismatched, f"placeholder mismatch: {mismatched[:10]}"


def test_subject_picker_canonical_values():
    i18n.set_language("zh-Hans")
    assert i18n.subject_display("") == "未分类"
    assert i18n.subject_display("数学") == "数学"
    assert i18n.subject_from_display("未分类") == ""
    assert i18n.subject_from_display("数学") == "数学"
    assert i18n.subject_from_display("线性代数") == "线性代数"
    assert "数学" in i18n.subject_choices("")
    assert "线性代数" in i18n.subject_choices("线性代数")

    i18n.set_language("en")
    assert i18n.subject_display("") == "Uncategorized"
    assert i18n.subject_display("数学") == "Mathematics"
    assert i18n.subject_from_display("Mathematics") == "数学"
    assert i18n.subject_from_display("Uncategorized") == ""
    assert i18n.subject_from_display("Linear Algebra") == "Linear Algebra"


def test_settings_roundtrip_language_and_font_family(tmp_path: Path):
    defaults = AppSettings()
    assert defaults.language == "zh-Hans"
    assert defaults.font_family == "system"

    settings = AppSettings(language="zh-Hant", font_family="pixel")
    path = tmp_path / "settings.json"
    settings.save(path)
    loaded = AppSettings.load(path)
    assert loaded.language == "zh-Hant"
    assert loaded.font_family == "pixel"

    coerced = AppSettings.from_dict({"language": "fr", "font_family": "comic"})
    assert coerced.language == "zh-Hans"
    assert coerced.font_family == "system"


def test_theme_font_family_setting_and_bundled_files():
    from lazyquiz.gui import theme

    previous = theme.get_font_family()
    try:
        assert theme.set_font_family("pixel") == "pixel"
        assert theme.get_font_family() == "pixel"
        assert theme.set_font_family("opencode") == "opencode"
        assert theme.set_font_family("invalid") == "system"
        assert theme.FONT_FAMILIES == ("system", "pixel", "opencode")

        pixel = theme.bundled_font_path("pixel")
        inter_paths = theme.bundled_font_paths("opencode")
        assert pixel is not None and pixel.name == "fusion-pixel.ttf"
        assert [path.name for path in inter_paths] == [
            "InterHybrid-Regular.ttf",
            "InterHybrid-Bold.ttf",
        ]
        assert pixel.stat().st_size > 100_000
        assert all(path.stat().st_size > 100_000 for path in inter_paths)
    finally:
        theme.set_font_family(previous)


def test_pixel_font_uses_native_pixel_sizes_and_no_synthetic_bold(monkeypatch):
    from lazyquiz.gui import theme

    previous_family = theme.get_font_family()
    previous_scale = theme.get_font_scale()
    previous_ui = theme._ui_scale_override
    try:
        theme.set_font_family("pixel")
        theme.set_font_scale(1.0)
        theme.set_ui_scale(1.0)
        monkeypatch.setattr(theme, "pick_font_family", lambda _widget: "Fusion Pixel 12px")
        assert theme.font(None, 9, "bold") == ("Fusion Pixel 12px", -12)
        assert theme.font(None, 10) == ("Fusion Pixel 12px", -12)
        assert theme.font(None, 11, "bold") == ("Fusion Pixel 12px", -24)
        assert theme.font(None, 15) == ("Fusion Pixel 12px", -24)
        theme.set_ui_scale(1.25)
        assert theme.font(None, 9) == ("Fusion Pixel 12px", -24)
        theme.set_ui_scale(2.0)
        assert theme.font(None, 9) == ("Fusion Pixel 12px", -24)
        assert theme.font(None, 12) == ("Fusion Pixel 12px", -36)

        # Large moves body/buttons to the 2x (24px) grid, clearly different
        # from Standard; tiny 8pt hints stay 1x.
        theme.set_ui_scale(1.0)
        theme.set_font_scale(1.1)
        assert theme.font(None, 8) == ("Fusion Pixel 12px", -12)
        assert theme.font(None, 9) == ("Fusion Pixel 12px", -24)
        assert theme.font(None, 10) == ("Fusion Pixel 12px", -24)
        assert theme.font(None, 11) == ("Fusion Pixel 12px", -24)
        assert theme.font(None, 18, "bold") == ("Fusion Pixel 12px", -24)
        # Extra large: 2x body, 3x brand / page titles (15pt+).
        theme.set_font_scale(1.2)
        assert theme.font(None, 8) == ("Fusion Pixel 12px", -24)
        assert theme.font(None, 9) == ("Fusion Pixel 12px", -24)
        assert theme.font(None, 15, "bold") == ("Fusion Pixel 12px", -36)
        assert theme.font(None, 18, "bold") == ("Fusion Pixel 12px", -36)
        theme.set_font_scale(1.0)

        theme.set_font_family("opencode")
        theme.set_ui_scale(1.0)
        monkeypatch.setattr(theme, "pick_font_family", lambda _widget: "Inter Hybrid")
        assert theme.font(None, 10) == ("Inter Hybrid", 11)
        assert theme.font(None, 10, "bold") == ("Inter Hybrid", 11, "bold")
    finally:
        theme.set_font_family(previous_family)
        theme.set_font_scale(previous_scale)
        theme.set_ui_scale(previous_ui)


def test_library_update_subject(tmp_path: Path):
    banks_dir = tmp_path / "banks"
    banks_dir.mkdir()
    source = Path(__file__).resolve().parents[1] / "examples" / "demo_bank.json"
    target = banks_dir / "demo_bank.json"
    shutil.copy2(source, target)
    library = BankLibrary(banks_dir)

    library.update_subject(target, "数学")
    loaded = load_bank_file(target)
    assert loaded.subject == "数学"
    assert loaded.question_count > 0
    data = json.loads(target.read_text(encoding="utf-8"))
    assert data["bank"]["subject"] == "数学"
    # Re-validate / reload through the library scan as well.
    banks, invalid = library.scan()
    assert not invalid and any(bank.subject == "数学" for bank in banks)

    library.update_subject(target, "")
    assert load_bank_file(target).subject == ""

    outside = tmp_path / "outside.json"
    shutil.copy2(source, outside)
    with pytest.raises(ValueError):
        library.update_subject(outside, "数学")

    bad = banks_dir / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(BankImportError):
        library.update_subject(bad, "数学")


def test_review_session_set_subject():
    bank = Bank(
        name="demo",
        questions=[Question(1, "single", "Q?", options=[], answer=[])],
    )
    from lazyquiz.pipeline import ExtractionResult

    result = ExtractionResult(bank=bank, source_path="demo.docx")
    session = ReviewSession(result)
    assert session.bank.subject == ""
    session.set_subject("物理")
    assert session.bank.subject == "物理"
    assert session.dirty is True
    assert session.to_bank_dict()["bank"]["subject"] == "物理"


def test_bank_name_defaults_to_imported_file_stem(tmp_path: Path):
    example = Path(__file__).resolve().parents[1] / "examples" / "demo_bank.docx"
    copied = tmp_path / "我的自定义题库文件.docx"
    shutil.copy2(example, copied)
    result = extract_file(copied)
    assert result.bank.name == "我的自定义题库文件"
    assert result.bank.source_file == "我的自定义题库文件.docx"
    assert result.questions


def test_traditional_ui_does_not_show_mainland_terms():
    i18n.set_language("zh-Hant")
    assert i18n.tr("设置") == "設定"
    assert i18n.tr("导入与审校") == "匯入與審校"
    assert i18n.tr("保存为 JSON…") == "儲存為 JSON…"
    assert i18n.tr("界面字体") == "介面字型"
    assert "檔案" in i18n.tr("把 Word / PDF 题库文档变成可练习的 JSON")
