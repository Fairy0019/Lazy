"""DOCX reader.

Reads paragraphs and tables in document order and reconstructs automatic
numbering labels (``1.`` / ``（一）`` / ``第一章``) from ``numbering.xml``.

Word stores list numbering separately from the text runs, so a plain
``paragraph.text`` loses every question number in auto-numbered documents.
That is why this module resolves ``w:numPr`` itself.
"""

from __future__ import annotations

import os
import posixpath
import re
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from docx import Document as WordDocument
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from ..logging_setup import get_logger
from .ir import Block, Document, TableBlock, TextBlock

logger = get_logger(__name__)

_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_REL_TAG = f"{{{_REL_NS}}}Relationship"
ET.register_namespace("", _REL_NS)

_CN_DIGITS = "零一二三四五六七八九"
_ROMAN_TABLE = (
    (1000, "m"),
    (900, "cm"),
    (500, "d"),
    (400, "cd"),
    (100, "c"),
    (90, "xc"),
    (50, "l"),
    (40, "xl"),
    (10, "x"),
    (9, "ix"),
    (5, "v"),
    (4, "iv"),
    (1, "i"),
)

_CHINESE_FMTS = {
    "chineseCounting",
    "chineseCountingThousand",
    "chineseLegalSimplified",
    "ideographDigital",
    "japaneseCounting",
    "japaneseDigitalTenThousand",
    "taiwaneseCounting",
    "taiwaneseCountingThousand",
    "koreanCounting",
}


def _int_to_chinese(number: int) -> str:
    if number <= 0:
        return str(number)
    if number < 10:
        return _CN_DIGITS[number]
    if number < 20:
        return "十" + (_CN_DIGITS[number % 10] if number % 10 else "")
    if number < 100:
        tens, ones = divmod(number, 10)
        return _CN_DIGITS[tens] + "十" + (_CN_DIGITS[ones] if ones else "")
    if number < 1000:
        hundreds, remainder = divmod(number, 100)
        text = _CN_DIGITS[hundreds] + "百"
        if remainder == 0:
            return text
        if remainder < 10:
            return text + "零" + _CN_DIGITS[remainder]
        return text + _int_to_chinese(remainder)
    if number < 10000:
        thousands, remainder = divmod(number, 1000)
        text = _CN_DIGITS[thousands] + "千"
        if remainder == 0:
            return text
        if remainder < 100:
            return text + "零" + _int_to_chinese(remainder)
        return text + _int_to_chinese(remainder)
    return str(number)


def _int_to_letters(number: int) -> str:
    """1 -> a, 26 -> z, 27 -> aa (Word's letter numbering)."""

    result = ""
    while number > 0:
        number, remainder = divmod(number - 1, 26)
        result = chr(ord("a") + remainder) + result
    return result


def _int_to_roman(number: int) -> str:
    if number <= 0 or number >= 4000:
        return str(number)
    result = []
    for value, symbol in _ROMAN_TABLE:
        while number >= value:
            result.append(symbol)
            number -= value
    return "".join(result)


def format_counter(number: int, num_fmt: str) -> str:
    """Format a numbering counter according to a Word ``w:numFmt`` value."""

    if num_fmt == "decimalZero":
        return f"{number:02d}"
    if num_fmt in ("lowerLetter", "upperLetter"):
        letters = _int_to_letters(number)
        return letters.upper() if num_fmt == "upperLetter" else letters
    if num_fmt in ("lowerRoman", "upperRoman"):
        roman = _int_to_roman(number)
        return roman.upper() if num_fmt == "upperRoman" else roman
    if num_fmt in _CHINESE_FMTS:
        return _int_to_chinese(number)
    if num_fmt in ("bullet", "none"):
        return ""
    return str(number)


class NumberingResolver:
    """Resolve ``(numId, ilvl)`` on paragraphs into display labels."""

    def __init__(self, numbering_element) -> None:  # noqa: ANN001 - lxml element
        # abstractNumId -> {ilvl: (numFmt, lvlText, start)}
        self.levels: dict[str, dict[int, tuple[str, str, int]]] = {}
        self.num_to_abstract: dict[str, str] = {}
        self.start_overrides: dict[tuple[str, int], int] = {}
        self.counters: dict[str, dict[int, int]] = {}
        self._load(numbering_element)

    def _load(self, root) -> None:  # noqa: ANN001 - lxml element
        for abstract in root.findall(qn("w:abstractNum")):
            abstract_id = abstract.get(qn("w:abstractNumId"))
            if abstract_id is None:
                continue
            levels: dict[int, tuple[str, str, int]] = {}
            for lvl in abstract.findall(qn("w:lvl")):
                try:
                    ilvl = int(lvl.get(qn("w:ilvl")) or 0)
                except ValueError:
                    ilvl = 0
                fmt_el = lvl.find(qn("w:numFmt"))
                text_el = lvl.find(qn("w:lvlText"))
                start_el = lvl.find(qn("w:start"))
                num_fmt = fmt_el.get(qn("w:val")) if fmt_el is not None else "decimal"
                lvl_text = text_el.get(qn("w:val")) if text_el is not None else ""
                try:
                    start = int(start_el.get(qn("w:val"))) if start_el is not None else 1
                except (TypeError, ValueError):
                    start = 1
                levels[ilvl] = (num_fmt or "decimal", lvl_text or "", start)
            self.levels[abstract_id] = levels

        for num in root.findall(qn("w:num")):
            num_id = num.get(qn("w:numId"))
            abstract_el = num.find(qn("w:abstractNumId"))
            if num_id is None or abstract_el is None:
                continue
            abstract_id = abstract_el.get(qn("w:val"))
            if abstract_id is None:
                continue
            self.num_to_abstract[num_id] = abstract_id
            for override in num.findall(qn("w:lvlOverride")):
                start_el = override.find(qn("w:startOverride"))
                if start_el is None:
                    continue
                try:
                    ilvl = int(override.get(qn("w:ilvl")) or 0)
                    self.start_overrides[(num_id, ilvl)] = int(start_el.get(qn("w:val")))
                except (TypeError, ValueError):
                    continue

    def _start_value(self, num_id: str, abstract_id: str, ilvl: int) -> int:
        if (num_id, ilvl) in self.start_overrides:
            return self.start_overrides[(num_id, ilvl)]
        return self.levels.get(abstract_id, {}).get(ilvl, ("decimal", "", 1))[2]

    def label(self, num_id: str, ilvl: int) -> str:
        """Advance the counter for this paragraph and return its label."""

        abstract_id = self.num_to_abstract.get(num_id)
        levels = self.levels.get(abstract_id or "")
        if not levels:
            return ""

        counters = self.counters.setdefault(num_id, {})
        for level in [key for key in counters if key > ilvl]:
            del counters[level]

        if ilvl in counters:
            counters[ilvl] += 1
        else:
            counters[ilvl] = self._start_value(num_id, abstract_id or "", ilvl)

        num_fmt, lvl_text, _ = levels.get(ilvl, ("decimal", f"%{ilvl + 1}.", 1))
        if num_fmt == "bullet" or not lvl_text:
            return ""

        def replace(match: re.Match[str]) -> str:
            level_index = int(match.group(1)) - 1
            value = counters.get(level_index)
            if value is None:
                value = self._start_value(num_id, abstract_id or "", level_index)
            level_fmt = levels.get(level_index, ("decimal", "", 1))[0]
            return format_counter(value, level_fmt)

        return re.sub(r"%([1-9])", replace, lvl_text).strip()


def _clean_rels_xml(
    data: bytes, rels_name: str, package_names: set[str]
) -> tuple[bytes, int]:
    """Drop internal relationships whose target part is missing from the zip."""

    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return data, 0
    parts = rels_name.split("/")
    if len(parts) < 2 or parts[-2] != "_rels":
        return data, 0
    base_parts = parts[:-2]
    removed = 0
    for rel in list(root):
        if rel.tag != _REL_TAG:
            continue
        if (rel.get("TargetMode") or "").lower() == "external":
            continue
        target = (rel.get("Target") or "").split("#", 1)[0]
        if not target:
            continue
        if target.startswith("/"):
            resolved = posixpath.normpath(target.lstrip("/"))
        elif base_parts:
            resolved = posixpath.normpath(posixpath.join(*base_parts, target))
        else:
            resolved = posixpath.normpath(target)
        if resolved not in package_names:
            root.remove(rel)
            removed += 1
    if not removed:
        return data, 0
    return ET.tostring(root, encoding="utf-8", xml_declaration=True), removed


def _repair_docx_package(path: Path) -> tuple[Path | None, int]:
    """Return a cleaned copy of a DOCX with dangling internal relationships removed."""

    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            package_names = {info.filename for info in infos}
            cleaned: dict[str, bytes] = {}
            total_removed = 0
            for info in infos:
                if not info.filename.endswith(".rels"):
                    continue
                raw = archive.read(info.filename)
                fixed, removed = _clean_rels_xml(raw, info.filename, package_names)
                if removed:
                    cleaned[info.filename] = fixed
                    total_removed += removed
            if not total_removed:
                return None, 0
            fd, temp_name = tempfile.mkstemp(prefix="lazyquiz-repair-", suffix=".docx")
            os.close(fd)
            temp_path = Path(temp_name)
            try:
                with zipfile.ZipFile(temp_path, "w", compression=zipfile.ZIP_DEFLATED) as out:
                    for info in infos:
                        payload = cleaned.get(info.filename)
                        if payload is None:
                            payload = archive.read(info.filename)
                        out.writestr(info, payload)
            except Exception:
                temp_path.unlink(missing_ok=True)
                raise
            return temp_path, total_removed
    except (OSError, zipfile.BadZipFile) as exc:
        logger.debug("尝试修复 DOCX 关系表失败：%s", exc)
        return None, 0


def read_docx(path: str | Path) -> Document:
    """Read a ``.docx`` file into the block intermediate representation."""

    path = Path(path)
    source_name = path.name
    repair_path: Path | None = None
    repair_warning = ""
    try:
        try:
            word = WordDocument(str(path))
        except Exception as original_exc:
            if not zipfile.is_zipfile(path):
                raise
            repaired, removed = _repair_docx_package(path)
            if repaired is None or removed <= 0:
                raise original_exc
            repair_path = repaired
            try:
                word = WordDocument(str(repaired))
            except Exception:
                raise original_exc from None
            logger.warning(
                "DOCX 文件包含 %d 个无效关系，已自动清理后继续读取：%s",
                removed,
                source_name,
            )
            repair_warning = (
                f"DOCX 文件包含 {removed} 个无效关系（如失效图片链接），已自动清理后读取"
            )

        resolver: NumberingResolver | None = None
        try:
            resolver = NumberingResolver(word.part.numbering_part.element)
        except Exception as exc:
            logger.warning("解析 Word 自动编号失败，将不还原编号前缀：%s", exc)
            resolver = None

        blocks: list[Block] = []
        warnings: list[str] = [repair_warning] if repair_warning else []

        for child in word.element.body.iterchildren():
            if child.tag == qn("w:p"):
                paragraph = Paragraph(child, word)
                text = (paragraph.text or "").strip()
                style_name = ""
                try:
                    style_name = paragraph.style.name if paragraph.style is not None else ""
                except Exception as exc:
                    logger.debug("读取段落样式名失败：%s", exc)
                    style_name = ""

                label = ""
                if resolver is not None:
                    p_pr = child.pPr
                    num_pr = p_pr.numPr if p_pr is not None else None
                    if num_pr is not None:
                        num_id_el = num_pr.find(qn("w:numId"))
                        ilvl_el = num_pr.find(qn("w:ilvl"))
                        num_id = num_id_el.get(qn("w:val")) if num_id_el is not None else None
                        if num_id and num_id != "0":
                            try:
                                ilvl = (
                                    int(ilvl_el.get(qn("w:val")) or 0)
                                    if ilvl_el is not None
                                    else 0
                                )
                            except (TypeError, ValueError):
                                ilvl = 0
                            label = resolver.label(num_id, ilvl)

                if label and text:
                    effective = f"{label} {text}"
                elif label:
                    effective = label
                else:
                    effective = text
                if not effective.strip():
                    continue
                blocks.append(TextBlock(text=effective, style=style_name, source=source_name))

            elif child.tag == qn("w:tbl"):
                table = Table(child, word)
                rows: list[list[str]] = []
                for row in table.rows:
                    rows.append([(cell.text or "").strip() for cell in row.cells])
                if any(any(cell.strip() for cell in row) for row in rows):
                    blocks.append(TableBlock(rows=rows, source=source_name))

        return Document(
            blocks=blocks,
            source_path=str(path),
            format="docx",
            warnings=warnings,
            metadata={
                "paragraph_style_count": len(
                    {b.style for b in blocks if isinstance(b, TextBlock)}
                ),
                "repaired_relationships": bool(repair_warning),
            },
        )
    finally:
        if repair_path is not None:
            repair_path.unlink(missing_ok=True)
