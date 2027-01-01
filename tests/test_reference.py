import datetime as dt
import json
from pathlib import Path

from helpers import blocks
from lazyquiz.cards import (
    DEFAULT_INTERVALS,
    SCOPE_ALL,
    SCOPE_DUE,
    SCOPE_NEEDS_WORK,
    SCOPE_NEW,
    SubjectiveDeck,
    build_deck,
    card_status,
    deck_stats,
    due_display,
    filter_deck,
    format_intervals,
    normalize_intervals,
    rate_progress,
)
from lazyquiz.parser import parse_document
from lazyquiz.reference import (
    build_answer_points,
    coverage_for_points,
    extract_keywords,
    keyword_aliases,
    match_point_keywords,
    normalize_for_match,
    split_answer_points,
)
from lazyquiz.reference_export import (
    export_format_for_path,
    export_html,
    export_markdown,
    export_text,
    write_export,
)
from lazyquiz.review import ReviewSession, check_question
from lazyquiz.schema import (
    Bank,
    Question,
    question_key,
    validate_bank,
)
from lazyquiz.settings import AppSettings


def make_card(**overrides):
    card = {
        "no": 1,
        "type": "subjective",
        "stem": "马克思主义中国化时代化的内涵是什么？",
        "chapter": "导论",
        "category": "简答题",
        "reference_answer": "第一，坚持马克思主义。\n第二，总结实践经验。",
        "answer_points": [
            {"text": "坚持马克思主义", "keywords": ["马克思主义", "立场"]},
            {"text": "总结实践经验", "keywords": ["实践经验", "两个结合|同中国具体实际相结合"]},
        ],
        "analysis": "",
        "bank_name": "测试题库",
    }
    card.update(overrides)
    return card


# ---------------------------------------------------------------------------
# Reference helpers
# ---------------------------------------------------------------------------


def test_split_answer_points_enumerations_and_preamble():
    answer = (
        "具体包含三层意思：\n"
        "第一，运用马克思主义的立场、观点、方法。\n"
        "第二，总结实践经验并上升为理论。\n"
        "第三，运用民族语言来阐述马克思主义。"
    )
    points = split_answer_points(answer)
    assert len(points) == 3
    assert points[0].startswith("具体包含三层意思：第一，运用马克思主义")
    assert points[1].startswith("总结实践经验")
    assert points[2].startswith("运用民族语言")


def test_split_answer_points_inline_markers_and_semicolons():
    inline = "（1）要点甲；（2）要点乙；\n① 要点丙。"
    points = split_answer_points(inline)
    assert len(points) == 3
    assert points[0].startswith("要点甲")
    assert points[1].startswith("要点乙")
    assert points[2].startswith("要点丙")

    plain = "只有一句话，没有枚举标记，保持为一个要点。"
    assert split_answer_points(plain) == [plain]

    semicolon = "甲方案可提高效率；乙方案可降低成本；丙方案更稳妥。"
    points = split_answer_points(semicolon)
    assert len(points) == 3
    assert all(point.endswith(("；", "。")) for point in points)


def test_split_answer_points_empty():
    assert split_answer_points("") == []
    assert split_answer_points("   \n  ") == []


def test_keywords_extract_quotes_books_and_numbers():
    keywords = extract_keywords(
        "1981年党的十一届六中全会通过的《关于建国以来党的若干历史问题的决议》提出了“三个基本方面”。"
    )
    assert any("历史问题的决议" in keyword for keyword in keywords)
    assert any("三个基本方面" == keyword for keyword in keywords)
    assert any("1981" in keyword for keyword in keywords)


def test_keywords_build_points_include_keywords():
    points = build_answer_points("第一，坚持马克思主义立场。\n第二，总结实践经验。")
    assert len(points) == 2
    assert all(point["text"] for point in points)
    assert all(isinstance(point["keywords"], list) for point in points)
    combined = [keyword for point in points for keyword in point["keywords"]]
    assert "马克思主义" in combined


def test_keyword_aliases_and_literal_coverage():
    assert normalize_for_match(" 马克思 主义，ABC！ ") == "马克思主义abc"
    assert keyword_aliases("两个结合|同中国具体实际相结合") == ["两个结合", "同中国具体实际相结合"]

    point = {"text": "坚持两个结合", "keywords": ["两个结合|同中国具体实际相结合", "马克思主义"]}
    hits = match_point_keywords("我们要坚持同中国具体实际相结合。", point)
    assert hits == [
        {"term": "两个结合|同中国具体实际相结合", "hit": True},
        {"term": "马克思主义", "hit": False},
    ]
    # Literal matching: synonyms not listed as aliases are not treated as hits.
    hits = match_point_keywords("坚持马克思主义", point)
    assert [item["hit"] for item in hits] == [False, True]
    # Punctuation/whitespace differences are normalised.
    hits = match_point_keywords("马克思 主义", point)
    assert hits[1]["hit"] is True

    summary = coverage_for_points("马克思主义", [point])
    assert summary[0]["hit_count"] == 1 and summary[0]["keyword_count"] == 2
    assert summary[0]["index"] == 1


def test_schema_allows_reference_cards_and_no_answer_cards():
    card = make_card(reference_answer="", answer_points=[])
    bank = Bank(name="主观题", questions=[Question(**{k: v for k, v in card.items() if k != "bank_name"})])
    data = bank.to_dict()
    assert validate_bank(data) == []
    saved = data["questions"][0]
    assert saved["type"] == "subjective"
    assert saved["reference_answer"] == ""
    assert saved["answer_points"] == []
    assert "options" not in saved and "answer" not in saved


def test_schema_rejects_invalid_reference_points():
    data = Bank(name="主观题", questions=[Question(1, "subjective", "题干")]).to_dict()
    data["questions"][0]["answer_points"] = [{"text": "", "keywords": ["ok"]}]
    codes = [issue.code for issue in validate_bank(data)]
    assert "question.answer_point_text" in codes
    data["questions"][0]["answer_points"] = [{"text": "要点", "keywords": [""]}]
    codes = [issue.code for issue in validate_bank(data)]
    assert "question.answer_point_keywords" in codes


def test_reference_question_key_uses_chapter_and_stem_not_answer():
    card = make_card()
    key = question_key(card)
    changed_answer = make_card(reference_answer="完全不同", answer_points=[])
    assert question_key(changed_answer) == key
    changed_stem = make_card(stem="马克思主义中国化时代化的内涵是什么?")  # ASCII punctuation differs
    assert question_key(changed_stem) != key
    changed_chapter = make_card(chapter="第一章")
    assert question_key(changed_chapter) != key
    # Objective keys still include the answer.
    objective = {"type": "single", "stem": "题", "answer": ["A"]}
    assert question_key(objective) != question_key({**objective, "answer": ["B"]})


def test_validate_bank_accepts_translation_cloze_reference_types():
    for qtype in ("translation", "cloze", "reference"):
        data = Bank(name="对照", questions=[Question(1, qtype, "题干", reference_answer="答案")]).to_dict()
        assert validate_bank(data) == []
        assert data["questions"][0]["type"] == qtype


# ---------------------------------------------------------------------------
# Review integration
# ---------------------------------------------------------------------------


def _review_session_with(cards):
    result_bank = Bank(name="测试题库", questions=cards, source_file="测试.docx")
    from lazyquiz.pipeline import ExtractionResult

    return ReviewSession(
        ExtractionResult(bank=result_bank, issues=[], stats={"total": len(cards)}, source_path="", format="docx")
    )


def test_review_reference_no_answer_is_not_content_issue_and_points_validate():
    empty = Question(1, "subjective", "无答案卡片", reference_answer="", answer_points=[])
    assert check_question(empty) == []
    bad = Question(
        2,
        "subjective",
        "有要点",
        reference_answer="x",
        answer_points=[{"text": "", "keywords": []}],
    )
    assert [issue.code for issue in check_question(bad)] == ["empty_point_text"]


def test_review_rebuild_points_and_type_conversion():
    card = Question(1, "subjective", "题干", chapter="第一章", reference_answer="第一，坚持马克思主义。\n第二，总结实践经验。")
    session = _review_session_with([card])
    session.rebuild_reference_points(0)
    assert len(session.questions[0].answer_points) == 2
    assert session.questions[0].answer_points[0]["keywords"]

    session.change_type(0, "single")
    assert session.questions[0].type == "single"
    assert len(session.questions[0].options) == 4
    assert session.questions[0].reference_answer == ""
    assert session.questions[0].answer_points == []
    assert session.stats()["single"] == 1
    assert session.stats()["reference_total"] == 0

    session.change_type(0, "translation")
    assert session.questions[0].type == "translation"
    assert session.questions[0].category == "翻译"
    assert session.questions[0].options == []
    assert session.questions[0].answer == []


def test_review_stats_track_reference_cards_separately():
    cards = [
        Question(1, "single", "客观题", options=[], answer=[]),
        Question(2, "subjective", "主观题一", reference_answer="答案"),
        Question(3, "subjective", "主观题二", reference_answer=""),
        Question(4, "translation", "翻译题", reference_answer="译文"),
    ]
    session = _review_session_with(cards)
    stats = session.stats()
    assert stats["total"] == 4
    assert stats["objective_total"] == 1 and stats["reference_total"] == 3
    assert stats["subjective"] == 2 and stats["translation"] == 1
    assert stats["missing_answers"] == 1
    assert stats["no_answer_cards"] == 1


# ---------------------------------------------------------------------------
# Subjective deck and scheduling
# ---------------------------------------------------------------------------


def test_normalize_intervals_and_settings_round_trip():
    assert normalize_intervals("1,3,7,15,30") == [1, 3, 7, 15, 30]
    assert normalize_intervals("2，5  9") == [2, 5, 9]
    assert normalize_intervals("") == list(DEFAULT_INTERVALS)
    assert normalize_intervals("0, -1, abc, 999") == list(DEFAULT_INTERVALS)
    assert normalize_intervals("1,1,2") == [1, 2]
    assert format_intervals([1, 3, 7]) == "1, 3, 7"

    settings = AppSettings.from_dict(
        {"subjective_intervals": "2,4,8", "subjective_cram": True, "theme_mode": "dark"}
    )
    assert settings.subjective_intervals == [2, 4, 8]
    assert settings.subjective_cram is True
    restored = AppSettings.from_dict(settings.to_dict())
    assert restored.subjective_intervals == [2, 4, 8]
    assert restored.subjective_cram is True
    assert AppSettings.from_dict({"subjective_cram": "yes"}).subjective_cram is False


def test_rate_progress_interval_sequence_and_reset():
    start = dt.datetime(2026, 3, 1, 9, 0, 0)
    progress = None
    # 不会 / 模糊 enter 待巩固, no due date.
    progress = rate_progress(progress, "unknown", intervals=[1, 3, 7], now=start)
    assert progress["needs_work"] is True
    assert progress["due_at"] is None and progress["stage"] == 0
    progress = rate_progress(progress, "fuzzy", intervals=[1, 3, 7], now=start)
    assert progress["needs_work"] is True and progress["review_count"] == 2

    # 掌握 removes from 待巩固 and schedules 1 → 3 → 7 → 7 days.
    expected_due = [
        start + dt.timedelta(days=1),
        start + dt.timedelta(days=3),
        start + dt.timedelta(days=7),
        start + dt.timedelta(days=7),
    ]
    for day in expected_due:
        progress = rate_progress(progress, "mastered", intervals=[1, 3, 7], now=start)
        assert progress["needs_work"] is False
        assert progress["due_at"] == day.isoformat(timespec="seconds")
    assert progress["stage"] == 3
    assert progress["review_count"] == 6

    # A later 模糊 resets back to 待巩固.
    progress = rate_progress(progress, "fuzzy", intervals=[1, 3, 7], now=start)
    assert progress["needs_work"] is True and progress["stage"] == 0 and progress["due_at"] is None


def test_rate_progress_rejects_unknown_rating():
    try:
        rate_progress(None, "easy")
    except ValueError as exc:
        assert "easy" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected ValueError")


def test_deck_store_rates_records_snapshots_and_is_stable_after_answer_edit(tmp_path: Path):
    deck = SubjectiveDeck(tmp_path / "history.db")
    card = make_card()
    key = question_key(card)
    now = dt.datetime(2026, 5, 1, 10, 0, 0)

    row = deck.rate(card, "unknown", mode="recall", intervals=[1, 3], now=now)
    assert row["qkey"] == key and bool(row["needs_work"]) is True
    assert row["stem"] == card["stem"] and row["reference_answer"] == card["reference_answer"]
    assert json.loads(row["answer_points_json"]) == card["answer_points"]

    # Editing the answer must still map to the same progress key and refresh
    # the stored snapshot on the next rating.
    edited = make_card(reference_answer="新的参考答案", answer_points=[])
    row = deck.rate(edited, "mastered", mode="review", intervals=[1, 3], now=now)
    assert row["qkey"] == key
    assert bool(row["needs_work"]) is False
    assert row["due_at"] == (now + dt.timedelta(days=1)).isoformat(timespec="seconds")
    assert row["reference_answer"] == "新的参考答案"
    assert row["answer_points_json"] == "[]"

    reviews = deck.reviews(key)
    assert [review["rating"] for review in reviews] == ["mastered", "unknown"]
    assert deck.all_progress()[key]["review_count"] == 2
    deck.close()


def test_deck_clear_removes_cards_and_reviews(tmp_path: Path):
    deck = SubjectiveDeck(tmp_path / "history.db")
    card = make_card()
    now = dt.datetime(2026, 5, 1, 10, 0, 0)
    assert deck.rate(card, "unknown", mode="recall", intervals=[1, 3], now=now)
    assert deck.count_needs_work() == 1
    deck.clear()
    assert deck.all_progress() == {}
    assert deck.reviews() == []
    assert deck.count_needs_work() == 0
    assert deck.rate(card, "mastered", mode="review", intervals=[1, 3], now=now)
    assert len(deck.all_progress()) == 1
    deck.close()


def test_build_deck_merges_loaded_cards_with_progress_and_orphans(tmp_path: Path):
    deck = SubjectiveDeck(tmp_path / "history.db")
    card = make_card()
    other = make_card(stem="另一道题", chapter="第二章")
    key = question_key(card)
    other_key = question_key(other)
    now = dt.datetime(2026, 5, 1, 10, 0, 0)

    # Rate card mastered on day 0 -> due day 1.
    deck.rate(card, "mastered", intervals=[1, 3], now=now)
    deck.rate(other, "unknown", intervals=[1, 3], now=now)
    progress = deck.all_progress()

    loaded = [{**card, "qkey": key, "bank_name": "测试题库"}, {**other, "qkey": other_key, "bank_name": "测试题库"}]
    all_items = build_deck(loaded, progress, now=now, cram=False)
    assert [item["qkey"] for item in all_items] == [key, other_key]
    assert all_items[0]["_status"] == "scheduled" and all_items[0]["_status_label"] == "已掌握"
    assert all_items[1]["_status"] == "needs_work"

    # Due date reached: scheduled card becomes "待复习".
    later = now + dt.timedelta(days=2)
    due_items = build_deck(loaded, progress, scope=SCOPE_DUE, now=later, cram=False)
    assert [item["qkey"] for item in due_items] == [key]
    assert due_items[0]["_status"] == "due"
    # Cram mode ignores due dates: the due tab shows every card.
    cram_due = build_deck(loaded, progress, scope=SCOPE_DUE, now=now, cram=True)
    assert len(cram_due) == 2
    # Needs-work scope always contains only unknown/fuzzy cards.
    assert [item["qkey"] for item in build_deck(loaded, progress, scope=SCOPE_NEEDS_WORK, now=now)] == [other_key]
    # New scope contains cards without any recorded progress.
    fresh = make_card(stem="全新卡片", chapter="第三章")
    fresh_key = question_key(fresh)
    loaded.append({**fresh, "qkey": fresh_key, "bank_name": "测试题库"})
    new_items = build_deck(loaded, progress, scope=SCOPE_NEW, now=now)
    assert [item["qkey"] for item in new_items] == [fresh_key]

    stats = deck_stats(all_items + new_items, now=now)
    assert stats == {"total": 3, "needs_work": 1, "due": 0, "scheduled": 1, "new": 1}

    # Filter by bank / type.
    assert len(build_deck(loaded, progress, bank_filter="不存在", now=now)) == 0
    assert len(build_deck(loaded, progress, type_filter="translation", now=now)) == 0
    assert len(build_deck(loaded, progress, type_filter="subjective", now=now)) == 3
    assert due_display({"needs_work": True}) == "待巩固（无固定日期）"
    assert "冲刺忽略" in due_display(progress[key], cram=True)
    deck.close()


def test_build_deck_keeps_orphan_snapshot_after_bank_removed(tmp_path: Path):
    deck = SubjectiveDeck(tmp_path / "history.db")
    card = make_card(bank_name="将被删除的题库")
    key = question_key(card)
    deck.rate(card, "fuzzy", intervals=[1, 3])
    progress = deck.all_progress()
    items = build_deck([], progress, scope=SCOPE_NEEDS_WORK)
    assert len(items) == 1
    item = items[0]
    assert item["qkey"] == key and item["stem"] == card["stem"]
    assert item["reference_answer"] == card["reference_answer"]
    assert item["answer_points"] == card["answer_points"]
    assert item["bank_name"] == "将被删除的题库"
    # Bank filter respects the snapshot; excluding orphans drops it.
    assert build_deck([], progress, bank_filter="别的题库", scope=SCOPE_NEEDS_WORK) == []
    assert build_deck([], progress, scope=SCOPE_ALL, include_orphans=False) == []
    deck.close()


def test_filter_deck_and_card_status_helpers(tmp_path: Path):
    card = make_card()
    key = question_key(card)
    now = dt.datetime(2026, 5, 1)
    item = build_deck([{**card, "qkey": key}], {}, now=now)[0]
    assert item["_status"] == "new" and card_status(item["_progress"], now=now) == "new"
    assert filter_deck([item], SCOPE_ALL, now=now) == [item]
    assert filter_deck([item], SCOPE_NEEDS_WORK, now=now) == []
    # A deeply overdue card without cram still reports due.
    progress = rate_progress(None, "mastered", intervals=[1], now=now - dt.timedelta(days=5))
    assert card_status(progress, now=now, cram=False) == "due"
    assert card_status(progress, now=now, cram=True) == "scheduled"


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------


def test_exports_cover_markdown_html_text_and_escape(tmp_path: Path):
    card = make_card(stem='包含 <script>alert("x")</script> 的题干', bank_name="题库 <A>")
    empty = make_card(stem="无答案卡片", reference_answer="", answer_points=[])

    markdown = export_markdown([card, empty], title="主观题 <卡片>")
    assert "# 主观题 <卡片>" in markdown
    assert "## 1. 包含 <script>" in markdown
    assert "**参考答案**" in markdown
    assert "> 第一，坚持马克思主义。" in markdown
    assert "关键词：实践经验 / 两个结合|同中国具体实际相结合" in markdown
    assert "（原文未提供参考答案）" in markdown
    assert "共 2 张卡片" in markdown

    plain = export_text([card], title="主观题")
    assert "【1】" in plain and "参考答案：" in plain and "答案要点：" in plain
    assert "两个结合|同中国具体实际相结合" in plain

    html = export_html([card, empty], title="<主观题 & 卡片>")
    assert "<title>&lt;主观题 &amp; 卡片&gt;</title>" in html
    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;" in html
    assert "<script>alert" not in html
    assert "window.print()" in html
    assert "@media print" in html
    assert "（原文未提供参考答案）" in html
    assert "题库 &lt;A&gt;" in html
    assert 'class="keywords"' in html

    assert export_format_for_path("a.html") == "html"
    assert export_format_for_path("a.htm") == "html"
    assert export_format_for_path("a.txt") == "txt"
    assert export_format_for_path("a.md") == "md"
    assert export_format_for_path("a.unknown") == "md"

    out = write_export([card], tmp_path / "cards.html", title="导出测试")
    assert out.exists() and out.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")
    out_md = write_export([card], tmp_path / "cards.md", title="导出测试")
    assert "# 导出测试" in out_md.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Parser: reference sections / translation / cloze / no-answer stubs
# ---------------------------------------------------------------------------


def _reference_questions(lines):
    result = parse_document(blocks(*lines))
    objective = [q for q in result.questions if q.type in ("single", "multiple", "judge")]
    reference = [q for q in result.questions if q.type in ("subjective", "translation", "cloze", "reference")]
    return result, objective, reference


def test_parser_extracts_programming_part_across_subchapters_as_reference_cards():
    result, objective, reference = _reference_questions(
        (
            "第一部分 选择题汇总",
            "第1章 Java 入门",
            "一、单选题",
            "1. Java 中用于输出的语句是（ ）。",
            "A. System.out.println",
            "B. print",
            "C. echo",
            "D. printf",
            "【答案】A",
            "第二部分 编程题汇总",
            "第1章 Java 入门",
            "1. 编写程序输出 Hello。",
            "public class Hello {",
            "    public static void main(String[] args) {",
            "        System.out.println(\"Hello\");",
            "    }",
            "}",
            "说明：调用 println 输出。",
            "第2章 Java 语言基础",
            "2. 编写程序求两数之和。",
            "int s = a + b;",
        )
    )
    assert result.issues == []
    assert len(objective) == 1 and objective[0].answer == ["A"]
    assert len(reference) == 2
    assert all(q.type == "reference" and q.category == "编程题" for q in reference)
    assert [q.chapter for q in reference] == ["第1章 Java 入门", "第2章 Java 语言基础"]
    assert reference[0].stem == "编写程序输出 Hello。"
    assert "public class Hello {" in reference[0].reference_answer
    assert "\n" in reference[0].reference_answer
    assert "System.out.println" in reference[0].reference_answer
    assert "说明：调用 println 输出。" in reference[0].reference_answer
    assert reference[0].answer_points == []
    assert reference[1].stem == "编写程序求两数之和。"
    assert reference[1].reference_answer == "int s = a + b;"


def test_parser_extracts_translation_and_cloze_sections_with_categories():
    result, objective, reference = _reference_questions(
        (
            "第一章 翻译与填空",
            "一、翻译题",
            "1. 把下面的句子翻译成英文。",
            "参考译文：Learning without thinking is useless.",
            "二、填空题",
            "1. 马克思主义中国化时代化的理论成果是一脉相承又______的关系。",
            "参考答案：与时俱进",
        )
    )
    assert result.issues == []
    assert objective == []
    assert [q.type for q in reference] == ["translation", "cloze"]
    assert [q.category for q in reference] == ["翻译题", "填空题"]
    assert reference[0].reference_answer == "Learning without thinking is useless."
    assert reference[1].reference_answer == "与时俱进"
    assert all(q.chapter == "第一章 翻译与填空" for q in reference)
    assert result.stats["reference_total"] == 2
    assert result.stats["translation"] == 1 and result.stats["cloze"] == 1
    assert result.stats["objective_total"] == 0
    assert result.stats["no_answer_cards"] == 0


def test_parser_pairs_question_only_stubs_and_keeps_unanswered_cards():
    lines = (
        "第二章 主观题专项",
        "二、简答题",
        "1. 第一道简答题的题干是什么？",
        "2. 第二道简答题没有参考答案。",
        "三、论述题",
        "1. 论述题题干。",
        "参考答案：",
        "一、选择题",
        "（一）单选题",
        "1.A",
        "二、简答题",
        "1. 第一道简答题的题干是什么？",
        "答案要点：",
        "（1）坚持马克思主义立场、观点和方法。",
        "（2）总结实践经验并上升为理论。",
        "三、论述题",
        "1. 论述题题干。",
        "答案要点：第一，理论逻辑。第二，实践逻辑。",
    )
    result, objective, reference = _reference_questions(lines)
    assert result.issues == []
    assert objective == []
    # Duplicate stubs are paired with answered copies, ordered by chapter/order.
    assert [q.stem for q in reference] == [
        "第一道简答题的题干是什么？",
        "第二道简答题没有参考答案。",
        "论述题题干。",
    ]
    assert [q.type for q in reference] == ["subjective", "subjective", "subjective"]
    answered, unanswered, essay = reference
    assert "坚持马克思主义" in answered.reference_answer
    assert len(answered.answer_points) == 2
    assert answered.answer_points[0]["keywords"]
    assert unanswered.reference_answer == "" and unanswered.answer_points == []
    assert [point["text"] for point in essay.answer_points] == ["理论逻辑。", "实践逻辑。"]
    assert result.stats["no_answer_cards"] == 1
    assert result.stats["reference_total"] == 3 and result.stats["subjective"] == 3


def test_parser_reference_answer_without_marker_after_answer_header():
    result, objective, reference = _reference_questions(
        (
            "导论 测试",
            "一、单选题",
            "1. 客观题（  ）。",
            "A. 甲",
            "B. 乙",
            "参考答案：",
            "一、选择题",
            "1.B",
            "二、名词解释",
            "1. 马克思主义中国化",
            "就是把马克思主义基本原理同中国具体实际相结合、同中华优秀传统文化相结合。",
            "2. 未作答名词",
        )
    )
    assert result.issues == []
    assert len(objective) == 1 and objective[0].answer == ["B"]
    assert [q.stem for q in reference] == ["马克思主义中国化", "未作答名词"]
    assert reference[0].category == "名词解释"
    assert "同中国具体实际相结合" in reference[0].reference_answer
    assert reference[1].reference_answer == ""
    assert result.stats["no_answer_cards"] == 1


def test_parser_joins_soft_wrapped_answer_lines_into_paragraphs():
    result, _objective, reference = _reference_questions(
        (
            "第一章 测试",
            "二、简答题",
            "1. 为什么说理论成果一脉相承？",
            "答案要点：",
            "马克思主义中国化时代化的理论成果是一脉相承又与时俱进的关系。一方面，毛泽东思想所蕴含的马克思主义的立场、观点和方法，为中国特",
            "色社会主义理论体系提供了基本遵循。另一方面，中国特色社会主义理论体系在新的历史条件下进一步丰富和发展了毛泽东思想。",
        )
    )
    assert result.issues == []
    card = reference[0]
    assert "中国特色" in card.reference_answer
    assert "中国特\n色" not in card.reference_answer
    assert len(card.reference_answer.split("\n")) == 1
    # Soft-wrapped lines merge into one logical point.
    assert len(card.answer_points) == 1
    assert "中国特色社会主义理论体系" in card.answer_points[0]["text"]


def test_chapter_level_short_answer_heading_extracts_subjective_cards_and_keeps_answer_out_of_stem():
    result, objective, reference = _reference_questions(
        (
            "第十三章 简答题与论述题",
            "1．简述货币的职能。",
            "货币具有价值尺度与流通手段两项基本职能。",
            "2．简述信用的形式。",
            "信用包括商业信用、银行信用和国家信用。",
        )
    )
    assert result.issues == []
    assert objective == []
    assert [q.type for q in reference] == ["subjective", "subjective"]
    assert [q.stem for q in reference] == ["简述货币的职能。", "简述信用的形式。"]
    assert [q.category for q in reference] == ["简答题与论述题", "简答题与论述题"]
    assert [q.chapter for q in reference] == ["第十三章 简答题与论述题"] * 2
    assert reference[0].reference_answer == "货币具有价值尺度与流通手段两项基本职能。"
    assert reference[1].reference_answer == "信用包括商业信用、银行信用和国家信用。"
    assert "货币具有" not in reference[0].stem
    assert "信用包括" not in reference[1].stem
    stats = result.stats
    assert stats["total"] == 2
    assert stats["objective_total"] == 0
    assert stats["reference_total"] == 2
    assert stats["subjective"] == 2
    assert stats["no_answer_cards"] == 0


def test_chapter_level_calculation_heading_extracts_reference_cards_from_prefixed_items():
    result, objective, reference = _reference_questions(
        (
            "第十四章 计算与分析题",
            "计算题 1：某债券面值 100 元，票面利率 5%，求理论价格。",
            "价格＝5÷1.06＋105÷1.06²＝98.5 元，属于折价发行。",
            "计算题 2：某银行利率敏感性资产 500 亿元，负债 400 亿元，求缺口。",
            "缺口＝500－400＝100 亿元，为正缺口。",
        )
    )
    assert result.issues == []
    assert objective == []
    assert [q.type for q in reference] == ["reference", "reference"]
    assert [q.stem for q in reference] == [
        "某债券面值 100 元，票面利率 5%，求理论价格。",
        "某银行利率敏感性资产 500 亿元，负债 400 亿元，求缺口。",
    ]
    assert [q.category for q in reference] == ["计算与分析题", "计算与分析题"]
    assert [q.chapter for q in reference] == ["第十四章 计算与分析题"] * 2
    assert reference[0].reference_answer == "价格＝5÷1.06＋105÷1.06²＝98.5 元，属于折价发行。"
    assert reference[1].reference_answer == "缺口＝500－400＝100 亿元，为正缺口。"
    for card in reference:
        assert "计算题" not in card.stem
    assert "价格＝" not in reference[0].stem
    assert "缺口＝" not in reference[1].stem
    stats = result.stats
    assert stats["total"] == 2
    assert stats["reference_total"] == 2 and stats["reference"] == 2
    assert stats["no_answer_cards"] == 0


def test_composite_calculation_analysis_subsection_after_judge_section():
    result, objective, reference = _reference_questions(
        (
            "第二十一章 强化题库（二）判断题与计算题",
            "一、判断题",
            "1．合成判断题一。",
            "【答案】错。合成解析。",
            "2．合成判断题二。",
            "【答案】对。",
            "二、计算与分析题",
            "计算题 1：某银行核心一级资本 200 亿元，风险加权资产 2 000 亿元，求充足率。",
            "核心一级资本充足率＝200÷2000＝10%，高于最低要求。",
            "计算题 2：某股票 β 为 1.2，无风险利率 3%，市场收益率为 10%，求预期收益率。",
            "预期收益率＝3%＋1.2×6%＝10.2%。",
        )
    )
    assert result.issues == []
    assert [(q.type, q.answer) for q in objective] == [("judge", ["B"]), ("judge", ["A"])]
    assert [q.stem for q in objective] == ["合成判断题一。", "合成判断题二。"]
    assert [q.type for q in reference] == ["reference", "reference"]
    assert [q.stem for q in reference] == [
        "某银行核心一级资本 200 亿元，风险加权资产 2 000 亿元，求充足率。",
        "某股票 β 为 1.2，无风险利率 3%，市场收益率为 10%，求预期收益率。",
    ]
    assert [q.category for q in reference] == ["计算与分析题", "计算与分析题"]
    assert [q.chapter for q in reference] == ["第二十一章 强化题库（二）判断题与计算题"] * 2
    assert reference[0].reference_answer == "核心一级资本充足率＝200÷2000＝10%，高于最低要求。"
    assert reference[1].reference_answer == "预期收益率＝3%＋1.2×6%＝10.2%。"
    for card in reference:
        assert "计算题" not in card.stem
    assert "核心一级资本充足率＝" not in reference[0].stem
    assert "预期收益率＝" not in reference[1].stem
    stats = result.stats
    assert stats["total"] == 4
    assert stats["objective_total"] == 2 and stats["judge"] == 2
    assert stats["reference_total"] == 2 and stats["reference"] == 2
    assert stats["no_answer_cards"] == 0


def _finance_review_like_fixture() -> tuple[str, ...]:
    """Short synthetic bank reproducing the section layout of the review sample."""

    lines: list[str] = ["第一章 合成单选题"]
    for i in range(1, 66):
        lines.append(f"{i}．合成单选题{i}（ ）。A．甲  B．乙  C．丙  D．丁")
        lines.append(f"【答案】{'ABCD'[i % 4]}")
    lines.append("第二章 合成判断题")
    for i in range(1, 26):
        lines.append(f"{i}．合成判断题{i}。")
        lines.append(f"【答案】{'对' if i % 2 else '错'}。合成解析{i}。")
    lines.append("第十三章 简答题与论述题")
    for i in range(1, 21):
        lines.append(f"{i}．简述合成简答题{i}的要点。")
        lines.append(f"合成简答题{i}的参考答案，包含完整的要点说明{i}。")
    lines.append("第十四章 计算与分析题")
    for i in range(1, 11):
        lines.append(f"计算题 {i}：合成计算题{i}，已知数值 {i}，求结果。")
        lines.append(f"合成计算题{i}的解答：结果为 {i * 2}。")
    lines.append("第二十一章 合成判断与计算题")
    lines.append("一、判断题")
    for i in range(1, 21):
        lines.append(f"{i}．合成强化判断题{i}。")
        lines.append(f"【答案】{'对' if i % 2 else '错'}。合成强化解析{i}。")
    lines.append("二、计算与分析题")
    for i in range(1, 11):
        lines.append(f"计算题 {i}：合成强化计算题{i}，已知数值 {i}，求结果。")
        lines.append(f"合成强化计算题{i}的解答：结果为 {i * 3}。")
    return tuple(lines)


def test_finance_review_sample_pattern_counts_baseline():
    result, objective, reference = _reference_questions(_finance_review_like_fixture())
    stats = result.stats
    assert result.issues == []
    assert stats["total"] == 150
    assert stats["single"] == 65
    assert stats["judge"] == 45
    assert stats["subjective"] == 20
    assert stats["reference"] == 20
    assert stats["reference_total"] == 40
    assert stats["objective_total"] == 110
    assert stats["missing_answers"] == 0
    assert stats["no_answer_cards"] == 0
    assert len(objective) == 110 and len(reference) == 40
    assert all(q.type == "subjective" for q in reference[:20])
    assert all(q.type == "reference" for q in reference[20:])
    assert all(q.reference_answer.strip() for q in reference)
    for card in reference:
        assert "参考答案" not in card.stem and "的解答" not in card.stem
