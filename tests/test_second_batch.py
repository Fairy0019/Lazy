from pathlib import Path

from helpers import blocks
from lazyquiz.auto_grade import (
    build_cloze_blanks,
    count_cloze_blanks,
    format_numeric_expected,
    grade_cloze,
    grade_numeric,
    normalize_numeric_answer,
    normalize_text_answer,
    numeric_is_configured,
    parse_number,
    split_cloze_answers,
)
from lazyquiz.cards import SubjectiveDeck
from lazyquiz.gui import theme
from lazyquiz.history import HistoryStore
from lazyquiz.parser import parse_document
from lazyquiz.review import check_question
from lazyquiz.schema import REFERENCE_TYPES, Bank, Question, validate_bank
from lazyquiz.study import format_question_text, grade_items


def parse(*lines: str):
    return parse_document(blocks(*lines))


# ---------------------------------------------------------------------------
# Cloze auto-grading
# ---------------------------------------------------------------------------


def test_cloze_blank_count_and_reference_splitting():
    assert count_cloze_blanks("A ____ B ____ C") == 2
    assert count_cloze_blanks("马克思主义中国化时代化是（ ）的重要成果。") == 1
    assert count_cloze_blanks("没有空标记") == 0

    assert split_cloze_answers("与时俱进", 1) == [["与时俱进"]]
    assert split_cloze_answers("甲；乙；丙", 3) == [["甲"], ["乙"], ["丙"]]
    assert split_cloze_answers("第一行\n第二行", 2) == [["第一行"], ["第二行"]]
    assert split_cloze_answers("（1）甲；（2）乙。", 2) == [["甲"], ["乙"]]
    # Ambiguous reference answer is never guessed.
    assert split_cloze_answers("甲；乙", 3) == []
    assert split_cloze_answers("", 2) == []
    assert split_cloze_answers("x", 0) == []


def test_build_cloze_blanks_from_stem_and_reference():
    blanks = build_cloze_blanks("A ____ B ____", "甲；乙")
    assert blanks == [
        {"answers": ["甲"], "case_sensitive": False},
        {"answers": ["乙"], "case_sensitive": False},
    ]
    assert build_cloze_blanks("没有标记", "甲") == []
    assert build_cloze_blanks("A ____ B ____", "只有一项") == []


def test_grade_cloze_normalizes_case_punctuation_spaces_and_aliases():
    blanks = [
        {"answers": ["Reading", "reading books"], "case_sensitive": False},
        {"answers": ["甲方案", "第一方案"]},
        {"answers": ["T"], "case_sensitive": True},
    ]
    results = grade_cloze(blanks, ["  reading。 ", "第一方案", "t"])
    assert [r["correct"] for r in results] == [True, True, False]
    assert results[0]["user"] == "reading。"
    assert results[0]["index"] == 1 and results[0]["answers"] == ["Reading", "reading books"]
    results = grade_cloze(blanks, ["READING BOOKS", "甲方案", "T"])
    assert [r["correct"] for r in results] == [True, True, True]
    # Missing answers count as not correct; empty never matches.
    results = grade_cloze(blanks[:1], [])
    assert results[0]["correct"] is False and results[0]["user"] == ""
    assert normalize_text_answer("  Hello，世界！ ") == "hello,世界"


def test_grade_cloze_skips_malformed_blank_entries():
    results = grade_cloze(
        [{"answers": ["甲"]}, {"answers": []}, "bad", {"answers": ["乙"]}], ["甲", "乙"]
    )
    assert [r["answers"] for r in results] == [["甲"], ["乙"]]


# ---------------------------------------------------------------------------
# Numeric auto-grading
# ---------------------------------------------------------------------------


def test_parse_number_and_normalization():
    assert parse_number("12.5") == 12.5
    assert parse_number(" 1,234.5 ") == 1234.5
    assert parse_number("1/4") == 0.25
    assert parse_number("3/0") is None
    assert parse_number("abc") is None
    assert parse_number("") is None
    assert normalize_numeric_answer("12.0") == "12"
    assert normalize_numeric_answer("12.50") == "12.5"
    assert normalize_numeric_answer("1,000") == "1000"


def test_grade_numeric_tolerance_unit_and_invalid_input():
    question = {"numeric_answer": "12.5", "numeric_tolerance": 0.1, "numeric_unit": "m/s"}
    assert numeric_is_configured(question)
    result = grade_numeric(question, "12.55 m/s")
    assert result["correct"] is True and result["parsed_user"] == 12.55
    result = grade_numeric(question, "12.7")
    assert result["correct"] is False
    result = grade_numeric(question, "abc")
    assert result["correct"] is False and result["parsed_user"] is None
    result = grade_numeric(question, "")
    assert result["correct"] is False
    assert format_numeric_expected(question) == "12.5 ± 0.1 m/s"
    assert format_numeric_expected({"numeric_answer": "12", "numeric_tolerance": 0, "numeric_unit": "cm"}) == "12 cm"
    assert format_numeric_expected({"numeric_answer": "50", "numeric_tolerance": 0, "numeric_unit": "%"}) == "50%"
    assert not numeric_is_configured({"numeric_answer": ""})
    assert not numeric_is_configured({"numeric_answer": "abc"})
    # Tolerance zero means exact match.
    exact = {"numeric_answer": "3.14", "numeric_tolerance": 0}
    assert grade_numeric(exact, "3.14")["correct"] is True
    assert grade_numeric(exact, "3.141")["correct"] is False


# ---------------------------------------------------------------------------
# Schema / review / parser integration
# ---------------------------------------------------------------------------


def test_schema_and_review_validate_cloze_blanks_and_numeric_fields():
    cloze = Question(
        1,
        "cloze",
        "A ____ B ____",
        reference_answer="甲；乙",
        blanks=build_cloze_blanks("A ____ B ____", "甲；乙"),
    )
    numeric = Question(
        2,
        "numeric",
        "速度为多少？",
        reference_answer="12.5 m/s",
        numeric_answer="12.5",
        numeric_tolerance=0.1,
        numeric_unit="m/s",
    )
    bank = Bank(name="自动批改", questions=[cloze, numeric]).to_dict()
    assert validate_bank(bank) == []
    assert bank["questions"][0]["blanks"][1]["answers"] == ["乙"]
    assert bank["questions"][1]["numeric_tolerance"] == 0.1
    assert "numeric" in REFERENCE_TYPES
    assert check_question(cloze) == [] and check_question(numeric) == []

    bad = Bank(name="坏数据", questions=[cloze, numeric]).to_dict()
    bad["questions"][0]["blanks"] = [{"answers": []}]
    codes = [issue.code for issue in validate_bank(bad)]
    assert "question.blank_answers" in codes

    bad = Bank(name="坏数值", questions=[numeric]).to_dict()
    bad["questions"][0]["numeric_answer"] = "not-a-number"
    bad["questions"][0]["numeric_tolerance"] = -1
    codes = [issue.code for issue in validate_bank(bad)]
    assert "question.numeric_answer_value" in codes
    assert "question.numeric_tolerance" in codes

    invalid_question = Question(3, "numeric", "题", numeric_answer="abc", numeric_tolerance=-1)
    review_codes = [issue.code for issue in check_question(invalid_question)]
    assert "numeric_answer_invalid" in review_codes
    assert "numeric_tolerance_invalid" in review_codes
    blank_bad = Question(4, "cloze", "A ____", blanks=[{"answers": []}])
    assert "blank_answers_empty" in [issue.code for issue in check_question(blank_bad)]


def test_parser_cloze_section_builds_blanks_and_numeric_header():
    result = parse(
        "第一章 填空与数值",
        "一、填空题",
        "1. 马克思主义中国化时代化是____同中国具体实际相结合、同____相结合。",
        "参考答案：马克思主义基本原理；中华优秀传统文化",
        "二、数值题",
        "1. 速度为多少？",
        "参考答案：12.5 m/s",
    )
    cloze = [q for q in result.questions if q.type == "cloze"][0]
    assert cloze.reference_answer == "马克思主义基本原理；中华优秀传统文化"
    assert len(cloze.blanks) == 2
    assert cloze.blanks[0]["answers"] == ["马克思主义基本原理"]
    assert cloze.blanks[1]["answers"] == ["中华优秀传统文化"]
    numeric = [q for q in result.questions if q.type == "numeric"][0]
    assert numeric.category == "数值题"
    assert numeric.reference_answer == "12.5 m/s"
    assert result.stats["cloze"] == 1 and result.stats["numeric"] == 1
    assert result.stats["reference_total"] == 2


def test_format_question_text_and_grade_items_keep_numeric_and_cloze_metadata():
    numeric = {
        "type": "numeric",
        "stem": "速度是多少？",
        "reference_answer": "12.5 m/s",
        "numeric_answer": "12.5",
        "numeric_tolerance": 0.1,
        "numeric_unit": "m/s",
        "bank_name": "物理",
        "answer": [],
    }
    text = format_question_text(numeric)
    assert "数值题" in text and "12.5 m/s" in text
    item = grade_items([numeric], {0: []})[0]
    assert item["type"] == "numeric"


# ---------------------------------------------------------------------------
# Learning overview / chapter stats
# ---------------------------------------------------------------------------


def test_history_overview_and_chapter_stats_use_latest_attempt(tmp_path: Path):
    store = HistoryStore(tmp_path / "history.db")
    q1 = {
        "qkey": "q1", "type": "single", "stem": "题一", "options": [], "answer": ["A"],
        "analysis": "", "chapter": "第一章", "material": "", "bank_name": "题库A",
    }
    q2 = {
        "qkey": "q2", "type": "single", "stem": "题二", "options": [], "answer": ["B"],
        "analysis": "", "chapter": "第二章", "material": "", "bank_name": "题库A",
    }
    store.record_attempt(
        "quick", ["题库A"],
        [{**q1, "user_answer": ["A"], "is_correct": True}, {**q2, "user_answer": ["A"], "is_correct": False}],
        "2026-01-01T10:00:00", "2026-01-01T10:01:00", 60,
    )
    overview = store.overview()
    assert overview == {"attempts": 1, "answered": 2, "correct": 1, "accuracy": 50, "wrong": 1}
    # Second attempt fixes q2; latest-attempt stats should reflect it.
    store.record_attempt(
        "quick", ["题库A"],
        [{**q2, "user_answer": ["B"], "is_correct": True}],
        "2026-01-01T11:00:00", "2026-01-01T11:01:00", 30,
    )
    overview = store.overview()
    assert overview == {"attempts": 2, "answered": 3, "correct": 2, "accuracy": 67, "wrong": 0}
    stats = store.chapter_stats()
    assert [(row["chapter"], row["total"], row["correct"], row["accuracy"]) for row in stats] == [
        ("第一章", 1, 1, 100),
        ("第二章", 1, 1, 100),
    ]
    store.close()


def test_subjective_deck_count_needs_work(tmp_path: Path):
    deck = SubjectiveDeck(tmp_path / "history.db")
    q1 = {"type": "subjective", "stem": "题一", "chapter": "第一章", "reference_answer": "答案"}
    q2 = {"type": "subjective", "stem": "题二", "chapter": "第一章", "reference_answer": "答案"}
    deck.rate(q1, "unknown")
    deck.rate(q2, "fuzzy")
    assert deck.count_needs_work() == 2
    deck.rate(q1, "mastered")
    assert deck.count_needs_work() == 1
    deck.close()


def test_content_font_family_for_code_and_formula_text():
    code = "public class Main {\n    public static void main(String[] args) {\n    }\n}"
    assert theme.content_font_family(code) == "Consolas"
    assert theme.content_font_family("∫ x² dx = x³/3 + C") == "Cambria Math"
    assert theme.content_font_family("普通中文题干内容") is None
    # Mixed CJK + code stays in the readable CJK UI font.
    assert theme.content_font_family("中文说明 def foo(): pass") is None
    assert theme.content_font_family("") is None


def test_no_native_messagebox_or_focus_force_remains_in_gui_source():
    gui_dir = Path(__file__).resolve().parents[1] / "src" / "lazyquiz" / "gui"
    for path in gui_dir.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "messagebox." not in text, f"{path.name} still uses native messagebox"
        assert "filedialog." not in text, f"{path.name} still uses native file dialogs"
        assert "default=messagebox" not in text, f"{path.name} still forces a dialog default button"
        assert "focus_force" not in text, f"{path.name} still force-focuses a window"
