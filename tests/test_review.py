import json
from pathlib import Path

import pytest

from lazyquiz.diagnostics import Issue
from lazyquiz.pipeline import ExtractionResult
from lazyquiz.review import ReviewSession, SaveValidationError, check_question
from lazyquiz.schema import Bank, Option, Question, validate_bank


def make_result() -> ExtractionResult:
    questions = [
        Question(
            no=1,
            type="single",
            stem="第一题",
            options=[Option("A", "甲"), Option("B", "乙")],
            answer=["A"],
        ),
        Question(
            no=2,
            type="single",
            stem="缺答案的第二题",
            options=[Option("A", "甲"), Option("B", "乙"), Option("C", "丙")],
            answer=[],
        ),
        Question(
            no=3,
            type="judge",
            stem="判断题",
            options=[Option("A", "对"), Option("B", "错")],
            answer=["A"],
        ),
    ]
    bank = Bank(name="测试题库", questions=questions, source_file="测试.docx")
    issues = [
        Issue(code="type_adjusted", message="第 1 题所在题型小节与答案不符，已按答案判定为多选题，请核对", question_no=1),
        Issue(code="missing_answer", message="第 2 题未找到答案", question_no=2),
        Issue(code="reader_warning", message="第 9 页可能是扫描页", question_no=None),
    ]
    return ExtractionResult(
        bank=bank,
        issues=issues,
        stats={"total": 3},
        source_path=str(Path("C:/题库/测试.docx")),
        format="docx",
    )


def codes(issues):
    return [issue.code for issue in issues]


def test_session_starts_with_original_advisory_and_document_issues():
    session = ReviewSession(make_result())
    assert session.stats()["total"] == 3
    assert session.stats()["missing_answers"] == 1
    assert session.stats()["flagged_questions"] == 2
    # Document-level warning + type_adjusted advisory + recomputed missing answer.
    assert codes(session.issues()) == ["reader_warning", "type_adjusted", "missing_answer"]
    assert session.content_issues_for(1)[0].code == "missing_answer"
    assert session.has_advisory(0)


def test_fixing_missing_answer_resolves_issue_and_acknowledging_hides_advisory():
    session = ReviewSession(make_result())
    session.questions[1].answer = ["B"]
    assert codes(session.issues()) == ["reader_warning", "type_adjusted"]
    assert session.stats()["missing_answers"] == 0
    assert session.stats()["flagged_questions"] == 1

    session.acknowledge(0)
    assert session.is_acknowledged(0)
    assert codes(session.issues()) == ["reader_warning"]
    assert session.stats()["flagged_questions"] == 0


def test_acknowledging_does_not_hide_content_issues():
    session = ReviewSession(make_result())
    session.acknowledge(1)
    assert codes(session.issues_for(1)) == ["missing_answer"]


def test_advisory_type_note_disappears_when_user_changes_type():
    session = ReviewSession(make_result())
    session.change_type(0, "multiple")
    assert codes(session.issues_for(0)) == []
    assert not session.has_advisory(0)


def test_batch_acknowledge_all_skips_content_issues():
    session = ReviewSession(make_result())
    assert session.advisory_acknowledgeable() == [0]
    assert session.acknowledge_all_advisories() == 1
    assert session.is_acknowledged(0)
    assert codes(session.issues()) == ["reader_warning", "missing_answer"]
    assert session.advisory_acknowledgeable() == []
    assert session.acknowledge_all_advisories() == 0


def test_batch_set_chapter_and_change_types():
    session = ReviewSession(make_result())
    assert session.dirty is False
    assert session.set_chapter_for([0, 1, 1, 99], " 新章节 ") == 2
    assert [q.chapter for q in session.questions[:2]] == ["新章节", "新章节"]
    assert session.dirty is True
    assert session.set_chapter_for([0], "新章节") == 0

    assert session.change_type_for([0, 2], "single") == 1
    assert session.questions[0].type == "single"
    assert session.questions[2].type == "single"
    assert session.change_type_for([0], "bogus") == 0
    assert session.change_type_for([1, 1], "judge") == 1
    assert session.questions[1].type == "judge"
    assert session.questions[1].answer == []


def test_clearing_answer_reports_missing_answer():
    session = ReviewSession(make_result())
    session.questions[0].answer = []
    assert "missing_answer" in codes(session.issues_for(0))


def test_check_question_detects_option_problems():
    question = Question(
        no=4,
        type="multiple",
        stem="多选题",
        options=[Option("A", "甲"), Option("A", "重复"), Option("B", "")],
        answer=["A", "D"],
    )
    found = codes(check_question(question))
    assert "duplicate_option_key" in found
    assert "empty_option_text" in found
    assert "answer_not_in_options" in found


def test_switching_to_single_truncates_multiple_answers():
    session = ReviewSession(make_result())
    session.change_type(0, "multiple")
    session.questions[0].answer = ["A", "B"]
    session.change_type(0, "single")
    assert session.questions[0].answer == ["A"]


def test_switching_to_judge_resets_options_and_unusable_answers():
    session = ReviewSession(make_result())
    session.questions[0].answer = ["C"]
    session.change_type(0, "judge")
    question = session.questions[0]
    assert question.type == "judge"
    assert [(o.key, o.text) for o in question.options] == [("A", "对"), ("B", "错")]
    assert question.answer == []
    assert "missing_answer" in codes(session.issues_for(0))


def test_switching_from_judge_back_keeps_editable_options():
    session = ReviewSession(make_result())
    session.change_type(2, "single")
    question = session.questions[2]
    assert question.type == "single"
    assert [(o.key, o.text) for o in question.options] == [("A", "对"), ("B", "错")]
    assert question.answer == ["A"]


def test_save_blocks_on_structural_errors():
    session = ReviewSession(make_result())
    session.questions[0].options = [Option("A", "甲")]  # now only one option
    with pytest.raises(SaveValidationError) as excinfo:
        session.save("unused.json")
    assert any(issue.code == "question.options_count" for issue in excinfo.value.issues)


def test_save_allows_missing_answers_as_draft(tmp_path: Path):
    session = ReviewSession(make_result())
    session.dirty = True
    target = session.save(tmp_path / "draft.json")
    assert target.exists()
    assert not session.dirty
    data = json.loads(target.read_text(encoding="utf-8"))
    assert data["bank"]["name"] == "测试题库"
    assert data["questions"][1]["answer"] == []
    # Draft passes structure-only validation, but strict validation flags missing answer.
    assert validate_bank(data, allow_missing_answers=True) == []
    assert any(i.code == "question.answer_missing" for i in validate_bank(data))


def test_save_after_fixes_produces_strictly_valid_bank(tmp_path: Path):
    session = ReviewSession(make_result())
    session.questions[1].answer = ["C"]
    session.acknowledge(0)
    target = session.save(tmp_path / "final.json")
    data = json.loads(target.read_text(encoding="utf-8"))
    assert validate_bank(data) == []
    assert data["questions"][1]["answer"] == ["C"]


def test_name_change_and_default_output_path():
    session = ReviewSession(make_result())
    assert session.default_output_path().name == "测试.lazy.json"
    session.set_name("  新名字  ")
    assert session.name == "新名字"
    session.set_name("   ")
    assert session.name == "测试"


def test_document_issue_without_question_is_kept():
    session = ReviewSession(make_result())
    doc_issues = [i for i in session.issues() if i.question_no is None]
    assert len(doc_issues) == 1
    assert doc_issues[0].code == "reader_warning"
    assert session.stats()["doc_issues"] == 1
