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
import tkinter as tk
import zipfile
from pathlib import Path
from unittest import mock

import pytest
from docx import Document

from lazyquiz.backup import inspect_backup

pytestmark = pytest.mark.skipif(
    os.environ.get("LAZY_TEST_GUI") != "1",
    reason="needs an interactive desktop session and LAZY_TEST_GUI=1",
)


def _label_texts(widget) -> list[str]:
    texts: list[str] = []
    for child in widget.winfo_children():
        if isinstance(child, tk.Label):
            texts.append(str(child.cget("text")))
        texts.extend(_label_texts(child))
    return texts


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
    from lazyquiz.credentials import CredentialStore
    from lazyquiz.gui.app import LazyApp
    from lazyquiz.schema import validate_bank

    class _MemoryCredentialBackend:
        name = "memory"

        def __init__(self) -> None:
            self.values: dict[str, str] = {}

        def available(self) -> bool:
            return True

        def read(self, target: str) -> str | None:
            return self.values.get(target)

        def write(self, target: str, username: str, secret: str) -> bool:
            self.values[target] = secret
            return True

        def delete(self, target: str) -> bool:
            self.values.pop(target, None)
            return True

    credential_backend = _MemoryCredentialBackend()
    source = _make_docx(tmp_path / "gui_test.docx")
    app = LazyApp(
        initial_path=source,
        data_dir=tmp_path / "data",
        credential_store=CredentialStore(credential_backend),
    )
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

        # Type switch to judge keeps the editor UI consistent.
        app.qtype_var.set("judge")
        app._on_type_changed()
        app.update()
        assert session.questions[0].type == "judge"
        assert [(o.key, o.text) for o in session.questions[0].options] == [("A", "对"), ("B", "错")]
        # Subject can be edited from the review summary card.
        app.subject_var.set("数学")
        app.update()
        assert session.bank.subject == "数学"

        # Batch operations: select all -> batch chapter -> restore, then batch type.
        app._on_select_all_questions()
        assert set(app.question_tree.selection()) == {"0", "1"}
        fake_dialog = mock.MagicMock()
        fake_dialog.result = "批量章节"
        with mock.patch("lazyquiz.gui.dialogs.InputDialog", return_value=fake_dialog):
            app._on_batch_chapter()
        assert [q.chapter for q in session.questions] == ["批量章节", "批量章节"]
        app._on_select_all_questions()
        fake_dialog.result = "第一章 示例章节"
        with mock.patch("lazyquiz.gui.dialogs.InputDialog", return_value=fake_dialog):
            app._on_batch_chapter()
        assert [q.chapter for q in session.questions] == ["第一章 示例章节", "第一章 示例章节"]
        app._select_question(1)
        app.update()
        fake_dialog.result = "多选"
        with (
            mock.patch("lazyquiz.gui.dialogs.InputDialog", return_value=fake_dialog),
            mock.patch("lazyquiz.gui.dialogs.ask_yes_no", return_value=True),
        ):
            app._on_batch_type()
        assert session.questions[1].type == "multiple"
        app._select_question(1)
        app.update()
        fake_dialog.result = "单选"
        with (
            mock.patch("lazyquiz.gui.dialogs.InputDialog", return_value=fake_dialog),
            mock.patch("lazyquiz.gui.dialogs.ask_yes_no", return_value=True),
        ):
            app._on_batch_type()
        assert session.questions[1].type == "single"
        app._select_question(0)
        app.update()

        # Save via the toolbar handler with the in-app file dialog mocked out.
        out = tmp_path / "saved.json"
        with (
            mock.patch("lazyquiz.gui.dialogs.ask_save_file", return_value=str(out)),
            mock.patch("lazyquiz.gui.dialogs.show_info") as show_info,
            mock.patch("lazyquiz.gui.dialogs.ask_yes_no", return_value=True),
        ):
            app._on_save()
        assert out.exists()
        assert show_info.called
        assert not session.dirty
        data = json.loads(out.read_text(encoding="utf-8"))
        assert validate_bank(data) == []
        assert data["bank"]["subject"] == "数学"
        assert data["questions"][0]["answer"] == ["A"]
        # Saved complete bank was automatically added to the local library.
        assert len(app.banks) == 1 and app.banks[0].question_count == 2
        # v1.0.0: after saving, the review returns to the selection screen.
        assert app.session is None
        assert app.empty_card.winfo_manager() != ""
        assert str(app.close_doc_button.cget("state")) == "disabled"

        # ---- Study flow: home -> quick practice -> history -----------------
        app.show_page("home")
        app.update()
        assert app.home_selected_bank_file == app.banks[0].path.name
        assert tuple(app.home_bank_tree["columns"]) == ("name", "subject", "objective", "reference")
        home_row = app.home_bank_tree.item(app.home_bank_tree.get_children()[0], "values")
        assert home_row[1] == "数学"
        assert home_row[-2:] == ("2 道", "0 张")
        # Edit subject via the home page picker and persist it to the bank JSON.
        with mock.patch("lazyquiz.gui.dialogs.ask_subject", return_value="英语"):
            app._on_edit_home_bank_subject()
        app.update()
        home_row = app.home_bank_tree.item(app.home_bank_tree.get_children()[0], "values")
        assert home_row[1] == "英语"
        assert json.loads(app.banks[0].path.read_text(encoding="utf-8"))["bank"]["subject"] == "英语"
        assert not hasattr(app, "home_objective_value")
        home_chapters = tuple(app.home_chapter_combo._combo.cget("values"))
        assert home_chapters == ("全部章节", "第一章 示例章节")
        app.home_chapter_var.set("第一章 示例章节")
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
        # Ending practice must not auto-select / jump the selection cursor to row 0.
        assert app._result_window.tree.selection() == ()
        assert "点击上方任意题目查看详情" in app._result_window.detail.get("1.0", "end-1c")
        app._result_window.destroy()

        # Wrong book stays empty after a perfect practice; history page lists it.
        app.show_page("wrong")
        app.update()
        assert app._wrong_items == []
        assert tuple(app.wrong_bank_combo._combo.cget("values")) == ("全部题库",)
        assert tuple(app.wrong_chapter_combo._combo.cget("values")) == ("全部章节",)
        app.show_page("history")
        app.update()
        assert len(app._attempts) == 1
        assert app.history_stat_labels["attempts"].cget("text") == "1"
        assert app.history_stat_labels["answered"].cget("text") == "2"
        assert app.history_stat_labels["accuracy"].cget("text") == "100%"
        assert app.history_stat_labels["wrong"].cget("text") == "0"
        assert app.history_stat_labels["needs_work"].cget("text") == "0"
        app.history_search_var.set("绝对不存在的关键词")
        app.update()
        assert "显示 0 / 1 条记录" in app.history_summary_label.cget("text")
        app.history_search_var.set("")
        app.update()
        assert "共 1 条记录" in app.history_summary_label.cget("text")
        # Wrong-book search filters by stem without altering stored items.
        app._wrong_all_items = [
            {
                "bank_name": "测试题库",
                "chapter": "第一章",
                "type": "single",
                "stem": "苹果题目",
                "options": [],
                "answer": ["A"],
            },
            {
                "bank_name": "测试题库",
                "chapter": "第一章",
                "type": "single",
                "stem": "香蕉题目",
                "options": [],
                "answer": ["B"],
            },
        ]
        app._update_wrong_filters()
        app.wrong_search_var.set("苹果")
        app._on_wrong_filter_changed()
        assert [item["stem"] for item in app._wrong_items] == ["苹果题目"]
        app.wrong_search_var.set("")
        app._wrong_all_items = []
        app._update_wrong_filters()
        app._apply_wrong_filters()
        app._populate_wrong_tree()
        app.show_page("history")
        app.update()
        app._on_show_chapter_stats()
        app.update()
        stats_window = app._chapter_stats_window
        assert stats_window is not None and stats_window.winfo_exists()
        assert len(stats_window.tree.get_children()) == 1
        stats_window.destroy()
        app.update()

        # ---- v0.7 subjective cards: page, A/B/C windows, deck, export ----
        from lazyquiz.schema import Bank, Question

        subj_bank = Bank(
            name="主观题库",
            questions=[
                Question(
                    1,
                    "subjective",
                    "马克思主义中国化时代化的内涵是什么？",
                    chapter="导论",
                    category="简答题",
                    reference_answer="第一，坚持马克思主义立场。\n第二，总结实践经验。",
                    answer_points=[
                        {"text": "坚持马克思主义立场", "keywords": ["马克思主义", "立场"]},
                        {"text": "总结实践经验", "keywords": ["实践经验", "两个结合|同中国具体实际相结合"]},
                    ],
                ),
                Question(2, "subjective", "无答案卡片示例", chapter="导论", category="简答题"),
            ],
        )
        subj_path = app.library.banks_dir / "subjective.json"
        subj_path.write_text(
            json.dumps(subj_bank.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        app.show_page("subjective")
        app.update()
        assert len(app._subjective_items) == 2
        assert app.subjective_stats_label.cget("text").startswith("共 2 张 · 待巩固 0 · 今日到期 0 · 新卡 2")
        tree_values = [
            app.subjective_tree.item(iid, "values")[0] for iid in app.subjective_tree.get_children()
        ]
        assert tree_values == ["新卡", "新卡"]
        subj_chapters = tuple(app.subjective_chapter_combo._combo.cget("values"))
        assert subj_chapters == ("全部章节", "导论")
        app.subjective_chapter_var.set("导论")
        app._on_subjective_filter_changed()
        app.update()
        assert len(app._subjective_items) == 2
        app.subjective_chapter_var.set("全部章节")
        app._on_subjective_filter_changed()
        app.update()
        # Selecting a card fills the spacious right-side reference panel.
        first_key = app.subjective_tree.get_children()[0]
        app.subjective_tree.selection_set(first_key)
        app._on_subjective_select()
        app.update()
        assert "马克思主义中国化时代化的内涵" in app.subjective_detail_title.cget("text")
        assert "坚持马克思主义立场" in app.subjective_detail_answer.get("1.0", "end-1c")
        assert str(app.subjective_detail_recall_btn.cget("state")) == "normal"
        assert str(app.subjective_detail_browse_btn.cget("state")) == "normal"

        # A browse: answer visible immediately, closing writes no progress.
        app._on_start_subjective_mode("browse")
        app.update()
        window = app._subjective_window
        assert window is not None and window.mode == "browse"
        assert window.revealed is True
        assert window.reveal_btn.winfo_manager() == ""
        assert window.answer_scroll.winfo_manager() == "grid"
        assert any(text.startswith("· 马克思主义") for text in _label_texts(window.answer_body))
        # Hiding hints re-renders browse mode too (reference answer stays).
        window._toggle_hints()
        app.update()
        assert window.revealed is True and window.hints_var.get() is False
        assert not any(text.startswith("· ") for text in _label_texts(window.answer_body))
        window._toggle_hints()
        app.update()
        assert any(text.startswith("· 马克思主义") for text in _label_texts(window.answer_body))
        window._next()
        app.update()
        assert window.index == 1 and "无答案卡片" in window.answer_body.winfo_children()[1].cget("text")
        window.destroy()
        app.update()
        assert app.subjective_deck.all_progress() == {}

        # B recall: keyboard input, reveal, literal keyword chips, ratings.
        app._on_start_subjective_mode("recall")
        app.update()
        window = app._subjective_window
        assert window is not None and window.mode == "recall"
        assert window.revealed is False
        assert window.answer_scroll.winfo_manager() == ""
        assert window.reveal_btn.winfo_manager() == "pack"
        window.input_var.set("keyboard")
        window._on_input_mode_changed()
        app.update()
        window.answer_input.insert("1.0", "我们要坚持同中国具体实际相结合，并坚持马克思主义。")
        # Mouse-only users can click the explicit reveal button.
        window.reveal_btn.invoke()
        app.update()
        assert window.revealed is True
        assert window.reveal_btn.winfo_manager() == ""
        assert window.answer_scroll.winfo_manager() == "grid"
        coverage = window._coverage
        assert coverage is not None
        assert coverage[0]["hits"] == [
            {"term": "马克思主义", "hit": True},
            {"term": "立场", "hit": False},
        ]
        assert coverage[1]["hits"][1] == {"term": "两个结合|同中国具体实际相结合", "hit": True}
        assert window.rating_frame.winfo_manager() == "pack"
        # Hints can be hidden independently from the chosen input method.
        window.hints_var.set(False)
        window._on_hints_changed()
        app.update()
        assert window.revealed is True and window.input_var.get() == "keyboard"
        window.hints_var.set(True)
        window._on_hints_changed()
        app.update()
        window._rate("unknown")
        app.update()
        first_key = window.questions[0]["qkey"]
        progress = app.subjective_deck.all_progress()
        assert progress[first_key]["last_rating"] == "unknown"
        assert bool(progress[first_key]["needs_work"]) is True
        assert window.index == 1 and window.revealed is False
        # Second card is a no-answer card: reveal shows the advisory, still rateable.
        window._reveal()
        app.update()
        body_texts = [
            child.cget("text")
            for child in window.answer_body.winfo_children()
            if isinstance(child, tk.Label)
        ]
        assert any("无答案卡片" in text for text in body_texts)
        window._rate("mastered")
        app.update()
        assert window._all_done()
        progress = app.subjective_deck.all_progress()
        second_key = window.questions[1]["qkey"]
        assert bool(progress[second_key]["needs_work"]) is False
        assert progress[second_key]["due_at"]
        window.destroy()
        app.update()

        # C deck contains only the "不会/模糊" card.
        app._refresh_subjective_deck()
        app.update()
        app._on_start_subjective_mode("review")
        app.update()
        window = app._subjective_window
        assert window is not None and window.mode == "review" and len(window.questions) == 1
        assert window.questions[0]["qkey"] == first_key
        window.destroy()
        app.update()

        # ---- Cloze blank auto-grading + numeric auto-grading ------------
        auto_bank = Bank(
            name="自动批改题库",
            questions=[
                Question(
                    1,
                    "cloze",
                    "马克思主义中国化时代化是____同中国具体实际相结合、同____相结合。",
                    chapter="第一章",
                    category="填空题",
                    reference_answer="马克思主义基本原理；中华优秀传统文化",
                    blanks=[
                        {"answers": ["马克思主义基本原理"], "case_sensitive": False},
                        {"answers": ["中华优秀传统文化"], "case_sensitive": False},
                    ],
                ),
                Question(
                    2,
                    "numeric",
                    "小车的速度是多少？",
                    chapter="第一章",
                    category="数值题",
                    reference_answer="12.5 m/s",
                    numeric_answer="12.5",
                    numeric_tolerance=0.1,
                    numeric_unit="m/s",
                ),
            ],
        )
        auto_path = app.library.banks_dir / "auto_bank.json"
        auto_path.write_text(
            json.dumps(auto_bank.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        app.show_page("subjective")
        app.update()
        app.subjective_bank_var.set("自动批改题库")
        app._on_subjective_filter_changed()
        app.update()
        assert len(app._subjective_items) == 2
        app._on_start_subjective_mode("recall")
        app.update()
        window = app._subjective_window
        assert window is not None and len(window._cloze_entries) == 2
        window._cloze_entries[0].insert(0, "马克思主义基本原理")
        window._cloze_entries[1].insert(0, "错误答案")
        window.reveal_btn.invoke()
        app.update()
        assert [item["correct"] for item in window._cloze_result] == [True, False]
        assert any("逐空批改：1 / 2 空正确" in text for text in _label_texts(window.answer_body))
        assert window.rating_frame.winfo_manager() == "pack"
        window._rate("unknown")
        app.update()
        assert window.index == 1 and window._numeric_entry is not None
        window._numeric_entry.insert(0, "12.55 m/s")
        window.reveal_btn.invoke()
        app.update()
        assert window._numeric_result is not None and window._numeric_result["correct"] is True
        assert any("数值批改：✓ 正确" in text for text in _label_texts(window.answer_body))
        window._rate("mastered")
        app.update()
        assert window._all_done()
        window.destroy()
        app.update()
        app.subjective_bank_var.set("全部题库")
        app._on_subjective_filter_changed()
        app.update()

        # Settings fields round-trip intervals and cram mode.
        app.show_page("settings")
        app.update()
        app.subjective_intervals_var.set("2, 5, 9")
        app.subjective_cram_var.set(True)
        collected = app._collect_settings_from_ui()
        assert collected.subjective_intervals == [2, 5, 9]
        assert collected.subjective_cram is True
        assert collected.font_scale == 1.0
        app.font_scale_var.set("1.1")
        assert app._collect_settings_from_ui().font_scale == 1.1
        app.font_scale_var.set("1.0")

        # v1.0.4: online API key is stored in system credentials, not settings.json.
        assert any("凭据管理器" in text for text in _label_texts(app.pages["settings"]))
        app.online_key_var.set("sk-gui-smoke")
        app.ai_backend_var.set("online")
        with mock.patch("lazyquiz.gui.dialogs.show_info") as saved_settings_info:
            app._on_save_settings()
        assert saved_settings_info.called
        assert credential_backend.values.get("LazyQuiz:online_api_key") == "sk-gui-smoke"
        saved_settings = json.loads((app.data_dir / "settings.json").read_text(encoding="utf-8"))
        assert saved_settings["online_api_key"] == ""
        app._clear_online_key()
        assert app.online_key_var.get() == ""
        app.ai_backend_var.set("local")
        with mock.patch("lazyquiz.gui.dialogs.show_info") as saved_settings_info:
            app._on_save_settings()
        assert saved_settings_info.called
        assert credential_backend.values == {}

        # v1.0.0 appearance: global font family + language switching.
        assert app.font_family_var.get() == "system"
        assert app.language_var.get() == "zh-Hans"
        assert app.apply_font_family("pixel") is True
        app.update()
        assert app.settings.font_family == "pixel"
        assert app.font_family_var.get() == "pixel"
        assert app.apply_font_family("system") is True
        app.update()
        assert app.settings.font_family == "system"
        sidebar_width_zh = app.sidebar.winfo_width()
        assert sidebar_width_zh > 0
        assert app.apply_language("en") is True
        app.update()
        assert app.settings.language == "en"
        assert app.current_page == "settings"
        assert app.page_title_label.cget("text") == "Settings"
        assert app.nav_buttons["settings"].cget("text") == "Settings"
        # The sidebar keeps the Simplified-Chinese width in every language.
        assert app.sidebar.winfo_width() == sidebar_width_zh
        assert app.apply_language("zh-Hans") is True
        app.update()
        assert app.page_title_label.cget("text") == "设置"
        assert app.sidebar.winfo_width() == sidebar_width_zh

        # In-app file dialogs never focus a button (no Save button auto-focus).
        from lazyquiz.gui import dialogs
        from lazyquiz.gui.theme import RoundedButton

        seen: dict[str, bool] = {}

        def _inspect_file_dialog():
            dlg = next(
                (child for child in app.winfo_children() if isinstance(child, dialogs.FileDialog)),
                None,
            )
            if dlg is None:
                app.after(40, _inspect_file_dialog)
                return
            app.update()
            focused = dlg.focus_get()
            seen["no_button_focus"] = not isinstance(focused, RoundedButton)
            seen["opened"] = True
            dlg._on_close()

        app.after(120, _inspect_file_dialog)
        chosen = dialogs.ask_save_file(
            app,
            "保存题库 JSON",
            initialdir=str(tmp_path),
            initialfile="x.json",
            defaultextension=".json",
            filetypes=[("JSON 文件", "*.json")],
        )
        assert chosen is None
        assert seen.get("opened") is True and seen.get("no_button_focus") is True

        # Simulated monitor DPI change rebuilds the layout in place.
        from lazyquiz.gui import theme as gui_theme

        if app._dpi_job:
            app.after_cancel(app._dpi_job)
            app._dpi_job = None
        real_dpi = gui_theme.dpi_for_window(app) or 96
        other_dpi = real_dpi + 48
        app._apply_monitor_dpi(other_dpi)
        app.update()
        assert abs(app.scale - other_dpi / 96.0) < 0.02
        assert abs(gui_theme.ui_scale(app) - other_dpi / 96.0) < 0.02
        assert app.current_page == "settings"
        app._apply_monitor_dpi(real_dpi)
        app.update()
        assert abs(app.scale - max(1.0, real_dpi / 96.0)) < 0.02
        assert app.page_title_label.cget("text") == "设置"

        # Export current list via the real handler (save dialog mocked).
        app.show_page("subjective")
        app.update()
        app._set_subjective_scope("all")
        app.update()
        html_out = tmp_path / "cards.html"
        with (
            mock.patch("lazyquiz.gui.dialogs.ask_save_file", return_value=str(html_out)),
            mock.patch("lazyquiz.gui.dialogs.show_info") as export_info,
        ):
            app._on_export_subjective("html")
        assert html_out.exists() and export_info.called
        html_text = html_out.read_text(encoding="utf-8")
        assert "马克思主义中国化时代化的内涵是什么？" in html_text
        assert "无答案卡片示例" in html_text

        # Later filling a saved no-answer card: open the library bank in the
        # review workbench, edit the reference answer, save back to the bank.
        app.subjective_bank_var.set("主观题库")
        app._on_subjective_filter_changed()
        app.update()
        # The earlier type-switch left the original review draft dirty.
        with mock.patch("lazyquiz.gui.dialogs.ask_yes_no", return_value=True):
            app._on_edit_subjective_bank()
        app.update()
        assert app.current_page == "review"
        assert app.session is not None and len(app.session.questions) == 2
        assert app.session.questions[0].type == "subjective"
        assert "坚持马克思主义立场" in app.reference_text.get("1.0", "end-1c")
        app._select_question(1)
        app.update()
        assert "无答案卡片" in app.reference_hint_label.cget("text")
        app.reference_text.insert("1.0", "补充后的参考答案。")
        app.update()
        assert app.session.questions[1].reference_answer == "补充后的参考答案。"
        with (
            mock.patch("lazyquiz.gui.dialogs.ask_save_file", return_value=str(subj_path)),
            mock.patch("lazyquiz.gui.dialogs.show_info") as save_info,
            mock.patch("lazyquiz.gui.dialogs.ask_yes_no", return_value=True),
        ):
            app._on_save()
        assert save_info.called
        saved_bank = json.loads(subj_path.read_text(encoding="utf-8"))
        assert saved_bank["questions"][1]["reference_answer"] == "补充后的参考答案。"
        assert "options" not in saved_bank["questions"][1]

        # Calculus question generator page (deterministic local templates).
        app.show_page("generator")
        app.update()
        assert len(app._generated_questions) == 5
        assert len(app.generator_tree.get_children()) == 5
        app.generator_topic_var.set("极限")
        app.generator_count_var.set("3")
        app._on_generate_questions()
        app.update()
        assert len(app._generated_questions) == 3
        assert all("极限" in q["chapter"] for q in app._generated_questions)
        assert all(q["type"] == "single" and len(q["options"]) == 4 for q in app._generated_questions)
        assert str(app.generator_start_btn.cget("state")) == "normal"
        with mock.patch.object(app, "_start_study") as start_study:
            app._on_start_generated_practice()
        assert start_study.called
        started_questions = start_study.call_args.args[0]
        assert len(started_questions) == 3
        assert all(q["type"] == "single" for q in started_questions)
        fake_dialog.result = "高数出题练习"
        with (
            mock.patch("lazyquiz.gui.dialogs.InputDialog", return_value=fake_dialog),
            mock.patch("lazyquiz.gui.dialogs.show_info") as save_generated_info,
        ):
            app._on_save_generated_bank()
        assert save_generated_info.called
        assert any(bank.name == "高数出题练习" for bank in app.banks)

        # Backup export and restore through the settings page handlers.
        app.show_page("settings")
        app.update()
        backup_path = tmp_path / "full-backup.zip"
        with (
            mock.patch("lazyquiz.gui.dialogs.ask_save_file", return_value=str(backup_path)),
            mock.patch("lazyquiz.gui.dialogs.show_info") as backup_info,
        ):
            app._on_export_backup()
        assert backup_path.exists() and backup_info.called
        bank_count = len(app.banks)
        extra = app.library.banks_dir / "auto_bank.json"
        if extra.exists():
            extra.unlink()
        app._reload_library()
        assert len(app.banks) < bank_count
        with (
            mock.patch("lazyquiz.gui.dialogs.ask_open_file", return_value=str(backup_path)),
            mock.patch("lazyquiz.gui.dialogs.ask_yes_no", return_value=True),
            mock.patch("lazyquiz.gui.dialogs.show_info") as restore_info,
        ):
            app._on_restore_backup()
        assert restore_info.called
        assert len(app.banks) == bank_count
        assert app.current_page == "settings"
        assert app.settings.language in ("zh-Hans", "zh-Hant", "en")
        diagnostics_path = tmp_path / "diagnostics.json"
        with (
            mock.patch("lazyquiz.gui.dialogs.ask_save_file", return_value=str(diagnostics_path)),
            mock.patch("lazyquiz.gui.dialogs.show_info") as diagnostics_info,
        ):
            app._on_export_diagnostics()
        assert diagnostics_path.exists() and diagnostics_info.called
        assert json.loads(diagnostics_path.read_text(encoding="utf-8"))["version"] == 1
        # Reset learning data clears history/deck progress but keeps banks.
        assert app.history.attempt_count() >= 1
        assert app.subjective_deck.all_progress() != {}
        data_dir = tmp_path / "data"
        backups_before = set((data_dir / "backups").glob("*.zip"))
        settings_before = (data_dir / "settings.json").read_bytes()
        bank_files_before = {
            path.name: path.read_bytes() for path in (data_dir / "banks").glob("*.json")
        }
        with (
            mock.patch("lazyquiz.gui.dialogs.ask_yes_no", return_value=True),
            mock.patch("lazyquiz.gui.dialogs.show_info") as clear_info,
        ):
            app._on_clear_learning_data()
        assert clear_info.called
        assert app.history.attempt_count() == 0
        assert app.subjective_deck.all_progress() == {}
        assert len(app.banks) == bank_count
        new_backups = set((data_dir / "backups").glob("*.zip")) - backups_before
        assert len(new_backups) == 1
        clear_backup = new_backups.pop()
        assert str(clear_backup) in clear_info.call_args.args[1]
        assert "（无）" not in clear_info.call_args.args[1]
        assert inspect_backup(clear_backup).has_history is True
        with zipfile.ZipFile(clear_backup) as archive:
            assert "history.db" in archive.namelist()
        assert (data_dir / "settings.json").read_bytes() == settings_before
        assert {
            path.name: path.read_bytes() for path in (data_dir / "banks").glob("*.json")
        } == bank_files_before
    finally:
        try:
            app.history.close()
        except Exception:
            pass
        try:
            app.subjective_deck.close()
        except Exception:
            pass
        try:
            app.destroy()
        except Exception:
            pass
