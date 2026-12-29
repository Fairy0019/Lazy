"""Question bank data model and JSON validation (schema_version 1.0)."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

from .diagnostics import Issue

SCHEMA_VERSION = "1.0"
GENERATOR = "lazyquiz 0.2.0"
TYPES = ("single", "multiple", "judge")
TYPE_LABELS = {"single": "单选", "multiple": "多选", "judge": "判断"}
OPTION_KEYS = "ABCDEFGH"
_KEY_RE = re.compile(r"^[A-H]$")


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
    tags: list[str] = field(default_factory=list)
    difficulty: int | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "no": self.no,
            "type": self.type,
            "stem": self.stem,
            "options": [option.to_dict() for option in self.options],
            "answer": list(self.answer),
            "analysis": self.analysis,
            "chapter": self.chapter,
        }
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
    """Stable identity used later for wrong-answer books and history."""

    if isinstance(question, dict):
        qtype = str(question.get("type", ""))
        stem = str(question.get("stem", ""))
        answer = ",".join(str(item) for item in question.get("answer", []))
    else:
        qtype = question.type
        stem = question.stem
        answer = ",".join(question.answer)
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
        error("bank.not_object", "题库顶层必须是一个 JSON 对象")
        return issues

    version = data.get("schema_version")
    if version is not None and version != SCHEMA_VERSION:
        error("bank.schema_version", f"不支持的 schema_version：{version!r}（当前支持 {SCHEMA_VERSION}）")

    meta = data.get("bank")
    if meta is not None and not isinstance(meta, dict):
        error("bank.meta_type", "bank 字段必须是对象")
        meta = {}
    meta = meta or {}
    if "name" in meta and not isinstance(meta["name"], str):
        error("bank.name_type", "bank.name 必须是字符串")

    questions = data.get("questions")
    if not isinstance(questions, list):
        error("bank.questions_missing", "缺少 questions 数组")
        return issues
    if not questions:
        error("bank.questions_empty", "questions 为空，没有可导入的题目")
        return issues

    for index, item in enumerate(questions, start=1):
        if not isinstance(item, dict):
            error("question.not_object", f"第 {index} 题不是 JSON 对象", index)
            continue

        qtype = item.get("type")
        if qtype not in TYPES:
            error("question.type", f"第 {index} 题题型无效：{qtype!r}（只支持 single / multiple / judge）", index)

        stem = item.get("stem")
        if not isinstance(stem, str) or not stem.strip():
            error("question.stem", f"第 {index} 题题干为空", index)

        options = item.get("options")
        option_keys: list[str] = []
        if options is None:
            options = []
        if not isinstance(options, list):
            error("question.options_type", f"第 {index} 题 options 必须是数组", index)
            options = []
        for position, option in enumerate(options, start=1):
            if not isinstance(option, dict):
                error("question.option_type", f"第 {index} 题第 {position} 个选项不是对象", index)
                continue
            key = option.get("key")
            text = option.get("text")
            if not isinstance(key, str) or not _KEY_RE.match(key):
                error("question.option_key", f"第 {index} 题选项编号无效：{key!r}（应为 A-H）", index)
                continue
            if key in option_keys:
                error("question.option_duplicate", f"第 {index} 题选项编号重复：{key}", index)
            option_keys.append(key)
            if not isinstance(text, str) or not text.strip():
                error("question.option_text", f"第 {index} 题选项 {key} 内容为空", index)

        if qtype == "judge":
            expected = ["A", "B"]
            if option_keys and sorted(option_keys) != expected:
                error("question.judge_options", f"第 {index} 题为判断题，options 只能是 A（对）/ B（错）或省略", index)
            option_keys = expected
        elif qtype in ("single", "multiple"):
            if len(option_keys) < 2:
                error("question.options_count", f"第 {index} 题至少需要 2 个选项", index)

        answer = item.get("answer")
        if not isinstance(answer, list):
            error("question.answer_type", f"第 {index} 题 answer 必须是数组", index)
            answer = []
        if not answer and not allow_missing_answers:
            error("question.answer_missing", f"第 {index} 题缺少答案", index)
        clean_answer: list[str] = []
        for token in answer:
            if not isinstance(token, str) or not _KEY_RE.match(token):
                error("question.answer_token", f"第 {index} 题答案项无效：{token!r}（应为 A-H）", index)
                continue
            if token in clean_answer:
                error("question.answer_duplicate", f"第 {index} 题答案重复：{token}", index)
                continue
            clean_answer.append(token)
        if clean_answer:
            if qtype == "single" and len(clean_answer) != 1:
                error("question.single_answer", f"第 {index} 题为单选题，答案必须有且只有 1 个", index)
            if qtype == "judge":
                if len(clean_answer) != 1 or clean_answer[0] not in ("A", "B"):
                    error("question.judge_answer", f"第 {index} 题为判断题，答案只能是 A（对）或 B（错）", index)
            if qtype in ("single", "multiple"):
                outside = [key for key in clean_answer if key not in option_keys]
                if outside:
                    error(
                        "question.answer_out_of_range",
                        f"第 {index} 题答案 {', '.join(outside)} 不在选项中",
                        index,
                    )

        for field_name in ("analysis", "chapter"):
            value = item.get(field_name, "")
            if value is not None and not isinstance(value, str):
                error("question.text_type", f"第 {index} 题 {field_name} 必须是字符串", index)
        tags = item.get("tags")
        if tags is not None and not (
            isinstance(tags, list) and all(isinstance(tag, str) for tag in tags)
        ):
            error("question.tags_type", f"第 {index} 题 tags 必须是字符串数组", index)
        difficulty = item.get("difficulty")
        if difficulty is not None and (
            isinstance(difficulty, bool) or not isinstance(difficulty, int) or not 1 <= difficulty <= 5
        ):
            error("question.difficulty", f"第 {index} 题 difficulty 必须是 1-5 的整数", index)

    return issues
