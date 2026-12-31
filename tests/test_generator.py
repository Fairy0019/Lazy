"""Tests for deterministic offline question generator (calculus pilot)."""

from __future__ import annotations

import pytest

from lazyquiz.auto_grade import parse_number
from lazyquiz.generator import (
    TEMPLATES,
    TOPICS,
    _definite_integral,
    _derivative_polynomial,
    _limit_factor,
    _limit_infinity,
    generate_questions,
    questions_to_bank_dict,
    template_catalog,
)
from lazyquiz.schema import validate_bank
from lazyquiz.study import StudySession


class FixedRng:
    def __init__(self, choices=(), ints=()):
        self.choices = list(choices)
        self.ints = list(ints)

    def choice(self, _seq):
        return self.choices.pop(0)

    def randint(self, _a, _b):
        return self.ints.pop(0)


def _answer_text(question: dict) -> str:
    key = question["answer"][0]
    return next(option["text"] for option in question["options"] if option["key"] == key)


def test_template_math_is_correct_with_fixed_parameters():
    stem, correct, extras, analysis = _limit_factor(FixedRng([2, -1]))
    assert "lim(x→2)" in stem and "x² - x - 2" in stem and "(x - 2)" in stem
    assert correct == 3 and "约去公共因式" in analysis and extras

    stem, correct, _extras, analysis = _limit_infinity(FixedRng([2, 3], [1, 2, 3, 4]))
    assert "lim(x→∞)" in stem and "6x² + x + 2" in stem and "3x² + 3x + 4" in stem
    assert correct == 2 and "6/3 = 2" in analysis

    stem, correct, _extras, analysis = _derivative_polynomial(FixedRng(ints=[2, -1, 3, -4, 2]))
    assert "f(x) = 2x³ - x² + 3x - 4" in stem
    assert "f'(2)" in stem and correct == 23 and "f'(x) = 6x² - 2x + 3" in analysis

    stem, correct, _extras, analysis = _derivative_polynomial(
        FixedRng(ints=[2, -1, 3, -4, 2]), tangent_slope=True
    )
    assert "曲线 y = 2x³ - x² + 3x - 4" in stem and "切线斜率" in stem
    assert correct == 23 and "f'(2) = 23" in analysis

    stem, correct, _extras, analysis = _definite_integral(FixedRng([3], [2, 2, -1]))
    assert "∫₀^3" in stem and "6x² + 4x - 1" in stem
    assert correct == 69 and "F(x) = 2x³ + 2x² - x" in analysis


@pytest.mark.parametrize("topic_key", [key for key, _label in TOPICS] + [None])
def test_generate_questions_schema_and_topic_filter(topic_key):
    questions = generate_questions(8, topic=topic_key, seed=7)
    assert len(questions) == 8
    stems = [q["stem"] for q in questions]
    assert len(set(stems)) == len(stems)
    label_by_key = dict(TOPICS)
    allowed_labels = (
        {label_by_key[topic_key]} if topic_key else set(label_by_key.values())
    )
    for index, question in enumerate(questions, start=1):
        assert question["no"] == index
        assert question["type"] == "single"
        assert question["answer"] and len(question["answer"]) == 1
        assert len(question["options"]) == 4
        keys = [option["key"] for option in question["options"]]
        assert keys == ["A", "B", "C", "D"]
        texts = [option["text"] for option in question["options"]]
        assert len(set(texts)) == 4
        assert question["answer"][0] in keys
        assert parse_number(_answer_text(question)) is not None
        assert question["analysis"]
        assert question["chapter"].startswith("高数 · ")
        assert any(question["chapter"].endswith(label) for label in allowed_labels)
        assert question["bank_name"].startswith("高数出题 · ")


def test_generation_is_seed_reproducible_and_covers_all_topics():
    first = generate_questions(5, seed=123)
    second = generate_questions(5, seed=123)
    assert first == second
    assert generate_questions(5, seed=124) != first
    assert {q["chapter"] for q in first} == {
        "高数 · 极限",
        "高数 · 导数与微分",
        "高数 · 定积分",
    }
    assert len(template_catalog()) == len(TEMPLATES)
    assert {item["topic"] for item in template_catalog()} == {key for key, _ in TOPICS}


def test_generated_questions_convert_to_schema_valid_bank():
    questions = generate_questions(6, seed=11)
    data = questions_to_bank_dict(questions, "高数出题测试题库")
    assert validate_bank(data) == []
    assert data["bank"]["name"] == "高数出题测试题库"
    assert len(data["questions"]) == 6
    assert all(q["type"] == "single" and len(q["options"]) == 4 for q in data["questions"])
    assert [q["no"] for q in data["questions"]] == [1, 2, 3, 4, 5, 6]
    assert questions_to_bank_dict(questions, "")["bank"]["name"] == "高数出题练习"


def test_generate_questions_rejects_bad_count_or_topic():
    with pytest.raises(ValueError):
        generate_questions(0)
    with pytest.raises(ValueError):
        generate_questions(51)
    with pytest.raises(ValueError):
        generate_questions(3, topic="unknown")


def test_generated_questions_work_with_study_session_and_grading():
    questions = generate_questions(4, seed=5)
    session = StudySession(questions, "quick")
    for index, question in enumerate(questions):
        correct_key = question["answer"][0]
        session.choose(index, correct_key)
        assert session.submit_answer(index) is True
    items = session.finish()
    assert len(items) == 4
    assert all(item["is_correct"] for item in items)
    assert all(item["bank_name"].startswith("高数出题 · ") for item in items)

    wrong_session = StudySession(generate_questions(1, seed=5), "quick")
    question = wrong_session.questions[0]
    wrong_key = next(key for key in "ABCD" if key != question["answer"][0])
    wrong_session.choose(0, wrong_key)
    assert wrong_session.submit_answer(0) is False
    wrong_items = wrong_session.finish()
    assert wrong_items[0]["is_correct"] is False
    assert wrong_items[0]["answer"] == question["answer"]
