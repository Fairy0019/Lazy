"""Bank management page mixin: import, preview, subject edit and delete."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import ttk

from ..i18n import subject_display, tr
from ..library import BankImportError, LoadedBank
from ..storage import open_folder
from . import dialogs
from . import theme as T
from .study_window import (
    BankPreviewWindow,
)
from .theme import (
    make_button,
    px,
)


class BanksPageMixin:
    """Page mixin for LazyApp."""

    def _build_banks_page(self) -> tk.Frame:
        page = tk.Frame(self.page_container, bg=T.BG)
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(2, weight=1)

        toolbar = tk.Frame(page, bg=T.BG)
        toolbar.grid(row=0, column=0, sticky="ew", padx=px(self, 18), pady=(px(self, 14), px(self, 6)))
        make_button(toolbar, tr('导入 JSON 题库…'), self._on_import_json, kind="primary", size=9).pack(side="left")
        make_button(toolbar, tr('导入文档（去审校）'), self._on_go_review_import, kind="secondary", size=9).pack(
            side="left", padx=(px(self, 8), 0)
        )
        self.view_bank_btn = make_button(
            toolbar, tr('查看题目'), self._on_view_bank_questions, kind="secondary", size=9, state="disabled"
        )
        self.view_bank_btn.pack(side="left", padx=(px(self, 8), 0))
        self.subject_bank_btn = make_button(
            toolbar, tr("修改科目"), self._on_edit_bank_subject, kind="secondary", size=9, state="disabled"
        )
        self.subject_bank_btn.pack(side="left", padx=(px(self, 8), 0))
        self.delete_bank_btn = make_button(
            toolbar, tr('删除题库'), self._on_delete_bank, kind="ghost", size=9, state="disabled"
        )
        self.delete_bank_btn.pack(side="left", padx=(px(self, 4), 0))
        make_button(toolbar, tr('打开题库文件夹'), self._on_open_banks_folder, kind="ghost", size=9).pack(
            side="right"
        )

        info = tk.Frame(page, bg=T.BG)
        info.grid(row=1, column=0, sticky="ew", padx=px(self, 18), pady=(0, px(self, 6)))
        self.banks_summary_label = tk.Label(info, text="", bg=T.BG, fg=T.MUTED, font=self._font(9))
        self.banks_summary_label.pack(side="left")
        self.banks_invalid_btn = make_button(
            info, tr('查看格式错误'), self._on_show_bank_errors, kind="ghost", size=8, state="disabled"
        )
        self.banks_invalid_btn.pack(side="right")

        card = self._card(page)
        card.grid(row=2, column=0, sticky="nsew", padx=px(self, 18), pady=(0, px(self, 14)))
        card.grid_rowconfigure(0, weight=1)
        card.grid_columnconfigure(0, weight=1)
        tree_frame = tk.Frame(card, bg=T.SURFACE)
        tree_frame.grid(row=0, column=0, sticky="nsew", padx=px(self, 10), pady=px(self, 10))
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)
        columns = ("name", "subject", "count", "file", "source")
        self.bank_tree = ttk.Treeview(tree_frame, columns=columns, show="headings", selectmode="browse")
        for column, heading, width, anchor in (
            ("name", tr('题库名称'), 260, "w"),
            ("subject", tr('科目'), 130, "w"),
            ("count", tr('题目数'), 180, "center"),
            ("file", tr('文件名'), 180, "w"),
            ("source", tr('来源文档'), 180, "w"),
        ):
            self.bank_tree.heading(column, text=heading, anchor=anchor)
            self.bank_tree.column(column, width=px(self, width), anchor=anchor, stretch=(column == "name"))
        bank_scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.bank_tree.yview)
        self.bank_tree.configure(yscrollcommand=bank_scroll.set)
        self.bank_tree.grid(row=0, column=0, sticky="nsew")
        bank_scroll.grid(row=0, column=1, sticky="ns")
        self.bank_tree.bind("<<TreeviewSelect>>", lambda _e: self._update_bank_buttons())
        self.bank_tree.bind("<Double-1>", lambda _e: self._on_view_bank_questions())
        return page

    def _refresh_banks_page(self) -> None:
        self._reload_library()
        selected = self.bank_tree.selection()
        keep = selected[0] if selected else None
        tree = self.bank_tree
        tree.delete(*tree.get_children())
        for bank in self.banks:
            count_text = (
                tr('{0}（客观 {1} / 对照 {2}）', bank.question_count, bank.objective_count, bank.reference_count)
                if bank.reference_count
                else str(bank.question_count)
            )
            tree.insert(
                "",
                "end",
                iid=bank.path.name,
                values=(
                    bank.name,
                    subject_display(bank.subject),
                    count_text,
                    bank.path.name,
                    bank.source_file or "—",
                ),
            )
        total_questions = sum(bank.question_count for bank in self.banks)
        total_reference = sum(bank.reference_count for bank in self.banks)
        summary = tr('共 {0} 个题库、{1} 道题', len(self.banks), total_questions)
        if total_reference:
            summary += tr('（其中对照卡片 {0} 张）', total_reference)
        summary += tr("。")
        if self.invalid_banks:
            summary += tr('  ⚠ {0} 个文件格式错误。', len(self.invalid_banks))
        self.banks_summary_label.configure(text=summary)
        self.banks_invalid_btn.configure(state="normal" if self.invalid_banks else "disabled")
        if keep and keep in tree.get_children():
            tree.selection_set(keep)
            tree.focus(keep)
        self._update_bank_buttons()

    def _update_bank_buttons(self) -> None:
        has_selection = bool(self.bank_tree.selection())
        state = "normal" if has_selection else "disabled"
        self.view_bank_btn.configure(state=state)
        self.delete_bank_btn.configure(state=state)
        self.subject_bank_btn.configure(state=state)

    def _on_edit_bank_subject(self) -> None:
        bank = self._selected_library_bank()
        if bank is None:
            dialogs.show_info(tr('提示'), tr('请先选择一个题库。'), parent=self)
            return
        subject = dialogs.ask_subject(self, tr("修改科目"), bank.subject)
        if subject is None:
            return
        try:
            self.library.update_subject(bank.path, subject)
        except Exception as exc:
            dialogs.show_error(tr('修改科目失败'), str(exc), parent=self)
            return
        keep = bank.path.name
        self._refresh_banks_page()
        if keep in self.bank_tree.get_children():
            self.bank_tree.selection_set(keep)
            self.bank_tree.focus(keep)
        self._update_bank_buttons()
        self._set_status(
            tr("已更新科目：{name} → {subject}", name=bank.name, subject=subject_display(subject))
        )

    def _selected_library_bank(self) -> LoadedBank | None:
        selection = self.bank_tree.selection()
        if not selection:
            return None
        return self._bank_by_file(selection[0])

    def _on_import_json(self) -> None:
        path = dialogs.ask_open_file(
            self,
            tr("选择题库 JSON 文件"),
            initialdir=str(self.library.banks_dir),
            filetypes=[(tr("JSON 文件"), "*.json"), (tr("所有文件"), "*.*")],
        )
        if not path:
            return
        try:
            target = self.library.import_json(Path(path))
        except BankImportError as exc:
            lines = [f"· {issue.message}" for issue in exc.issues[:6]]
            detail = str(exc)
            if lines and len(detail) < 40:
                detail += "\n" + "\n".join(lines)
            dialogs.show_error(tr('导入失败'), detail, parent=self)
            return
        except Exception as exc:
            dialogs.show_error(tr('导入失败'), tr('无法导入题库：{0}', exc), parent=self)
            return
        self.home_selected_bank_file = target.name
        self._refresh_banks_page()
        if target.name in self.bank_tree.get_children():
            self.bank_tree.selection_set(target.name)
            self.bank_tree.focus(target.name)
        self._update_bank_buttons()
        dialogs.show_info(tr('导入成功'), tr('题库已加入本地题库列表：\n{0}', target), parent=self)

    def _on_delete_bank(self) -> None:
        bank = self._selected_library_bank()
        if bank is None:
            return
        if not dialogs.ask_yes_no(
            tr('删除题库'),
            tr('确定从本地题库列表删除“{0}”吗？\n\n会删除文件：\n{1}\n历史记录与错题本不受影响。', bank.name, bank.path),
            parent=self
        ):
            return
        try:
            self.library.remove(bank.path)
        except Exception as exc:
            dialogs.show_error(tr('删除失败'), str(exc), parent=self)
            return
        self._refresh_banks_page()

    def _on_view_bank_questions(self) -> None:
        bank = self._selected_library_bank()
        if bank is None:
            dialogs.show_info(tr('提示'), tr('请先选择一个题库。'), parent=self)
            return
        BankPreviewWindow(self, bank)

    def _on_open_banks_folder(self) -> None:
        try:
            open_folder(self.library.banks_dir)
        except Exception as exc:
            dialogs.show_error(tr('无法打开文件夹'), str(exc), parent=self)

    def _on_show_bank_errors(self) -> None:
        if not self.invalid_banks:
            return
        parts: list[str] = []
        for path, issues in self.invalid_banks[:8]:
            first = issues[0].message if issues else tr('格式错误')
            parts.append(tr("· {0}：{1}", path.name, first))
        if len(self.invalid_banks) > 8:
            parts.append(tr('…… 另有 {0} 个文件', len(self.invalid_banks) - 8))
        dialogs.show_warning(tr('题库文件格式错误'), "\n".join(parts), parent=self)

    def _on_go_review_import(self) -> None:
        self.show_page("review")
        if not self._scanning:
            self._open_dialog()
