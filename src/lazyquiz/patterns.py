"""Line-level recognisers for question-bank documents.

All functions take a raw line and return normalised matches (or ``None``).
They are deliberately conservative: a line that merely *contains* a keyword
(like a question stem mentioning "单选题") must not be mistaken for a header.
"""

from __future__ import annotations

import re

from .textnorm import normalize_line

CN_NUM = "一二三四五六七八九十百千万零〇两0-9"

# ---------------------------------------------------------------------------
# Chapter / section headers
# ---------------------------------------------------------------------------

_CHAPTER_RE = re.compile(
    rf"^第\s*[{CN_NUM}]+\s*(?:章|讲|单元|篇|部分|专题)(?:\s*[:：、.．\-—]?\s*.*)?$"
)
_SECTION_UNIT_RE = re.compile(
    rf"^第\s*[{CN_NUM}]+\s*(?:节|课)(?:$|[\s:：、.．\-—].*$)"
)
_SPECIAL_CHAPTER_RE = re.compile(
    r"^(?:(?:导论|绪论|引言)(?:\s*[:：、.．\-—]?\s*.{0,30})?"
    rf"|专题\s*[{CN_NUM}]+(?:\s*[:：、.．\-—]?\s*.*)?)$"
)


def detect_chapter(line: str) -> str | None:
    """Return the chapter heading text, or ``None`` if the line is not one."""

    s = normalize_line(line)
    if not s or len(s) > 40:
        return None
    if re.search(r"[？?]", s):
        return None
    if QUESTION_START_RE.match(s) or OPTION_START_RE.match(s):
        return None
    if _CHAPTER_RE.match(s) or _SECTION_UNIT_RE.match(s) or _SPECIAL_CHAPTER_RE.match(s):
        return s
    return None


# ---------------------------------------------------------------------------
# Question-type headers, e.g. "一、单选题" / "（二）多项选择题（每题2分）"
# ---------------------------------------------------------------------------

_TYPE_PREFIX_RE = re.compile(
    r"^\s*(?:[（(]\s*[一二三四五六七八九十]+\s*[）)]|[一二三四五六七八九十]+\s*[、.．]|\d{1,3}\s*[、.．)）])\s*"
)
_SINGLE_NAMES = {"单选题", "单选", "单项选择", "单项选择题", "选择题", "选择"}
_MULTIPLE_NAMES = {
    "多选题",
    "多选",
    "多项选择",
    "多项选择题",
    "不定项",
    "不定项选择",
    "不定项选择题",
}
_JUDGE_NAMES = {"判断题", "判断", "是非题", "是非", "对错题", "对错"}


def detect_type_header(line: str) -> str | None:
    """Return ``single`` / ``multiple`` / ``judge`` for a question-type heading."""

    s = normalize_line(line)
    if not s or len(s) > 40:
        return None
    core = _TYPE_PREFIX_RE.sub("", s, count=1)
    core = re.split(r"[（(:：]", core, maxsplit=1)[0].strip()
    core = core.rstrip("、.．。 ")
    if not core or len(core) > 9:
        return None
    if core in _MULTIPLE_NAMES:
        return "multiple"
    if core in _SINGLE_NAMES:
        return "single"
    if core in _JUDGE_NAMES:
        return "judge"
    return None


# ---------------------------------------------------------------------------
# Answer / analysis headers
# ---------------------------------------------------------------------------

ANSWER_HEADER_RE = re.compile(
    r"^\s*(?:[一二三四五六七八九十]+\s*[、.．]\s*)?"
    r"(?:参考答案与解析|参考答案及解析|参考答案|标准答案|答案表|答案部分|答案汇总|答案与解析|答案及解析|答案)"
    r"(?:\s*[（(][^）)]{0,20}[）)])?\s*[:：]?\s*$"
)

INLINE_ANSWER_RE = re.compile(
    r"^\s*(?:[【\[]\s*(?:参考|标准|正确)?答案\s*[】\]]\s*[:：]?"
    r"|(?:参考|标准|正确)?答案\s*[:：]?)\s*(.+?)\s*$"
)

ANALYSIS_LINE_RE = re.compile(
    r"^\s*(?:[【\[]\s*(?:答案)?(?:解析|详解)\s*[】\]]\s*[:：]?"
    r"|(?:答案)?(?:解析|详解)\s*[:：])\s*(.*)$"
)

INLINE_ANALYSIS_SPLIT_RE = re.compile(
    r"(?:[【\[]\s*(?:答案)?(?:解析|详解)\s*[】\]]\s*[:：]?|(?:答案)?(?:解析|详解)\s*[:：])"
)


# ---------------------------------------------------------------------------
# Questions
# ---------------------------------------------------------------------------

QUESTION_START_RE = re.compile(r"^\s*(\d{1,3})\s*[.、．)）]\s*(?!\d)(.*)$")
_QUESTION_DI_TI_RE = re.compile(r"^\s*第\s*(\d{1,3})\s*题\s*[:：、.．]?\s*(.*)$")


def match_question_start(line: str) -> tuple[int, str] | None:
    """Match ``1. stem`` / ``1、stem`` / ``第1题 stem``.

    Returns ``(source_number, rest_of_line)``.
    """

    s = normalize_line(line)
    if not s:
        return None
    m = _QUESTION_DI_TI_RE.match(s)
    if m:
        return int(m.group(1)), m.group(2).strip()
    m = QUESTION_START_RE.match(s)
    if m:
        return int(m.group(1)), m.group(2).strip()
    return None


# ---------------------------------------------------------------------------
# Options
# ---------------------------------------------------------------------------

OPTION_START_RE = re.compile(
    r"^\s*(?:[（(]\s*([A-Ha-h])\s*[）)]|([A-Ha-h])\s*[.、．:：)）])\s*(.*)$"
)
_OPTION_BARE_RE = re.compile(r"^\s*([A-Ha-h])\s*$")
# A marker is either "(A)" anywhere or "A." at line start / after whitespace.
_OPTION_MARK_RE = re.compile(
    r"(?:[（(]\s*([A-Ha-h])\s*[）)]|(?:^|(?<=\s))([A-Ha-h])\s*[.、．:：)）])\s*"
)


def parse_option_line(line: str) -> list[tuple[str, str]] | None:
    """Parse an option line into ``[(key, text), ...]``.

    Supports a single option per line and several options on one line such as
    ``A. 甲  B. 乙  C. 丙  D. 丁`` (also ``A、甲`` / ``（A）甲``).
    Returns ``None`` when the line does not start with an option marker.
    """

    s = normalize_line(line)
    if not s:
        return None

    if _OPTION_BARE_RE.match(s):
        return [(s.strip().upper(), "")]

    m = OPTION_START_RE.match(s)
    if not m:
        return None

    first = (m.group(1) or m.group(2)).upper()
    markers = list(_OPTION_MARK_RE.finditer(s))
    keys = [(mm.group(1) or mm.group(2)).upper() for mm in markers]
    consecutive = (
        bool(markers)
        and markers[0].start() == 0
        and all(key == chr(ord(first) + i) for i, key in enumerate(keys))
    )
    if consecutive and len(markers) > 1:
        result: list[tuple[str, str]] = []
        for i, marker in enumerate(markers):
            end = markers[i + 1].start() if i + 1 < len(markers) else len(s)
            result.append((keys[i], s[marker.end() : end].strip()))
        return result

    # A line that starts with a valid marker but whose later markers are not
    # consecutive is treated as a single option, not split heuristically.
    return [(first, m.group(3).strip())]
