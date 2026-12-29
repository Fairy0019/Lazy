"""Answer-key recognition.

Teachers write answer keys in many shapes::

    1.A 2.B 3.C            (pairs)
    1.AB 2.BC              (multiple choice pairs)
    1-5 DCBAA 6-10 ...     (ranges)
    答案：1.B 2.A           (prefixed pairs)
    题号 | 1 | 2 | 3       (Word / PDF grid tables)
    答案 | A | B | C

This module recognises pure key lines and key tables.  Scoping (which chapter
and question type a key belongs to) is handled by the parser, because it
depends on the surrounding document structure.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .textnorm import nfkc, normalize_line

_RANGE_PART = (
    r"(?<!\d)(?P<rs>\d{1,4})\s*[-~—–至到]\s*(?P<re>\d{1,4})\s*[:：.、]?\s*"
    r"(?P<rtok>[A-Ha-h](?:[ \t]?[A-Ha-h])*)(?![A-Za-z])"
)
_PAIR_PART = (
    r"(?<!\d)(?P<pn>\d{1,4})\s*[.、．:：\)）]\s*"
    r"(?P<ptok>正确|错误|[A-Ha-h]{1,8}|对|错|√|×|✓|✗)(?![A-Za-z])"
)
# Typo-resistant variant seen in real banks: "17B." instead of "17.B".
_NOSPACE_PART = (
    r"(?<!\d)(?P<ns_no>\d{1,3})\s*(?P<ns_tok>[A-Ha-h]{1,8})\s*[.、．)）]"
)
_KEY_RE = re.compile(f"(?:{_RANGE_PART})|(?:{_PAIR_PART})|(?:{_NOSPACE_PART})")

_ANSWER_LABEL_RE = re.compile(r"^.*?(?:参考答案|标准答案|答案)\s*[:：]\s*")
_ANSWER_LABEL_SPACE_RE = re.compile(r"^(?:参考答案|标准答案|答案(?:表|部分|汇总)?)\s+")
_ALLOWED_RESIDUE = set(" \t,，;；、|/。.．")


@dataclass(slots=True)
class KeyScan:
    """Result of scanning one line for answer-key content."""

    entries: list[tuple[int, str]] = field(default_factory=list)
    has_range: bool = False
    invalid_ranges: list[str] = field(default_factory=list)


def _strip_answer_label(text: str) -> str:
    match = _ANSWER_LABEL_RE.match(text)
    if match:
        return text[match.end() :]
    match = _ANSWER_LABEL_SPACE_RE.match(text)
    if match:
        return text[match.end() :]
    return text


def scan_key_line(line: str) -> KeyScan | None:
    """Scan a line as a pure answer-key line.

    Returns ``None`` when the line contains anything other than answer pairs,
    ranges, separators and an optional leading "答案：" label.  This strictness
    is what keeps normal question stems from being mistaken for answer keys.
    """

    raw = normalize_line(line)
    if not raw:
        return None

    text = nfkc(_strip_answer_label(raw)).strip()
    if not text:
        return None

    entries: list[tuple[int, str]] = []
    invalid: list[str] = []
    spans: list[tuple[int, int]] = []
    has_range = False

    for match in _KEY_RE.finditer(text):
        spans.append(match.span())
        if match.group("rs") is not None:
            has_range = True
            start, end = int(match.group("rs")), int(match.group("re"))
            token = re.sub(r"\s+", "", match.group("rtok")).upper()
            count = end - start + 1
            if 1 <= start <= end and 1 <= count <= 300 and len(token) == count:
                entries.extend((start + offset, char) for offset, char in enumerate(token))
            else:
                invalid.append(match.group(0).strip())
        elif match.group("pn") is not None:
            entries.append((int(match.group("pn")), match.group("ptok")))
        else:
            entries.append((int(match.group("ns_no")), match.group("ns_tok")))

    # Everything outside the matches must be harmless separators.
    cursor = 0
    pieces: list[str] = []
    for start, end in spans:
        pieces.append(text[cursor:start])
        cursor = end
    pieces.append(text[cursor:])
    residue = "".join(pieces)
    if any(char not in _ALLOWED_RESIDUE for char in residue):
        return None
    if not entries and not invalid:
        return None
    return KeyScan(entries=entries, has_range=has_range, invalid_ranges=invalid)


_TOKEN_RE = re.compile(r"^(?:正确|错误|[A-Ha-h]{1,8}|对|错|√|×|✓|✗|T|F)$", re.IGNORECASE)
_RANGE_CELL_RE = re.compile(r"^(\d{1,4})\s*[-~—–至到]\s*(\d{1,4})$")


def _is_answer_token(text: str) -> bool:
    token = nfkc(text).strip().rstrip("。.．")
    return bool(token) and bool(_TOKEN_RE.match(token))


def parse_key_table(rows: list[list[str]]) -> list[tuple[int, str]] | None:
    """Recognise answer tables (Word tables / PDF grids).

    Supported shapes:

    * grid: ``题号 | 1 | 2 | 3`` followed by ``答案 | A | B | C``
    * range-grid: ``题号 | 1-5 | 6-10`` followed by ``答案 | ABCDE | ...``
    * two columns: repeated rows of ``1 | A`` / ``2 | B``
    """

    if not rows:
        return None
    grid = [[normalize_line(cell) for cell in row] for row in rows]
    entries: list[tuple[int, str]] = []
    seen: set[tuple[int, str]] = set()

    def add(number: int, token: str) -> None:
        item = (number, token.strip())
        if item[1] and item not in seen:
            seen.add(item)
            entries.append(item)

    # Repeated two-column rows: number | answer.
    for row in grid:
        if len(row) >= 2 and re.fullmatch(r"\d{1,4}", row[0]) and _is_answer_token(row[1]):
            add(int(row[0]), row[1])

    # Number row immediately followed by answer row.
    for row_index in range(len(grid) - 1):
        number_row, answer_row = grid[row_index], grid[row_index + 1]
        if len(number_row) != len(answer_row):
            continue
        found: list[tuple[int, str]] = []
        for column, cell in enumerate(number_row):
            if not cell:
                continue
            answer_cell = answer_row[column].strip()
            if re.fullmatch(r"\d{1,4}", cell):
                if _is_answer_token(answer_cell):
                    found.append((int(cell), answer_cell))
                continue
            range_match = _RANGE_CELL_RE.match(cell)
            if range_match:
                start, end = int(range_match.group(1)), int(range_match.group(2))
                token = re.sub(r"\s+", "", nfkc(answer_cell)).upper()
                count = end - start + 1
                if 1 <= start <= end and len(token) == count and all(
                    char in "ABCDEFGH" or char in "√×✓✗对错" for char in token
                ):
                    found.extend((start + offset, char) for offset, char in enumerate(token))
        has_header = any(
            keyword in cell
            for cell in (*number_row, *answer_row)
            for keyword in ("题号", "答案", "题型")
        )
        if found and (len(found) >= 2 or has_header):
            for number, token in found:
                add(number, token)

    return entries or None
