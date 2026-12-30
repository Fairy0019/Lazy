"""Extraction of reference-answer cards (subjective / translation / cloze / reference).

This runs as a second, independent pass over the document IR so the objective
rules parser stays untouched.  It recognises reference section headers such as
``二、主观题`` / ``三、名词解释`` / ``四、翻译题`` / ``五、填空题``, collects
numbered items with their ``答案要点：`` / ``答案：`` / ``参考译文：`` blocks, then
pairs question-only stubs with their answered duplicates (many real banks print
the questions twice: once in the chapter and once in the answer section).
Unpaired stubs are kept as no-answer cards on purpose.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .auto_grade import build_cloze_blanks
from .documents.ir import Document, TableBlock, TextBlock
from .patterns import (
    ANSWER_HEADER_RE,
    detect_chapter,
    detect_reference_header,
    detect_type_header,
    match_question_start,
)
from .reference import build_answer_points, normalize_for_match
from .schema import Question
from .textnorm import clean_text, normalize_line, smart_join

_REF_ANSWER_MARKER_RE = re.compile(
    r"^\s*(?:"
    r"[【\[]\s*(?:参考)?(?:答案要点|答案与解析|答案解析|参考答案|答案|要点|参考译文|译文|解答|解析)\s*[】\]]\s*[:：]?"
    r"|(?:参考)?(?:答案要点|答案与解析|答案解析|参考答案|答案|要点|参考译文|译文|解答|解析)\s*[:：]"
    r")\s*(.*)$"
)
_INLINE_MARKER_RE = re.compile(
    r"(?:^|\s)(?:[【\[]\s*(?:参考)?(?:答案要点|参考答案|答案|要点|参考译文|译文|解答)\s*[】\]]\s*[:：]?"
    r"|(?:参考)?(?:答案要点|参考答案|答案|要点|参考译文|译文|解答)\s*[:：])\s*"
)


def _split_inline_marker(text: str) -> tuple[str, str | None]:
    """Split ``stem 答案：xxx`` into ``(stem, "xxx")`` when a marker is inline."""

    match = _INLINE_MARKER_RE.search(text or "")
    if match:
        return text[: match.start()].strip(), text[match.end() :].strip()
    return text, None


_ENUM_START_RE = re.compile(
    r"^\s*(?:[（(]\s*\d{1,2}\s*[）)]|[①②③④⑤⑥⑦⑧⑨⑩]"
    r"|第\s*[一二三四五六七八九十]+\s*[，,、：:]"
    r"|[一二三四五六七八九十]+\s*是\s*|首先\s*[，,、]?|其次\s*[，,、]?|再次\s*[，,、]?|最后\s*[，,、]?)"
)
_PARA_END = set("。！？；：!?;:")


def join_wrapped_lines(lines: list[str]) -> str:
    """Join soft-wrapped Word/PDF lines into paragraphs.

    A new paragraph starts after sentence-ending punctuation or before an
    enumeration marker; everything else is treated as a wrapped fragment of
    the previous line.  Enumeration markers are preserved because
    :func:`lazyquiz.reference.split_answer_points` uses them as point starts.
    """

    paragraphs: list[str] = []
    for raw in lines:
        piece = normalize_line(raw)
        if not piece:
            continue
        if not paragraphs:
            paragraphs.append(piece)
            continue
        previous = paragraphs[-1]
        starts_enum = bool(_ENUM_START_RE.match(piece))
        if starts_enum or previous[-1] in _PARA_END:
            paragraphs.append(piece)
        else:
            paragraphs[-1] = smart_join([previous, piece])
    return "\n".join(paragraphs)


@dataclass
class _RawCard:
    chapter: str
    chapter_index: int
    kind: str
    category: str
    number: int | None
    order: int
    section_id: int
    stem_parts: list[str] = field(default_factory=list)
    answer_parts: list[str] = field(default_factory=list)
    has_answer: bool = False
    got_stem_line: bool = False

    def stem_text(self) -> str:
        return clean_text(smart_join(self.stem_parts))

    def answer_text(self) -> str:
        return join_wrapped_lines(self.answer_parts)


class _ReferenceScanner:
    def __init__(self) -> None:
        self.chapter = ""
        self.chapter_index = -1
        self.section: dict | None = None
        self.order = 0
        self.section_counter = 0
        self.cards: list[_RawCard] = []
        # Set when a "参考答案" header has been seen in this chapter.  Later
        # reference sections can then contain bare answers without an explicit
        # "答案要点：" marker (the question line is followed directly by answer
        # paragraphs).
        self.answer_context = False

    # -- state helpers -----------------------------------------------------

    def _close_item(self) -> None:
        if self.section is None:
            return
        current: _RawCard | None = self.section["current"]
        if current is not None:
            self.cards.append(current)
            self.section["current"] = None

    def _close_section(self) -> None:
        self._close_item()
        self.section = None

    def _start_section(self, kind: str, category: str) -> None:
        self._close_section()
        self.section_counter += 1
        self.section = {
            "kind": kind,
            "category": category,
            "id": self.section_counter,
            "preamble": [],
            "current": None,
            "has_items": False,
            "answer_context": self.answer_context,
        }

    def _start_item(self, number: int | None, rest: str) -> None:
        section = self.section
        if section is None:
            return
        self._close_item()
        card = _RawCard(
            chapter=self.chapter,
            chapter_index=self.chapter_index,
            kind=section["kind"],
            category=section["category"],
            number=number,
            order=self.order,
            section_id=section["id"],
        )
        self.order += 1
        # Material-analysis sections often have a shared material paragraph
        # before the numbered questions; keep it with every sub-question.
        if not section["has_items"] and section["preamble"] and "材料" in section["category"]:
            preamble = join_wrapped_lines(section["preamble"])
            if preamble:
                card.stem_parts.append(preamble)
        stem_text, inline_answer = _split_inline_marker(rest)
        if stem_text:
            card.stem_parts.append(stem_text)
            card.got_stem_line = True
        if inline_answer is not None:
            card.has_answer = True
            if inline_answer:
                card.answer_parts.append(inline_answer)
        section["current"] = card
        section["has_items"] = True

    # -- line feeding ------------------------------------------------------

    def feed_line(self, raw_line: str) -> None:
        line = normalize_line(raw_line)
        if not line:
            return

        chapter = detect_chapter(line)
        if chapter:
            self._close_section()
            self.chapter = chapter
            self.chapter_index += 1
            self.answer_context = False
            return

        if ANSWER_HEADER_RE.match(line):
            self._close_section()
            self.answer_context = True
            return

        if self.section is not None:
            header = detect_reference_header(line)
            if header is not None:
                self._start_section(header[0], header[1])
                return
            if detect_type_header(line) is not None:
                self._close_section()
                return
            question = match_question_start(line)
            if question is not None:
                self._start_item(question[0], question[1])
                return
            current: _RawCard | None = self.section["current"]
            if current is None:
                self.section["preamble"].append(line)
                return
            if not current.has_answer:
                marker = _REF_ANSWER_MARKER_RE.match(line)
                if marker:
                    current.has_answer = True
                    content = marker.group(1).strip()
                    if content:
                        current.answer_parts.append(content)
                    return
                if self.section["answer_context"] and current.got_stem_line:
                    # Answer section without "答案要点：" markers: the question
                    # line is followed directly by answer paragraphs.
                    current.has_answer = True
                    current.answer_parts.append(line)
                    return
                current.stem_parts.append(line)
                current.got_stem_line = True
                return
            # Inside the answer block: keep every following line.
            current.answer_parts.append(line)
            return

        # Not inside a reference section: only a header can start one.
        header = detect_reference_header(line)
        if header is not None:
            self._start_section(header[0], header[1])

    def finish(self) -> list[_RawCard]:
        self._close_section()
        return self.cards


def _scan_document(document: Document) -> list[_RawCard]:
    scanner = _ReferenceScanner()
    for block in document.blocks:
        if isinstance(block, TextBlock):
            for line in block.text.splitlines():
                scanner.feed_line(line)
        elif isinstance(block, TableBlock):
            for row in block.rows:
                joined = " | ".join(cell for cell in row if cell and cell.strip())
                if joined:
                    scanner.feed_line(joined)
    return scanner.finish()


def _merge_and_order(cards: list[_RawCard]) -> list[_RawCard]:
    """Pair no-answer stubs with answered cards and remove duplicates."""

    answered: list[_RawCard] = []
    stubs: list[_RawCard] = []
    for card in cards:
        if card.has_answer and card.answer_text():
            answered.append(card)
        else:
            stubs.append(card)

    # Deduplicate answered cards by (chapter, kind, normalized stem).  When
    # the same question is answered twice, keep the richer answer; the
    # earlier position is preserved for chapter ordering.
    index_by_key: dict[tuple, int] = {}
    unique_answered: list[_RawCard] = []
    for card in answered:
        key = (card.chapter_index, card.kind, normalize_for_match(card.stem_text()))
        existing_index = index_by_key.get(key)
        if existing_index is None:
            index_by_key[key] = len(unique_answered)
            unique_answered.append(card)
            continue
        existing = unique_answered[existing_index]
        if len(card.answer_text()) > len(existing.answer_text()):
            card.order = min(card.order, existing.order)
            unique_answered[existing_index] = card

    used: set[int] = set()
    merged_stubs: list[_RawCard] = []
    for stub in stubs:
        stub_norm = normalize_for_match(stub.stem_text())
        match_index: int | None = None
        for index, card in enumerate(unique_answered):
            if index in used:
                continue
            if card.chapter_index == stub.chapter_index and card.kind == stub.kind:
                if normalize_for_match(card.stem_text()) == stub_norm:
                    match_index = index
                    break
        if match_index is None:
            # Same chapter + kind + category + number (stems may differ slightly).
            candidates = [
                index
                for index, card in enumerate(unique_answered)
                if index not in used
                and card.chapter_index == stub.chapter_index
                and card.kind == stub.kind
                and card.category == stub.category
                and card.number is not None
                and card.number == stub.number
            ]
            if len(candidates) == 1:
                match_index = candidates[0]
        if match_index is None and stub.number is not None:
            candidates = [
                index
                for index, card in enumerate(unique_answered)
                if index not in used
                and card.chapter_index == stub.chapter_index
                and card.kind == stub.kind
                and card.number == stub.number
            ]
            if len(candidates) == 1:
                match_index = candidates[0]
        if match_index is None:
            # Identical stem anywhere (e.g. answer section moved chapters).
            candidates = [
                index
                for index, card in enumerate(unique_answered)
                if index not in used and normalize_for_match(card.stem_text()) == stub_norm
            ]
            if len(candidates) == 1:
                match_index = candidates[0]
        if match_index is not None:
            used.add(match_index)
            # Keep the stub's earlier position for chapter ordering.
            unique_answered[match_index].order = min(unique_answered[match_index].order, stub.order)
        else:
            merged_stubs.append(stub)

    result = unique_answered + merged_stubs
    result.sort(key=lambda card: (card.chapter_index, card.order))
    return result


def extract_reference_cards(document: Document) -> list[Question]:
    """Extract all reference-answer cards from a loaded document."""

    cards = _merge_and_order(_scan_document(document))
    questions: list[Question] = []
    for index, card in enumerate(cards, start=1):
        stem = card.stem_text()
        if not stem:
            continue
        answer_text = card.answer_text() if card.has_answer else ""
        blanks = build_cloze_blanks(stem, answer_text) if card.kind == "cloze" and answer_text else []
        questions.append(
            Question(
                no=index,
                type=card.kind,
                stem=stem,
                chapter=clean_text(card.chapter),
                category=clean_text(card.category),
                reference_answer=answer_text,
                answer_points=build_answer_points(answer_text) if answer_text else [],
                blanks=blanks,
            )
        )
    return questions
