import json
import os
import subprocess
import sys
from pathlib import Path

from docx import Document

from lazyquiz.cli import main
from lazyquiz.schema import validate_bank


def _run_cli(*args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    return subprocess.run(
        [sys.executable, "-m", "lazyquiz", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=60,
        check=False,
    )


def _make_docx(path: Path, *, with_answer: bool = True) -> Path:
    doc = Document()
    doc.add_paragraph("一、单选题")
    doc.add_paragraph("1. 第一题（  ）。")
    doc.add_paragraph("A. 甲")
    doc.add_paragraph("B. 乙")
    if with_answer:
        doc.add_paragraph("答案：B")
    doc.add_paragraph("2. 第二题（  ）。")
    doc.add_paragraph("A. 甲")
    doc.add_paragraph("B. 乙")
    if with_answer:
        doc.add_paragraph("答案：A")
    doc.save(str(path))
    return path


def test_scan_writes_valid_bank_and_returns_zero(tmp_path: Path):
    source = _make_docx(tmp_path / "练习.docx")
    output = tmp_path / "out.json"
    completed = _run_cli("scan", str(source), "-o", str(output))
    assert completed.returncode == 0, completed.stderr
    assert output.exists()
    data = json.loads(output.read_text(encoding="utf-8"))
    assert validate_bank(data) == []
    assert len(data["questions"]) == 2
    assert data["bank"]["name"] == "练习"
    assert "已生成草稿" in completed.stdout
    assert "共 2 题" in completed.stdout


def test_scan_default_output_path(tmp_path: Path):
    source = _make_docx(tmp_path / "默认名.docx")
    completed = _run_cli("scan", str(source), "--quiet")
    assert completed.returncode == 0, completed.stderr
    assert (tmp_path / "默认名.lazy.json").exists()


def test_scan_outputs_json_to_stdout(tmp_path: Path):
    source = _make_docx(tmp_path / "标准输出.docx")
    completed = _run_cli("scan", str(source), "-o", "-")
    assert completed.returncode == 0, completed.stderr
    data = json.loads(completed.stdout)
    assert len(data["questions"]) == 2
    assert "共 2 题" in completed.stderr


def test_scan_with_missing_answers_returns_draft_exit_code(tmp_path: Path):
    source = _make_docx(tmp_path / "缺答案.docx", with_answer=False)
    output = tmp_path / "draft.json"
    completed = _run_cli("scan", str(source), "-o", str(output))
    assert completed.returncode == 2
    assert output.exists()
    assert "未找到答案" in completed.stdout + completed.stderr
    data = json.loads(output.read_text(encoding="utf-8"))
    assert all(q["answer"] == [] for q in data["questions"])


def test_scan_unsupported_file_returns_error(tmp_path: Path):
    path = tmp_path / "x.txt"
    path.write_text("hello", encoding="utf-8")
    completed = _run_cli("scan", str(path))
    assert completed.returncode == 1
    assert "不支持" in completed.stderr


def test_validate_command(tmp_path: Path, capsys):
    source = _make_docx(tmp_path / "待校验.docx")
    output = tmp_path / "bank.json"
    assert main(["scan", str(source), "-o", str(output), "--quiet"]) == 0

    capsys.readouterr()
    assert main(["validate", str(output)]) == 0
    captured = capsys.readouterr()
    assert "校验通过" in captured.out

    data = json.loads(output.read_text(encoding="utf-8"))
    data["questions"][0]["answer"] = []
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert main(["validate", str(bad)]) == 1
    assert main(["validate", str(bad), "--allow-missing-answers"]) == 0
