"""Optional GUI integration test (needs a desktop session).

Skipped unless ``LAZY_TEST_GUI=1``.  Run locally with::

    $env:LAZY_TEST_GUI = "1"; .venv\\Scripts\\python -m pytest tests/test_gui_smoke.py -q

Only one Tk root is created per test function on purpose: creating a second
Tk root in the same process after using ttk themes is unreliable on Windows.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from unittest import mock

import pytest
from docx import Document

pytestmark = pytest.mark.skipif(
    os.environ.get("LAZY_TEST_GUI") != "1",
    reason="needs an interactive desktop session and LAZY_TEST_GUI=1",
)


def _make_docx(path: Path) -> Path:
    doc = Document()
    doc.add_paragraph("第一章 示例章节")
    doc.add_paragraph("一、单选题")
    doc.add_paragraph("1. 第一题还没有答案（  ）。")
    for line in ("A. 选项甲", "B. 选项乙", "C. 选项丙", "D. 选项丁"):
        doc.add_paragraph(line)
    doc.add_paragraph("2. 第二题是正常的（  ）。")
    for line in ("A. 选项甲", "B. 选项乙"):
        doc.add_paragraph(line)
    doc.add_paragraph("答案：B")
    doc.save(str(path))
    return path


def test_gui_review_then_study_flow(tmp_path: Path):
    from lazyquiz.gui.app import LazyApp
    from lazyquiz.schema import validate_bank

    source = _make_docx(tmp_path / "gui_test.docx")
    app = LazyApp(initial_path=source, data_dir=tmp_path / "data")
    try:
        deadline = time.time() + 30
        while app.session is None and time.time() < deadline:
            app.update()
            time.sleep(0.02)
        session = app.session
        assert session is not None
        assert app.current_page == "review"
        assert session.stats()["total"] == 2
        assert session.stats()["missing_answers"] == 1
        assert app.current_index == 0  # first flagged question is selected automatically
        assert "1 条提示" in app.qstatus_badge.cget("text")

        # Fix the missing answer through the actual checkbox handler.
        assert "A" in app._answer_vars
        app._answer_vars["A"].set(True)
        app._toggle_answer("A")
        app.update()
        assert session.questions[0].answer == ["A"]
        assert session.stats()["issues"] == 0
        assert app.qstatus_badge.cget("text") == "✓ 本题无误"

        # Save via the toolbar handler with native dialogs mocked out.
        out = tmp_path / "saved.json"
        with (
            mock.patch("lazyquiz.gui.app.filedialog.asksaveasfilename", return_value=str(out)),
            mock.patch("lazyquiz.gui.app.messagebox.showinfo") as show_info,
            mock.patch("lazyquiz.gui.app.messagebox.askyesno", return_value=True),
        ):
            app._on_save()
        assert out.exists()
        assert show_info.called
        assert not session.dirty
        data = json.loads(out.read_text(encoding="utf-8"))
        assert validate_bank(data) == []
        assert data["questions"][0]["answer"] == ["A"]
        # Saved complete bank was automatically added to the local library.
        assert len(app.banks) == 1 and app.banks[0].question_count == 2

        # Type switch to judge keeps the editor UI consistent.
        app.qtype_var.set("judge")
        app._on_type_changed()
        app.update()
        assert session.questions[0].type == "judge"
        assert [(o.key, o.text) for o in session.questions[0].options] == [("A", "对"), ("B", "错")]

        # ---- Study flow: home -> quick practice -> history -----------------
        app.show_page("home")
        app.update()
        assert app.home_selected_bank_file == app.banks[0].path.name
        app.practice_count_var.set("2")
        app._home_start_mode("quick")
        app.update()
        window = app._study_window
        assert window is not None
        assert window.study.total == 2
        guard = 0
        while not window.finished and guard < 8:
            guard += 1
            question = window.questions[window.idx]
            for key in question["answer"]:
                window._on_option_click(key)
            if question["type"] == "multiple":
                window._confirm_multi()
            window._cancel_advance()
            window._auto_advance()
            app.update()
        assert window.finished
        app.update()
        attempts = app.history.list_attempts()
        assert len(attempts) == 1
        assert attempts[0]["mode"] == "quick"
        assert attempts[0]["total"] == 2 and attempts[0]["correct"] == 2
        assert app._result_window is not None and app._result_window.winfo_exists()
        app._result_window.destroy()

        # Wrong book stays empty after a perfect practice; history page lists it.
        app.show_page("wrong")
        app.update()
        assert app._wrong_items == []
        app.show_page("history")
        app.update()
        assert len(app._attempts) == 1
    finally:
        try:
            app.history.close()
        except Exception:
            pass
        try:
            app.destroy()
        except Exception:
            pass
