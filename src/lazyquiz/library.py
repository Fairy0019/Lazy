"""Local question-bank library backed by JSON files in the user data directory."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path

from .diagnostics import Issue
from .i18n import tr
from .logging_setup import get_logger
from .schema import (
    OBJECTIVE_TYPES,
    REFERENCE_TYPES,
    SCHEMA_VERSION,
    TYPE_LABELS,
    question_key,
    validate_bank,
)
from .storage import safe_filename

logger = get_logger(__name__)


class BankImportError(ValueError):
    """Raised when an external bank file cannot be imported."""

    def __init__(self, message: str, issues: list[Issue] | None = None) -> None:
        super().__init__(message)
        self.issues = issues or []


@dataclass
class LoadedBank:
    path: Path
    name: str
    subject: str = ""
    description: str = ""
    source_file: str = ""
    questions: list[dict] = field(default_factory=list)

    @property
    def question_count(self) -> int:
        return len(self.questions)

    @property
    def objective_count(self) -> int:
        return sum(1 for q in self.questions if q.get("type") in OBJECTIVE_TYPES)

    @property
    def reference_count(self) -> int:
        return sum(1 for q in self.questions if q.get("type") in REFERENCE_TYPES)

    def type_counts(self) -> dict[str, int]:
        counts = {key: 0 for key in TYPE_LABELS}
        for question in self.questions:
            qtype = question.get("type")
            if qtype in counts:
                counts[qtype] += 1
        return counts


def _clean_question(question: dict, number: int) -> dict:
    """Keep only schema fields and make sure ``no`` is present."""

    qtype = question["type"]
    if qtype in REFERENCE_TYPES:
        points = []
        for point in question.get("answer_points") or []:
            if isinstance(point, dict):
                points.append(
                    {
                        "text": str(point.get("text", "")),
                        "keywords": [str(k) for k in point.get("keywords", []) if str(k).strip()],
                    }
                )
        item: dict = {
            "no": question.get("no", number),
            "type": qtype,
            "stem": question["stem"],
            "analysis": str(question.get("analysis", "") or ""),
            "chapter": str(question.get("chapter", "") or ""),
            "category": str(question.get("category", "") or ""),
            "reference_answer": str(question.get("reference_answer", "") or ""),
            "answer_points": points,
        }
        blanks = []
        for blank in question.get("blanks") or []:
            if isinstance(blank, dict):
                answers = [str(a).strip() for a in blank.get("answers", []) if str(a).strip()]
                if answers:
                    blanks.append(
                        {"answers": answers, "case_sensitive": bool(blank.get("case_sensitive"))}
                    )
        if blanks:
            item["blanks"] = blanks
        if qtype == "numeric":
            from .auto_grade import normalize_numeric_answer

            raw_numeric = question.get("numeric_answer", "")
            item["numeric_answer"] = normalize_numeric_answer(raw_numeric) or str(raw_numeric or "").strip()
            try:
                item["numeric_tolerance"] = max(0.0, float(question.get("numeric_tolerance") or 0))
            except (TypeError, ValueError):
                item["numeric_tolerance"] = 0.0
            item["numeric_unit"] = str(question.get("numeric_unit", "") or "")
        if question.get("material"):
            item["material"] = str(question["material"])
        if question.get("tags"):
            item["tags"] = [str(tag) for tag in question["tags"]]
        if question.get("difficulty") is not None:
            item["difficulty"] = question["difficulty"]
        return item

    item = {
        "no": question.get("no", number),
        "type": qtype,
        "stem": question["stem"],
        "options": [
            {"key": option["key"], "text": option["text"]}
            for option in question.get("options", [])
        ],
        "answer": list(question["answer"]),
        "analysis": str(question.get("analysis", "") or ""),
        "chapter": str(question.get("chapter", "") or ""),
    }
    if question.get("material"):
        item["material"] = str(question["material"])
    if question.get("tags"):
        item["tags"] = [str(tag) for tag in question["tags"]]
    if question.get("difficulty") is not None:
        item["difficulty"] = question["difficulty"]
    return item


def _bank_from_dict(path: Path, data: dict) -> LoadedBank:
    meta = data.get("bank") if isinstance(data.get("bank"), dict) else {}
    questions = [
        _clean_question(item, index)
        for index, item in enumerate(data.get("questions", []), start=1)
    ]
    return LoadedBank(
        path=path,
        name=str(meta.get("name") or path.stem),
        subject=str(meta.get("subject") or ""),
        description=str(meta.get("description") or ""),
        source_file=str(meta.get("source_file") or ""),
        questions=questions,
    )


def load_bank_file(path: str | Path) -> LoadedBank:
    """Read one bank file, raising ``BankImportError`` when invalid."""

    target = Path(path)
    try:
        data = json.loads(target.read_text(encoding="utf-8-sig"))
    except OSError as exc:
        logger.warning("无法读取题库文件 %s：%s", target, exc)
        raise BankImportError(tr('无法读取文件：{0}', exc)) from exc
    except json.JSONDecodeError as exc:
        logger.warning("题库 JSON 解析失败 %s：第 %s 行第 %s 列 %s", target, exc.lineno, exc.colno, exc.msg)
        raise BankImportError(
            tr('JSON 语法错误（第 {0} 行第 {1} 列）：{2}', exc.lineno, exc.colno, exc.msg)
        ) from exc
    issues = validate_bank(data)
    if issues:
        logger.warning("题库校验未通过 %s：%s", target, issues[0].message)
        raise BankImportError(tr('题库校验未通过（{0} 个问题）：{1}', len(issues), issues[0].message), issues)
    return _bank_from_dict(target, data)


class BankLibrary:
    """Manage bank JSON files inside a single directory."""

    def __init__(self, banks_dir: str | Path) -> None:
        self.banks_dir = Path(banks_dir)
        self.banks_dir.mkdir(parents=True, exist_ok=True)

    def scan(self) -> tuple[list[LoadedBank], list[tuple[Path, list[Issue]]]]:
        """Load all valid banks and report invalid files separately."""

        banks: list[LoadedBank] = []
        invalid: list[tuple[Path, list[Issue]]] = []
        for path in sorted(self.banks_dir.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8-sig"))
            except OSError as exc:
                invalid.append((path, [Issue("bank.read_error", tr('无法读取：{0}', exc), "error")]))
                continue
            except json.JSONDecodeError as exc:
                invalid.append(
                    (
                        path,
                        [
                            Issue(
                                "bank.json_error",
                                tr('JSON 语法错误（第 {0} 行第 {1} 列）：{2}', exc.lineno, exc.colno, exc.msg),
                                "error",
                            )
                        ],
                    )
                )
                continue
            issues = validate_bank(data)
            if issues:
                invalid.append((path, issues))
                continue
            banks.append(_bank_from_dict(path, data))
        banks.sort(key=lambda bank: bank.name)
        return banks, invalid

    def _unique_target(self, name: str) -> Path:
        stem = safe_filename(name)
        target = self.banks_dir / f"{stem}.json"
        counter = 2
        while target.exists():
            target = self.banks_dir / f"{stem}-{counter}.json"
            counter += 1
        return target

    def import_json(self, source: str | Path, *, name: str | None = None) -> Path:
        """Validate and copy an external bank JSON into the library.

        If a bank with the same name and identical content already exists, the
        existing file is returned.  Different content with the same name gets a
        numeric suffix so nothing is overwritten.
        """

        source_path = Path(source).resolve()
        try:
            data = json.loads(source_path.read_text(encoding="utf-8-sig"))
        except OSError as exc:
            raise BankImportError(tr('无法读取文件：{0}', exc)) from exc
        except json.JSONDecodeError as exc:
            raise BankImportError(
                tr('JSON 语法错误（第 {0} 行第 {1} 列）：{2}', exc.lineno, exc.colno, exc.msg)
            ) from exc

        issues = validate_bank(data)
        if issues:
            raise BankImportError(
                tr('题库校验未通过（{0} 个问题）：{1}', len(issues), issues[0].message), issues
            )

        meta = data.get("bank") if isinstance(data.get("bank"), dict) else {}
        bank_name = (name or str(meta.get("name") or "")).strip() or source_path.stem
        meta = dict(meta)
        meta["name"] = bank_name
        data = dict(data)
        data["bank"] = meta
        data.setdefault("schema_version", SCHEMA_VERSION)

        if source_path.parent == self.banks_dir.resolve():
            return source_path

        # Deduplicate against existing banks by content.
        for existing in sorted(self.banks_dir.glob("*.json")):
            try:
                existing_data = json.loads(existing.read_text(encoding="utf-8-sig"))
            except Exception as exc:
                logger.debug("导入题库去重时跳过无法解析的文件 %s：%s", existing.name, exc)
                continue
            if _comparable(existing_data) == _comparable(data):
                return existing

        target = self._unique_target(bank_name)
        payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        temp = target.with_name(target.name + ".tmp")
        temp.write_text(payload, encoding="utf-8")
        temp.replace(target)
        return target

    def remove(self, path: str | Path) -> None:
        """Delete one bank file inside the library directory."""

        target = Path(path).resolve()
        banks_dir = self.banks_dir.resolve()
        if target.parent != banks_dir:
            raise ValueError(tr('只能删除题库文件夹内的文件'))
        target.unlink()

    def update_subject(self, path: str | Path, subject: str) -> Path:
        """Update ``bank.subject`` in an existing library JSON file in place."""

        target = Path(path).resolve()
        banks_dir = self.banks_dir.resolve()
        if target.parent != banks_dir:
            raise ValueError(tr('只能修改题库文件夹内的文件'))
        try:
            data = json.loads(target.read_text(encoding="utf-8-sig"))
        except OSError as exc:
            raise BankImportError(tr('无法读取文件：{0}', exc)) from exc
        except json.JSONDecodeError as exc:
            raise BankImportError(
                tr('JSON 语法错误（第 {0} 行第 {1} 列）：{2}', exc.lineno, exc.colno, exc.msg)
            ) from exc
        if not isinstance(data, dict):
            raise BankImportError(tr('题库顶层必须是一个 JSON 对象'))
        meta = data.get("bank") if isinstance(data.get("bank"), dict) else {}
        meta = dict(meta)
        meta["subject"] = str(subject or "").strip()
        data = dict(data)
        data["bank"] = meta
        issues = validate_bank(data)
        if issues:
            raise BankImportError(
                tr('题库校验未通过（{0} 个问题）：{1}', len(issues), issues[0].message), issues
            )
        payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        temp = target.with_name(target.name + ".tmp")
        temp.write_text(payload, encoding="utf-8")
        temp.replace(target)
        return target

    def example_source(self) -> Path | None:
        from .storage import example_path

        return example_path()


def _comparable(data: dict) -> str:
    meta = data.get("bank") if isinstance(data.get("bank"), dict) else {}
    payload = {
        "schema_version": data.get("schema_version", SCHEMA_VERSION),
        "bank": {
            "name": meta.get("name", ""),
            "subject": meta.get("subject", ""),
            "description": meta.get("description", ""),
            "source_file": meta.get("source_file", ""),
        },
        "questions": data.get("questions", []),
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def flatten_questions(banks: list[LoadedBank]) -> list[dict]:
    """Return a flat, study-ready question list with ``qkey`` and bank name."""

    result: list[dict] = []
    for bank in banks:
        for index, question in enumerate(bank.questions, start=1):
            item = copy.deepcopy(question)
            item.setdefault("no", index)
            item["bank_name"] = bank.name
            item["bank_file"] = bank.path.name
            item["qkey"] = question_key(question)
            if item.get("type") == "judge" and not item.get("options"):
                item["options"] = [{"key": "A", "text": "对"}, {"key": "B", "text": "错"}]
            result.append(item)
    return result
