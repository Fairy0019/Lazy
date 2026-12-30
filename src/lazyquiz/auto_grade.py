"""Deterministic auto-grading helpers for cloze blanks and numeric answers.

No language model / semantic matching is involved: cloze answers compare
normalized literal strings (with optional ``|``-separated alias answers in the
bank), and numeric answers compare parsed floats within an absolute tolerance.
"""

from __future__ import annotations

import math
import re
import unicodedata

_BLANK_RE = re.compile(r"_{2,}|＿{2,}|（\s+）|\(\s+\)|【\s*】")
_LINE_MARKER_RE = re.compile(
    r"^\s*(?:[（(]\s*\d{1,2}\s*[）)]|[①②③④⑤⑥⑦⑧⑨⑩]|\d{1,2}\s*[.、．)）:：])\s*"
)
_EDGE_PUNCT = " \t\r\n。．.；;，,、!?！？\"'“”‘’"


def count_cloze_blanks(stem: str) -> int:
    """Count visible blank markers (``____`` / ``（ ）`` / ``【 】``) in a stem."""

    return len(_BLANK_RE.findall(str(stem or "")))


def normalize_text_answer(text: object, *, case_sensitive: bool = False) -> str:
    """NFKC + collapse whitespace + trim edge punctuation (case optional)."""

    value = unicodedata.normalize("NFKC", str(text or ""))
    value = re.sub(r"\s+", " ", value).strip()
    value = value.strip(_EDGE_PUNCT)
    if not case_sensitive:
        value = value.lower()
    return value


def _clean_reference_line(line: str) -> str:
    value = _LINE_MARKER_RE.sub("", str(line or "").strip()).strip()
    return value.strip(_EDGE_PUNCT).strip()


def split_cloze_answers(reference_answer: str, blank_count: int) -> list[list[str]]:
    """Conservatively split a reference answer into ``blank_count`` answers.

    Returns an empty list when the split is ambiguous (never guesses).
    """

    if blank_count <= 0:
        return []
    reference = str(reference_answer or "").strip()
    if not reference:
        return []
    if blank_count == 1:
        cleaned = _clean_reference_line(reference) or reference
        return [[cleaned]]

    lines = [
        _clean_reference_line(line)
        for line in reference.splitlines()
        if _clean_reference_line(line)
    ]
    if len(lines) == blank_count:
        return [[line] for line in lines]

    for separator in (r"[；;]", r"[、]", r"[，,]"):
        parts = [
            _clean_reference_line(part) or part.strip()
            for part in re.split(separator, reference)
            if part.strip()
        ]
        if len(parts) == blank_count:
            return [[part] for part in parts]
    return []


def build_cloze_blanks(stem: str, reference_answer: str) -> list[dict]:
    """Build ``blanks`` from stem markers + reference answer (empty if unclear)."""

    count = count_cloze_blanks(stem)
    answers = split_cloze_answers(reference_answer, count)
    if not answers:
        return []
    return [{"answers": item, "case_sensitive": False} for item in answers]


def _normalize_blanks(blanks: object) -> list[dict]:
    result: list[dict] = []
    if not isinstance(blanks, list):
        return result
    for blank in blanks:
        if not isinstance(blank, dict):
            continue
        answers: list[str] = []
        for answer in blank.get("answers") or []:
            text = str(answer or "").strip()
            if text:
                answers.append(text)
        if answers:
            result.append(
                {"answers": answers, "case_sensitive": bool(blank.get("case_sensitive"))}
            )
    return result


def grade_cloze(blanks: list[dict], user_answers: list[str]) -> list[dict]:
    """Grade each blank; returns per-blank detail dicts (1-based ``index``)."""

    results: list[dict] = []
    clean_blanks = _normalize_blanks(blanks)
    for index, blank in enumerate(clean_blanks):
        user = str(user_answers[index] if index < len(user_answers) else "" or "")
        answers: list[str] = list(blank["answers"])
        case_sensitive = bool(blank.get("case_sensitive"))
        normalized_user = normalize_text_answer(user, case_sensitive=case_sensitive)
        correct = bool(normalized_user) and any(
            normalized_user
            == normalize_text_answer(answer, case_sensitive=case_sensitive)
            for answer in answers
        )
        results.append(
            {
                "index": index + 1,
                "user": user.strip(),
                "correct": correct,
                "answers": answers,
            }
        )
    return results


def parse_number(text: object) -> float | None:
    """Parse a typed number (supports commas and simple ``a/b`` fractions)."""

    raw = unicodedata.normalize("NFKC", str(text or "")).strip()
    if not raw:
        return None
    raw = raw.replace(",", "").replace(" ", "")
    fraction = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)/([+-]?\d+(?:\.\d+)?)", raw)
    if fraction:
        numerator = float(fraction.group(1))
        denominator = float(fraction.group(2))
        if denominator == 0:
            return None
        return numerator / denominator
    try:
        return float(raw)
    except ValueError:
        return None


def normalize_numeric_answer(value: object) -> str:
    """Canonical string for a numeric answer (empty when not parseable)."""

    raw = str(value if value is not None else "").strip()
    if not raw:
        return ""
    parsed = parse_number(raw)
    if parsed is None:
        return raw
    if abs(parsed - round(parsed)) < 1e-12:
        return str(int(round(parsed)))
    return format(parsed, ".12g")


def _strip_unit(value: str, unit: str) -> str:
    text = value.strip()
    clean_unit = str(unit or "").strip()
    if clean_unit and text.endswith(clean_unit):
        text = text[: -len(clean_unit)].strip()
    return text


def numeric_is_configured(question: dict) -> bool:
    return bool(str(question.get("numeric_answer") or "").strip()) and (
        parse_number(question.get("numeric_answer")) is not None
    )


def format_numeric_expected(question: dict) -> str:
    answer = normalize_numeric_answer(question.get("numeric_answer")) or str(
        question.get("numeric_answer") or ""
    )
    tolerance = float(question.get("numeric_tolerance") or 0)
    unit = str(question.get("numeric_unit") or "").strip()
    text = answer
    if tolerance > 0:
        text += f" ± {format(tolerance, 'g')}"
    if unit:
        text += f" {unit}" if unit != "%" else "%"
    return text


def grade_numeric(question: dict, user_text: object) -> dict:
    """Compare a typed numeric answer within ``numeric_tolerance``."""

    expected_raw = str(question.get("numeric_answer") or "").strip()
    expected = parse_number(expected_raw)
    tolerance = max(0.0, float(question.get("numeric_tolerance") or 0))
    unit = str(question.get("numeric_unit") or "").strip()
    raw_user = str(user_text or "").strip()
    cleaned_user = _strip_unit(unicodedata.normalize("NFKC", raw_user), unit)
    user_value = parse_number(cleaned_user)
    correct = False
    if expected is not None and user_value is not None:
        correct = math.isclose(user_value, expected, rel_tol=0.0, abs_tol=tolerance + 1e-9)
    return {
        "configured": expected is not None,
        "correct": correct,
        "user": raw_user,
        "parsed_user": user_value,
        "expected": expected,
        "expected_text": format_numeric_expected(question),
        "tolerance": tolerance,
        "unit": unit,
    }
