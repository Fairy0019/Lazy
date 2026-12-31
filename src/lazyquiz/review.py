"""Editable review session (no Tk dependency, fully unit-testable).

The parser produces a *draft* plus a list of :class:`Issue` diagnostics.  The
review workbench lets the user fix questions one by one; this module keeps the
editable bank, recomputes content issues as the user edits, tracks advisory
notes from the parser, and saves the final JSON.
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Iterable
from pathlib import Path

from .diagnostics import Issue
from .i18n import tr
from .pipeline import ExtractionResult
from .reference import build_answer_points
from .schema import OBJECTIVE_TYPES, REFERENCE_TYPES, TYPES, Bank, Option, Question, validate_bank
from .textnorm import preview

_OPTION_KEY_RE = re.compile(r"^[A-H]$")

# Issue codes that are derived directly from the current question content and
# therefore become outdated as soon as the user edits the question.
_CONTENT_CODES = frozenset(
    {
        "empty_stem",
        "too_few_options",
        "option_key_invalid",
        "duplicate_option_key",
        "empty_option_text",
        "missing_answer",
        "answer_not_in_options",
        "answer_token_invalid",
        "single_answer_count",
        "judge_answer_count",
        "answer_unresolved",
        "empty_point_text",
        "empty_keyword",
        "numeric_answer_invalid",
        "numeric_tolerance_invalid",
        "blank_answers_empty",
    }
)


class SaveValidationError(ValueError):
    """Raised when the bank still has structural errors and cannot be saved."""

    def __init__(self, issues: list[Issue]) -> None:
        self.issues = issues
        lines = "\n".join(f"- {issue.message}" for issue in issues[:8])
        more = tr('\n…… 还有 {0} 条', len(issues) - 8) if len(issues) > 8 else ""
        super().__init__(tr('题库仍有结构问题，无法保存：\n{0}{1}', lines, more))


def check_question(question: Question) -> list[Issue]:
    """Recompute content issues for one editable question."""

    issues: list[Issue] = []
    number = question.no

    def add(code: str, message: str) -> None:
        issues.append(Issue(code=code, message=message, severity="warning", question_no=number))

    stem_preview = preview(question.stem) or tr('无题干')
    if not question.stem.strip():
        add("empty_stem", tr('第 {0} 题题干为空', number))

    qtype = question.type
    if qtype not in TYPES:
        add("question_type", tr('第 {0} 题题型无效：{1!r}', number, qtype))
        return issues

    if qtype in REFERENCE_TYPES:
        # Reference cards are not auto-graded.  An empty reference answer is a
        # legitimate "no-answer card", not an error.
        for position, point in enumerate(question.answer_points or [], start=1):
            if not isinstance(point, dict) or not str(point.get("text", "")).strip():
                add("empty_point_text", tr('第 {0} 题第 {1} 个要点内容为空', number, position))
                continue
            keywords = point.get("keywords")
            if keywords is not None and (
                not isinstance(keywords, list)
                or any(not isinstance(keyword, str) or not keyword.strip() for keyword in keywords)
            ):
                add("empty_keyword", tr('第 {0} 题第 {1} 个要点存在空关键词', number, position))
        for position, blank in enumerate(question.blanks or [], start=1):
            if not isinstance(blank, dict):
                add("blank_answers_empty", tr('第 {0} 题第 {1} 个填空项无法识别', number, position))
                continue
            answers = blank.get("answers")
            if not (
                isinstance(answers, list)
                and answers
                and all(isinstance(answer, str) and answer.strip() for answer in answers)
            ):
                add("blank_answers_empty", tr('第 {0} 题第 {1} 个填空项没有答案', number, position))
        if question.type == "numeric":
            raw_numeric = str(question.numeric_answer or "").strip()
            if raw_numeric:
                from .auto_grade import parse_number

                if parse_number(raw_numeric) is None:
                    add(
                        "numeric_answer_invalid",
                        tr('第 {0} 题数值答案无法识别为数字：{1!r}', number, raw_numeric),
                    )
            try:
                tolerance = float(question.numeric_tolerance or 0)
            except (TypeError, ValueError):
                tolerance = -1.0
            if tolerance < 0:
                add("numeric_tolerance_invalid", tr('第 {0} 题允许误差必须是非负数字', number))
        return issues

    if qtype == "judge":
        if not question.answer:
            add("missing_answer", tr('第 {0} 题（{1}）还没有选择答案（对 / 错）', number, stem_preview))
        elif len(question.answer) != 1 or question.answer[0] not in ("A", "B"):
            add("judge_answer_count", tr('第 {0} 题判断题答案只能是“对”或“错”其中一个', number))
        return issues

    # single / multiple
    if len(question.options) < 2:
        add("too_few_options", tr('第 {0} 题至少需要 2 个选项（当前 {1} 个）', number, len(question.options)))

    keys: list[str] = []
    seen: set[str] = set()
    for option in question.options:
        key = option.key.upper()
        if not _OPTION_KEY_RE.match(key):
            add("option_key_invalid", tr('第 {0} 题选项编号 {1!r} 无效（应为 A-H）', number, option.key))
        if key in seen:
            add("duplicate_option_key", tr('第 {0} 题选项 {1} 重复', number, key))
        else:
            seen.add(key)
            keys.append(key)
        if not option.text.strip():
            add("empty_option_text", tr('第 {0} 题选项 {1} 内容为空', number, key))

    if not question.answer:
        add("missing_answer", tr('第 {0} 题（{1}）还没有选择答案', number, stem_preview))
        return issues

    valid_keys = set(keys)
    for key in question.answer:
        if key not in valid_keys:
            add("answer_not_in_options", tr('第 {0} 题答案 {1} 不在选项中', number, key))
    answer_set = set(question.answer)
    if qtype == "single" and len(answer_set) != 1:
        add("single_answer_count", tr('第 {0} 题是单选题，只能有 1 个答案（当前 {1} 个）', number, len(answer_set)))
    if qtype == "multiple" and len(answer_set) < 1:
        add("missing_answer", tr('第 {0} 题（{1}）还没有选择答案', number, stem_preview))
    return issues


class ReviewSession:
    """Mutable review state for one extracted document."""

    def __init__(self, result: ExtractionResult) -> None:
        self.result = result
        self.source_path = result.source_path
        self.source_name = Path(result.source_path).name if result.source_path else tr('未命名题库')
        self.bank: Bank = Bank(
            name=result.bank.name,
            subject=result.bank.subject,
            description=result.bank.description,
            source_file=result.bank.source_file,
            questions=copy.deepcopy(result.bank.questions),
        )
        self.original_issues: list[Issue] = list(result.issues)
        self._original_types: dict[int, str] = {
            index: question.type for index, question in enumerate(self.bank.questions)
        }
        self._doc_issues: list[Issue] = [
            issue for issue in self.original_issues if issue.question_no is None
        ]
        self._original_by_question: dict[int, list[Issue]] = {}
        for issue in self.original_issues:
            if issue.question_no is not None:
                self._original_by_question.setdefault(issue.question_no, []).append(issue)
        self._acknowledged: set[int] = set()
        self.dirty = False

    # -- basic accessors ---------------------------------------------------

    @property
    def questions(self) -> list[Question]:
        return self.bank.questions

    @property
    def name(self) -> str:
        return self.bank.name

    def set_name(self, name: str) -> None:
        cleaned = name.strip()
        self.bank.name = cleaned or (
            Path(self.source_name).stem if self.source_name else tr('未命名题库')
        )
        self.dirty = True

    def set_subject(self, subject: str) -> None:
        cleaned = str(subject or "").strip()
        if cleaned != self.bank.subject:
            self.bank.subject = cleaned
            self.dirty = True

    def display_name(self) -> str:
        return self.bank.name or tr('未命名题库')

    # -- issues ------------------------------------------------------------

    def _advisory_issues(self, index0: int) -> list[Issue]:
        if index0 in self._acknowledged:
            return []
        question = self.bank.questions[index0]
        advisory: list[Issue] = []
        for issue in self._original_by_question.get(index0 + 1, []):
            if issue.code in _CONTENT_CODES:
                continue
            if (
                issue.code == "type_adjusted"
                and question.type != self._original_types.get(index0)
            ):
                # The user already resolved the type conflict manually.
                continue
            advisory.append(issue)
        return advisory

    def content_issues_for(self, index0: int) -> list[Issue]:
        return check_question(self.bank.questions[index0])

    def issues_for(self, index0: int) -> list[Issue]:
        """All current issues for a question (content + unacknowledged advisory)."""

        return self.content_issues_for(index0) + self._advisory_issues(index0)

    def advisory_issues_for(self, index0: int) -> list[Issue]:
        return self._advisory_issues(index0)

    def has_advisory(self, index0: int) -> bool:
        return bool(self._advisory_issues(index0))

    def has_content_issues(self, index0: int) -> bool:
        return bool(self.content_issues_for(index0))

    def acknowledge(self, index0: int) -> None:
        """Hide advisory notes for a question (only meaningful once content is valid)."""

        self._acknowledged.add(index0)

    def is_acknowledged(self, index0: int) -> bool:
        return index0 in self._acknowledged

    def advisory_acknowledgeable(self) -> list[int]:
        """Indexes whose advisory notes can be acknowledged in one batch.

        Questions with unresolved content issues (missing answer, bad options,
        ...) are deliberately excluded: their advisory notes should stay visible
        until the content is fixed.
        """

        return [
            index0
            for index0 in range(len(self.bank.questions))
            if self.has_advisory(index0) and not self.has_content_issues(index0)
        ]

    def acknowledge_all_advisories(self) -> int:
        """Acknowledge all currently eligible advisory notes; return count."""

        candidates = self.advisory_acknowledgeable()
        for index0 in candidates:
            self.acknowledge(index0)
        return len(candidates)

    # -- batch editing helpers (used by the GUI) ---------------------------

    def set_chapter_for(self, indexes: Iterable[int], chapter: str) -> int:
        """Set the chapter on selected questions; return number changed."""

        cleaned = str(chapter or "").strip()
        changed = 0
        seen: set[int] = set()
        for index0 in indexes:
            if index0 in seen or not 0 <= index0 < len(self.bank.questions):
                continue
            seen.add(index0)
            question = self.bank.questions[index0]
            if question.chapter != cleaned:
                question.chapter = cleaned
                changed += 1
        if changed:
            self.dirty = True
        return changed

    def change_type_for(self, indexes: Iterable[int], new_type: str) -> int:
        """Switch the type of selected questions; return number changed."""

        if new_type not in TYPES:
            return 0
        changed = 0
        seen: set[int] = set()
        for index0 in indexes:
            if index0 in seen or not 0 <= index0 < len(self.bank.questions):
                continue
            seen.add(index0)
            if self.bank.questions[index0].type == new_type:
                continue
            self.change_type(index0, new_type)
            changed += 1
        return changed

    def question_has_issues(self, index0: int) -> bool:
        return bool(self.issues_for(index0))

    def issues(self) -> list[Issue]:
        """Document-level issues first, then one group per question in order."""

        all_issues: list[Issue] = list(self._doc_issues)
        for index0 in range(len(self.bank.questions)):
            all_issues.extend(self.issues_for(index0))
        return all_issues

    def stats(self) -> dict[str, int]:
        questions = self.bank.questions
        issues = self.issues()
        flagged = sum(
            1 for index0 in range(len(questions)) if self.question_has_issues(index0)
        )
        objective = [q for q in questions if q.type in OBJECTIVE_TYPES]
        reference = [q for q in questions if q.type in REFERENCE_TYPES]
        return {
            "total": len(questions),
            "objective_total": len(objective),
            "reference_total": len(reference),
            "single": sum(1 for q in objective if q.type == "single"),
            "multiple": sum(1 for q in objective if q.type == "multiple"),
            "judge": sum(1 for q in objective if q.type == "judge"),
            "subjective": sum(1 for q in reference if q.type == "subjective"),
            "translation": sum(1 for q in reference if q.type == "translation"),
            "cloze": sum(1 for q in reference if q.type == "cloze"),
            "reference": sum(1 for q in reference if q.type == "reference"),
            "answered": sum(1 for q in objective if q.answer),
            "missing_answers": sum(1 for q in objective if not q.answer),
            "no_answer_cards": sum(1 for q in reference if not q.reference_answer.strip()),
            "flagged_questions": flagged,
            "issues": len(issues),
            "doc_issues": len(self._doc_issues),
            "chapters": len({q.chapter for q in questions if q.chapter}),
        }

    def rebuild_reference_points(self, index0: int) -> None:
        """Recompute points + keywords from the current reference answer."""

        question = self.bank.questions[index0]
        if question.type not in REFERENCE_TYPES:
            return
        answer = question.reference_answer.strip()
        question.answer_points = build_answer_points(answer) if answer else []
        self.dirty = True

    # -- type switching helpers (used by the GUI) -------------------------

    def change_type(self, index0: int, new_type: str) -> None:
        """Switch question type (including objective <-> reference cards)."""

        if new_type not in TYPES:
            return
        question = self.bank.questions[index0]
        if question.type == new_type:
            return
        old_type = question.type
        if question.type in REFERENCE_TYPES and new_type in OBJECTIVE_TYPES:
            question.type = new_type
            question.category = ""
            question.reference_answer = ""
            question.answer_points = []
            question.blanks = []
            question.numeric_answer = ""
            question.numeric_tolerance = 0.0
            question.numeric_unit = ""
            question.material = ""
            if new_type == "judge":
                question.options = [Option("A", "对"), Option("B", "错")]
            else:
                question.options = [Option(key, "") for key in "ABCD"]
            question.answer = []
            self.dirty = True
            return
        if question.type in OBJECTIVE_TYPES and new_type in REFERENCE_TYPES:
            from .schema import TYPE_LABELS

            question.type = new_type
            question.options = []
            question.answer = []
            question.category = TYPE_LABELS.get(new_type, "")
            question.reference_answer = ""
            question.answer_points = []
            question.blanks = []
            question.numeric_answer = ""
            question.numeric_tolerance = 0.0
            question.numeric_unit = ""
            question.material = ""
            self.dirty = True
            return
        if question.type in REFERENCE_TYPES and new_type in REFERENCE_TYPES:
            question.type = new_type
            if new_type != "cloze":
                question.blanks = []
            if new_type != "numeric":
                question.numeric_answer = ""
                question.numeric_tolerance = 0.0
                question.numeric_unit = ""
            self.dirty = True
            return
        if new_type == "judge":
            # Map old A/B answers onto 对/错; anything else is cleared.
            answer = [key for key in question.answer if key in ("A", "B")]
            question.options = [Option("A", "对"), Option("B", "错")]
            question.answer = sorted(set(answer)) if len(set(answer)) == 1 else []
        elif old_type == "judge":
            # Keep the canonical 对/错 options as editable regular options.
            question.options = [Option("A", "对"), Option("B", "错")]
            question.answer = [key for key in question.answer if key in ("A", "B")]
        else:
            if new_type == "single" and len(set(question.answer)) > 1:
                question.answer = [question.answer[0]]
            keys = {option.key for option in question.options}
            question.answer = [key for key in question.answer if key in keys]
        question.type = new_type
        self.dirty = True

    # -- serialization -----------------------------------------------------

    def to_bank_dict(self) -> dict:
        return self.bank.to_dict()

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_bank_dict(), ensure_ascii=False, indent=indent) + "\n"

    def blocking_errors(self) -> list[Issue]:
        """Structural schema errors that must be fixed before any save."""

        return validate_bank(self.to_bank_dict(), allow_missing_answers=True)

    def default_output_path(self) -> Path:
        if self.source_path:
            source = Path(self.source_path)
            return source.with_name(f"{source.stem}.lazy.json")
        return Path(f"{self.display_name()}.lazy.json")

    def save(self, path: str | Path) -> Path:
        """Atomically write the bank JSON. Raises :class:`SaveValidationError`."""

        errors = self.blocking_errors()
        if errors:
            raise SaveValidationError(errors)
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(target.name + ".tmp")
        temp.write_text(self.to_json(), encoding="utf-8")
        temp.replace(target)
        self.dirty = False
        return target


def session_from_bank_file(path: str | Path) -> ReviewSession:
    """Open an existing library bank JSON as an editable :class:`ReviewSession`.

    This makes saved no-answer reference cards editable later: the user can
    open the bank in the review workbench, fill in reference answers / points,
    and save the JSON back to the library.
    """

    from .library import load_bank_file

    target = Path(path)
    loaded = load_bank_file(target)
    questions: list[Question] = []
    for index, item in enumerate(loaded.questions, start=1):
        qtype = str(item.get("type") or "")
        common: dict = {
            "no": int(item.get("no") or index),
            "type": qtype,
            "stem": str(item.get("stem") or ""),
            "analysis": str(item.get("analysis") or ""),
            "chapter": str(item.get("chapter") or ""),
            "material": str(item.get("material") or ""),
            "tags": list(item.get("tags") or []),
            "difficulty": item.get("difficulty"),
        }
        if qtype in REFERENCE_TYPES:
            common.update(
                category=str(item.get("category") or ""),
                reference_answer=str(item.get("reference_answer") or ""),
                answer_points=copy.deepcopy(item.get("answer_points") or []),
                blanks=copy.deepcopy(item.get("blanks") or []),
                numeric_answer=str(item.get("numeric_answer") or ""),
                numeric_tolerance=float(item.get("numeric_tolerance") or 0),
                numeric_unit=str(item.get("numeric_unit") or ""),
            )
            questions.append(Question(**common))
        else:
            options = [Option(str(opt.get("key")), str(opt.get("text"))) for opt in item.get("options") or []]
            if qtype == "judge" and not options:
                options = [Option("A", "对"), Option("B", "错")]
            common.update(options=options, answer=list(item.get("answer") or []))
            questions.append(Question(**common))
    bank = Bank(
        name=loaded.name,
        questions=questions,
        subject=loaded.subject,
        description=loaded.description,
        source_file=loaded.source_file,
    )
    result = ExtractionResult(
        bank=bank,
        issues=[],
        stats={"total": len(questions)},
        source_path=str(target),
        format="json",
    )
    return ReviewSession(result)


__all__ = [
    "ReviewSession",
    "SaveValidationError",
    "check_question",
    "session_from_bank_file",
]
