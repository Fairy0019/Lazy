from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from lazyquiz.documents.ocr import clean_ocr_line, merge_ocr_lines, ocr_available
from lazyquiz.documents.pdf_reader import _is_garbled_text, read_pdf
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


def test_garbled_text_heuristic_distinguishes_normal_text():
    assert _is_garbled_text("第一章 导论 1. 正常题目（ ） A. 甲 B. 乙") is False
    assert _is_garbled_text("½¾¹»¼¿½¾¹»¼¿½¾¹»¼¿") is True
    assert _is_garbled_text("一\x18单项选择题\x181\x18恩格斯认为Y全部哲学") is True


def _make_garbled_pdf(path: Path) -> Path:
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text(
        (56, 64),
        "1. ½¾¹»¼¿ ½¾¹»¼¿ ½¾¹»¼¿ ½¾¹»¼¿ ½¾¹»¼¿",
        fontname="helv",
        fontsize=12,
    )
    pdf.save(str(path))
    pdf.close()
    return path


def test_garbled_pdf_is_dropped_and_reported_without_ocr(tmp_path: Path):
    path = _make_garbled_pdf(tmp_path / "garbled.pdf")
    document = read_pdf(path, ocr=False)
    assert document.metadata["garbled_pages"] == [1]
    assert document.metadata["empty_pages"] == []
    assert document.blocks == []
    assert any("疑似乱码" in warning and "OCR 已关闭" in warning for warning in document.warnings)


def test_garbled_pdf_uses_ocr_fallback(tmp_path: Path, monkeypatch):
    from lazyquiz.documents import pdf_reader

    path = _make_garbled_pdf(tmp_path / "garbled.pdf")
    monkeypatch.setattr(pdf_reader, "ocr_available", lambda: True)
    monkeypatch.setattr(
        pdf_reader,
        "recognize_image",
        lambda _png: [
            "一、单选题",
            "1. OCR 识别出的题目（  ）。",
            "A. 甲",
            "B. 乙",
            "答案：A",
        ],
    )
    document = read_pdf(path, ocr=True)
    assert document.metadata["garbled_pages"] == [1]
    assert document.metadata["ocr_pages"] == [1]
    assert len(document.blocks) == 1
    assert getattr(document.blocks[0], "style", "") == "ocr"
    assert "OCR 识别出的题目" in document.blocks[0].text
    assert any("已自动改用 OCR" in warning for warning in document.warnings)
    result = parse_document(document)
    assert len(result.questions) == 1 and result.questions[0].answer == ["A"]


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
