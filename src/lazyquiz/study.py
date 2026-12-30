"""Practice / exam session engine (pure logic, no UI dependencies)."""

from __future__ import annotations

import copy
import datetime as _dt
import math
import random
import time
from collections.abc import Iterable

from .i18n import tr
from .schema import REFERENCE_TYPES, TYPE_LABELS, question_key

MODE_LABELS = {
    "quick": "快速练习",
    "sequential": "顺序练习",
    "random": "随机练习",
    "exam": "模拟考试",
    "wrong": "错题练习",
    "recite": "背题模式",
}
MODES = tuple(MODE_LABELS.keys())
INSTANT_MODES = ("quick", "sequential", "random", "wrong")
AUTO_ADVANCE_MODES = ("quick", "wrong")


class StudyError(ValueError):
    """Invalid session operation (empty answer, modifying a submitted question...)."""


def pick_questions(
    pool: Iterable[dict],
    mode: str,
    count: int = 0,
    *,
    rng: random.Random | None = None,
) -> list[dict]:
    """Select questions for a practice mode (not used for exams)."""

    generator = rng or random
    items = [copy.deepcopy(question) for question in pool]
    if mode in ("random", "quick", "wrong"):
        generator.shuffle(items)
    if count and int(count) > 0:
        items = items[: int(count)]
    return items


ALL_CHAPTERS = "全部章节"


def chapters_for(questions: Iterable[dict], *, types: Iterable[str] | None = None) -> list[str]:
    """Ordered unique non-empty chapter names from a question list."""

    allowed = set(types) if types is not None else None
    chapters: list[str] = []
    for question in questions:
        if allowed is not None and question.get("type") not in allowed:
            continue
        chapter = str(question.get("chapter") or "").strip()
        if chapter and chapter not in chapters:
            chapters.append(chapter)
    return chapters


def filter_by_chapter(questions: Iterable[dict], chapter: str | None) -> list[dict]:
    """Keep questions from one chapter; empty / 全部章节 means no filtering."""

    name = str(chapter or "").strip()
    if not name or name in (ALL_CHAPTERS, tr(ALL_CHAPTERS)):
        return list(questions)
    return [question for question in questions if str(question.get("chapter") or "").strip() == name]


def sample_exam(
    pool: Iterable[dict],
    count: int,
    types: Iterable[str] | None = None,
    *,
    rng: random.Random | None = None,
) -> list[dict]:
    """Randomly sample an exam paper from a pool, optionally filtering by type."""

    generator = rng or random
    allowed = set(types) if types else None
    candidates = [
        copy.deepcopy(question)
        for question in pool
        if allowed is None or question.get("type") in allowed
    ]
    if not candidates:
        return []
    wanted = max(1, min(int(count or 1), len(candidates)))
    return generator.sample(candidates, wanted)


def display_answer(qtype: str, answer: Iterable[str] | None) -> str:
    keys = [str(key) for key in (answer or [])]
    if not keys:
        return tr('（未作答）')
    if qtype == "judge":
        mapping = {"A": tr("对"), "B": tr("错")}
        return tr("、").join(mapping.get(key.upper(), key) for key in keys)
    return tr("、").join(keys)


def format_duration(seconds: float | int) -> str:
    total = max(0, int(seconds))
    return f"{total // 60:02d}:{total % 60:02d}"


def format_question_text(
    question: dict,
    *,
    user_answer: Iterable[str] | None = None,
    show_answer: bool = True,
    wrong_count: int | None = None,
) -> str:
    """Human-readable question block used in previews, results and wrong book."""

    qtype = str(question.get("type", ""))
    label = (
        str(question.get("category") or "").strip()
        if qtype in REFERENCE_TYPES
        else tr(TYPE_LABELS.get(qtype, qtype))
    )
    head = tr("【{0}】", label or tr(TYPE_LABELS.get(qtype, qtype)))
    if question.get("chapter"):
        head += f" {question['chapter']}"
    if question.get("bank_name"):
        head += f"  ·  {question['bank_name']}"
    material = str(question.get("material") or "").strip()
    if qtype in REFERENCE_TYPES:
        lines = [head]
        if material:
            lines.extend([tr('材料：'), material, ""])
        lines.extend([str(question.get("stem", "")), ""])
        reference = str(question.get("reference_answer") or "").strip()
        if reference:
            lines.append(tr('参考答案：'))
            lines.append(reference)
        else:
            lines.append(tr('参考答案：（原文未提供）'))
        if question.get("analysis"):
            lines.append("")
            lines.append(tr('解析：') + str(question["analysis"]))
        return "\n".join(lines)
    lines = [head]
    if material:
        lines.extend([tr('材料：'), material, ""])
    lines.extend([str(question.get("stem", "")), ""])
    for option in question.get("options") or []:
        option_text = str(option.get("text", ""))
        if qtype == "judge" and option_text in ("对", "错"):
            option_text = tr(option_text)
        lines.append(f"{option.get('key', '?')}. {option_text}")
    if show_answer:
        lines.append("")
        lines.append(tr('正确答案：') + display_answer(qtype, question.get("answer", [])))
    if user_answer is not None:
        lines.append(tr('你的答案：') + display_answer(qtype, user_answer))
    if question.get("analysis"):
        lines.append(tr('解析：') + str(question["analysis"]))
    if wrong_count is not None:
        lines.append("")
        lines.append(tr('累计答错 {0} 次', wrong_count))
    return "\n".join(lines)


def is_correct_answer(question: dict, user_answer: Iterable[str] | None) -> bool:
    user = {str(key) for key in (user_answer or [])}
    expected = {str(key) for key in question.get("answer", [])}
    return bool(user) and user == expected


def grade_items(questions: list[dict], answers: dict[int, list[str]]) -> list[dict]:
    """Build the graded item dictionaries stored in history/results."""

    items: list[dict] = []
    for index, question in enumerate(questions):
        user = sorted({str(key) for key in (answers.get(index) or [])})
        options = question.get("options") or []
        if question.get("type") == "judge" and not options:
            options = [{"key": "A", "text": "对"}, {"key": "B", "text": "错"}]
        items.append(
            {
                "qkey": question.get("qkey") or question_key(question),
                "type": question.get("type", "single"),
                "stem": question.get("stem", ""),
                "options": copy.deepcopy(options),
                "answer": list(question.get("answer", [])),
                "analysis": question.get("analysis", ""),
                "chapter": question.get("chapter", ""),
                "material": question.get("material", ""),
                "bank_name": question.get("bank_name", ""),
                "user_answer": user,
                "is_correct": is_correct_answer(question, user),
            }
        )
    return items


def stored_item_to_question(item: dict) -> dict:
    """Convert a history/wrong-book item back into a practice question."""

    question = {
        "no": 0,
        "type": item.get("type", "single"),
        "stem": item.get("stem", ""),
        "options": copy.deepcopy(item.get("options") or []),
        "answer": list(item.get("answer") or []),
        "analysis": item.get("analysis", ""),
        "chapter": item.get("chapter", ""),
        "material": item.get("material", ""),
        "bank_name": item.get("bank_name", ""),
    }
    if question["type"] == "judge" and not question["options"]:
        question["options"] = [{"key": "A", "text": "对"}, {"key": "B", "text": "错"}]
    question["qkey"] = item.get("qkey") or question_key(question)
    return question


def summarize(items: list[dict]) -> dict[str, int]:
    total = len(items)
    correct = sum(1 for item in items if item.get("is_correct"))
    answered = sum(1 for item in items if item.get("user_answer"))
    score = round(correct / total * 100) if total else 0
    return {
        "total": total,
        "correct": correct,
        "wrong": total - correct,
        "answered": answered,
        "unanswered": total - answered,
        "score": score,
    }


class StudySession:
    """State for one running practice / exam / recitation window."""

    def __init__(
        self,
        questions: Iterable[dict],
        mode: str,
        minutes: int = 0,
        *,
        started_at: _dt.datetime | None = None,
        start_ts: float | None = None,
    ) -> None:
        if mode not in MODES:
            raise StudyError(tr('未知模式：{0}', mode))
        self.questions: list[dict] = []
        for index, question in enumerate(questions, start=1):
            item = copy.deepcopy(question)
            item.setdefault("no", index)
            item.setdefault("qkey", question_key(item))
            if item.get("type") == "judge" and not item.get("options"):
                item["options"] = [{"key": "A", "text": "对"}, {"key": "B", "text": "错"}]
            self.questions.append(item)
        self.mode = mode
        self.minutes = max(0, int(minutes or 0))
        self.started_at = started_at or _dt.datetime.now()
        self.start_ts = float(start_ts if start_ts is not None else time.time())
        self.deadline_ts: float | None = (
            self.start_ts + self.minutes * 60 if mode == "exam" and self.minutes > 0 else None
        )
        self.answers: dict[int, list[str]] = {}
        self.submitted: set[int] = set()
        self.finished = False
        self._result: list[dict] | None = None

    # -- properties --------------------------------------------------------

    @property
    def total(self) -> int:
        return len(self.questions)

    @property
    def is_instant(self) -> bool:
        return self.mode in INSTANT_MODES

    def answer_for(self, index: int) -> list[str]:
        return list(self.answers.get(index, []))

    def is_submitted(self, index: int) -> bool:
        return index in self.submitted

    def answered_count(self) -> int:
        return sum(1 for value in self.answers.values() if value)

    # -- choices / submission ----------------------------------------------

    def choose(self, index: int, key: str, *, toggle: bool = False) -> list[str]:
        """Apply a click on an option and return the new selection.

        * exam mode: single/judge replace the selection; multi with
          ``toggle=True`` toggles the key;
        * instant modes: same rule, but refused once the question is submitted.
        """

        if self.finished:
            raise StudyError(tr('本次练习已结束'))
        if not 0 <= index < self.total:
            raise StudyError(tr('题目序号超出范围'))
        if self.mode == "recite":
            return []
        if self.mode != "exam" and index in self.submitted:
            return self.answer_for(index)
        question = self.questions[index]
        qtype = question.get("type")
        current = set(self.answers.get(index, []))
        if qtype == "multiple":
            if key in current:
                current.remove(key)
            else:
                current.add(key)
        else:
            current = {key}
        answer = sorted(current)
        if answer:
            self.answers[index] = answer
        else:
            self.answers.pop(index, None)
        return answer

    def submit_answer(self, index: int) -> bool:
        """Submit the current answer for an instant-feedback mode."""

        if self.mode not in INSTANT_MODES:
            raise StudyError(tr('当前模式不支持立即提交'))
        if self.finished:
            raise StudyError(tr('本次练习已结束'))
        if not 0 <= index < self.total:
            raise StudyError(tr('题目序号超出范围'))
        if not self.answers.get(index):
            raise StudyError(tr('请先选择答案'))
        self.submitted.add(index)
        return is_correct_answer(self.questions[index], self.answers[index])

    # -- timing ------------------------------------------------------------

    def remaining_seconds(self, now: float | None = None) -> int | None:
        if self.deadline_ts is None:
            return None
        current = time.time() if now is None else now
        return max(0, int(math.ceil(self.deadline_ts - current)))

    def elapsed_seconds(self, now: float | None = None) -> int:
        current = time.time() if now is None else now
        return max(0, int(current - self.start_ts))

    def is_expired(self, now: float | None = None) -> bool:
        if self.deadline_ts is None:
            return False
        current = time.time() if now is None else now
        return current >= self.deadline_ts

    # -- finishing ---------------------------------------------------------

    def finish(self) -> list[dict]:
        """Grade and return the items saved to history (idempotent)."""

        if self._result is not None:
            return self._result
        self.finished = True
        if self.mode == "recite":
            self._result = []
            return self._result
        if self.mode == "exam":
            self._result = grade_items(self.questions, self.answers)
            return self._result
        indices = sorted(index for index in self.submitted if self.answers.get(index))
        subset_questions = [self.questions[index] for index in indices]
        subset_answers = {new: self.answers[old] for new, old in enumerate(indices)}
        self._result = grade_items(subset_questions, subset_answers)
        return self._result

    def result_summary(self, items: list[dict] | None = None) -> dict[str, int]:
        return summarize(self._result if items is None and self._result is not None else items or [])
