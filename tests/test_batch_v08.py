import json
import sqlite3
from pathlib import Path

from helpers import blocks
from lazyquiz.gui import theme
from lazyquiz.history import HistoryStore
from lazyquiz.library import load_bank_file
from lazyquiz.parser import parse_document
from lazyquiz.schema import (
    OBJECTIVE_TYPES,
    REFERENCE_TYPES,
    Bank,
    Option,
    Question,
    validate_bank,
)
from lazyquiz.settings import AppSettings
from lazyquiz.study import (
    ALL_CHAPTERS,
    chapters_for,
    filter_by_chapter,
    format_question_text,
    grade_items,
    stored_item_to_question,
)


def parse(*lines: str):
    return parse_document(blocks(*lines))


# ---------------------------------------------------------------------------
# Shared material / reading passage
# ---------------------------------------------------------------------------


def test_parser_reading_comprehension_material_shared_by_objective_questions():
    result = parse(
        "第一章 阅读理解",
        "一、阅读理解",
        "阅读下面的短文，完成 1-2 题。",
        "Learning without thinking is useless, and thinking without learning is dangerous.",
        "1. What is the main idea of the passage?",
        "A. Learning needs both reading and thinking.",
        "B. Learning is always easy.",
        "C. Thinking is useless.",
        "D. Reading is dangerous.",
        "2. What does the passage suggest?",
        "A. Stop learning.",
        "B. Combine learning with thinking.",
        "C. Only read books.",
        "D. Only think.",
        "参考答案：",
        "1.A 2.B",
    )
    objective = [q for q in result.questions if q.type in OBJECTIVE_TYPES]
    reference = [q for q in result.questions if q.type in REFERENCE_TYPES]
    assert result.issues == []
    assert len(objective) == 2 and reference == []
    assert objective[0].answer == ["A"] and objective[1].answer == ["B"]
    for question in objective:
        assert question.material.startswith("阅读下面的短文")
        assert "Learning without thinking" in question.material
    assert objective[0].chapter == "第一章 阅读理解"


def test_parser_material_groups_reset_on_new_material_and_chapter():
    result = parse(
        "一、单选题",
        "材料一：",
        "第一段材料。",
        "材料二：",
        "第二段材料。",
        "1. 题一（ ）。",
        "A. 甲",
        "B. 乙",
        "答案：A",
        "材料三：新的材料。",
        "2. 题二（ ）。",
        "A. 甲",
        "B. 乙",
        "答案：B",
        "第二章 新章节",
        "3. 题三（ ）。",
        "A. 甲",
        "B. 乙",
        "答案：A",
    )
    objective = [q for q in result.questions if q.type in OBJECTIVE_TYPES]
    assert result.issues == []
    assert [q.stem for q in objective] == ["题一（ ）。", "题二（ ）。", "题三（ ）。"]
    assert "第一段材料" in objective[0].material and "第二段材料" in objective[0].material
    assert objective[1].material == "材料三：新的材料。"
    assert objective[2].material == ""
    assert [q.answer for q in objective] == [["A"], ["B"], ["A"]]


def test_parser_material_does_not_break_existing_type_and_skip_sections():
    result = parse(
        "一、单选题",
        "1. 普通题（ ）。",
        "A. 甲",
        "B. 乙",
        "答案：A",
        "二、材料分析题",
        "材料：某地推进乡村振兴。",
        "1. 结合材料说明理由。",
        "答案要点：第一，坚持党的领导。",
    )
    objective = [q for q in result.questions if q.type in OBJECTIVE_TYPES]
    reference = [q for q in result.questions if q.type in REFERENCE_TYPES]
    assert len(objective) == 1 and objective[0].material == ""
    assert len(reference) == 1 and reference[0].type == "subjective"
    assert "乡村振兴" in reference[0].stem


def test_schema_material_roundtrip_and_validation():
    question = Question(
        1,
        "single",
        "根据材料回答问题。",
        options=[Option("A", "甲"), Option("B", "乙")],
        answer=["A"],
        material="第一段材料。\n第二段材料。",
    )
    bank = Bank(name="材料题", questions=[question]).to_dict()
    assert bank["questions"][0]["material"] == "第一段材料。\n第二段材料。"
    assert validate_bank(bank) == []
    bad = Bank(
        name="坏材料",
        questions=[
            Question(
                1,
                "single",
                "题",
                options=[Option("A", "甲"), Option("B", "乙")],
                answer=["A"],
                material=123,
            )
        ],
    ).to_dict()
    assert "question.text_type" in [issue.code for issue in validate_bank(bad)]


def test_library_and_history_preserve_material(tmp_path: Path):
    bank = Bank(
        name="材料题库",
        questions=[
            Question(
                1,
                "single",
                "题一（ ）。",
                options=[Option("A", "甲"), Option("B", "乙")],
                answer=["A"],
                chapter="第一章",
                material="共享材料内容。",
            )
        ],
    )
    path = tmp_path / "material_bank.json"
    path.write_text(json.dumps(bank.to_dict(), ensure_ascii=False), encoding="utf-8")
    loaded = load_bank_file(path)
    assert loaded.questions[0]["material"] == "共享材料内容。"
    flattened = dict(loaded.questions[0], bank_name=loaded.name, qkey="k1")
    question = stored_item_to_question(flattened)
    assert question["material"] == "共享材料内容。"
    text = format_question_text(flattened)
    assert "材料：" in text and "共享材料内容。" in text
    item = grade_items([flattened], {0: ["A"]})[0]
    assert item["material"] == "共享材料内容。"

    store = HistoryStore(tmp_path / "history.db")
    store.record_attempt("quick", ["材料题库"], [item], "2026-01-01T10:00:00", "2026-01-01T10:01:00", 60)
    stored = store.get_items(store.list_attempts()[0]["id"])[0]
    assert stored["material"] == "共享材料内容。"
    wrong = store.wrong_questions()
    assert wrong == []
    store.close()


def test_history_db_migrates_old_attempt_items_without_material(tmp_path: Path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL,
            finished_at TEXT NOT NULL, mode TEXT NOT NULL, bank_names TEXT NOT NULL DEFAULT '[]',
            total INTEGER NOT NULL, correct INTEGER NOT NULL, duration_sec INTEGER NOT NULL
        );
        CREATE TABLE attempt_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT, attempt_id INTEGER NOT NULL,
            qkey TEXT NOT NULL, type TEXT NOT NULL, stem TEXT NOT NULL,
            options_json TEXT NOT NULL, answer_json TEXT NOT NULL,
            analysis TEXT NOT NULL DEFAULT '', user_answer_json TEXT NOT NULL,
            is_correct INTEGER NOT NULL, bank_name TEXT NOT NULL DEFAULT '',
            chapter TEXT NOT NULL DEFAULT ''
        );
        """
    )
    conn.commit()
    conn.close()
    store = HistoryStore(path)
    columns = {row["name"] for row in store.conn.execute("PRAGMA table_info(attempt_items)")}
    assert "material" in columns
    item = {
        "qkey": "q1", "type": "single", "stem": "题", "options": [], "answer": ["A"],
        "analysis": "", "chapter": "第一章", "material": "旧库升级后的材料", "bank_name": "题库",
        "user_answer": [], "is_correct": False,
    }
    store.record_attempt("quick", ["题库"], [item], "2026-01-01T10:00:00", "2026-01-01T10:01:00", 60)
    wrong = store.wrong_questions()
    assert wrong and wrong[0]["material"] == "旧库升级后的材料"
    store.close()


# ---------------------------------------------------------------------------
# Chapter helpers / filters
# ---------------------------------------------------------------------------


def test_chapter_helpers_and_filters():
    questions = [
        {"stem": "1", "type": "single", "chapter": "第一章"},
        {"stem": "2", "type": "multiple", "chapter": "第二章"},
        {"stem": "3", "type": "subjective", "chapter": "第一章"},
        {"stem": "4", "type": "single", "chapter": ""},
        {"stem": "5", "type": "judge", "chapter": "第二章"},
    ]
    assert chapters_for(questions) == ["第一章", "第二章"]
    assert chapters_for(questions, types=OBJECTIVE_TYPES) == ["第一章", "第二章"]
    assert chapters_for(questions, types=("subjective",)) == ["第一章"]
    assert [q["stem"] for q in filter_by_chapter(questions, "第二章")] == ["2", "5"]
    assert filter_by_chapter(questions, ALL_CHAPTERS) == questions
    assert filter_by_chapter(questions, "") == questions
    assert filter_by_chapter(questions, "不存在") == []


# ---------------------------------------------------------------------------
# Font scale settings / theme helpers
# ---------------------------------------------------------------------------


def test_settings_font_scale_roundtrip_and_validation():
    assert AppSettings().font_scale == 1.0
    settings = AppSettings.from_dict({"font_scale": 1.1, "theme_mode": "dark"})
    assert settings.font_scale == 1.1
    restored = AppSettings.from_dict(settings.to_dict())
    assert restored.font_scale == 1.1
    assert AppSettings.from_dict({"font_scale": "1.2"}).font_scale == 1.2
    assert AppSettings.from_dict({"font_scale": 2.0}).font_scale == 1.0
    assert AppSettings.from_dict({"font_scale": True}).font_scale == 1.0
    assert AppSettings.from_dict({"font_scale": "bad"}).font_scale == 1.0


def test_theme_font_scale_scales_font_sizes_and_validates():
    try:
        assert theme.set_font_scale(0.9) == 0.9
        assert theme.scaled_size(10) == 9
        assert theme.set_font_scale("1.2") == 1.2
        assert theme.scaled_size(10) == 12
        assert theme.get_font_scale() == 1.2
        assert theme.set_font_scale(99) == 1.0
        assert theme.scaled_size(8) == 8
        assert theme.FONT_SCALES == (0.9, 1.0, 1.1, 1.2)
    finally:
        theme.set_font_scale(1.0)


def test_light_palette_is_soft_paper_not_pure_white():
    assert theme.LIGHT["SURFACE"].lower() != "#ffffff"
    assert theme.LIGHT["BG"].lower() != "#ffffff"
    assert theme.LIGHT["TEXT"] != theme.LIGHT["BG"]
    # Dark palette remains layered and readable.
    assert theme.DARK["SURFACE"] != theme.DARK["BG"]
    assert theme.DARK["TEXT"] != theme.DARK["SURFACE"]
