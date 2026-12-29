"""Test helpers: build tiny .docx / .pdf fixtures on the fly."""

from __future__ import annotations

from pathlib import Path

import pymupdf
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn

from lazyquiz.documents.ir import Document as IRDocument
from lazyquiz.documents.ir import TableBlock, TextBlock


def blocks(*lines: str) -> IRDocument:
    """Create an IR document from plain lines (one paragraph per line)."""

    return IRDocument(blocks=[TextBlock(text=line) for line in lines])


def add_numbering(
    doc: Document,
    *,
    num_id: int,
    abstract_id: int,
    fmt: str = "decimal",
    lvl_text: str = "%1.",
    start: int = 1,
) -> None:
    numbering = doc.part.numbering_part.element
    abstract = parse_xml(
        f'<w:abstractNum {nsdecls("w")} w:abstractNumId="{abstract_id}">'
        '<w:multiLevelType w:val="hybridMultilevel"/>'
        f'<w:lvl w:ilvl="0"><w:start w:val="{start}"/><w:numFmt w:val="{fmt}"/>'
        f'<w:lvlText w:val="{lvl_text}"/><w:lvlJc w:val="left"/></w:lvl>'
        "</w:abstractNum>"
    )
    first_num = numbering.find(qn("w:num"))
    if first_num is not None:
        first_num.addprevious(abstract)
    else:
        numbering.append(abstract)
    num = parse_xml(
        f'<w:num {nsdecls("w")} w:numId="{num_id}">'
        f'<w:abstractNumId w:val="{abstract_id}"/></w:num>'
    )
    numbering.append(num)


def add_numbered_paragraph(doc: Document, text: str, num_id: int, ilvl: int = 0):
    paragraph = doc.add_paragraph(text)
    p_pr = paragraph._p.get_or_add_pPr()
    num_pr = parse_xml(
        f'<w:numPr {nsdecls("w")}><w:ilvl w:val="{ilvl}"/><w:numId w:val="{num_id}"/></w:numPr>'
    )
    p_pr.insert(0, num_pr)
    return paragraph


def add_table(doc: Document, rows: list[list[str]]) -> None:
    table = doc.add_table(rows=len(rows), cols=len(rows[0]))
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            table.rows[r].cells[c].text = value


def save_docx(doc: Document, path: Path) -> Path:
    doc.save(str(path))
    return path


def make_text_pdf(path: Path, pages: list[list[str]]) -> Path:
    """Create a text-layer PDF with Chinese text using PyMuPDF's built-in CJK font."""

    document = pymupdf.open()
    for lines in pages:
        page = document.new_page()
        page.insert_text((56, 64), "\n".join(lines), fontname="china-s", fontsize=10.5)
    document.save(str(path))
    document.close()
    return path


__all__ = [
    "TableBlock",
    "add_numbered_paragraph",
    "add_numbering",
    "add_table",
    "blocks",
    "make_text_pdf",
    "save_docx",
]
