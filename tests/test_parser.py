from helpers import TableBlock, blocks
from lazyquiz.documents.ir import Document
from lazyquiz.parser import parse_document


def parse(*lines: str):
    return parse_document(blocks(*lines))


def codes(result):
    return [issue.code for issue in result.issues]


def qs(result):
    return [(q.type, q.stem, q.answer) for q in result.questions]


# ---------------------------------------------------------------------------
# Inline answers and basic structure
# ---------------------------------------------------------------------------


def test_inline_answers_with_sections_and_analysis():
    result = parse(
        "第一章 导论",
        "一、单选题",
        "1. 第一题题干（  ）。",
        "A. 选项甲",
        "B. 选项乙",
        "C. 选项丙",
        "D. 选项丁",
        "答案：C",
        "解析：因为如此。",
        "2. 第二题题干（  ）。",
        "A. 甲 B. 乙 C. 丙 D. 丁",
        "答案：B",
        "二、多选题",
        "1. 多选一题（  ）。",
        "A. 甲",
        "B. 乙",
        "C. 丙",
        "D. 丁",
        "答案：ABD",
        "三、判断题",
        "1. 地球是圆的。",
        "答案：对",
        "2. 太阳从西边升起。",
        "答案：×",
    )
    assert result.issues == []
    assert len(result.questions) == 5
    assert [q.no for q in result.questions] == [1, 2, 3, 4, 5]
    assert all(q.chapter == "第一章 导论" for q in result.questions)

    q1, q2, q3, q4, q5 = result.questions
    assert (q1.type, q1.answer, q1.analysis) == ("single", ["C"], "因为如此。")
    assert [o.key for o in q1.options] == ["A", "B", "C", "D"]
    assert q2.answer == ["B"]
    assert [o.text for o in q2.options] == ["甲", "乙", "丙", "丁"]
    assert q3.type == "multiple" and q3.answer == ["A", "B", "D"]
    assert q4.type == "judge" and q4.answer == ["A"]
    assert [(o.key, o.text) for o in q4.options] == [("A", "对"), ("B", "错")]
    assert q5.type == "judge" and q5.answer == ["B"]
    assert result.stats["single"] == 2
    assert result.stats["multiple"] == 1
    assert result.stats["judge"] == 2
    assert result.stats["missing_answers"] == 0


def test_inline_fullwidth_options_in_stem_and_bracket_answers():
    result = parse(
        "一、单项选择题（30题）",
        "1．货币在执行价值尺度职能时（ ）。A．需要现实货币  B．只需观念上的货币  C．必须是金属货币  D．必须是纸币",
        "【答案】B",
        "2．货币作为交换媒介，克服了物物交换的（ ）。A．价值矛盾  B．双重巧合难题  C．信用风险  D．通胀风险",
        "【答案】B。货币解决双重巧合问题。",
        "二、多项选择题",
        "3．商业银行的资产业务包括（ ）。A．贷款 B．票据贴现 C．证券投资 D．存款",
        "【答案】ABC。存款是负债业务。",
        "三、判断题",
        "4．纸币本身具有价值。",
        "【答案】错。纸币本身无价值。",
    )
    assert result.issues == []
    assert [q.type for q in result.questions] == ["single", "single", "multiple", "judge"]
    assert [q.stem for q in result.questions[:3]] == [
        "货币在执行价值尺度职能时（ ）。",
        "货币作为交换媒介，克服了物物交换的（ ）。",
        "商业银行的资产业务包括（ ）。",
    ]
    assert [(o.key, o.text) for o in result.questions[0].options] == [
        ("A", "需要现实货币"),
        ("B", "只需观念上的货币"),
        ("C", "必须是金属货币"),
        ("D", "必须是纸币"),
    ]
    assert [q.answer for q in result.questions] == [["B"], ["B"], ["A", "B", "C"], ["B"]]
    assert result.questions[1].analysis == "货币解决双重巧合问题。"
    assert result.questions[2].analysis == "存款是负债业务。"
    assert result.questions[3].analysis == "纸币本身无价值。"


def test_exam_paper_answers_grouped_by_section_and_paper():
    from helpers import blocks
    from lazyquiz.parser import parse_document

    result = parse_document(
        blocks(
            "《金融学》期末考试（闭卷）试卷A",
            "一、单项选择题（每小题 3 分）",
            "1. 第一题（ ）。",
            "A. 甲",
            "B. 乙",
            "2. 第二题（ ）。",
            "A. 丙",
            "B. 丁",
            "二、填空题（每小题 3 分）",
            "1. 货币制度包括＿＿＿＿。",
            "2. 信用具有＿＿＿＿和收益性。",
            "三、计算题（每小题 10 分）",
            "1. 计算第一题。",
            "2. 计算第二题。",
            "参考答案与评分要点",
            "一、单项选择题：1. B　2. A（每小题 3 分）",
            "二、填空题：1. 准备制度　2. 流动性（每小题 3 分）",
            "三、1.（10 分）第一题答案是 42。",
            "三、2.（10 分）第二题答案是 43。",
            "《金融学》期末考试（闭卷）试卷B",
            "一、单项选择题（每小题 3 分）",
            "1. 第三题（ ）。",
            "A. 戊",
            "B. 己",
            "参考答案与评分要点",
            "一、单项选择题：1. A（每小题 3 分）",
        )
    )
    assert result.issues == []
    questions = result.questions
    single = [q for q in questions if q.type == "single"]
    assert [q.answer for q in single] == [["B"], ["A"], ["A"]]
    assert [q.chapter for q in single] == [
        "《金融学》期末考试（闭卷）试卷A",
        "《金融学》期末考试（闭卷）试卷A",
        "《金融学》期末考试（闭卷）试卷B",
    ]
    cloze = [q for q in questions if q.type == "cloze"]
    assert [q.reference_answer for q in cloze] == ["准备制度", "流动性"]
    calc = [q for q in questions if q.type == "reference"]
    assert [q.reference_answer for q in calc] == ["第一题答案是 42。", "第二题答案是 43。"]
    assert all(q.category == "计算题" for q in calc)
    assert all(q.reference_answer for q in questions if q.type in ("cloze", "reference"))


def test_option_parser_does_not_split_lowercase_code_variables_and_bracket_answer_note():
    result = parse(
        "一、单选题",
        "1. 下列方法声明不合法的是（  ）。",
        "A. float play() { return 1; }",
        "B. void play(int d, e) { }",
        "C. double play(int d) { return 2.0; }",
        "D. int play(int r) { return 1; }",
        "【答案】B（提示：C、D 也不合法）",
        "2. 下列方法可读字符串的是（  ）。",
        "A. read()",
        "B. next()",
        "C. readLine()",
        "D. console()",
        "【答案】B（提示：B、C、D 均可读取字符串）",
    )
    assert result.issues == []
    q1, q2 = result.questions
    assert [o.text for o in q1.options] == [
        "float play() { return 1; }",
        "void play(int d, e) { }",
        "double play(int d) { return 2.0; }",
        "int play(int r) { return 1; }",
    ]
    assert q1.answer == ["B"] and q2.answer == ["B"]
    assert "提示：" in q1.analysis and "提示：" in q2.analysis


def test_numbered_definition_lines_skipped_but_quoted_stem_kept():
    result = parse(
        "第一章 复习提纲",
        "1．货币：从商品世界分离出来的、固定充当一般等价物的特殊商品。",
        "2．格雷欣法则：实际价值高的良币被收藏、劣币充斥市场。",
        "3．马克思说：“社会生活在本质上是实践的。”这一命题的主要含义是（ ）。",
        "A. 甲",
        "B. 乙",
        "答案：A",
    )
    assert result.issues == []
    assert len(result.questions) == 1
    assert "马克思说" in result.questions[0].stem
    assert result.questions[0].answer == ["A"]


def test_end_of_document_answer_table_with_chapter_and_type_scopes():
    result = parse(
        "第一章 导论",
        "一、单选题",
        "1. 甲题（  ）。",
        "A. 一",
        "B. 二",
        "2. 乙题（  ）。",
        "A. 一",
        "B. 二",
        "二、多选题",
        "1. 丙题（  ）。",
        "A. 一",
        "B. 二",
        "C. 三",
        "第二章 新时代",
        "一、单选题",
        "1. 丁题（  ）。",
        "A. 一",
        "B. 二",
        "2. 戊题（  ）。",
        "A. 一",
        "B. 二",
        "参考答案",
        "第一章",
        "一、单选题",
        "1.A 2.B",
        "二、多选题",
        "1.ABC",
        "第二章",
        "一、单选题",
        "1.B 2.A",
    )
    assert result.issues == []
    assert [q.stem for q in result.questions] == ["甲题（ ）。", "乙题（ ）。", "丙题（ ）。", "丁题（ ）。", "戊题（ ）。"]
    assert [q.answer for q in result.questions] == [["A"], ["B"], ["A", "B", "C"], ["B"], ["A"]]
    assert [q.chapter for q in result.questions] == [
        "第一章 导论",
        "第一章 导论",
        "第一章 导论",
        "第二章 新时代",
        "第二章 新时代",
    ]
    # No phantom questions from the answer section.
    assert result.stats["total"] == 5


def test_chapter_end_answer_table_with_header_keeps_chapter_context():
    result = parse(
        "第一章 导论",
        "一、单选题",
        "1. 题一（  ）。",
        "A. 甲",
        "B. 乙",
        "参考答案",
        "一、单选题",
        "1.A",
        "第二章 新时代",
        "一、单选题",
        "1. 题二（  ）。",
        "A. 甲",
        "B. 乙",
        "参考答案",
        "一、单选题",
        "1.B",
    )
    assert result.issues == []
    assert [q.chapter for q in result.questions] == ["第一章 导论", "第二章 新时代"]
    assert [q.answer for q in result.questions] == [["A"], ["B"]]


def test_implicit_chapter_end_answer_line_without_header():
    result = parse(
        "第一章 导论",
        "一、单选题",
        "1. 题一（  ）。",
        "A. 甲",
        "B. 乙",
        "答案：1.B 2.A",
        "2. 题二（  ）。",
        "A. 甲",
        "B. 乙",
        "第二章 新时代",
        "一、单选题",
        "1. 题三（  ）。",
        "A. 甲",
        "B. 乙",
        "答案：1.A",
    )
    # "答案：1.B 2.A" follows question 1 but is a key line for 1-2.
    assert result.issues == []
    assert [q.stem for q in result.questions] == ["题一（ ）。", "题二（ ）。", "题三（ ）。"]
    assert [q.answer for q in result.questions] == [["B"], ["A"], ["A"]]


def test_range_answer_key_at_end_without_chapter_headings():
    result = parse(
        "一、单选题",
        "1. 题一（  ）。",
        "A. 甲",
        "B. 乙",
        "2. 题二（  ）。",
        "A. 甲",
        "B. 乙",
        "3. 题三（  ）。",
        "A. 甲",
        "B. 乙",
        "参考答案",
        "1-3 BBA",
    )
    assert result.issues == []
    assert [q.answer for q in result.questions] == [["B"], ["B"], ["A"]]


def test_global_answer_table_without_headings_serves_earlier_chapters_when_numbering_is_continuous():
    result = parse(
        "第一章 导论",
        "一、单选题",
        "1. 甲题（  ）。",
        "A. 一",
        "B. 二",
        "第二章 新时代",
        "一、单选题",
        "2. 乙题（  ）。",
        "A. 一",
        "B. 二",
        "参考答案",
        "1.A 2.B",
    )
    assert result.issues == []
    assert [q.answer for q in result.questions] == [["A"], ["B"]]


def test_judge_answer_variants_in_judge_section():
    result = parse(
        "一、判断题",
        "1. 题一。",
        "答案：√",
        "2. 题二。",
        "答案：错误",
        "3. 题三。",
        "答案：T",
        "4. 题四。",
        "答案：F",
        "5. 题五。",
        "答案：A",
        "6. 题六。",
        "答案：×",
    )
    assert result.issues == []
    assert all(q.type == "judge" for q in result.questions)
    assert [q.answer for q in result.questions] == [["A"], ["B"], ["A"], ["B"], ["A"], ["B"]]


def test_judge_inferred_without_section_header():
    result = parse("1. 这句话是对的。", "答案：对")
    assert result.issues == []
    assert result.questions[0].type == "judge"
    assert result.questions[0].answer == ["A"]
    assert [(o.key, o.text) for o in result.questions[0].options] == [("A", "对"), ("B", "错")]


def test_multiple_choice_adjusts_mislabeled_single_section_with_warning():
    result = parse(
        "一、单选题",
        "1. 题（  ）。",
        "A. 甲",
        "B. 乙",
        "C. 丙",
        "答案：AB",
    )
    assert codes(result) == ["type_adjusted"]
    assert result.questions[0].type == "multiple"
    assert result.questions[0].answer == ["A", "B"]


def test_missing_answer_is_reported_and_question_is_kept():
    result = parse(
        "一、单选题",
        "1. 题一（  ）。",
        "A. 甲",
        "B. 乙",
        "2. 题二（  ）。",
        "A. 甲",
        "B. 乙",
        "答案：B",
    )
    assert codes(result) == ["missing_answer"]
    assert result.issues[0].question_no == 1
    assert result.questions[0].answer == []
    assert result.questions[1].answer == ["B"]
    assert result.stats["missing_answers"] == 1
    assert result.stats["answered"] == 1


def test_answer_not_in_options_reports_warning():
    result = parse(
        "一、单选题",
        "1. 题（  ）。",
        "A. 甲",
        "B. 乙",
        "答案：D",
    )
    assert codes(result) == ["answer_not_in_options"]
    assert result.questions[0].answer == []


def test_multiline_stem_option_and_analysis_continuation():
    result = parse(
        "一、单选题",
        "1. 第一行题干",
        "第二行继续",
        "A. 选项第一行",
        "选项继续",
        "B. 乙",
        "答案：A",
        "解析：解析第一行",
        "解析第二行",
    )
    assert result.issues == []
    question = result.questions[0]
    assert question.stem == "第一行题干第二行继续"
    assert [(o.key, o.text) for o in question.options] == [("A", "选项第一行选项继续"), ("B", "乙")]
    assert question.analysis == "解析第一行\n解析第二行"


def test_inline_answer_and_analysis_on_same_line():
    result = parse(
        "一、单选题",
        "1. 题（  ）。",
        "A. 甲",
        "B. 乙",
        "答案：B 解析：因为 B 正确。",
    )
    assert result.issues == []
    q = result.questions[0]
    assert q.answer == ["B"]
    assert q.analysis == "因为 B 正确。"


def test_bracket_answer_and_analysis_styles():
    result = parse(
        "一、单选题",
        "1. 题一（  ）。",
        "A. 甲",
        "B. 乙",
        "【答案】A",
        "【解析】解析内容。",
    )
    assert result.issues == []
    assert result.questions[0].answer == ["A"]
    assert result.questions[0].analysis == "解析内容。"


def test_question_number_formats_and_option_forms():
    result = parse(
        "一、单选题",
        "第1题：第一题？",
        "（A）甲",
        "（B）乙",
        "答案：A",
        "2、第二题？",
        "A、甲",
        "B、乙",
        "答案：B",
        "3）第三题？",
        "A）甲",
        "B）乙",
        "答案：A",
    )
    assert result.issues == []
    assert [q.stem for q in result.questions] == ["第一题？", "第二题？", "第三题？"]
    assert [q.answer for q in result.questions] == [["A"], ["B"], ["A"]]


def test_bare_option_letter_line_continues_on_next_line():
    result = parse(
        "一、单选题",
        "1. 题（  ）。",
        "A.",
        "选项内容甲",
        "B.",
        "选项内容乙",
        "答案：B",
    )
    assert result.issues == []
    assert [o.text for o in result.questions[0].options] == ["选项内容甲", "选项内容乙"]


def test_table_answer_key_grid():
    document = Document(
        blocks=[
            *blocks(
                "一、单选题",
                "1. 题一（  ）。",
                "A. 甲",
                "B. 乙",
                "2. 题二（  ）。",
                "A. 甲",
                "B. 乙",
                "3. 题三（  ）。",
                "A. 甲",
                "B. 乙",
            ).blocks,
            TableBlock(rows=[["题号", "1", "2", "3"], ["答案", "A", "B", "A"]]),
        ]
    )
    result = parse_document(document)
    assert result.issues == []
    assert [q.answer for q in result.questions] == [["A"], ["B"], ["A"]]
    assert result.stats["key_tables"] == 1


def test_table_answer_key_row_pairs():
    document = Document(
        blocks=[
            *blocks(
                "一、单选题",
                "1. 题一（  ）。",
                "A. 甲",
                "B. 乙",
                "2. 题二（  ）。",
                "A. 甲",
                "B. 乙",
            ).blocks,
            TableBlock(rows=[["1.A", "2.B"]]),
        ]
    )
    result = parse_document(document)
    assert result.issues == []
    assert [q.answer for q in result.questions] == [["A"], ["B"]]


def test_prefixed_answer_key_line_with_single_pair():
    result = parse(
        "一、单选题",
        "1. 题一（  ）。",
        "A. 甲",
        "B. 乙",
        "答案：1.B",
    )
    assert result.issues == []
    assert result.questions[0].answer == ["B"]


def test_duplicate_conflicting_answer_keys_are_reported():
    result = parse(
        "一、单选题",
        "1. 题一（  ）。",
        "A. 甲",
        "B. 乙",
        "参考答案",
        "1.A",
        "1.B",
    )
    assert "duplicate_answer_key" in codes(result)


def test_questions_with_types_inferred_from_answer_tokens():
    result = parse(
        "1. 题一（  ）。",
        "A. 甲",
        "B. 乙",
        "C. 丙",
        "答案：AB",
        "2. 题二（  ）。",
        "A. 甲",
        "B. 乙",
        "C. 丙",
        "答案：C",
    )
    assert result.issues == []
    assert result.questions[0].type == "multiple"
    assert result.questions[1].type == "single"


def test_analysis_lines_starting_with_option_letters_are_not_options():
    result = parse(
        "一、单选题",
        "1. 题（  ）。",
        "A. 甲",
        "B. 乙",
        "C. 丙",
        "答案：A",
        "解析：",
        "A. 甲说法正确，符合题意。",
        "B. 乙说法错误。",
    )
    assert result.issues == []
    q = result.questions[0]
    assert [o.key for o in q.options] == ["A", "B", "C"]
    assert q.analysis == "A. 甲说法正确，符合题意。\nB. 乙说法错误。"


def test_zhuan_ti_chapter_heading():
    result = parse(
        "专题一 新时代坚持和发展中国特色社会主义",
        "一、单选题",
        "1. 题（  ）。",
        "A. 甲",
        "B. 乙",
        "答案：A",
    )
    assert result.issues == []
    assert result.questions[0].chapter == "专题一 新时代坚持和发展中国特色社会主义"


def test_answer_header_with_parenthetical_note():
    result = parse(
        "一、单选题",
        "1. 题（  ）。",
        "A. 甲",
        "B. 乙",
        "参考答案（附解析）",
        "1.B",
    )
    assert result.issues == []
    assert result.questions[0].answer == ["B"]


def test_inline_answer_with_trailing_annotation():
    result = parse(
        "一、单选题",
        "1. 题一（  ）。",
        "A. 甲",
        "B. 乙",
        "答案：A（正确）",
        "2. 题二（  ）。",
        "A. 甲",
        "B. 乙",
        "答案：B。",
    )
    assert result.issues == []
    assert [q.answer for q in result.questions] == [["A"], ["B"]]


def test_chapter_key_normalises_numerals_and_titles():
    from lazyquiz.parser import chapter_key

    assert chapter_key("第一章 导论") == chapter_key("第一章") == chapter_key("第1章") == "第1章"
    assert chapter_key("专题一 新时代") == chapter_key("专题1") == "专题1"
    assert chapter_key("导论 部分") == "导论"
    assert chapter_key("第二十三讲") == "第23讲"
    assert chapter_key("第一百零五课") == "第105课"
    assert chapter_key(None) is None


def test_chapter_and_answer_heading_with_different_numeral_styles():
    result = parse(
        "第1章 测试",
        "一、单选题",
        "1. 题一（  ）。",
        "A. 甲",
        "B. 乙",
        "第二章 其它",
        "一、单选题",
        "1. 题二（  ）。",
        "A. 甲",
        "B. 乙",
        "参考答案",
        "第一章",
        "一、单选题",
        "1.A",
        "第二章",
        "一、单选题",
        "1.B",
    )
    assert result.issues == []
    assert [q.chapter for q in result.questions] == ["第1章 测试", "第二章 其它"]
    assert [q.answer for q in result.questions] == [["A"], ["B"]]


def test_section_unit_chapter_heading_is_recognised():
    result = parse(
        "第一节 概述",
        "一、单选题",
        "1. 题（  ）。",
        "A. 甲",
        "B. 乙",
        "答案：A",
    )
    assert result.issues == []
    assert result.questions[0].chapter == "第一节 概述"


def test_sentence_starting_with_lesson_word_is_not_a_chapter():
    result = parse(
        "第一节课我们学习了三个重要概念。",
        "1. 题（  ）。",
        "A. 甲",
        "B. 乙",
        "答案：A",
    )
    assert result.issues == []
    assert result.questions[0].chapter == ""


def test_year_like_line_is_not_a_question_start():
    result = parse(
        "一、单选题",
        "2023.年期末考试说明",
        "1. 真正的题目（  ）。",
        "A. 甲",
        "B. 乙",
        "答案：A",
    )
    assert result.issues == []
    assert [q.stem for q in result.questions] == ["真正的题目（ ）。"]


def test_options_without_any_delimiter():
    result = parse(
        "一、单选题",
        "1. 十月革命一声炮响，给中国送来了（  ）。",
        "A鸦片战争",
        "B新文化运动",
        "C五四运动",
        "D十月革命",
        "2. 下列属于正确选项的是（  ）。",
        "A“三个代表”重要思想",
        "B科学发展观",
        "答案：1.D 2.A",
    )
    assert result.issues == []
    assert [(o.key, o.text) for o in result.questions[0].options] == [
        ("A", "鸦片战争"),
        ("B", "新文化运动"),
        ("C", "五四运动"),
        ("D", "十月革命"),
    ]
    assert [(o.key, o.text) for o in result.questions[1].options] == [
        ("A", "“三个代表”重要思想"),
        ("B", "科学发展观"),
    ]
    assert [q.answer for q in result.questions] == [["D"], ["A"]]


def test_question_stem_starting_with_year_is_not_a_decimal():
    result = parse(
        "一、单选题",
        "1. 第一题（  ）。",
        "A. 甲",
        "B. 乙",
        "2.1938年在党的六届六中全会上作报告的是（  ）。",
        "A. 甲",
        "B. 乙",
        "11.20世纪50年代末提出的思想是（  ）。",
        "A. 甲",
        "B. 乙",
        "参考答案",
        "1.A 2.B 11.A",
    )
    assert result.issues == []
    assert [q.stem for q in result.questions] == [
        "第一题（ ）。",
        "1938年在党的六届六中全会上作报告的是（ ）。",
        "20世纪50年代末提出的思想是（ ）。",
    ]
    assert [q.answer for q in result.questions] == [["A"], ["B"], ["A"]]
    from lazyquiz.patterns import match_question_start

    assert match_question_start("1.5倍速是什么") is None


def test_question_number_glued_to_stem_after_options():
    result = parse(
        "一、多选题",
        "1. 毛泽东思想的科学内涵是（  ）",
        "A. 甲",
        "B. 乙",
        "C. 丙",
        "D. 丁",
        "2标志着毛泽东思想开始萌芽的著作有（  ）",
        "A. 《星星之火，可以燎原》",
        "B. 《中国社会各阶级的分析》",
        "C. 《反对本本主义》",
        "D. 《湖南农民运动考察报告》",
        "参考答案",
        "1.ABC 2.BD",
    )
    assert result.issues == []
    assert [q.stem for q in result.questions] == [
        "毛泽东思想的科学内涵是（ ）",
        "标志着毛泽东思想开始萌芽的著作有（ ）",
    ]
    assert [q.answer for q in result.questions] == [["A", "B", "C"], ["B", "D"]]


def test_subjective_sections_become_reference_cards_and_are_not_objective_questions():
    result = parse(
        "导论 测试章节",
        "一、选择题",
        "（一）单选题",
        "1. 客观题一（  ）。",
        "A. 甲",
        "B. 乙",
        "C. 丙",
        "D. 丁",
        "二、主观题",
        "1. 主观题一是什么？",
        "答案要点：",
        "（1）要点一；",
        "2. 主观题二是什么？",
        "一、选择题",
        "（一）单选题",
        "1.B",
        "（二）多选题",
        "1.AB",
        "二、主观题",
        "1. 主观题一是什么？",
        "答案要点：一大段主观题答案。",
        "第一章 下一章",
        "一、选择题",
        "（一）单选题",
        "1. 客观题二（  ）。",
        "A. 甲",
        "B. 乙",
        "C. 丙",
        "D. 丁",
        "答案：C",
    )
    assert result.issues == []
    objective = [q for q in result.questions if q.type in ("single", "multiple", "judge")]
    reference = [q for q in result.questions if q.type in ("subjective", "translation", "cloze", "reference")]
    assert [q.stem for q in objective] == ["客观题一（ ）。", "客观题二（ ）。"]
    assert [q.answer for q in objective] == [["B"], ["C"]]
    assert [q.chapter for q in objective] == ["导论 测试章节", "第一章 下一章"]
    assert result.stats["total"] == 4
    assert result.stats["objective_total"] == 2
    assert result.stats["reference_total"] == 2
    assert len(reference) == 2
    card = reference[0]
    assert card.type == "subjective"
    assert card.stem == "主观题一是什么？"
    assert card.chapter == "导论 测试章节"
    assert "一大段主观题答案" in card.reference_answer
    # The duplicate from the first subjective section was paired with its
    # answered copy (keeping the richer answer) instead of becoming a stub.
    assert reference[1].stem == "主观题二是什么？"
    assert reference[1].reference_answer == ""
    assert result.stats["no_answer_cards"] == 1


def test_subjective_section_after_answer_header_becomes_reference_card():
    result = parse(
        "一、单选题",
        "1. 题一（  ）。",
        "A. 甲",
        "B. 乙",
        "参考答案：",
        "一、选择题",
        "（一）单选题",
        "1.A",
        "二、主观题",
        "1. 主观题一是什么？",
        "答案要点：一段话。",
        "第二章 新的一章",
        "一、单选题",
        "1. 题二（  ）。",
        "A. 甲",
        "B. 乙",
        "答案：B",
    )
    assert result.issues == []
    objective = [q for q in result.questions if q.type in ("single", "multiple", "judge")]
    reference = [q for q in result.questions if q.type in ("subjective", "translation", "cloze", "reference")]
    assert [q.stem for q in objective] == ["题一（ ）。", "题二（ ）。"]
    assert [q.answer for q in objective] == [["A"], ["B"]]
    assert [q.chapter for q in objective] == ["", "第二章 新的一章"]
    assert len(reference) == 1
    assert reference[0].stem == "主观题一是什么？"
    assert reference[0].reference_answer == "一段话。"
    assert reference[0].chapter == ""
