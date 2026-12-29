import json

from lazyquiz.schema import question_key, validate_bank


def valid_bank():
    return {
        "schema_version": "1.0",
        "bank": {"name": "测试题库", "subject": "测试"},
        "questions": [
            {
                "no": 1,
                "type": "single",
                "stem": "1+1=?",
                "options": [{"key": "A", "text": "1"}, {"key": "B", "text": "2"}],
                "answer": ["B"],
                "analysis": "",
                "chapter": "",
            },
            {
                "no": 2,
                "type": "multiple",
                "stem": "偶数有？",
                "options": [
                    {"key": "A", "text": "2"},
                    {"key": "B", "text": "3"},
                    {"key": "C", "text": "4"},
                ],
                "answer": ["A", "C"],
            },
            {"no": 3, "type": "judge", "stem": "地球是圆的", "answer": ["A"]},
        ],
    }


def codes(issues):
    return [issue.code for issue in issues]


def test_valid_bank_passes():
    assert validate_bank(valid_bank()) == []


def test_top_level_errors():
    assert codes(validate_bank([])) == ["bank.not_object"]
    assert "bank.questions_missing" in codes(validate_bank({}))
    assert "bank.questions_empty" in codes(validate_bank({"questions": []}))
    assert "bank.schema_version" in codes(validate_bank({"schema_version": "2.0", "questions": []}))


def test_question_level_errors():
    bank = valid_bank()
    bank["questions"][0]["answer"] = []
    bank["questions"][1]["answer"] = ["A", "Z"]
    bank["questions"][2]["answer"] = ["C"]
    bank["questions"].append({"type": "unknown", "stem": "", "answer": [1]})
    found = codes(validate_bank(bank))
    assert "question.answer_missing" in found
    assert "question.answer_token" in found
    assert "question.judge_answer" in found
    assert "question.type" in found
    assert "question.stem" in found


def test_missing_answer_allowed_for_drafts():
    bank = valid_bank()
    bank["questions"][0]["answer"] = []
    assert validate_bank(bank, allow_missing_answers=True) == []
    assert "question.answer_missing" in codes(validate_bank(bank))


def test_option_checks():
    bank = valid_bank()
    bank["questions"][0]["options"] = [{"key": "A", "text": "1"}]
    bank["questions"][1]["options"][0]["key"] = "Z"
    bank["questions"][1]["answer"] = ["A", "C"]
    found = codes(validate_bank(bank))
    assert "question.options_count" in found
    assert "question.option_key" in found
    assert "question.answer_out_of_range" in found


def test_answer_out_of_range_and_single_count():
    bank = valid_bank()
    bank["questions"][0]["answer"] = ["A", "B"]
    bank["questions"][1]["answer"] = ["A", "D"]  # D not in options
    found = codes(validate_bank(bank))
    assert "question.single_answer" in found
    assert "question.answer_out_of_range" in found


def test_judge_options_must_be_a_b_or_omitted():
    bank = valid_bank()
    bank["questions"][2]["options"] = [
        {"key": "A", "text": "对"},
        {"key": "B", "text": "错"},
    ]
    assert validate_bank(bank) == []
    bank["questions"][2]["options"] = [
        {"key": "A", "text": "对"},
        {"key": "C", "text": "错"},
    ]
    assert "question.judge_options" in codes(validate_bank(bank))


def test_tags_and_difficulty():
    bank = valid_bank()
    bank["questions"][0]["tags"] = ["重点"]
    bank["questions"][0]["difficulty"] = 5
    assert validate_bank(bank) == []
    bank["questions"][0]["difficulty"] = 9
    bank["questions"][0]["tags"] = "not-a-list"
    found = codes(validate_bank(bank))
    assert "question.difficulty" in found
    assert "question.tags_type" in found


def test_question_key_is_stable_and_content_based():
    q1 = valid_bank()["questions"][0]
    q2 = dict(q1, no=99)
    assert question_key(q1) == question_key(q2)
    assert question_key(q1) != question_key(dict(q1, answer=["A"]))
    assert len(question_key(q1)) == 20


def test_json_roundtrip():
    from lazyquiz.schema import Bank, Option, Question

    bank = Bank(
        name="示例",
        questions=[
            Question(
                no=1,
                type="single",
                stem="题干",
                options=[Option("A", "甲"), Option("B", "乙")],
                answer=["A"],
            )
        ],
    )
    data = json.loads(json.dumps(bank.to_dict(), ensure_ascii=False))
    assert validate_bank(data) == []
    assert data["bank"]["name"] == "示例"
    assert data["questions"][0]["options"][0] == {"key": "A", "text": "甲"}
