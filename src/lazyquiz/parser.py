"""Rule-based question-bank parser.

The parser walks lines from a :class:`~lazyquiz.documents.ir.Document` with a
small state machine:

* ``questions`` mode: recognises chapter headings, question-type headings,
  question starts, options, inline ``答案：`` / ``解析：`` lines;
* ``answers`` mode: recognises pure answer-key lines and answer tables,
  while still tracking chapter / type sub-headings so that per-chapter and
  per-type keys are scoped correctly.

Key design points:

* Answer keys are indexed by ``(chapter, section_type, number)``; when a
  document restarts numbering in every chapter, keys never bleed across
  chapters.
* Entering an explicit "参考答案" section resets the answer context, so a
  document-wide answer table at the end is not mistakenly attributed to the
  last chapter.
* Headings that appear *inside* the answer section are only used as key
  context; they never become phantom chapters/questions until a real question
  line appears.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .answer_key import KeyScan, parse_key_table, scan_key_line
from .diagnostics import Issue
from .documents.ir import Document, TableBlock, TextBlock
from .patterns import (
    ANALYSIS_LINE_RE,
    ANSWER_HEADER_RE,
    CN_NUM,
    INLINE_ANALYSIS_SPLIT_RE,
    INLINE_ANSWER_RE,
    detect_chapter,
    detect_chapter_reference_header,
    detect_objective_part,
    detect_reference_part,
    detect_skip_header,
    detect_type_header,
    match_bare_question_start,
    match_question_start,
    parse_option_line,
    split_inline_options,
)
from .schema import OBJECTIVE_TYPES, REFERENCE_TYPES, TYPE_LABELS, Option, Question
from .textnorm import clean_multiline, clean_text, nfkc, normalize_line, preview, smart_join

_PAGE_NOISE_RE = re.compile(
    r"^(?:第\s*\d+\s*页(?:\s*[，,/]?\s*共\s*\d+\s*页)?|[-—–]?\s*\d{1,3}\s*[-—–]?)$"
)
_MATERIAL_START_RE = re.compile(
    r"^\s*(?:"
    r"材料\s*[一二三四五六七八九十\d]*\s*(?:[:：、.]|\s|$)"
    r"|(?:[（(]?[一二三四五六七八九十\d]+[）)]?\s*)?"
    r"阅读(?:下面|下列|以下)?(?:的)?(?:材料|短文|文本|文章)"
    r"|根据(?:下面|下列|以下)?(?:的)?(?:材料|短文|文本|文章)"
    r"|(?:Passage|Text)\s+[A-Za-z0-9]+"
    r")"
)

# ---------------------------------------------------------------------------
# Answer token helpers
# ---------------------------------------------------------------------------

_TRUE_JUDGE = {"A", "对", "正确", "√", "✓", "T", "TRUE", "Y", "YES", "是", "1"}
_FALSE_JUDGE = {"B", "错", "错误", "×", "✗", "X", "F", "FALSE", "N", "NO", "否", "0"}
_PLAIN_LETTER_RE = re.compile(r"^([A-Ha-h])[.、．:：)）]?$")
_ANSWER_PREFIX_RE = re.compile(r"^(?:参考|正确|标准)?答案\s*[:：]?\s*")
_JUDGE_OPTION_TEXTS_TRUE = {"对", "正确", "√", "✓", "是", "T", "TRUE"}
_JUDGE_OPTION_TEXTS_FALSE = {"错", "错误", "×", "✗", "否", "F", "FALSE"}
_EDGE_PUNCT_RE = re.compile(r"^[ 。.．:：)）（(]+|[ 。.．:：)）（(]+$")


def _strip_edge_punct(text: str) -> str:
    return _EDGE_PUNCT_RE.sub("", text)


def judge_token_to_key(token: str) -> str | None:
    """Map a judge answer token to ``A`` (true) or ``B`` (false)."""

    text = nfkc(token).strip()
    text = _ANSWER_PREFIX_RE.sub("", text)
    text = _strip_edge_punct(text)
    if not text:
        return None
    upper = text.upper()
    if text in _TRUE_JUDGE or upper in _TRUE_JUDGE:
        return "A"
    if text in _FALSE_JUDGE or upper in _FALSE_JUDGE:
        return "B"
    return None


def _is_plain_option_letter(token: str) -> bool:
    return bool(_PLAIN_LETTER_RE.match(nfkc(token).strip()))


def is_judge_symbol(token: str) -> bool:
    """True for judge tokens such as ``对`` / ``√`` (but not plain ``A``/``B``)."""

    return judge_token_to_key(token) is not None and not _is_plain_option_letter(token)


def letters_from_token(token: str) -> tuple[list[str], bool]:
    """Parse one answer token (``A`` / ``ABD`` / ``A、B``) into letters.

    Returns ``(letters, ok)``; ``ok`` is False when the token is not made of
    option letters at all.
    """

    text = nfkc(token).strip()
    text = _ANSWER_PREFIX_RE.sub("", text)
    text = _strip_edge_punct(text)
    if not text:
        return [], False
    if re.fullmatch(r"[A-Ha-h]+", text):
        return [char.upper() for char in text], True
    parts = [part for part in re.split(r"[、,，;；/\s]+", text) if part]
    letters: list[str] = []
    for part in parts:
        match = _PLAIN_LETTER_RE.match(part.strip())
        if not match:
            return [], False
        letters.append(match.group(1).upper())
    return letters, bool(letters)


_DEFINITION_PREFIX_RE = re.compile(r"^([^：:，。；;（）()\s]{1,10})[：:]")
_DEFINITION_QUOTE_START = ("“", "‘", '"', "'", "「", "『")


def _looks_like_definition_line(rest: str) -> bool:
    """Heuristic for outline/glossary lines such as ``货币：从商品世界…``.

    Review-note documents often contain numbered definitions before a real
    question section.  They are not objective questions; treating them as such
    creates dozens of empty-option warnings.  Quoted-speech stems such as
    ``马克思说：“……”`` must stay objective questions.
    """

    text = rest.strip()
    if len(text) < 18 or "？" in text or "?" in text:
        return False
    if re.search(r"[（(]\s*[）)]", text):
        return False
    match = _DEFINITION_PREFIX_RE.match(text)
    if not match:
        return False
    term = match.group(1)
    if term.endswith(("说", "认为", "指出", "提出", "强调", "写道", "曰", "问", "答")):
        return False
    after_colon = text[match.end() :].lstrip()
    if after_colon.startswith(_DEFINITION_QUOTE_START):
        return False
    return True


def _split_inline_answer_note(value: str) -> tuple[str, str]:
    """Separate an answer token from a trailing note: ``B。解析…`` / ``B（提示…）``."""

    text = value.strip()
    note_match = re.match(
        r"^([A-Ha-h]{1,8}|对|错|正确|错误|√|×)\s*[（(](.*)[）)]\s*$", text
    )
    if note_match:
        return note_match.group(1), note_match.group(2).strip()
    head, sep, tail = text.partition("。")
    if sep and head.strip() and tail.strip():
        return head.strip(), tail.strip()
    return text, ""


def tokenize_answer_value(value: str) -> list[str]:
    """Split the text after ``答案：`` into raw answer tokens."""

    text = nfkc(value).strip()
    text = _ANSWER_PREFIX_RE.sub("", text)
    text = text.strip(" 。.．;；")
    text = re.sub(r"^(?:选|选项)\s*", "", text)
    if not text:
        return []
    parts = re.split(r"[、,，;；/\s]+", text)
    tokens: list[str] = []
    for part in parts:
        # Drop a trailing annotation such as "A（正确）" or "B（解析见下）".
        part = re.sub(r"[（(][^（）()]{0,30}[）)]\s*$", "", part)
        cleaned = _strip_edge_punct(part.strip())
        if cleaned:
            tokens.append(cleaned)
    return tokens


def _options_are_judge(raw_options: list[dict[str, str]]) -> bool:
    if len(raw_options) != 2:
        return False
    first = nfkc(raw_options[0]["text"]).strip().upper()
    second = nfkc(raw_options[1]["text"]).strip().upper()
    return first in _JUDGE_OPTION_TEXTS_TRUE and second in _JUDGE_OPTION_TEXTS_FALSE


# ---------------------------------------------------------------------------
# Raw draft structures
# ---------------------------------------------------------------------------


@dataclass
class RawOption:
    key: str
    parts: list[str] = field(default_factory=list)


@dataclass
class RawQuestion:
    no: int | None
    chapter: str = ""
    section_type: str | None = None
    page: int | None = None
    stem_parts: list[str] = field(default_factory=list)
    options: list[RawOption] = field(default_factory=list)
    inline_answer: list[str] | None = None
    analysis_parts: list[str] = field(default_factory=list)
    material: str = ""
    field: str = "stem"  # stem | option | analysis


@dataclass(slots=True)
class ParseResult:
    questions: list[Question]
    issues: list[Issue]
    stats: dict[str, int]


# ---------------------------------------------------------------------------
# Scoped answer-key index
# ---------------------------------------------------------------------------


_CHAPTER_KEY_RE = re.compile(
    rf"^第\s*([{CN_NUM}]+)\s*(章|讲|单元|篇|部分|专题|节|课)"
)
_TOPIC_KEY_RE = re.compile(rf"^专题\s*([{CN_NUM}]+)")
_CN_DIGIT_VALUES = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
_CN_UNIT_VALUES = {"十": 10, "百": 100, "千": 1000}


def _parse_cn_number(text: str) -> int | None:
    """Parse ``"一"`` / ``"十二"`` / ``"二十三"`` / ``"3"`` into an int."""

    if text.isdigit():
        return int(text)
    total = 0
    current = 0
    for char in text:
        if char in _CN_DIGIT_VALUES:
            current = _CN_DIGIT_VALUES[char]
        elif char in _CN_UNIT_VALUES:
            unit = _CN_UNIT_VALUES[char]
            total += (current or 1) * unit
            current = 0
        else:
            return None
    return total + current


def chapter_key(chapter: str | None) -> str | None:
    """Canonical chapter identifier used for matching question/key scopes.

    ``"第一章 导论"`` (question heading), ``"第一章"`` and ``"第1章"`` (answer
    key headings) must refer to the same scope, so only the structural part is
    kept and Chinese numerals are normalised to digits.
    """

    if not chapter:
        return None
    text = normalize_line(nfkc(chapter))
    match = _CHAPTER_KEY_RE.match(text)
    if match:
        number = _parse_cn_number(match.group(1))
        number_text = str(number) if number is not None else match.group(1)
        return f"第{number_text}{match.group(2)}"
    topic = _TOPIC_KEY_RE.match(text)
    if topic:
        number = _parse_cn_number(topic.group(1))
        return f"专题{number if number is not None else topic.group(1)}"
    for word in ("导论", "绪论", "引言"):
        if text.startswith(word):
            return word
    return text


def _scope_label(chapter: str | None, section_type: str | None) -> str:
    parts: list[str] = []
    if chapter:
        parts.append(chapter)
    if section_type:
        parts.append(TYPE_LABELS.get(section_type, section_type))
    return " / ".join(parts) if parts else "未分章节"


class _KeyIndex:
    """Answer keys indexed by ``(chapter, section_type) -> {number: token}``."""

    def __init__(self) -> None:
        self.by_scope: dict[tuple[str | None, str | None], dict[int, str]] = {}
        # Fallback index for document-wide answer tables without chapter
        # headings, keyed by (declared type or None, number).
        self.fallback: dict[tuple[str | None, int], str] = {}
        self.fallback_conflicts: set[tuple[str | None, int]] = set()

    def configure_fallback(
        self,
        records: list[tuple[str | None, int, str]],
        *,
        enabled: bool,
    ) -> None:
        """Build the global fallback index from header-entered key blocks.

        ``enabled`` must be False when question numbers restart in every
        chapter, otherwise chapter-end keys would leak into other chapters.
        """

        self.fallback.clear()
        self.fallback_conflicts.clear()
        if not enabled:
            return
        raw: dict[tuple[str | None, int], list[str]] = {}
        for declared_type, number, token in records:
            raw.setdefault((declared_type, number), []).append(token)
        for key, tokens in raw.items():
            normalized = {token.upper() for token in tokens}
            if len(normalized) == 1:
                self.fallback[key] = tokens[0]
            else:
                self.fallback_conflicts.add(key)

    def add(
        self,
        number: int,
        token: str,
        chapter: str | None,
        section_type: str | None,
        issues: list[Issue],
    ) -> None:
        scope = (chapter_key(chapter), section_type or None)
        bucket = self.by_scope.setdefault(scope, {})
        token = token.strip()
        if number in bucket:
            if bucket[number].upper() != token.upper():
                issues.append(
                    Issue(
                        code="duplicate_answer_key",
                        message=(
                            f"答案表中题号 {number}（{_scope_label(*scope)}）出现了不同答案："
                            f"{bucket[number]} 与 {token}，保留先出现的答案"
                        ),
                        severity="warning",
                    )
                )
            return
        bucket[number] = token

    def lookup(
        self,
        number: int,
        chapter: str | None,
        section_type: str | None,
    ) -> tuple[str | None, str | None]:
        """Return ``(token, ambiguity_message)`` for a question."""

        if number is None or number < 0:
            return None, None
        ch = chapter_key(chapter)
        st = section_type or None

        def get(scope: tuple[str | None, str | None]) -> str | None:
            bucket = self.by_scope.get(scope)
            return bucket.get(number) if bucket else None

        # Most specific to most general.
        for scope in ((ch, st), (ch, None), (None, st), (None, None)):
            token = get(scope)
            if token is not None:
                return token, None

        def unique(values: set[str]) -> tuple[str | None, str | None, bool]:
            normalized = {value.upper() for value in values}
            if len(normalized) == 1:
                return next(iter(values)), None, True
            if len(normalized) > 1:
                return None, "/".join(sorted(values)), False
            return None, None, False

        # Question type unknown, but answer keys were split by type inside
        # the same chapter: only accept when exactly one candidate exists.
        if ch is not None:
            values = {
                bucket[number]
                for (key_ch, key_type), bucket in self.by_scope.items()
                if key_ch == ch and key_type is not None and number in bucket
            }
            token, display, _ = unique(values)
            if token is not None:
                return token, None
            if display:
                return None, (
                    f"题号 {number} 在章节“{ch}”下存在多个题型候选答案（{display}），无法确定"
                )

        # Both chapter and type are unknown: accept a unique global candidate.
        if ch is None and st is None:
            values = {
                bucket[number]
                for (key_ch, key_type), bucket in self.by_scope.items()
                if (key_ch is not None or key_type is not None) and number in bucket
            }
            token, display, _ = unique(values)
            if token is not None:
                return token, None
            if display:
                return None, f"题号 {number} 存在多个候选答案（{display}），无法确定"

        # Last resort: a document-wide answer table without chapter headings
        # (only usable when numbering does not restart per chapter).
        candidates: list[str] = []
        if st is not None:
            typed_key = (st, number)
            if typed_key in self.fallback_conflicts:
                return None, f"题号 {number} 的全局答案存在冲突，无法确定"
            if typed_key in self.fallback:
                candidates.append(self.fallback[typed_key])
        untyped_key = (None, number)
        if untyped_key in self.fallback_conflicts:
            return None, f"题号 {number} 的全局答案存在冲突，无法确定"
        if untyped_key in self.fallback:
            candidates.append(self.fallback[untyped_key])
        if candidates:
            normalized = {value.upper() for value in candidates}
            if len(normalized) == 1:
                return candidates[0], None
            return None, f"题号 {number} 的全局答案存在冲突（{'/'.join(sorted(set(candidates)))}），无法确定"

        return None, None


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------


class _Parser:
    def __init__(self) -> None:
        self.mode = "questions"
        self.chapter: str | None = None
        self.section_type: str | None = None
        self.current: RawQuestion | None = None
        self.raw_questions: list[RawQuestion] = []
        self.issues: list[Issue] = []
        self.keys = _KeyIndex()
        self.key_lines = 0
        self.key_tables = 0
        # State of the current answer block (for document-wide fallback keys).
        self.block_from_header = False
        self.block_explicit_chapter = False
        self.block_explicit_type = False
        self.fallback_records: list[tuple[str | None, int, str]] = []
        # Shared material / reading passage for following objective questions.
        self.material_lines: list[str] = []
        self.material_active = False
        self.material_used = False

    # -- state helpers ----------------------------------------------------

    def _reset_material(self) -> None:
        self.material_lines = []
        self.material_active = False
        self.material_used = False

    def _material_text(self) -> str:
        if not self.material_lines:
            return ""
        from .reference_extract import join_wrapped_lines

        return join_wrapped_lines(self.material_lines)

    def _begin_material(self, line: str) -> None:
        if self.material_active and not self.material_used:
            self.material_lines.append(line)
        else:
            self.material_lines = [line]
            self.material_active = True
            self.material_used = False
        self._close_current()

    def _begin_answer_block(self, *, from_header: bool) -> None:
        self._close_current()
        self._reset_material()
        self.mode = "answers"
        self.block_from_header = from_header
        self.block_explicit_chapter = False
        self.block_explicit_type = False

    def _add_key(self, number: int, token: str) -> None:
        self.keys.add(number, token, self.chapter, self.section_type, self.issues)
        if self.block_from_header and not self.block_explicit_chapter:
            declared_type = self.section_type if self.block_explicit_type else None
            self.fallback_records.append((declared_type, number, token))

    def _close_current(self) -> None:
        if self.current is not None:
            self.raw_questions.append(self.current)
            self.current = None

    def _start_question(self, number: int | None, rest: str, page: int | None) -> None:
        self._close_current()
        material = self._material_text() if self.material_lines else ""
        if material:
            self.material_used = True
        question = RawQuestion(
            no=number,
            chapter=self.chapter or "",
            section_type=self.section_type,
            page=page,
            material=material,
        )
        question.field = "stem"
        if rest:
            split = split_inline_options(rest)
            if split is not None:
                stem_text, inline_options = split
                question.stem_parts.append(stem_text)
                for key, text in inline_options:
                    question.options.append(RawOption(key=key, parts=[text] if text else []))
                question.field = "option"
            else:
                question.stem_parts.append(rest)
        self.current = question

    def _record_scan(self, scan: KeyScan) -> None:
        if scan.section_type:
            self.section_type = scan.section_type
        for bad in scan.invalid_ranges:
            self.issues.append(
                Issue(
                    code="invalid_range_key",
                    message=f"答案表片段无法解析：{bad!r}（题号范围与答案个数不一致）",
                    severity="warning",
                )
            )
        for number, token in scan.entries:
            self._add_key(number, token)

    # -- input feeding ----------------------------------------------------

    def feed_document(self, document: Document) -> None:
        for block in document.blocks:
            if isinstance(block, TableBlock):
                self._feed_table(block)
            elif isinstance(block, TextBlock):
                for line in block.text.splitlines():
                    self._feed_line(line, block.page)

    def _feed_table(self, table: TableBlock) -> None:
        rows = [[normalize_line(cell) for cell in row] for row in table.rows]

        # 1) Every non-empty row is itself a pure key line, e.g.
        #    | 1.A | 2.B | 3.C |
        row_scans: list[KeyScan | None] = []
        for row in rows:
            joined = " | ".join(cell for cell in row if cell)
            row_scans.append(scan_key_line(joined) if joined else None)
        non_empty = [scan for scan, row in zip(row_scans, rows, strict=True) if any(row)]
        if non_empty and all(scan is not None for scan in non_empty):
            if self.mode != "answers":
                self._begin_answer_block(from_header=False)
            else:
                self._close_current()
            self.key_tables += 1
            for scan in non_empty:
                self._record_scan(scan)  # type: ignore[arg-type]
            return

        # 2) Grid table: number row followed by answer row, or number|answer rows.
        entries = parse_key_table(rows)
        if entries is not None:
            if self.mode != "answers":
                self._begin_answer_block(from_header=False)
            else:
                self._close_current()
            self.key_tables += 1
            for number, token in entries:
                self._add_key(number, token)
            return

        # 3) Ordinary table (e.g. questions placed in cells): feed the cells
        #    through the normal line parser in row-major order.
        for row in rows:
            for cell in row:
                for line in cell.splitlines():
                    self._feed_line(line, table.page)

    def _feed_line(self, raw_line: str, page: int | None) -> None:
        line = normalize_line(raw_line)
        if not line or _PAGE_NOISE_RE.match(line):
            return
        if self.mode == "answers":
            self._feed_answers_line(line, page)
        elif self.mode == "skip":
            self._feed_skip_line(line, page)
        elif self.mode == "skip_part":
            self._feed_skip_part_line(line, page)
        else:
            self._feed_questions_line(line, page)

    def _feed_skip_part_line(self, line: str, page: int | None) -> None:
        """Stay inside a reference-only umbrella part (may contain sub-chapters)."""

        if ANSWER_HEADER_RE.match(line):
            self._begin_answer_block(from_header=True)
            return
        if detect_reference_part(line) is not None:
            self.chapter = line
            self._reset_material()
            return
        if detect_objective_part(line):
            self.mode = "questions"
            self.chapter = line
            self.section_type = None
            self._reset_material()
            return
        chapter = detect_chapter(line)
        if chapter:
            self.chapter = chapter
            self.section_type = None
            self._reset_material()
            return
        section = detect_type_header(line)
        if section:
            self.section_type = section
            self.mode = "answers"
            self._reset_material()
            self.block_from_header = False
            self.block_explicit_chapter = False
            self.block_explicit_type = True
            return
        # Everything else in a reference-only part is ignored by the
        # objective parser; reference_extract picks these cards up separately.

    def _feed_skip_line(self, line: str, page: int | None) -> None:
        """Ignore subjective questions/answers until objective content resumes."""

        if ANSWER_HEADER_RE.match(line):
            self._begin_answer_block(from_header=True)
            return
        if detect_reference_part(line) is not None:
            self.chapter = line
            self.section_type = None
            self.mode = "skip_part"
            self._reset_material()
            return
        if detect_objective_part(line):
            self.chapter = line
            self.section_type = None
            self.mode = "questions"
            self._reset_material()
            return
        if detect_skip_header(line):
            return

        chapter = detect_chapter(line)
        if chapter:
            self.chapter = chapter
            self.section_type = None
            # A chapter titled after a reference question type (e.g.
            # "第十四章 计算与分析题") keeps the parser skipping its items.
            if detect_chapter_reference_header(line) is None:
                self.mode = "questions"
            self._reset_material()
            return

        section = detect_type_header(line)
        if section:
            # Usually the answer section of the current chapter starts here
            # (e.g. "一、选择题" right after the subjective part).
            self.section_type = section
            self.mode = "answers"
            self._reset_material()
            self.block_from_header = False
            self.block_explicit_chapter = False
            self.block_explicit_type = True
            return

        # Everything else inside the subjective part is ignored.

    def _feed_answers_line(self, line: str, page: int | None) -> None:
        if ANSWER_HEADER_RE.match(line):
            return

        if detect_reference_part(line) is not None:
            self.chapter = line
            self.section_type = None
            self.mode = "skip_part"
            self.block_from_header = False
            self.block_explicit_chapter = False
            self.block_explicit_type = False
            return
        if detect_objective_part(line):
            self.chapter = line
            self.section_type = None
            self.mode = "questions"
            self.block_from_header = False
            self.block_explicit_chapter = False
            self.block_explicit_type = False
            return

        if detect_skip_header(line):
            # Objective answers are followed by subjective answers/notes.
            self.mode = "skip"
            self.section_type = None
            self.block_from_header = False
            self.block_explicit_chapter = False
            self.block_explicit_type = False
            return

        chapter = detect_chapter(line)
        if chapter:
            self.chapter = chapter
            self.section_type = None
            self.block_explicit_chapter = True
            self.block_explicit_type = False
            if detect_chapter_reference_header(line) is not None:
                # Reference-only chapter: its numbered items are not answer
                # keys for the previous chapter.
                self.mode = "skip"
                self.block_from_header = False
                self.block_explicit_chapter = False
            return

        # Grouped answer lines can look like a short type header (e.g.
        # "一、单项选择题：1. B 2. A"); scan them before header detection.
        scan = scan_key_line(line)
        if scan is not None:
            self.key_lines += 1
            self._record_scan(scan)
            return

        section = detect_type_header(line)
        if section:
            self.section_type = section
            self.block_explicit_type = True
            return

        question = match_question_start(line)
        if question is not None:
            # The next chapter/section of real questions has started.
            self.mode = "questions"
            self._start_question(question[0], question[1], page)
            return

        # Instructions / notes inside the answer section are ignored.

    def _feed_questions_line(self, line: str, page: int | None) -> None:
        # 1) Pure answer-key lines end the current question and start an
        #    implicit answer block (keys inherit the current chapter/type).
        scan = scan_key_line(line)
        if scan is not None:
            self._begin_answer_block(from_header=False)
            self.key_lines += 1
            self._record_scan(scan)
            return

        # 2) Answer-section headers must win over the optional-colon inline
        #    answer pattern (e.g. "参考答案与评分要点").
        if ANSWER_HEADER_RE.match(line):
            self._begin_answer_block(from_header=True)
            return

        # 3) Inline answer / analysis for the current question.
        if self.current is not None:
            analysis = ANALYSIS_LINE_RE.match(line)
            if analysis:
                self.current.analysis_parts.append(analysis.group(1).strip())
                self.current.field = "analysis"
                return

            inline = INLINE_ANSWER_RE.match(line)
            if inline:
                value = inline.group(1).strip()
                value, note = _split_inline_answer_note(value)
                pieces = INLINE_ANALYSIS_SPLIT_RE.split(value, maxsplit=1)
                tokens = tokenize_answer_value(pieces[0])
                if tokens:
                    self.current.inline_answer = tokens
                    self.current.field = "analysis"
                    if note:
                        self.current.analysis_parts.append(note)
                    if len(pieces) > 1 and pieces[1].strip():
                        self.current.analysis_parts.append(pieces[1].strip())
                    return

        # 4) Structural headings.
        part = detect_reference_part(line)
        if part is not None:
            self._close_current()
            self.chapter = line
            self.section_type = None
            self.mode = "skip_part"
            self._reset_material()
            return

        chapter = detect_chapter(line)
        if chapter:
            self._close_current()
            self.chapter = chapter
            self.section_type = None
            self._reset_material()
            if detect_chapter_reference_header(line) is not None:
                # Chapter-level reference section (e.g. "第十三章 简答题与论述题"):
                # reference_extract builds its cards separately.
                self.mode = "skip"
                self.block_from_header = False
                self.block_explicit_chapter = False
                self.block_explicit_type = False
            return

        if detect_skip_header(line):
            # Subjective section: stop extracting until the next chapter,
            # answer header or objective type header.
            self._close_current()
            self.mode = "skip"
            self.section_type = None
            self.block_from_header = False
            self.block_explicit_chapter = False
            self.block_explicit_type = False
            self._reset_material()
            return

        section = detect_type_header(line)
        if section:
            self._close_current()
            self.section_type = section
            self._reset_material()
            return

        # 3b) Shared material / reading passage before a group of questions.
        # A new material marker may follow a finished question (one that
        # already has options) even if the parser has not closed it yet.
        if _MATERIAL_START_RE.match(line) and (
            self.current is None or self.current.options
        ):
            self._begin_material(line)
            return

        # 4) New question.  Numbered glossary/definition lines in a review
        #    outline are not objective questions.
        question = match_question_start(line)
        if question is not None:
            if not _looks_like_definition_line(question[1]):
                self._start_question(question[0], question[1], page)
            return

        # Missing-delimiter typo ("2标志着……"): only trusted once the previous
        # question already has options, so ordinary wrapped stem lines such as
        # "20世纪70年代……" are never mistaken for question starts.
        if self.current is not None and self.current.field == "option":
            bare = match_bare_question_start(line)
            if bare is not None:
                self._start_question(bare[0], bare[1], page)
                return

        # 5) Option line or continuation of the current field.  Once the
        #    analysis has started, lines like "A. 说法错误……" are explanation
        #    text, not new options.
        if self.current is not None:
            if self.current.field != "analysis":
                options = parse_option_line(line)
                if options is not None:
                    for key, text in options:
                        self.current.options.append(RawOption(key=key, parts=[text] if text else []))
                    self.current.field = "option"
                    return

            if self.current.field == "stem":
                self.current.stem_parts.append(line)
            elif self.current.field == "option":
                if self.current.options:
                    self.current.options[-1].parts.append(line)
            elif self.current.field == "analysis":
                self.current.analysis_parts.append(line)
            return

        # Continuation paragraph of a material block before its first question.
        if self.material_active and not self.material_used:
            self.material_lines.append(line)
            return

        # Lines before the first question (instructions, title, ...) are ignored.

    # -- finish -----------------------------------------------------------

    def finish(self) -> ParseResult:
        self._close_current()
        issues = list(self.issues)

        # Question numbers restarting across chapters mean a header-entered
        # answer block can only belong to the chapter it followed; a unique
        # numbering across chapters may be served by a document-wide table.
        number_chapters: dict[int, set[str]] = {}
        for raw in self.raw_questions:
            if raw.no is not None:
                number_chapters.setdefault(raw.no, set()).add(raw.chapter or "")
        per_chapter_numbering = any(len(chapters) > 1 for chapters in number_chapters.values())
        self.keys.configure_fallback(self.fallback_records, enabled=not per_chapter_numbering)

        questions = [
            _finalize_question(index, raw, self.keys, issues)
            for index, raw in enumerate(self.raw_questions, start=1)
        ]
        stats = _compute_stats(questions, self.key_lines, self.key_tables)
        return ParseResult(questions=questions, issues=issues, stats=stats)


def _compute_stats(questions: list[Question], key_lines: int, key_tables: int) -> dict[str, int]:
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
        "numeric": sum(1 for q in reference if q.type == "numeric"),
        "answered": sum(1 for q in objective if q.answer),
        "missing_answers": sum(1 for q in objective if not q.answer),
        "no_answer_cards": sum(1 for q in reference if not q.reference_answer.strip()),
        "chapters": len({q.chapter for q in questions if q.chapter}),
        "key_lines": key_lines,
        "key_tables": key_tables,
    }


# ---------------------------------------------------------------------------
# Finalisation: raw draft -> validated Question
# ---------------------------------------------------------------------------


def _finalize_question(
    index: int,
    raw: RawQuestion,
    keys: _KeyIndex,
    issues: list[Issue],
) -> Question:
    stem = clean_text(smart_join(raw.stem_parts))
    stem_preview = preview(stem)
    if not stem:
        issues.append(
            Issue(
                code="empty_stem",
                message=f"第 {index} 题题干为空（原文题号 {raw.no}）",
                severity="warning",
                question_no=index,
                page=raw.page,
            )
        )

    tokens: list[str] = []
    have_answer = False
    if raw.inline_answer is not None:
        tokens = list(raw.inline_answer)
        have_answer = bool(tokens)
    elif raw.no is not None:
        token, ambiguity = keys.lookup(raw.no, raw.chapter, raw.section_type)
        if ambiguity:
            issues.append(
                Issue(
                    code="ambiguous_answer_key",
                    message=f"第 {index} 题：{ambiguity}",
                    severity="warning",
                    question_no=index,
                    page=raw.page,
                )
            )
        if token is not None:
            tokens = [token]
            have_answer = True

    raw_options = [
        {"key": option.key.upper(), "text": smart_join(option.parts)}
        for option in raw.options
    ]

    # ---- decide the question type --------------------------------------
    letter_list: list[str] = []
    judge_symbols: list[str] = []
    other_tokens: list[str] = []
    for token in tokens:
        if is_judge_symbol(token):
            judge_symbols.append(token)
            continue
        letters, ok = letters_from_token(token)
        if ok and letters:
            letter_list.extend(letters)
        elif ok and not letters:
            continue
        else:
            other_tokens.append(token)

    distinct_letters = sorted(set(letter_list))
    section_type = raw.section_type
    qtype: str | None = section_type
    adjusted = False

    if qtype == "judge":
        pass
    elif qtype in ("single", "multiple"):
        if tokens and not distinct_letters and judge_symbols and not other_tokens:
            qtype = "judge"
            adjusted = True
        elif qtype == "single" and len(distinct_letters) > 1:
            qtype = "multiple"
            adjusted = True
    else:
        if tokens and judge_symbols and not distinct_letters:
            qtype = "judge"
        elif len(distinct_letters) > 1:
            qtype = "multiple"
        elif _options_are_judge(raw_options):
            qtype = "judge"
        else:
            qtype = "single"

    if adjusted and qtype is not None:
        issues.append(
            Issue(
                code="type_adjusted",
                message=(
                    f"第 {index} 题所在题型小节与答案不符，已按答案判定为"
                    f"{TYPE_LABELS.get(qtype, qtype)}题，请核对"
                ),
                severity="warning",
                question_no=index,
                page=raw.page,
            )
        )

    # ---- options ---------------------------------------------------------
    if qtype == "judge":
        options = [Option("A", "对"), Option("B", "错")]
    else:
        options = []
        by_key: dict[str, Option] = {}
        for raw_option in raw_options:
            key = raw_option["key"].strip().upper()
            text = raw_option["text"].strip()
            if not key:
                continue
            if key in by_key:
                issues.append(
                    Issue(
                        code="duplicate_option_key",
                        message=f"第 {index} 题选项 {key} 重复出现，已合并内容",
                        severity="warning",
                        question_no=index,
                        page=raw.page,
                    )
                )
                if text:
                    by_key[key].text = smart_join([by_key[key].text, text])
                continue
            option = Option(key=key, text=text)
            by_key[key] = option
            options.append(option)
        if len(options) < 2:
            issues.append(
                Issue(
                    code="too_few_options",
                    message=f"第 {index} 题只识别到 {len(options)} 个选项，请人工检查",
                    severity="warning",
                    question_no=index,
                    page=raw.page,
                )
            )
        for option in options:
            if not option.text:
                issues.append(
                    Issue(
                        code="empty_option_text",
                        message=f"第 {index} 题选项 {option.key} 内容为空",
                        severity="warning",
                        question_no=index,
                        page=raw.page,
                    )
                )

    # ---- answers ---------------------------------------------------------
    answer: list[str] = []
    specific_answer_issue = False

    def add_answer_issue(code: str, message: str) -> None:
        nonlocal specific_answer_issue
        specific_answer_issue = True
        issues.append(
            Issue(code=code, message=message, severity="warning", question_no=index, page=raw.page)
        )

    if tokens:
        if qtype == "judge":
            judge_keys: list[str] = []
            for token in tokens:
                key = judge_token_to_key(token)
                if key is None:
                    add_answer_issue(
                        "answer_token_invalid",
                        f"第 {index} 题答案 {token!r} 无法识别为判断题答案（应为 对/错/√/×/A/B）",
                    )
                elif key not in judge_keys:
                    judge_keys.append(key)
            judge_keys.sort()
            if len(judge_keys) == 1:
                answer = judge_keys
            elif len(judge_keys) > 1:
                add_answer_issue(
                    "judge_answer_count",
                    f"第 {index} 题为判断题，但识别到多个答案：{'、'.join(tokens)}",
                )
        else:
            valid_keys = {option.key for option in options}
            found_keys: list[str] = []
            for token in tokens:
                letters, ok = letters_from_token(token)
                if not ok or not letters:
                    add_answer_issue(
                        "answer_token_invalid",
                        f"第 {index} 题答案 {token!r} 无法识别（应为 A-H 字母）",
                    )
                    continue
                for letter in letters:
                    if letter not in valid_keys:
                        add_answer_issue(
                            "answer_not_in_options",
                            f"第 {index} 题答案 {letter} 不在已识别选项中"
                            f"（选项：{'、'.join(sorted(valid_keys)) or '无'}）",
                        )
                    elif letter not in found_keys:
                        found_keys.append(letter)
            found_keys.sort()
            if qtype == "single":
                if len(found_keys) == 1:
                    answer = found_keys
                elif len(found_keys) > 1:
                    add_answer_issue(
                        "single_answer_count",
                        f"第 {index} 题为单选题，但识别到多个答案：{'、'.join(found_keys)}",
                    )
            else:
                answer = found_keys

    if not have_answer:
        issues.append(
            Issue(
                code="missing_answer",
                message=f"第 {index} 题（{stem_preview or '无题干'}）未找到答案，请人工补全",
                severity="warning",
                question_no=index,
                page=raw.page,
            )
        )
    elif not answer and not specific_answer_issue:
        issues.append(
            Issue(
                code="answer_unresolved",
                message=f"第 {index} 题答案无法使用（原文：{' '.join(tokens)}），请人工核对",
                severity="warning",
                question_no=index,
                page=raw.page,
            )
        )

    analysis = clean_multiline("\n".join(raw.analysis_parts))
    material = clean_multiline(raw.material) if raw.material else ""
    assert qtype is not None
    return Question(
        no=index,
        type=qtype,
        stem=stem,
        options=options,
        answer=answer,
        analysis=analysis,
        chapter=clean_text(raw.chapter),
        material=material,
    )


def parse_document(document: Document) -> ParseResult:
    """Parse a loaded document into validated questions plus diagnostics."""

    from .reference_extract import extract_reference_cards

    parser = _Parser()
    parser.feed_document(document)
    result = parser.finish()

    # Second pass: reference-answer cards (subjective / translation / cloze /
    # generic direct-compare).  Kept separate from objective scoring.
    reference_questions = extract_reference_cards(document)
    if reference_questions:
        start = len(result.questions)
        for offset, question in enumerate(reference_questions, start=1):
            question.no = start + offset
        result.questions.extend(reference_questions)
        result.stats = _compute_stats(result.questions, parser.key_lines, parser.key_tables)
    return result
