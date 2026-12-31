"""PDF reader for text-layer PDFs (with tables when PyMuPDF can detect them).

Pages without a text layer (scanned / photographed pages) are sent to the
optional RapidOCR backend when it is installed; otherwise they are reported as
warnings so the user knows which pages need manual attention.
"""

from __future__ import annotations

from pathlib import Path

from ..logging_setup import get_logger
from ..textnorm import normalize_line
from .ir import Block, Document, TableBlock, TextBlock
from .ocr import merge_ocr_lines, ocr_available, recognize_image

logger = get_logger(__name__)

try:  # PyMuPDF >= 1.24 exposes the canonical ``pymupdf`` module name
    import pymupdf
except ImportError:  # pragma: no cover - older PyMuPDF
    import fitz as pymupdf  # type: ignore[no-redef]

_SUSPICIOUS_GLYPHS = frozenset("½¾¹»¼¿")


def _is_garbled_text(text: str) -> bool:
    """Heuristic for PDF text layers with broken font encodings.

    Real-world Chinese PDFs sometimes embed fonts whose ToUnicode map turns
    punctuation into control characters / ``½¾¹»``-style glyphs.  Such a text
    layer looks non-empty but is unusable; OCR usually reads the page far
    better.
    """

    length = len(text)
    if length < 15:
        return False
    control = sum(
        1 for char in text if ord(char) < 32 and char not in "\n\r\t"
    )
    suspicious = control + sum(1 for char in text if char in _SUSPICIOUS_GLYPHS)
    return control >= 3 or (suspicious >= 5 and suspicious / length >= 0.015)


def _page_tables(page) -> list[tuple[object, list[list[str]]]]:  # noqa: ANN001
    """Return ``[(rect, rows), ...]`` for tables detected on a page."""

    finder = getattr(page, "find_tables", None)
    if finder is None:
        return []
    try:
        found = finder()
    except Exception as exc:
        logger.debug("PDF 表格检测失败，按普通文本读取：%s", exc)
        return []
    tables: list[tuple[object, list[list[str]]]] = []
    for table in getattr(found, "tables", []):
        try:
            raw_rows = table.extract()
            rect = pymupdf.Rect(table.bbox)
        except Exception as exc:
            logger.debug("跳过无法解析的 PDF 表格：%s", exc)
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


def read_pdf(path: str | Path, *, ocr: bool | str = "auto") -> Document:
    """Extract text blocks and tables from a PDF in page order.

    Pages without a text layer are sent to the optional RapidOCR backend when
    it is installed (``ocr="auto"`` / ``ocr=True``); otherwise they are
    reported as warnings.
    """

    path = Path(path)
    blocks: list[Block] = []
    empty_pages: list[int] = []
    ocr_pages: list[int] = []
    garbled_pages: list[int] = []
    garbled_failed_pages: list[int] = []
    warnings: list[str] = []
    ocr_requested = not (
        ocr is False or (isinstance(ocr, str) and ocr.strip().lower() in ("off", "none", "false", "0"))
    )
    ocr_missing = False
    ocr_had_error = False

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
            except Exception as exc:
                logger.warning("读取 PDF 第 %s 页文本块失败：%s", page_no, exc)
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

            page_text = "\n".join(block.text for _y0, block in text_items) + "\n" + table_text
            garbled = page_chars >= 15 and _is_garbled_text(page_text)
            if garbled:
                garbled_pages.append(page_no)
                if ocr_requested:
                    logger.info("PDF 第 %s 页文字层疑似乱码，尝试 OCR 回退", page_no)
            if (page_chars < 15 and not table_items) or garbled:
                ocr_lines: list[str] = []
                if ocr_requested:
                    if ocr_available():
                        try:
                            pixmap = page.get_pixmap(dpi=200, alpha=False)
                            ocr_lines = recognize_image(pixmap.tobytes("png"))
                        except Exception as exc:
                            ocr_had_error = True
                            logger.warning("第 %s 页 OCR 识别失败：%s", page_no, exc)
                            warnings.append(f"第 {page_no} 页 OCR 识别失败：{exc}")
                    else:
                        ocr_missing = True
                if ocr_lines:
                    blocks.append(
                        TextBlock(
                            text="\n".join(merge_ocr_lines(ocr_lines)),
                            page=page_no,
                            style="ocr",
                            source=path.name,
                        )
                    )
                    ocr_pages.append(page_no)
                    page_chars += sum(len(line) for line in ocr_lines)
                    continue
                # Garbled text is worse than no text: drop it and report the
                # page instead of emitting unreadable questions.
                if garbled:
                    garbled_failed_pages.append(page_no)
                else:
                    empty_pages.append(page_no)
                continue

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

    if garbled_pages:
        ocr_ok_pages = [p for p in garbled_pages if p in ocr_pages]
        if ocr_ok_pages:
            pages = "、".join(str(p) for p in ocr_ok_pages[:12])
            more = " 等" if len(ocr_ok_pages) > 12 else ""
            warnings.append(
                f"第 {pages}{more} 页文字层疑似乱码或字体编码异常，已自动改用 OCR 识别（请核对识别结果）。"
            )
        if garbled_failed_pages:
            pages = "、".join(str(p) for p in garbled_failed_pages[:12])
            more = " 等" if len(garbled_failed_pages) > 12 else ""
            if not ocr_requested:
                suffix = "（OCR 已关闭，这些页的文字层不可用，需要重新开启 OCR 后导入）"
            elif ocr_missing:
                suffix = '；未安装 OCR 组件，运行 pip install "lazyquiz[ocr]" 后会自动改用 OCR。'
            elif ocr_had_error:
                suffix = "；OCR 处理这些页时出现问题，请检查上面的提示。"
            else:
                suffix = "；OCR 未能识别成功，需要人工处理或重新导入。"
            warnings.append(
                f"第 {pages}{more} 页文字层疑似乱码或字体编码异常{suffix}"
            )

    if empty_pages:
        pages = "、".join(str(p) for p in empty_pages[:12])
        more = " 等" if len(empty_pages) > 12 else ""
        if not ocr_requested:
            suffix = "（OCR 已关闭，这些页需要人工处理）"
        elif ocr_missing:
            suffix = '；未安装 OCR 组件，运行 pip install "lazyquiz[ocr]" 后会自动识别。'
        elif ocr_had_error:
            suffix = "；OCR 处理这些页时出现问题，请检查上面的提示。"
        else:
            suffix = "；OCR 未能识别出文字，可能需要更清晰的扫描件。"
        warnings.append(
            f"第 {pages}{more} 页几乎没有可提取的文字，可能是扫描页或图片页{suffix}"
        )

    return Document(
        blocks=blocks,
        source_path=str(path),
        format="pdf",
        warnings=warnings,
        metadata={
            "pages": page_count,
            "empty_pages": empty_pages,
            "ocr_pages": ocr_pages,
            "garbled_pages": garbled_pages,
        },
    )
