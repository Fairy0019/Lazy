"""PDF reader for text-layer PDFs (with tables when PyMuPDF can detect them).

Pages without a text layer (scanned / photographed pages) are reported as a
warning; OCR is an optional future add-on and is intentionally not part of the
core install.
"""

from __future__ import annotations

from pathlib import Path

from ..textnorm import normalize_line
from .ir import Block, Document, TableBlock, TextBlock

try:  # PyMuPDF >= 1.24 exposes the canonical ``pymupdf`` module name
    import pymupdf
except ImportError:  # pragma: no cover - older PyMuPDF
    import fitz as pymupdf  # type: ignore[no-redef]


def _page_tables(page) -> list[tuple[object, list[list[str]]]]:  # noqa: ANN001
    """Return ``[(rect, rows), ...]`` for tables detected on a page."""

    finder = getattr(page, "find_tables", None)
    if finder is None:
        return []
    try:
        found = finder()
    except Exception:
        return []
    tables: list[tuple[object, list[list[str]]]] = []
    for table in getattr(found, "tables", []):
        try:
            raw_rows = table.extract()
            rect = pymupdf.Rect(table.bbox)
        except Exception:
            continue
        rows = [
            [normalize_line("" if cell is None else str(cell)) for cell in row]
            for row in raw_rows
        ]
        if any(any(cell for cell in row) for row in rows):
            tables.append((rect, rows))
    return tables


def _non_empty_count(row: list[str]) -> int:
    return sum(1 for cell in row if cell)


def _split_table_blocks(rows: list[list[str]], page_no: int, source: str) -> list[Block]:
    """Turn a detected PDF table into text blocks + a core table block.

    PyMuPDF's table detector sometimes absorbs nearby text lines (for example
    the last option before an answer table) as single-cell rows at the top or
    bottom.  Those rows are re-emitted as ordinary text blocks so nothing is
    lost.
    """

    first = 0
    while first < len(rows) and _non_empty_count(rows[first]) <= 1:
        first += 1
    last = len(rows)
    while last > first and _non_empty_count(rows[last - 1]) <= 1:
        last -= 1

    blocks: list[Block] = []
    for row in rows[:first]:
        text = next((cell for cell in row if cell), "")
        if text:
            blocks.append(TextBlock(text=text, page=page_no, source=source))
    core = rows[first:last]
    if core:
        blocks.append(TableBlock(rows=core, page=page_no, source=source))
    for row in rows[last:]:
        text = next((cell for cell in row if cell), "")
        if text:
            blocks.append(TextBlock(text=text, page=page_no, source=source))
    return blocks


def read_pdf(path: str | Path) -> Document:
    """Extract text blocks and tables from a PDF in page order."""

    path = Path(path)
    blocks: list[Block] = []
    empty_pages: list[int] = []
    warnings: list[str] = []

    try:
        document = pymupdf.open(str(path))
    except Exception as exc:  # pragma: no cover - depends on damaged files
        raise ValueError(f"无法打开 PDF：{exc}") from exc

    try:
        if getattr(document, "needs_pass", False):
            raise ValueError("PDF 已加密，请先用其他工具解除密码后再导入。")

        page_count = document.page_count
        for page_index in range(page_count):
            page = document.load_page(page_index)
            page_no = page_index + 1

            tables = _page_tables(page)
            table_rects = [rect for rect, _ in tables]
            table_text = "\n".join(
                cell for _, rows in tables for row in rows for cell in row if cell
            )

            text_items: list[tuple[float, TextBlock]] = []
            page_chars = 0
            try:
                raw_blocks = page.get_text("blocks")
            except Exception:
                raw_blocks = []

            for raw in raw_blocks:
                if len(raw) < 7:
                    continue
                x0, y0, x1, y1, text, _block_no, block_type = raw[:7]
                if block_type != 0:  # 1 == image block
                    continue
                text = (text or "").strip()
                if not text:
                    continue
                page_chars += len(text)
                rect = pymupdf.Rect(x0, y0, x1, y1)
                if table_rects:
                    area = max(rect.get_area(), 1e-6)
                    overlap = any(
                        (rect & table_rect).get_area() > 0.45 * area for table_rect in table_rects
                    )
                    lines = [line for line in text.splitlines() if line.strip()]
                    covered = all(line in table_text for line in lines) if lines else True
                    if overlap and covered:
                        continue
                text_items.append((y0, TextBlock(text=text, page=page_no, source=path.name)))

            table_items: list[tuple[float, list[Block]]] = []
            for rect, rows in tables:
                page_chars += sum(len(cell) for row in rows for cell in row)
                table_items.append((rect.y0, _split_table_blocks(rows, page_no, path.name)))

            if page_chars < 15 and not table_items:
                empty_pages.append(page_no)

            # Keep PyMuPDF's reading order for text blocks and slot tables in
            # at roughly their vertical position.
            table_items.sort(key=lambda item: item[0])
            next_table = 0
            for y0, block in text_items:
                while next_table < len(table_items) and table_items[next_table][0] <= y0:
                    blocks.extend(table_items[next_table][1])
                    next_table += 1
                blocks.append(block)
            while next_table < len(table_items):
                blocks.extend(table_items[next_table][1])
                next_table += 1
    finally:
        document.close()

    if empty_pages:
        pages = "、".join(str(p) for p in empty_pages[:12])
        more = " 等" if len(empty_pages) > 12 else ""
        warnings.append(
            f"第 {pages}{more} 页几乎没有可提取的文字，可能是扫描页或图片页；"
            "当前核心版本未集成 OCR，这些页需要人工处理。"
        )

    return Document(
        blocks=blocks,
        source_path=str(path),
        format="pdf",
        warnings=warnings,
        metadata={"pages": page_count, "empty_pages": empty_pages},
    )
