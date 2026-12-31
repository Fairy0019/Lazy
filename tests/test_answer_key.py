import pytest

from lazyquiz.answer_key import parse_key_table, scan_key_line


def entries(line: str):
    scan = scan_key_line(line)
    assert scan is not None
    return scan.entries


def test_pair_answers():
    assert entries("1.A 2.B 3.C") == [(1, "A"), (2, "B"), (3, "C")]
    assert entries("1、A 2、B") == [(1, "A"), (2, "B")]
    assert entries("1) A 2) B") == [(1, "A"), (2, "B")]
    assert entries("1.A2.B3.C") == [(1, "A"), (2, "B"), (3, "C")]


def test_multiple_choice_pair_answers():
    assert entries("1.AB 2.BC 3.ACD") == [(1, "AB"), (2, "BC"), (3, "ACD")]
    assert entries("1、AB 2、BC") == [(1, "AB"), (2, "BC")]


def test_range_answers():
    assert entries("1-5 DCBAA 6-8 ABC") == [
        (1, "D"),
        (2, "C"),
        (3, "B"),
        (4, "A"),
        (5, "A"),
        (6, "A"),
        (7, "B"),
        (8, "C"),
    ]
    assert entries("1~3：ABC") == [(1, "A"), (2, "B"), (3, "C")]
    assert entries("1—5 A B C D A") == [(1, "A"), (2, "B"), (3, "C"), (4, "D"), (5, "A")]


def test_prefixed_and_pipe_separated_answers():
    assert entries("答案：1.B 2.A") == [(1, "B"), (2, "A")]
    assert entries("参考答案：1-3 ABC") == [(1, "A"), (2, "B"), (3, "C")]
    assert entries("一、单选题答案：1.A 2.B") == [(1, "A"), (2, "B")]
    assert entries("1.A|2.B|3.C") == [(1, "A"), (2, "B"), (3, "C")]


def test_grouped_section_answer_line_and_score_note():
    scan = scan_key_line("一、单项选择题：1. B　2. A（每小题 3 分）")
    assert scan is not None
    assert scan.entries == [(1, "B"), (2, "A")]
    assert scan.section_type == "single"
    scan = scan_key_line("二、多项选择题：1. AB 2. CD（共 10 分）")
    assert scan is not None and scan.entries == [(1, "AB"), (2, "CD")]
    assert scan.section_type == "multiple"


def test_judge_tokens_in_answer_key():
    assert entries("1.对 2.错") == [(1, "对"), (2, "错")]
    assert entries("1.√ 2.×") == [(1, "√"), (2, "×")]
    assert entries("1.正确 2.错误") == [(1, "正确"), (2, "错误")]


def test_typo_variant_number_letter_dot():
    # Seen in real banks: "17B." instead of "17.B".
    assert entries("1.A 2.B 16.D 17B. 18.C 19.A") == [
        (1, "A"),
        (2, "B"),
        (16, "D"),
        (17, "B"),
        (18, "C"),
        (19, "A"),
    ]


@pytest.mark.parametrize(
    "line",
    [
        "1. 下列属于单选题的是",
        "一、单选题",
        "1.5倍速是什么",
        "A. 甲 B. 乙",
        "1.A 2.B 答案",
        "2023年考试题",
        "（1）A",
        "",
    ],
)
def test_non_key_lines_are_rejected(line):
    assert scan_key_line(line) is None


def test_invalid_range_is_reported_not_raised():
    scan = scan_key_line("1-5 ABC")
    assert scan is not None
    assert scan.entries == []
    assert scan.invalid_ranges == ["1-5 ABC"]


def test_table_grid():
    rows = [["题号", "1", "2", "3"], ["答案", "A", "B", "C"]]
    assert parse_key_table(rows) == [(1, "A"), (2, "B"), (3, "C")]


def test_table_range_grid():
    rows = [["题号", "1-3", "4-5"], ["答案", "ABC", "DE"]]
    assert parse_key_table(rows) == [(1, "A"), (2, "B"), (3, "C"), (4, "D"), (5, "E")]


def test_table_two_columns():
    rows = [["1", "A"], ["2", "B"]]
    assert parse_key_table(rows) == [(1, "A"), (2, "B")]


def test_question_table_is_not_mistaken_for_answer_table():
    rows = [["1", "题干一", "A"], ["2", "题干二", "B"]]
    assert parse_key_table(rows) is None
