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
# Exam-paper titles act as chapters so numbering / answer keys can restart per
# paper (e.g. "《金融学》期末考试（闭卷）试卷A").
_EXAM_PAPER_RE = re.compile(
    r"^.{0,36}(?:试卷|试题卷)\s*[A-Ha-h一二三四五六七八九十]+(?:\s*[（(][^）)]{0,16}[）)])?$"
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
    if (
        _CHAPTER_RE.match(s)
        or _SECTION_UNIT_RE.match(s)
        or _SPECIAL_CHAPTER_RE.match(s)
        or _EXAM_PAPER_RE.match(s)
    ):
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
_REFERENCE_KIND_ALIASES: dict[str, str] = {
    # Subjective / short-answer family
    "主观题": "subjective",
    "简答题": "subjective",
    "简答": "subjective",
    "论述题": "subjective",
    "论述": "subjective",
    "材料分析题": "subjective",
    "材料分析": "subjective",
    "材料题": "subjective",
    "名词解释": "subjective",
    "名词解释题": "subjective",
    "辨析题": "subjective",
    "辨析": "subjective",
    "问答题": "subjective",
    "问答": "subjective",
    "分析题": "subjective",
    "非选择题": "subjective",
    # Translation family (direct comparison)
    "翻译题": "translation",
    "翻译": "translation",
    "英译汉": "translation",
    "汉译英": "translation",
    "句子翻译": "translation",
    "段落翻译": "translation",
    # Cloze family (direct comparison)
    "填空题": "cloze",
    "填空": "cloze",
    "完形填空": "cloze",
    # Generic direct-compare family for future / science-like types
    "计算题": "reference",
    "计算": "reference",
    "证明题": "reference",
    "证明": "reference",
    "综合题": "reference",
    "综合": "reference",
    "应用题": "reference",
    "应用": "reference",
    "案例题": "reference",
    "案例": "reference",
    "默写题": "reference",
    "默写": "reference",
    "改错题": "reference",
    "改错": "reference",
    "写作": "reference",
    "作文": "reference",
    "对照题": "reference",
    "参考题": "reference",
    "其他题": "reference",
    # Programming / code questions (Java etc.) are stored as reference cards.
    "编程题": "reference",
    "程序题": "reference",
    "代码题": "reference",
    "程序设计题": "reference",
    "程序阅读题": "reference",
    "编程": "reference",
    # Numeric auto-graded fill-in (calculation result / value + optional unit)
    "数值题": "numeric",
    "数值填空": "numeric",
    "计算填空题": "numeric",
}
# Kept for prefix matching of composite labels such as "简答与论述".
_SKIP_KEYWORDS = tuple(_REFERENCE_KIND_ALIASES) + ("其他",)


def _header_core(line: str) -> str:
    s = normalize_line(line)
    if not s or len(s) > 30:
        return ""
    core = _TYPE_PREFIX_RE.sub("", s, count=1)
    core = re.split(r"[（(:：]", core, maxsplit=1)[0].strip()
    return core.rstrip("、.．。 ")


_COMPOSITE_REFERENCE_SPLIT_RE = re.compile(r"\s*(?:以及|与|和|及|、|/|／|\+|＋|或)\s*")
_REFERENCE_KIND_PRIORITY = {
    "reference": 4,
    "subjective": 3,
    "translation": 2,
    "cloze": 1,
    "numeric": 0,
}


def _single_reference_kind(label: str) -> str | None:
    if label in _REFERENCE_KIND_ALIASES:
        return _REFERENCE_KIND_ALIASES[label]
    if label.endswith("题") and label[:-1] in _REFERENCE_KIND_ALIASES:
        return _REFERENCE_KIND_ALIASES[label[:-1]]
    return None


def resolve_reference_label(label: str) -> tuple[str, str] | None:
    """Map a section title to ``(kind, category_label)``.

    Accepts a single known type name ("简答题", "计算题") or a composite title
    whose parts are all known type names ("简答题与论述题", "计算与分析题").
    Composite titles keep their full text as category label; when the parts
    belong to different families the reference-answer kind wins, so
    "计算与分析题" yields ``reference`` cards instead of ``subjective``.
    """

    text = (label or "").strip().rstrip("、.．。 ")
    if not text:
        return None
    direct = _single_reference_kind(text)
    if direct is not None:
        return direct, text
    parts = [part.strip() for part in _COMPOSITE_REFERENCE_SPLIT_RE.split(text) if part.strip()]
    if len(parts) < 2:
        return None
    kinds: list[str] = []
    for part in parts:
        kind = _single_reference_kind(part)
        if kind is None:
            return None
        kinds.append(kind)
    kind = max(kinds, key=lambda item: _REFERENCE_KIND_PRIORITY.get(item, -1))
    return kind, text


def is_composite_reference_label(label: str) -> bool:
    """True when ``label`` is a composite title such as "计算与分析题"."""

    text = (label or "").strip().rstrip("、.．。 ")
    if not text or _single_reference_kind(text) is not None:
        return False
    return resolve_reference_label(text) is not None


def detect_reference_header(line: str) -> tuple[str, str] | None:
    """Recognise section headers for reference-answer cards.

    Returns ``(kind, category_label)`` where kind is one of ``subjective`` /
    ``translation`` / ``cloze`` / ``reference``.  Objective headers such as
    "一、单选题" return ``None``.  Composite labels such as
    "二、计算与分析题" or "二、简答题与论述题" are accepted when every part is
    a known type name.
    """

    if detect_type_header(line) is not None:
        return None
    core = _header_core(line)
    if not core or len(core) > 10:
        return None
    return resolve_reference_label(core)


_CHAPTER_TITLE_RE = re.compile(
    rf"^第\s*[{CN_NUM}]+\s*(?:章|讲|单元|篇|部分|专题)(?:\s*[:：、.．\-—]?\s*(.*))?$"
)


def detect_chapter_reference_header(line: str) -> tuple[str, str] | None:
    """Recognise chapter headings that name only reference question types.

    ``第十三章 简答题与论述题`` and ``第十四章 计算与分析题`` open reference-card
    sections themselves.  Ordinary chapters (``第十七章 商业银行管理深化``) and
    chapters whose title is not a pure type name (``第十二章 名词解释汇编``,
    ``第十六章 判断题``) are left untouched.  Returns ``(kind, title)``.
    """

    chapter = detect_chapter(line)
    if not chapter:
        return None
    match = _CHAPTER_TITLE_RE.match(chapter)
    if not match:
        return None
    title = (match.group(1) or "").strip()
    if not title:
        return None
    resolved = resolve_reference_label(title)
    if resolved is None:
        return None
    return resolved


def detect_skip_header(line: str) -> bool:
    """True for reference-answer section headers ("二、主观题", "三、翻译题" ...).

    Objective question extraction stops at these headers until the next
    chapter, type header or answer header; a separate reference-card extractor
    picks up their content.
    """

    if detect_reference_header(line) is not None:
        return True
    core = _header_core(line)
    if not core or len(core) > 10:
        return False
    return any(core.startswith(keyword) for keyword in _SKIP_KEYWORDS)


_PART_HEADER_RE = re.compile(
    rf"^第\s*[{CN_NUM}]+\s*部分(?:\s*[:：、.．\-—]?\s*(.*))?$"
)
_OBJECTIVE_PART_WORDS = ("选择题", "客观题", "单选题", "多选题", "判断题", "选择", "客观")


def _part_title(line: str) -> str | None:
    s = normalize_line(line)
    m = _PART_HEADER_RE.match(s)
    if not m:
        return None
    return (m.group(1) or s).strip()


def detect_reference_part(line: str) -> tuple[str, str] | None:
    """Recognise umbrella part headers such as ``第二部分 编程题汇总``.

    These parts may contain several sub-chapters (``第1章 ...``) that all belong
    to the same reference-card section, unlike an ordinary chapter heading.
    """

    title = _part_title(line)
    if title is None:
        return None
    matches = [
        (keyword, kind)
        for keyword, kind in _REFERENCE_KIND_ALIASES.items()
        if keyword and keyword in title
    ]
    if not matches:
        return None
    matches.sort(key=lambda item: len(item[0]), reverse=True)
    keyword, kind = matches[0]
    return kind, keyword


def detect_objective_part(line: str) -> bool:
    """True for umbrella part headers such as ``第一部分 选择题汇总``."""

    title = _part_title(line)
    if title is None or detect_reference_part(line) is not None:
        return False
    return any(word in title for word in _OBJECTIVE_PART_WORDS)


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
    r"(?:(?:参考答案|标准答案)(?:与|及)?(?:解析|评分要点|评分标准|评分细则|答案要点)?"
    r"|答案表|答案部分|答案汇总|答案与解析|答案及解析|答案)"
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
# Questions whose stem starts with a year/decade: "2.1938年，……" / "11.20世纪50年代……".
# These look like decimals at first glance, so only date-like prefixes are
# accepted here (keeping "1.5倍速是什么" a non-question line).
_QUESTION_START_DATE_RE = re.compile(
    r"^\s*(\d{1,3})\s*[.．]\s*(\d{4}\s*年.*|\d{2}\s*世纪.*)$"
)
_QUESTION_DI_TI_RE = re.compile(r"^\s*第\s*(\d{1,3})\s*题\s*[:：、.．]?\s*(.*)$")
# Rare typo in real banks: the number is glued to the stem, e.g. "2标志着……".
# Only used by the parser when it has already seen the options of a question.
_BARE_QUESTION_START_RE = re.compile(r"^\s*(\d{1,2})(?=[\u4e00-\u9fff“（(《])(.*)$")


def match_bare_question_start(line: str) -> tuple[int, str] | None:
    """Match ``2 stem`` (missing delimiter) in a post-options context only."""

    s = normalize_line(line)
    m = _BARE_QUESTION_START_RE.match(s)
    if m:
        return int(m.group(1)), m.group(2).strip()
    return None


def match_question_start(line: str) -> tuple[int, str] | None:
    """Match ``1. stem`` / ``1、stem`` / ``第1题 stem`` / ``2.1938年……``.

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
    m = _QUESTION_START_DATE_RE.match(s)
    if m:
        return int(m.group(1)), m.group(2).strip()
    return None


_PREFIXED_REFERENCE_LABELS = "|".join(
    re.escape(label)
    for label in sorted(
        (
            label
            for label, kind in _REFERENCE_KIND_ALIASES.items()
            if kind == "reference" and label.endswith("题")
        ),
        key=len,
        reverse=True,
    )
)
_PREFIXED_REFERENCE_ITEM_RE = re.compile(
    rf"^\s*(?:{_PREFIXED_REFERENCE_LABELS})\s*(\d{{1,3}})\s*[:：]\s*(.*)$"
)


def match_prefixed_reference_item(line: str) -> tuple[int, str] | None:
    """Match label-prefixed reference items such as ``计算题 3：...``.

    Only used inside reference-card sections of kind ``reference``; returns
    ``(source_number, rest)`` with the label prefix removed.
    """

    s = normalize_line(line)
    if not s:
        return None
    m = _PREFIXED_REFERENCE_ITEM_RE.match(s)
    if m:
        return int(m.group(1)), m.group(2).strip()
    return None


# ---------------------------------------------------------------------------
# Options
# ---------------------------------------------------------------------------

OPTION_START_RE = re.compile(
    r"^\s*(?:[（(]\s*([A-Ha-h])\s*[）)]|([A-Ha-h])\s*[.、．:：)）])\s*(.*)$"
)
# Some teacher-made banks write options as "A鸦片战争" (letter + Chinese text
# with no delimiter at all).  Restricted to a letter immediately followed by
# CJK text / CJK punctuation to avoid eating English words.
_OPTION_NODELIM_RE = re.compile(
    r"^\s*([A-Ha-h])\s*([\u3400-\u9fff“”‘’\"'（(《【].*)$"
)
_OPTION_BARE_RE = re.compile(r"^\s*([A-Ha-h])\s*$")
# A marker is either "(A)" anywhere or "A." at line start / after whitespace.
_OPTION_MARK_RE = re.compile(
    r"(?:[（(]\s*([A-Ha-h])\s*[）)]|(?:^|(?<=\s))([A-H])\s*[.、．:：)）])\s*"
)


def parse_option_line(line: str) -> list[tuple[str, str]] | None:
    """Parse an option line into ``[(key, text), ...]``.

    Supports a single option per line and several options on one line such as
    ``A. 甲  B. 乙  C. 丙  D. 丁`` (also ``A、甲`` / ``（A）甲`` / ``A甲``).
    Returns ``None`` when the line does not start with an option marker.
    """

    s = normalize_line(line)
    if not s:
        return None

    if _OPTION_BARE_RE.match(s):
        return [(s.strip().upper(), "")]

    m = OPTION_START_RE.match(s)
    if not m:
        nodilim = _OPTION_NODELIM_RE.match(s)
        if nodilim:
            return [(nodilim.group(1).upper(), nodilim.group(2).strip())]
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


_FIRST_INLINE_OPTION_RE = re.compile(
    r"(?:^|(?<=[\s。？！？；;：:）)】\]》]))([A-Ha-h])\s*[.、．:：)）]\s*"
)


def split_inline_options(line: str) -> tuple[str, list[tuple[str, str]]] | None:
    """Split a stem line that also contains inline options.

    Handles teacher-made banks such as
    ``1．货币在执行价值尺度职能时（ ）。A．需要现实货币  B．只需…`` where the
    question stem and all options live in one paragraph.  Only a consecutive
    run starting from ``A`` with at least two options is accepted, so ordinary
    sentences mentioning ``A.`` are not split.
    """

    s = normalize_line(line)
    if len(s) < 4:
        return None
    first_re = _FIRST_INLINE_OPTION_RE
    starts = list(first_re.finditer(s))
    for first in starts:
        if first.group(1).upper() != "A" or first.start() == 0:
            continue
        stem = s[: first.start()].strip()
        if not stem:
            continue
        markers = [first]
        expected = "B"
        cursor = first.end()
        while True:
            pattern = re.compile(
                rf"(?<![A-Za-z])({expected})\s*[.、．:：)）]\s*",
                re.IGNORECASE,
            )
            match = pattern.search(s, cursor)
            if match is None:
                break
            markers.append(match)
            cursor = match.end()
            if expected == "H":
                break
            expected = chr(ord(expected) + 1)
        if len(markers) < 2:
            continue
        options: list[tuple[str, str]] = []
        for marker_index, marker in enumerate(markers):
            end = (
                markers[marker_index + 1].start()
                if marker_index + 1 < len(markers)
                else len(s)
            )
            options.append((marker.group(1).upper(), s[marker.end() : end].strip()))
        return stem, options
    return None
