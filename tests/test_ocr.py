from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from lazyquiz.documents.ocr import clean_ocr_line, merge_ocr_lines, ocr_available
from lazyquiz.documents.pdf_reader import read_pdf
from lazyquiz.parser import parse_document


def test_clean_ocr_line_removes_cjk_spaces():
    assert clean_ocr_line("地 球 围 绕 太 阳 转 动") == "地球围绕太阳转动"
    assert clean_ocr_line("A. 选 项 甲") == "A. 选项甲"
    assert clean_ocr_line("  你好 ， 世界  ") == "你好，世界"
    assert clean_ocr_line("") == ""


def test_merge_ocr_lines_rejoins_markers_and_brackets():
    lines = [
        "第一章测试章节",
        "一、单选题",
        "1.",
        "地球围绕太阳转动的周期大约是（",
        "）。",
        "A.",
        "一天",
        "B.",
        "一个月",
        "二、",
        "判断题",
        "参考答案",
    ]
    assert merge_ocr_lines(lines) == [
        "第一章测试章节",
        "一、单选题",
        "1. 地球围绕太阳转动的周期大约是（）。",
        "A. 一天",
        "B. 一个月",
        "二、 判断题",
        "参考答案",
    ]


def test_pdf_without_ocr_flag_emits_warning(tmp_path: Path):
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_image(page.rect, stream=_blank_png(page.rect))
    path = tmp_path / "scan_off.pdf"
    pdf.save(str(path))
    pdf.close()
    document = read_pdf(path, ocr=False)
    assert any("OCR" in warning for warning in document.warnings)
    assert document.metadata["empty_pages"] == [1]
    assert document.metadata["ocr_pages"] == []


def _blank_png(rect) -> bytes:
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False)
    pix.clear_with(255)
    return pix.tobytes("png")


@pytest.mark.skipif(not ocr_available(), reason="RapidOCR is not installed")
def test_scanned_pdf_is_recognised_by_ocr(tmp_path: Path):
    # Build a text PDF, rasterize it into an image-only PDF, then OCR it.
    text_pdf = tmp_path / "text.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    lines = [
        "第一章 测试章节",
        "一、单选题",
        "1. 地球围绕太阳转动的周期大约是（  ）。",
        "A. 一天",
        "B. 一个月",
        "C. 一年",
        "D. 十年",
        "2. 下列属于行星的是（  ）。",
        "A. 太阳",
        "B. 火星",
        "C. 月球",
        "D. 彗星",
        "参考答案",
        "一、单选题",
        "1.C 2.B",
    ]
    page.insert_text((56, 64), "\n".join(lines), fontname="china-s", fontsize=12)
    doc.save(str(text_pdf))
    doc.close()

    source = pymupdf.open(str(text_pdf))
    pixmap = source[0].get_pixmap(dpi=170, alpha=False)
    scan_pdf = tmp_path / "scan.pdf"
    out = pymupdf.open()
    scan_page = out.new_page(width=source[0].rect.width, height=source[0].rect.height)
    scan_page.insert_image(scan_page.rect, stream=pixmap.tobytes("png"))
    out.save(str(scan_pdf))
    out.close()
    source.close()

    document = read_pdf(scan_pdf, ocr=True)
    assert document.metadata["ocr_pages"] == [1]
    assert document.metadata["empty_pages"] == []
    ocr_blocks = [b for b in document.blocks if getattr(b, "style", "") == "ocr"]
    assert len(ocr_blocks) == 1
    assert "单选题" in ocr_blocks[0].text
    assert any("第一章" in line for line in ocr_blocks[0].text.splitlines())

    result = parse_document(document)
    # OCR is best-effort: expect at least the two single-choice questions with
    # their answers; tiny OCR mistakes are left for the review workbench.
    assert result.stats["single"] >= 2
    assert result.questions[0].stem.startswith("地球")
    assert result.questions[0].answer == ["C"]
    assert result.questions[1].answer == ["B"]
