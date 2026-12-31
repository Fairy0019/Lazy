"""Question bank data model and JSON validation (schema_version 1.0)."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

from . import __version__
from .diagnostics import Issue
from .i18n import tr

SCHEMA_VERSION = "1.0"
GENERATOR = f"lazyquiz {__version__}"
OBJECTIVE_TYPES = ("single", "multiple", "judge")
# Reference-answer cards: no automatic grading; show / recall / self-assess.
# "reference" is the generic catch-all for future direct-compare types
# (calculation, proof, dictation, ...), labelled through ``category``.
REFERENCE_TYPES = ("subjective", "translation", "cloze", "reference", "numeric")
TYPES = OBJECTIVE_TYPES + REFERENCE_TYPES
TYPE_LABELS = {
    "single": "单选",
    "multiple": "多选",
    "judge": "判断",
    "subjective": "主观题",
    "translation": "翻译",
    "cloze": "填空",
    "reference": "对照题",
    "numeric": "数值题",
}
OPTION_KEYS = "ABCDEFGH"
_KEY_RE = re.compile(r"^[A-H]$")
_WHITESPACE_RE = re.compile(r"\s+")


@dataclass(slots=True)
class Option:
    key: str
    text: str

    def to_dict(self) -> dict[str, str]:
        return {"key": self.key, "text": self.text}


@dataclass(slots=True)
class Question:
    no: int
    type: str
    stem: str
    options: list[Option] = field(default_factory=list)
    answer: list[str] = field(default_factory=list)
    analysis: str = ""
    chapter: str = ""
    material: str = ""
    tags: list[str] = field(default_factory=list)
    difficulty: int | None = None
    # Reference-answer card fields (used when type is in REFERENCE_TYPES).
    category: str = ""
    reference_answer: str = ""
    answer_points: list[dict] = field(default_factory=list)
    # Cloze per-blank answers: [{"answers": ["ans", "alias"], "case_sensitive": false}]
    blanks: list[dict] = field(default_factory=list)
    # Numeric auto-grading (type == "numeric"): canonical answer + tolerance + unit.
    numeric_answer: str = ""
    numeric_tolerance: float = 0.0
    numeric_unit: str = ""

    def to_dict(self) -> dict[str, Any]:
        if self.type in REFERENCE_TYPES:
            points = []
            for point in self.answer_points or []:
                if isinstance(point, dict):
                    points.append(
                        {
                            "text": str(point.get("text", "")),
                            "keywords": [str(k) for k in point.get("keywords", []) if str(k).strip()],
                        }
                    )
            data: dict[str, Any] = {
                "no": self.no,
                "type": self.type,
                "stem": self.stem,
                "analysis": self.analysis,
                "chapter": self.chapter,
            }
            if self.category:
                data["category"] = self.category
            data["reference_answer"] = self.reference_answer
            data["answer_points"] = points
            clean_blanks = []
            for blank in self.blanks or []:
                if isinstance(blank, dict):
                    answers = [str(a).strip() for a in blank.get("answers", []) if str(a).strip()]
                    if answers:
                        clean_blanks.append(
                            {
                                "answers": answers,
                                "case_sensitive": bool(blank.get("case_sensitive")),
                            }
                        )
            if clean_blanks:
                data["blanks"] = clean_blanks
            if self.type == "numeric":
                data["numeric_answer"] = str(self.numeric_answer or "")
                data["numeric_tolerance"] = float(self.numeric_tolerance or 0)
                data["numeric_unit"] = str(self.numeric_unit or "")
        else:
            data = {
                "no": self.no,
                "type": self.type,
                "stem": self.stem,
                "options": [option.to_dict() for option in self.options],
                "answer": list(self.answer),
                "analysis": self.analysis,
                "chapter": self.chapter,
            }
        if self.material:
            data["material"] = self.material
        if self.tags:
            data["tags"] = list(self.tags)
        if self.difficulty is not None:
            data["difficulty"] = self.difficulty
        return data


@dataclass(slots=True)
class Bank:
    name: str
    questions: list[Question]
    subject: str = ""
    description: str = ""
    source_file: str = ""
    schema_version: str = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "bank": {
                "name": self.name,
                "subject": self.subject,
                "description": self.description,
                "source_file": self.source_file,
                "generator": GENERATOR,
            },
            "questions": [question.to_dict() for question in self.questions],
        }


def question_key(question: Question | dict[str, Any]) -> str:
    """Stable identity used for history, wrong books and subjective cards.

    Objective questions keep ``type + stem + answer`` identity.  Reference
    cards use the normalized chapter + stem only, so editing the reference
    answer or points never resets a learner's card progress.
    """

    if isinstance(question, dict):
        qtype = str(question.get("type", ""))
        stem = str(question.get("stem", ""))
        chapter = str(question.get("chapter", "") or "")
        answer = ",".join(str(item) for item in question.get("answer", []))
    else:
        qtype = question.type
        stem = question.stem
        chapter = question.chapter
        answer = ",".join(question.answer)
    if qtype in REFERENCE_TYPES:
        normalized = _WHITESPACE_RE.sub("", stem)
        normalized_chapter = _WHITESPACE_RE.sub("", chapter)
        payload = f"reference\n{normalized_chapter}\n{normalized}".encode()
    else:
        payload = f"{qtype}\n{stem}\n{answer}".encode()
    return hashlib.sha1(payload).hexdigest()[:20]


def validate_bank(
    data: Any,
    *,
    allow_missing_answers: bool = False,
) -> list[Issue]:
    """Validate a decoded bank JSON object.

    Returns a list of issues. An empty list means the bank can be used as-is.
    ``allow_missing_answers=True`` is used for drafts produced by the extractor
    (questions whose answer could not be found are collected by the reviewer).
    """

    issues: list[Issue] = []

    def error(code: str, message: str, no: int | None = None) -> None:
        issues.append(Issue(code=code, message=message, severity="error", question_no=no))

    if not isinstance(data, dict):
        error("bank.not_object", tr('题库顶层必须是一个 JSON 对象'))
        return issues

    version = data.get("schema_version")
    if version is not None and version != SCHEMA_VERSION:
        error("bank.schema_version", tr('不支持的 schema_version：{0!r}（当前支持 {1}）', version, SCHEMA_VERSION))

    meta = data.get("bank")
    if meta is not None and not isinstance(meta, dict):
        error("bank.meta_type", tr('bank 字段必须是对象'))
        meta = {}
    meta = meta or {}
    if "name" in meta and not isinstance(meta["name"], str):
        error("bank.name_type", tr('bank.name 必须是字符串'))

    questions = data.get("questions")
    if not isinstance(questions, list):
        error("bank.questions_missing", tr('缺少 questions 数组'))
        return issues
    if not questions:
        error("bank.questions_empty", tr('questions 为空，没有可导入的题目'))
        return issues

    for index, item in enumerate(questions, start=1):
        if not isinstance(item, dict):
            error("question.not_object", tr('第 {0} 题不是 JSON 对象', index), index)
            continue

        qtype = item.get("type")
        if qtype not in TYPES:
            error(
                "question.type",
                tr('第 {0} 题题型无效：{1!r}（支持 single / multiple / judge / subjective / translation / cloze / reference / numeric）', index, qtype),
                index,
            )

        stem = item.get("stem")
        if not isinstance(stem, str) or not stem.strip():
            error("question.stem", tr('第 {0} 题题干为空', index), index)

        # Shared optional fields (validated for every question type).
        for field_name in ("analysis", "chapter", "material"):
            value = item.get(field_name, "")
            if value is not None and not isinstance(value, str):
                error("question.text_type", tr('第 {0} 题 {1} 必须是字符串', index, field_name), index)
        tags = item.get("tags")
        if tags is not None and not (
            isinstance(tags, list) and all(isinstance(tag, str) for tag in tags)
        ):
            error("question.tags_type", tr('第 {0} 题 tags 必须是字符串数组', index), index)
        difficulty = item.get("difficulty")
        if difficulty is not None and (
            isinstance(difficulty, bool) or not isinstance(difficulty, int) or not 1 <= difficulty <= 5
        ):
            error("question.difficulty", tr('第 {0} 题 difficulty 必须是 1-5 的整数', index), index)

        if qtype in REFERENCE_TYPES:
            # Reference-answer cards never use options / letter answers.
            category = item.get("category", "")
            if category is not None and not isinstance(category, str):
                error("question.category_type", tr('第 {0} 题 category 必须是字符串', index), index)
            reference_answer = item.get("reference_answer", "")
            if reference_answer is not None and not isinstance(reference_answer, str):
                error(
                    "question.reference_answer_type",
                    tr('第 {0} 题 reference_answer 必须是字符串（可为空）', index),
                    index,
                )
            points = item.get("answer_points", [])
            if points is not None and not isinstance(points, list):
                error("question.answer_points_type", tr('第 {0} 题 answer_points 必须是数组', index), index)
                points = []
            for point_index, point in enumerate(points or [], start=1):
                if not isinstance(point, dict):
                    error(
                        "question.answer_point_type",
                        tr('第 {0} 题第 {1} 个要点不是对象', index, point_index),
                        index,
                    )
                    continue
                text = point.get("text")
                if not isinstance(text, str) or not text.strip():
                    error(
                        "question.answer_point_text",
                        tr('第 {0} 题第 {1} 个要点内容为空', index, point_index),
                        index,
                    )
                keywords = point.get("keywords", [])
                if keywords is not None and not (
                    isinstance(keywords, list)
                    and all(isinstance(keyword, str) and keyword.strip() for keyword in keywords)
                ):
                    error(
                        "question.answer_point_keywords",
                        tr('第 {0} 题第 {1} 个要点的 keywords 必须是非空字符串数组', index, point_index),
                        index,
                    )
            blanks = item.get("blanks")
            if blanks is not None:
                if not isinstance(blanks, list):
                    error("question.blanks_type", tr('第 {0} 题 blanks 必须是数组', index), index)
                else:
                    for blank_index, blank in enumerate(blanks, start=1):
                        if not isinstance(blank, dict):
                            error(
                                "question.blank_type",
                                tr('第 {0} 题第 {1} 个填空项不是对象', index, blank_index),
                                index,
                            )
                            continue
                        answers = blank.get("answers")
                        if not (
                            isinstance(answers, list)
                            and answers
                            and all(isinstance(answer, str) and answer.strip() for answer in answers)
                        ):
                            error(
                                "question.blank_answers",
                                tr('第 {0} 题第 {1} 个填空项需要非空的 answers 字符串数组', index, blank_index),
                                index,
                            )
                        if "case_sensitive" in blank and not isinstance(
                            blank.get("case_sensitive"), bool
                        ):
                            error(
                                "question.blank_case_sensitive",
                                tr('第 {0} 题第 {1} 个填空项的 case_sensitive 必须是布尔值', index, blank_index),
                                index,
                            )
            numeric_answer = item.get("numeric_answer", "")
            if numeric_answer is not None and not isinstance(numeric_answer, (str, int, float)):
                error(
                    "question.numeric_answer_type",
                    tr('第 {0} 题 numeric_answer 必须是字符串或数字', index),
                    index,
                )
            elif numeric_answer not in (None, ""):
                from .auto_grade import parse_number

                if parse_number(numeric_answer) is None:
                    error(
                        "question.numeric_answer_value",
                        tr('第 {0} 题 numeric_answer 不是有效数值：{1!r}', index, numeric_answer),
                        index,
                    )
            tolerance = item.get("numeric_tolerance", 0)
            if tolerance is not None:
                if (
                    isinstance(tolerance, bool)
                    or not isinstance(tolerance, (int, float))
                    or float(tolerance) < 0
                ):
                    error(
                        "question.numeric_tolerance",
                        tr('第 {0} 题 numeric_tolerance 必须是非负数字', index),
                        index,
                    )
            unit = item.get("numeric_unit", "")
            if unit is not None and not isinstance(unit, str):
                error(
                    "question.numeric_unit_type",
                    tr('第 {0} 题 numeric_unit 必须是字符串', index),
                    index,
                )
            continue

        options = item.get("options")
        option_keys: list[str] = []
        if options is None:
            options = []
        if not isinstance(options, list):
            error("question.options_type", tr('第 {0} 题 options 必须是数组', index), index)
            options = []
        for position, option in enumerate(options, start=1):
            if not isinstance(option, dict):
                error("question.option_type", tr('第 {0} 题第 {1} 个选项不是对象', index, position), index)
                continue
            key = option.get("key")
            text = option.get("text")
            if not isinstance(key, str) or not _KEY_RE.match(key):
                error("question.option_key", tr('第 {0} 题选项编号无效：{1!r}（应为 A-H）', index, key), index)
                continue
            if key in option_keys:
                error("question.option_duplicate", tr('第 {0} 题选项编号重复：{1}', index, key), index)
            option_keys.append(key)
            if not isinstance(text, str) or not text.strip():
                error("question.option_text", tr('第 {0} 题选项 {1} 内容为空', index, key), index)

        if qtype == "judge":
            expected = ["A", "B"]
            if option_keys and sorted(option_keys) != expected:
                error("question.judge_options", tr('第 {0} 题为判断题，options 只能是 A（对）/ B（错）或省略', index), index)
            option_keys = expected
        elif qtype in ("single", "multiple"):
            if len(option_keys) < 2:
                error("question.options_count", tr('第 {0} 题至少需要 2 个选项', index), index)

        answer = item.get("answer")
        if not isinstance(answer, list):
            error("question.answer_type", tr('第 {0} 题 answer 必须是数组', index), index)
            answer = []
        if not answer and not allow_missing_answers:
            error("question.answer_missing", tr('第 {0} 题缺少答案', index), index)
        clean_answer: list[str] = []
        for token in answer:
            if not isinstance(token, str) or not _KEY_RE.match(token):
                error("question.answer_token", tr('第 {0} 题答案项无效：{1!r}（应为 A-H）', index, token), index)
                continue
            if token in clean_answer:
                error("question.answer_duplicate", tr('第 {0} 题答案重复：{1}', index, token), index)
                continue
            clean_answer.append(token)
        if clean_answer:
            if qtype == "single" and len(clean_answer) != 1:
                error("question.single_answer", tr('第 {0} 题为单选题，答案必须有且只有 1 个', index), index)
            if qtype == "judge":
                if len(clean_answer) != 1 or clean_answer[0] not in ("A", "B"):
                    error("question.judge_answer", tr('第 {0} 题为判断题，答案只能是 A（对）或 B（错）', index), index)
            if qtype in ("single", "multiple"):
                outside = [key for key in clean_answer if key not in option_keys]
                if outside:
                    error(
                        "question.answer_out_of_range",
                        tr('第 {0} 题答案 {1} 不在选项中', index, ', '.join(outside)),
                        index,
                    )

    return issues
