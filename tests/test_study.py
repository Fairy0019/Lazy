import datetime as dt
import random

import pytest

from lazyquiz.schema import question_key
from lazyquiz.study import (
    StudyError,
    StudySession,
    display_answer,
    format_duration,
    grade_items,
    pick_questions,
    sample_exam,
    stored_item_to_question,
    summarize,
)


def make_q(no: int, qtype: str = "single", answer=None, *, stem: str | None = None) -> dict:
    if answer is None:
        answer = ["A"] if qtype != "multiple" else ["A", "B"]
    if qtype == "judge":
        options = [{"key": "A", "text": "对"}, {"key": "B", "text": "错"}]
    else:
        options = [
            {"key": "A", "text": f"选项A{no}"},
            {"key": "B", "text": f"选项B{no}"},
            {"key": "C", "text": f"选项C{no}"},
            {"key": "D", "text": f"选项D{no}"},
        ]
    return {
        "no": no,
        "type": qtype,
        "stem": stem or f"第{no}题",
        "options": options,
        "answer": answer,
        "analysis": "",
        "chapter": "第一章",
        "bank_name": "测试题库",
    }


def pool() -> list[dict]:
    return [make_q(1), make_q(2, "multiple"), make_q(3, "judge", ["B"]), make_q(4), make_q(5, "multiple")]


# ---------------------------------------------------------------------------
# Selection helpers
# ---------------------------------------------------------------------------


def test_pick_questions_sequential_and_count():
    items = pick_questions(pool(), "sequential", 3)
    assert [q["no"] for q in items] == [1, 2, 3]
    assert len(pick_questions(pool(), "sequential", 0)) == 5
    assert len(pick_questions(pool(), "sequential", 99)) == 5


def test_pick_questions_random_is_deterministic_with_seed():
    first = pick_questions(pool(), "random", 4, rng=random.Random(42))
    second = pick_questions(pool(), "random", 4, rng=random.Random(42))
    assert [q["no"] for q in first] == [q["no"] for q in second]
    assert len(first) == 4
    # deep copies: mutating a picked question does not touch the source pool
    original = pool()
    picked = pick_questions(original, "sequential", 1)
    picked[0]["stem"] = "changed"
    assert original[0]["stem"] == "第1题"


def test_sample_exam_filters_types_and_caps_count():
    exam = sample_exam(pool(), 2, {"multiple"}, rng=random.Random(1))
    assert len(exam) == 2
    assert all(q["type"] == "multiple" for q in exam)
    all_q = sample_exam(pool(), 99, None, rng=random.Random(1))
    assert len(all_q) == 5
    assert sample_exam(pool(), 2, {"single"}, rng=random.Random(1))  # filter works
    assert sample_exam([], 5) == []


def test_display_answer_and_duration():
    assert display_answer("judge", ["A"]) == "对"
    assert display_answer("judge", ["B"]) == "错"
    assert display_answer("single", []) == "（未作答）"
    assert display_answer("multiple", ["A", "C"]) == "A、C"
    assert format_duration(0) == "00:00"
    assert format_duration(125) == "02:05"
    assert format_duration(-5) == "00:00"


# ---------------------------------------------------------------------------
# Grading
# ---------------------------------------------------------------------------


def test_grade_items_handles_order_unanswered_and_keys():
    questions = pool()[:3]
    items = grade_items(questions, {0: ["A"], 1: ["B", "A"], 2: []})
    assert [item["is_correct"] for item in items] == [True, True, False]
    assert items[1]["user_answer"] == ["A", "B"]
    assert items[2]["user_answer"] == []
    assert items[0]["qkey"] == question_key(questions[0])
    assert items[0]["bank_name"] == "测试题库"
    assert summarize(items) == {
        "total": 3,
        "correct": 2,
        "wrong": 1,
        "answered": 2,
        "unanswered": 1,
        "score": 67,
    }


def test_stored_item_roundtrip_for_wrong_practice():
    item = grade_items([make_q(1, "judge", ["A"])], {0: ["B"]})[0]
    question = stored_item_to_question(item)
    assert question["type"] == "judge"
    assert question["answer"] == ["A"]
    assert question["qkey"] == item["qkey"]
    assert [(o["key"], o["text"]) for o in question["options"]] == [("A", "对"), ("B", "错")]


# ---------------------------------------------------------------------------
# StudySession — instant modes
# ---------------------------------------------------------------------------


def test_instant_single_submits_and_locks():
    session = StudySession(pool(), "sequential")
    assert session.is_instant
    assert session.choose(0, "B") == ["B"]
    assert session.submit_answer(0) is False
    # Once submitted, further clicks are ignored.
    assert session.choose(0, "A") == ["B"]
    assert session.is_submitted(0)
    items = session.finish()
    assert len(items) == 1
    assert items[0]["is_correct"] is False
    assert items[0]["user_answer"] == ["B"]


def test_instant_multiple_toggle_and_requires_answer():
    pool_items = [pool()[1], pool()[0]]  # multiple-choice first, single second
    session = StudySession(pool_items, "random")
    with pytest.raises(StudyError):
        session.submit_answer(0)
    assert session.choose(0, "A", toggle=True) == ["A"]
    assert session.choose(0, "C", toggle=True) == ["A", "C"]
    assert session.choose(0, "A", toggle=True) == ["C"]
    assert session.submit_answer(0) is False  # correct answer is ["A", "B"]
    # A selected but unsubmitted question is not saved on finish.
    assert session.choose(1, "B") == ["B"]
    items = session.finish()
    assert len(items) == 1
    assert items[0]["user_answer"] == ["C"]


def test_instant_multiple_correct():
    session = StudySession(pool(), "quick")
    session.choose(1, "B", toggle=True)
    session.choose(1, "A", toggle=True)
    assert session.submit_answer(1) is True
    items = session.finish()
    assert items[0]["user_answer"] == ["A", "B"]
    assert items[0]["is_correct"] is True


def test_submit_not_allowed_in_exam_and_recite():
    for mode in ("exam", "recite"):
        session = StudySession(pool(), mode)
        if mode == "exam":
            session.choose(0, "A")
            with pytest.raises(StudyError):
                session.submit_answer(0)
        else:
            with pytest.raises(StudyError):
                session.submit_answer(0)


# ---------------------------------------------------------------------------
# StudySession — exam & recite
# ---------------------------------------------------------------------------


def test_exam_selects_answers_and_finishes_all_questions():
    session = StudySession(pool()[:3], "exam", minutes=10)
    assert session.choose(0, "A") == ["A"]
    assert session.choose(0, "B") == ["B"]  # single: replaces selection
    assert session.choose(1, "A", toggle=True) == ["A"]
    assert session.choose(1, "B", toggle=True) == ["A", "B"]
    assert session.choose(1, "A", toggle=True) == ["B"]
    # question 2 left unanswered
    items = session.finish()
    assert len(items) == 3
    assert [item["is_correct"] for item in items] == [False, False, False]
    assert items[2]["user_answer"] == []
    assert session.result_summary()["unanswered"] == 1
    assert session.answered_count() == 2


def test_exam_timing_uses_absolute_deadline():
    started = dt.datetime(2026, 1, 1, 10, 0, 0)
    session = StudySession(pool(), "exam", minutes=5, started_at=started, start_ts=100.0)
    assert session.remaining_seconds(now=100.0) == 300
    assert session.remaining_seconds(now=160.5) == 240
    assert session.remaining_seconds(now=399.0) == 1
    assert session.remaining_seconds(now=400.0) == 0
    assert session.is_expired(now=399.0) is False
    assert session.is_expired(now=401.0) is True
    assert session.elapsed_seconds(now=250.9) == 150
    untimed = StudySession(pool(), "exam", minutes=0, start_ts=100.0)
    assert untimed.remaining_seconds(now=999.0) is None
    assert untimed.is_expired(now=999.0) is False
    quick = StudySession(pool(), "quick", minutes=10, start_ts=100.0)
    assert quick.remaining_seconds(now=999.0) is None


def test_recite_finish_saves_nothing_and_choose_is_ignored():
    session = StudySession(pool(), "recite")
    assert session.choose(0, "A") == []
    assert session.finish() == []
    assert session.result_summary()["total"] == 0


def test_session_finish_is_idempotent_and_blocks_further_changes():
    session = StudySession(pool(), "quick")
    session.choose(0, "A")
    session.submit_answer(0)
    first = session.finish()
    second = session.finish()
    assert first is second
    with pytest.raises(StudyError):
        session.choose(1, "A")
    with pytest.raises(StudyError):
        session.submit_answer(1)


def test_unknown_mode_and_bad_index_raise():
    with pytest.raises(StudyError):
        StudySession(pool(), "unknown")
    session = StudySession(pool(), "exam")
    with pytest.raises(StudyError):
        session.choose(99, "A")
    with pytest.raises(StudyError):
        session.choose(-1, "A")


def test_session_adds_qkey_and_judge_options():
    judge = {"no": 1, "type": "judge", "stem": "判断", "answer": ["A"]}
    session = StudySession([judge], "recite")
    question = session.questions[0]
    assert question["qkey"] == question_key(judge)
    assert [(o["key"], o["text"]) for o in question["options"]] == [("A", "对"), ("B", "错")]
