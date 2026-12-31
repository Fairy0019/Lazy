from pathlib import Path

from docx import Document

from helpers import (
    add_numbered_paragraph,
    add_numbering,
    add_table,
    blocks,
    make_text_pdf,
    save_docx,
)
from lazyquiz.documents.docx_reader import read_docx
from lazyquiz.documents.ir import Document as IRDocument
from lazyquiz.documents.ir import TableBlock, TextBlock
from lazyquiz.documents.pdf_reader import read_pdf
from lazyquiz.parser import parse_document
from lazyquiz.pipeline import extract_file


def test_docx_reader_restores_decimal_auto_numbering(tmp_path: Path):
    doc = Document()
    doc.add_heading("第一章 导论", level=1)
    doc.add_paragraph("一、单选题")
    add_numbering(doc, num_id=100, abstract_id=100, fmt="decimal", lvl_text="%1.")
    add_numbered_paragraph(doc, "第一题题干（  ）。", 100)
    doc.add_paragraph("A. 甲")
    doc.add_paragraph("B. 乙")
    doc.add_paragraph("答案：A")
    add_numbered_paragraph(doc, "第二题题干（  ）。", 100)
    doc.add_paragraph("A. 甲 B. 乙 C. 丙")
    doc.add_paragraph("答案：C")
    path = save_docx(doc, tmp_path / "numbered.docx")

    document = read_docx(path)
    texts = [block.text for block in document.blocks if isinstance(block, TextBlock)]
    assert "1. 第一题题干（  ）。" in texts
    assert "2. 第二题题干（  ）。" in texts

    result = parse_document(document)
    assert result.issues == []
    assert [q.stem for q in result.questions] == ["第一题题干（ ）。", "第二题题干（ ）。"]
    assert [q.answer for q in result.questions] == [["A"], ["C"]]
    assert all(q.chapter == "第一章 导论" for q in result.questions)


def test_docx_reader_restores_chinese_heading_numbering(tmp_path: Path):
    doc = Document()
    add_numbering(
        doc, num_id=101, abstract_id=101, fmt="chineseCounting", lvl_text="第%1章"
    )
    add_numbered_paragraph(doc, "导论", 101)
    doc.add_paragraph("一、单选题")
    doc.add_paragraph("1. 题（  ）。")
    doc.add_paragraph("A. 甲")
    doc.add_paragraph("B. 乙")
    doc.add_paragraph("答案：A")
    path = save_docx(doc, tmp_path / "heading.docx")

    document = read_docx(path)
    texts = [block.text for block in document.blocks if isinstance(block, TextBlock)]
    assert texts[0] == "第一章 导论"
    result = parse_document(document)
    assert result.issues == []
    assert result.questions[0].chapter == "第一章 导论"


def test_docx_reader_reads_tables_in_order(tmp_path: Path):
    doc = Document()
    doc.add_paragraph("一、单选题")
    doc.add_paragraph("1. 题一（  ）。")
    doc.add_paragraph("A. 甲")
    doc.add_paragraph("B. 乙")
    add_table(doc, [["题号", "1"], ["答案", "B"]])
    doc.add_paragraph("2. 题二（  ）。")
    doc.add_paragraph("A. 甲")
    doc.add_paragraph("B. 乙")
    add_table(doc, [["题号", "2"], ["答案", "A"]])
    path = save_docx(doc, tmp_path / "tables.docx")

    document = read_docx(path)
    assert any(isinstance(block, TableBlock) for block in document.blocks)

    result = parse_document(document)
    assert result.issues == []
    assert [q.answer for q in result.questions] == [["B"], ["A"]]


def test_pdf_reader_text_layer_and_answer_table(tmp_path: Path):
    path = make_text_pdf(
        tmp_path / "题库.pdf",
        [
            [
                "第一章 导论",
                "一、单选题",
                "1. 第一题题干（  ）。",
                "A. 选项甲",
                "B. 选项乙",
                "C. 选项丙",
                "2. 第二题题干（  ）。",
                "A. 选项甲",
                "B. 选项乙",
                "C. 选项丙",
                "二、判断题",
                "1. 地球是圆的。",
            ],
            [
                "参考答案",
                "第一章",
                "一、单选题",
                "1-2 BC",
                "二、判断题",
                "1.√",
            ],
        ],
    )

    document = read_pdf(path)
    assert document.format == "pdf"
    assert document.metadata["pages"] == 2
    assert document.warnings == []
    assert any(isinstance(block, TextBlock) and block.page == 2 for block in document.blocks)

    result = parse_document(document)
    assert result.issues == []
    assert [q.answer for q in result.questions] == [["B"], ["C"], ["A"]]
    assert result.questions[2].type == "judge"
    assert result.questions[0].chapter == "第一章 导论"


def test_pdf_reader_flags_pages_without_text(tmp_path: Path):
    import pymupdf

    document = pymupdf.open()
    document.new_page()  # blank page, like a scanned page without OCR
    page = document.new_page()
    page.insert_text((56, 64), "1. 有文字的题目？\nA. 甲\nB. 乙\n答案：A", fontname="china-s", fontsize=10.5)
    path = tmp_path / "mixed.pdf"
    document.save(str(path))
    document.close()

    loaded = read_pdf(path)
    assert any("OCR" in warning for warning in loaded.warnings)
    assert loaded.metadata["empty_pages"] == [1]


def test_docx_with_dangling_relationship_is_repaired(tmp_path: Path):
    import zipfile

    doc = Document()
    doc.add_paragraph("一、单选题")
    doc.add_paragraph("1. 修复后仍然可以读取的题目（  ）。")
    doc.add_paragraph("A. 甲")
    doc.add_paragraph("B. 乙")
    doc.add_paragraph("答案：A")
    original = save_docx(doc, tmp_path / "broken.docx")

    # Simulate teacher-made Word files whose relationship table points at a
    # missing image part ("../NULL"): python-docx refuses to open these unless
    # the dangling relationships are cleaned first.
    broken = tmp_path / "broken_with_null.docx"
    with zipfile.ZipFile(original) as src, zipfile.ZipFile(broken, "w") as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == "word/_rels/document.xml.rels":
                text = data.decode("utf-8")
                rel = (
                    '<Relationship Id="rId999" '
                    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
                    'Target="../NULL"/>'
                )
                text = text.replace("</Relationships>", rel + "</Relationships>")
                data = text.encode("utf-8")
            dst.writestr(info, data)

    document = read_docx(broken)
    assert document.source_path == str(broken)
    assert any("无效关系" in warning for warning in document.warnings)
    assert document.metadata["repaired_relationships"] is True
    texts = [block.text for block in document.blocks if isinstance(block, TextBlock)]
    assert "1. 修复后仍然可以读取的题目（  ）。" in texts
    assert all(block.source == broken.name for block in document.blocks)
    result = extract_file(broken)
    assert [q.answer for q in result.questions] == [["A"]]
    assert any(issue.code == "reader_warning" for issue in result.issues)


def test_extract_file_docx_end_to_end(tmp_path: Path):
    doc = Document()
    doc.add_heading("第一章 马克思主义", level=1)
    doc.add_paragraph("一、单选题")
    add_numbering(doc, num_id=100, abstract_id=100, fmt="decimal", lvl_text="%1.")
    add_numbering(doc, num_id=101, abstract_id=101, fmt="decimal", lvl_text="%1.")
    add_numbering(doc, num_id=102, abstract_id=102, fmt="decimal", lvl_text="%1.")
    add_numbered_paragraph(doc, "第一题题干（  ）。", 100)
    doc.add_paragraph("A. 甲")
    doc.add_paragraph("B. 乙")
    add_numbered_paragraph(doc, "第二题题干（  ）。", 100)
    doc.add_paragraph("A. 甲")
    doc.add_paragraph("B. 乙")
    add_numbered_paragraph(doc, "第三题题干（  ）。", 100)
    doc.add_paragraph("A. 甲")
    doc.add_paragraph("B. 乙")
    doc.add_paragraph("二、多选题")
    add_numbered_paragraph(doc, "多选第一题（  ）。", 101)
    doc.add_paragraph("A. 甲 B. 乙 C. 丙 D. 丁")
    doc.add_paragraph("参考答案")
    doc.add_paragraph("一、单选题")
    add_table(doc, [["题号", "1", "2", "3"], ["答案", "A", "B", "A"]])
    doc.add_paragraph("二、多选题")
    add_table(doc, [["题号", "1"], ["答案", "ACD"]])
    path = save_docx(doc, tmp_path / "综合测试题库.docx")

    result = extract_file(path)
    assert result.issues == []
    assert result.bank.name == "综合测试题库"
    assert result.bank.source_file == "综合测试题库.docx"
    assert result.stats["total"] == 4
    assert result.stats["single"] == 3
    assert result.stats["multiple"] == 1
    assert [q.answer for q in result.questions] == [["A"], ["B"], ["A"], ["A", "C", "D"]]
    data = result.bank_dict()
    assert data["schema_version"] == "1.0"
    assert data["questions"][3]["type"] == "multiple"
    assert data["questions"][3]["options"][0]["key"] == "A"
    assert data["questions"][0]["chapter"] == "第一章 马克思主义"


def test_extract_file_unsupported_extension(tmp_path: Path):
    import pytest

    from lazyquiz.documents import UnsupportedFormatError

    path = tmp_path / "notes.txt"
    path.write_text("1. hi", encoding="utf-8")
    with pytest.raises(UnsupportedFormatError):
        extract_file(path)


def test_blocks_helper_is_usable():
    document = IRDocument(blocks=blocks("1. hi", "A. a", "B. b", "答案：A").blocks)
    assert len(document.blocks) == 4


def test_split_table_blocks_restores_absorbed_text_rows():
    from lazyquiz.documents.pdf_reader import _split_table_blocks

    rows = [
        ["B. 乙", "", "", ""],
        ["参考答案", "", "", ""],
        ["一、单选题", "", "", ""],
        ["题号", "1", "2", "3"],
        ["答案", "A", "B", "A"],
        ["注：请核对", "", "", ""],
    ]
    result = _split_table_blocks(rows, 1, "x.pdf")
    assert [type(block).__name__ for block in result] == ["TextBlock", "TextBlock", "TextBlock", "TableBlock", "TextBlock"]
    assert [block.text for block in result[:3]] == ["B. 乙", "参考答案", "一、单选题"]
    assert result[3].rows == [["题号", "1", "2", "3"], ["答案", "A", "B", "A"]]
    assert result[4].text == "注：请核对"
