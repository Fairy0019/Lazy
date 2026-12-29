"""Optional real-Word integration test for legacy ``.doc`` conversion.

Skipped unless ``LAZY_TEST_WORD=1`` is set, because it needs Microsoft Word
installed and drives it through COM automation (slow, Windows only).

Run locally with::

    $env:LAZY_TEST_WORD = "1"; .venv\\Scripts\\python -m pytest tests/test_word_integration.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from docx import Document

from lazyquiz.pipeline import extract_file

pytestmark = pytest.mark.skipif(
    os.environ.get("LAZY_TEST_WORD") != "1" or sys.platform != "win32",
    reason="needs Microsoft Word on Windows and LAZY_TEST_WORD=1",
)


def _docx_to_doc(docx_path: Path, doc_path: Path) -> None:
    from lazyquiz.documents.doc_convert import _run_powershell

    script = r"""
$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try { $word.AutomationSecurity = 3 } catch {}
try {
    $doc = $word.Documents.Open($env:LAZYQUIZ_DOC_SRC, $false, $true)
    $doc.SaveAs2($env:LAZYQUIZ_DOC_DST, 0)  # wdFormatDocument (.doc)
    $doc.Close($false)
} finally {
    $word.Quit()
}
"""
    env = dict(os.environ)
    env["LAZYQUIZ_DOC_SRC"] = str(docx_path.resolve())
    env["LAZYQUIZ_DOC_DST"] = str(doc_path.resolve())
    completed = _run_powershell(script, env, timeout=180)
    assert doc_path.exists(), completed.stderr or completed.stdout


def test_doc_file_is_converted_and_extracted(tmp_path: Path):
    docx_path = tmp_path / "source.docx"
    doc = Document()
    doc.add_paragraph("第一章 测试")
    doc.add_paragraph("一、单选题")
    doc.add_paragraph("1. 第一题（  ）。")
    doc.add_paragraph("A. 甲")
    doc.add_paragraph("B. 乙")
    doc.add_paragraph("2. 第二题（  ）。")
    doc.add_paragraph("A. 甲 B. 乙 C. 丙")
    doc.add_paragraph("二、判断题")
    doc.add_paragraph("1. 地球是圆的。")
    doc.add_paragraph("参考答案")
    doc.add_paragraph("一、单选题")
    doc.add_paragraph("1.B 2.C")
    doc.add_paragraph("二、判断题")
    doc.add_paragraph("1.√")
    doc.save(str(docx_path))

    doc_path = tmp_path / "legacy.doc"
    _docx_to_doc(docx_path, doc_path)

    result = extract_file(doc_path)
    assert result.issues == []
    assert result.format == "doc"
    assert result.bank.source_file == "legacy.doc"
    assert [q.answer for q in result.questions] == [["B"], ["C"], ["A"]]
    assert result.questions[2].type == "judge"
