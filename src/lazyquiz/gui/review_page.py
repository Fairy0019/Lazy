"""Review workbench mixin for :class:`lazyquiz.gui.app.LazyApp`.

Owns the embedded import / review page: document loading, issue list, question
list, structured editor (objective + reference cards), saving and closing.
Kept separate from the main window shell to keep ``app.py`` small.
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from ..i18n import subject_choices, subject_display, subject_from_display, tr
from ..logging_setup import get_logger
from ..pipeline import ExtractionResult, extract_file
from ..review import ReviewSession
from ..schema import (
    TYPE_LABELS,
)
from ..storage import example_path
from . import dialogs
from . import theme as T
from .review_constants import (
    RADIO_TYPE_LABELS,
    TYPE_KEYS,
    _type_filter_labels,
    _type_filter_value,
)
from .review_save import ReviewSaveMixin
from .theme import RoundedCombobox, RoundedEntry

logger = get_logger(__name__)


def _short(text: str, limit: int = 46) -> str:
    flat = " ".join(str(text).split())
    if len(flat) <= limit:
        return flat
    return flat[: limit - 1] + "…"


def _example_path() -> Path | None:
    return example_path()


class ReviewPageMixin(ReviewSaveMixin):
    """Import / review workbench methods for the main window."""

    def _build_progress_strip(self, parent=None) -> None:
        self.progress_frame = tk.Frame(parent or self, bg=T.PRIMARY_SOFT)
        inner = tk.Frame(self.progress_frame, bg=T.PRIMARY_SOFT)
        inner.pack(fill="x", padx=self._px(20), pady=self._px(8))
        self.progress_label = tk.Label(
            inner,
            text="",
            bg=T.PRIMARY_SOFT,
            fg=T.PRIMARY_DARK,
            font=self._font(10),
            anchor="w",
        )
        self.progress_label.pack(side="left")
        self.cancel_scan_button = self._button(
            inner, tr('取消'), self._cancel_scan, kind="secondary", size=9
        )
        self.cancel_scan_button.pack(side="right")
        self.progress_bar = ttk.Progressbar(
            inner, mode="indeterminate", style="Accent.Horizontal.TProgressbar", length=self._px(180)
        )
        self.progress_bar.pack(side="right", padx=(0, self._px(10)))

    def _build_statusbar(self, parent=None) -> None:
        bar = tk.Frame(parent or self, bg=T.SURFACE)
        bar.grid(row=3, column=0, sticky="ew")
        tk.Frame(bar, bg=T.BORDER, height=1).pack(fill="x", side="top")
        inner = tk.Frame(bar, bg=T.SURFACE)
        inner.pack(fill="x", padx=self._px(20), pady=self._px(6))
        self.status_label = tk.Label(
            inner, text=tr('就绪'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9), anchor="w"
        )
        self.status_label.pack(side="left")
        self.status_right = tk.Label(
            inner,
            text=tr('修改实时生效 · 导出前请处理全部提示'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(9),
            anchor="e",
        )
        self.status_right.pack(side="right")

    def _build_main(self, parent=None) -> None:
        main = tk.Frame(parent or self, bg=T.BG)
        main.grid(row=0, column=0, sticky="nsew")
        main.grid_rowconfigure(0, weight=1)
        main.grid_columnconfigure(0, minsize=self._px(350))
        main.grid_columnconfigure(1, weight=1, minsize=self._px(520))
        main.grid_rowconfigure(0, weight=1)

        left = tk.Frame(main, bg=T.BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(self._px(16), self._px(8)), pady=self._px(12))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(0, weight=0)
        left.grid_rowconfigure(1, weight=1, minsize=self._px(170))
        left.grid_rowconfigure(2, weight=2, minsize=self._px(240))

        self._build_summary_card(left)
        self._build_issues_card(left)
        self._build_questions_card(left)

        right = tk.Frame(main, bg=T.BG)
        right.grid(row=0, column=1, sticky="nsew", padx=(self._px(8), self._px(16)), pady=self._px(12))
        right.grid_rowconfigure(0, weight=1)
        right.grid_columnconfigure(0, weight=1)

        self._build_empty_state(right)
        self._build_editor(right)

    def _build_summary_card(self, parent) -> None:
        card = self._card(parent)
        card.grid(row=0, column=0, sticky="ew", pady=(0, self._px(10)))
        inner = tk.Frame(card, bg=T.SURFACE)
        inner.pack(fill="x", padx=self._px(14), pady=self._px(12))

        top = tk.Frame(inner, bg=T.SURFACE)
        top.pack(fill="x")
        tk.Label(top, text=tr('当前文档'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9)).pack(anchor="w")
        self.file_label = tk.Label(
            top, text=tr('尚未打开文档'), bg=T.SURFACE, fg=T.TEXT, font=self._font(11, "bold"), anchor="w"
        )
        self.file_label.pack(anchor="w", pady=(self._px(1), 0))
        self.doc_badge = tk.Label(
            top, text="", bg=T.SUCCESS_SOFT, fg=T.SUCCESS, font=self._font(8, "bold"), padx=self._px(7), pady=self._px(2)
        )

        name_row = tk.Frame(inner, bg=T.SURFACE)
        name_row.pack(fill="x", pady=(self._px(10), self._px(4)))
        tk.Label(
            name_row, text=tr('题库名称'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9), width=10, anchor="w"
        ).pack(side="left")
        self.name_var = tk.StringVar(value="")
        self.name_var.trace_add("write", self._on_name_changed)
        self.name_entry = RoundedEntry(name_row, textvariable=self.name_var, font=self._font(10))
        self.name_entry.pack(side="left", fill="x", expand=True)

        subject_row = tk.Frame(inner, bg=T.SURFACE)
        subject_row.pack(fill="x", pady=(0, self._px(4)))
        tk.Label(
            subject_row, text=tr("科目"), bg=T.SURFACE, fg=T.MUTED, font=self._font(9), width=7, anchor="w"
        ).pack(side="left")
        self.subject_var = tk.StringVar(value=subject_display(""))
        self.subject_var.trace_add("write", self._on_subject_changed)
        self.subject_combo = RoundedCombobox(
            subject_row,
            textvariable=self.subject_var,
            values=subject_choices(""),
            state="normal",
            width=16,
            font=self._font(10),
            takefocus=0,
        )
        self.subject_combo.pack(side="left", fill="x", expand=True)

        stats_row = tk.Frame(inner, bg=T.SURFACE)
        stats_row.pack(fill="x", pady=(self._px(8), 0))
        self.stat_labels: dict[str, tk.Label] = {}
        for col, (key, caption) in enumerate(
            (
                ("total", tr('总题数')),
                ("single", tr('单选')),
                ("multiple", tr('多选')),
                ("judge", tr('判断')),
                ("reference", tr('对照卡')),
                ("flagged", tr('待处理')),
            )
        ):
            cell = tk.Frame(stats_row, bg=T.SURFACE)
            cell.grid(row=0, column=col, sticky="w", padx=(0, self._px(10)))
            value = tk.Label(cell, text="–", bg=T.SURFACE, fg=T.TEXT, font=self._font(15, "bold"))
            value.pack(anchor="w")
            tk.Label(cell, text=caption, bg=T.SURFACE, fg=T.MUTED, font=self._font(8)).pack(anchor="w")
            self.stat_labels[key] = value
        self.stat_labels["flagged"].configure(fg=T.WARNING)

    def _build_issues_card(self, parent) -> None:
        card = self._card(parent)
        card.grid(row=1, column=0, sticky="nsew", pady=(0, self._px(10)))
        card.grid_rowconfigure(2, weight=1)
        card.grid_columnconfigure(0, weight=1)

        head = tk.Frame(card, bg=T.SURFACE)
        head.grid(row=0, column=0, sticky="ew", padx=self._px(14), pady=(self._px(10), self._px(2)))
        tk.Label(head, text=tr('待处理提示'), bg=T.SURFACE, fg=T.TEXT, font=self._font(11, "bold")).pack(side="left")
        self.issue_count_label = tk.Label(head, text="", bg=T.SURFACE, fg=T.MUTED, font=self._font(9))
        self.issue_count_label.pack(side="left", padx=(self._px(8), 0))
        tk.Label(
            card,
            text=tr('点击一条提示，直接跳到对应题目去修改。'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(8),
            anchor="w",
        ).grid(row=1, column=0, sticky="ew", padx=self._px(14), pady=(0, self._px(6)))

        tree_frame = tk.Frame(card, bg=T.SURFACE)
        tree_frame.grid(row=2, column=0, sticky="nsew", padx=self._px(10), pady=(0, self._px(10)))
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)
        self.issue_tree = ttk.Treeview(
            tree_frame, columns=("where", "message"), show="headings", selectmode="browse", height=5
        )
        self.issue_tree.heading("where", text=tr('位置'), anchor="center")
        self.issue_tree.heading("message", text=tr('说明'), anchor="w")
        self.issue_tree.column("where", width=self._px(84), minwidth=self._px(72), anchor="center", stretch=False)
        self.issue_tree.column("message", width=self._px(250), minwidth=self._px(140), anchor="w")
        self.issue_tree.tag_configure("doc", foreground=T.MUTED)
        self.issue_tree.tag_configure("question", foreground=T.WARNING)
        issue_scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.issue_tree.yview)
        self.issue_tree.configure(yscrollcommand=issue_scroll.set)
        self.issue_tree.grid(row=0, column=0, sticky="nsew")
        issue_scroll.grid(row=0, column=1, sticky="ns")
        self.issue_tree.bind("<<TreeviewSelect>>", self._on_issue_select)

        self.issue_empty_label = tk.Label(
            tree_frame,
            text=tr('✓  没有待处理提示，可以直接保存'),
            bg=T.SURFACE,
            fg=T.SUCCESS,
            font=self._font(10),
        )

    def _build_questions_card(self, parent) -> None:
        card = self._card(parent)
        card.grid(row=2, column=0, sticky="nsew")
        card.grid_rowconfigure(3, weight=1)
        card.grid_columnconfigure(0, weight=1)

        head = tk.Frame(card, bg=T.SURFACE)
        head.grid(row=0, column=0, sticky="ew", padx=self._px(14), pady=(self._px(10), self._px(4)))
        tk.Label(head, text=tr('题目列表'), bg=T.SURFACE, fg=T.TEXT, font=self._font(11, "bold")).pack(side="left")
        self.qlist_count_label = tk.Label(head, text="", bg=T.SURFACE, fg=T.MUTED, font=self._font(9))
        self.qlist_count_label.pack(side="left", padx=(self._px(8), 0))

        filters = tk.Frame(card, bg=T.SURFACE)
        filters.grid(row=1, column=0, sticky="ew", padx=self._px(14), pady=(0, self._px(6)))
        filters.grid_columnconfigure(1, weight=1)
        tk.Label(filters, text=tr('搜索'), bg=T.SURFACE, fg=T.MUTED, font=self._font(8)).grid(
            row=0, column=0, sticky="w", padx=(0, self._px(4))
        )
        self.search_var = tk.StringVar(value="")
        self.search_var.trace_add("write", self._on_filter_changed)
        self.search_entry = RoundedEntry(filters, textvariable=self.search_var, font=self._font(9))
        self.search_entry.grid(row=0, column=1, sticky="ew")
        self.type_filter_var = tk.StringVar(value=tr('全部题型'))
        self.type_filter_var.trace_add("write", self._on_filter_changed)
        self.type_combo = RoundedCombobox(
            filters,
            textvariable=self.type_filter_var,
            values=_type_filter_labels(),
            state="readonly",
            width=11,
            font=self._font(9),
        )
        self.type_combo.grid(row=0, column=2, sticky="w", padx=(self._px(6), 0))
        self.only_flagged_var = tk.BooleanVar(value=False)
        self.only_flagged_check = tk.Checkbutton(
            filters,
            text=tr('只看待处理'),
            variable=self.only_flagged_var,
            command=self._on_filter_toggle,
            bg=T.SURFACE,
            activebackground=T.SURFACE,
            fg=T.TEXT,
            selectcolor=T.SURFACE,
            highlightthickness=0,
            bd=0,
            font=self._font(9),
            cursor="hand2",
        )
        self.only_flagged_check.grid(row=1, column=0, columnspan=3, sticky="w", pady=(self._px(4), 0))

        batch_row = tk.Frame(card, bg=T.SURFACE)
        batch_row.grid(row=2, column=0, sticky="ew", padx=self._px(14), pady=(0, self._px(6)))
        self._button(
            batch_row, tr('全选当前列表'), self._on_select_all_questions, kind="ghost", size=8
        ).pack(side="left")
        self._button(
            batch_row, tr('批量改章节…'), self._on_batch_chapter, kind="secondary", size=8
        ).pack(side="left", padx=(self._px(6), 0))
        self._button(
            batch_row, tr('批量改题型…'), self._on_batch_type, kind="secondary", size=8
        ).pack(side="left", padx=(self._px(6), 0))
        self._button(
            batch_row, tr('批量确认建议提示'), self._on_acknowledge_all, kind="ghost", size=8
        ).pack(side="left", padx=(self._px(6), 0))
        tk.Label(
            batch_row,
            text=tr('Ctrl / Shift 可多选题目'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(8),
        ).pack(side="left", padx=(self._px(8), 0))

        tree_frame = tk.Frame(card, bg=T.SURFACE)
        tree_frame.grid(row=3, column=0, sticky="nsew", padx=self._px(10), pady=(0, self._px(10)))
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)
        self.question_tree = ttk.Treeview(
            tree_frame, columns=("no", "type", "stem"), show="headings", selectmode="extended"
        )
        self.question_tree.heading("no", text=tr('序号'), anchor="center")
        self.question_tree.heading("type", text=tr('题型'), anchor="center")
        self.question_tree.heading("stem", text=tr('题干'), anchor="w")
        self.question_tree.column("no", width=self._px(66), minwidth=self._px(56), anchor="center", stretch=False)
        self.question_tree.column("type", width=self._px(78), minwidth=self._px(64), anchor="center", stretch=False)
        self.question_tree.column("stem", width=self._px(220), minwidth=self._px(120), anchor="w")
        self.question_tree.tag_configure("flagged", foreground=T.WARNING)
        self.question_tree.tag_configure("normal", foreground=T.TEXT)
        q_scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.question_tree.yview)
        self.question_tree.configure(yscrollcommand=q_scroll.set)
        self.question_tree.grid(row=0, column=0, sticky="nsew")
        q_scroll.grid(row=0, column=1, sticky="ns")
        self.question_tree.bind("<<TreeviewSelect>>", self._on_question_select)

    def _build_empty_state(self, parent) -> None:
        self.empty_card = self._card(parent)
        self.empty_card.grid(row=0, column=0, sticky="nsew")
        self.empty_card.grid_rowconfigure(0, weight=1)
        self.empty_card.grid_columnconfigure(0, weight=1)
        center = tk.Frame(self.empty_card, bg=T.SURFACE)
        center.place(relx=0.5, rely=0.44, anchor="center")

        tk.Label(
            center,
            text=tr('把题库文档变成可练习的 JSON'),
            bg=T.SURFACE,
            fg=T.TEXT,
            font=self._font(18, "bold"),
        ).pack()
        tk.Label(
            center,
            text=tr('支持 .docx / .doc / .pdf（文字层） · 全程离线 · 不上传任何内容'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(10),
        ).pack(pady=(self._px(8), self._px(18)))

        buttons = tk.Frame(center, bg=T.SURFACE)
        buttons.pack()
        self._button(buttons, tr('选择文档…'), self._open_dialog, kind="primary").pack(side="left")
        example = _example_path()
        if example is not None:
            self._button(
                buttons, tr('打开示例题库'), lambda: self.open_path(example), kind="secondary"
            ).pack(side="left", padx=(self._px(8), 0))

        steps = tk.Label(
            center,
            text=tr('1. 打开文档    2. 核对提示并修正    3. 保存为 JSON'),
            bg=T.SURFACE,
            fg=T.PRIMARY_DARK,
            font=self._font(10),
        )
        steps.pack(pady=(self._px(26), self._px(6)))
        tk.Label(
            center,
            text=tr('支持客观题与主观题/对照卡片；缺少答案的客观题不会被自动猜测，主观题可作为无答案卡片保留。'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(9),
        ).pack()


    def _bind_shortcuts(self) -> None:
        self.bind_all("<Control-o>", lambda _e: self._open_dialog())
        self.bind_all("<Control-s>", lambda _e: self._on_save())
        self.bind_all("<Alt-Left>", lambda _e: self._go_relative(-1))
        self.bind_all("<Alt-Right>", lambda _e: self._go_relative(1))

    def _update_toolbar_state(self) -> None:
        has_session = self.session is not None
        if self._scanning:
            self.open_button.configure(state="disabled")
            self.save_button.configure(state="disabled")
            self.ai_button.configure(state="disabled")
            self.close_doc_button.configure(state="disabled")
        else:
            self.open_button.configure(state="normal")
            self.ai_button.configure(state="normal")
            self.save_button.configure(state="normal" if has_session else "disabled")
            self.close_doc_button.configure(state="normal" if has_session else "disabled")

    def _set_status(self, text: str) -> None:
        self.status_label.configure(text=text)

    def _default_status(self) -> str:
        if self.session is None:
            return tr('就绪 · 打开一份题库文档开始审校')
        stats = self.session.stats()
        base = tr('已载入 {0} · 共 {1} 题 · 待处理 {2} 条', self.session.source_name, stats['total'], stats['issues'])
        if self.session.dirty:
            base += tr(' · ● 有尚未保存的修改')
        return base

    def _show_empty_state(self) -> None:
        self.editor_card.grid_remove()
        self.empty_card.grid()
        self.empty_card.tkraise()

    def _show_editor(self) -> None:
        self.empty_card.grid_remove()
        self.editor_card.grid()
        self.editor_card.tkraise()

    def _smoke_tick(self, elapsed: int = 0) -> None:
        if self._scanning and elapsed < 30_000:
            self.after(200, lambda: self._smoke_tick(elapsed + 200))
            return
        self.after(350, self._force_destroy)

    def _force_destroy(self) -> None:
        try:
            self.destroy()
        except Exception:
            pass

    def _schedule_refresh(self) -> None:
        if self._refresh_job is not None:
            try:
                self.after_cancel(self._refresh_job)
            except Exception:
                pass
        self._refresh_job = self.after(180, self._refresh_after_edit)

    def _cancel_refresh_job(self) -> None:
        if self._refresh_job is not None:
            try:
                self.after_cancel(self._refresh_job)
            except Exception:
                pass
            self._refresh_job = None

    def _refresh_after_edit(self) -> None:
        self._refresh_job = None
        if self.session is None:
            return
        self._update_summary()
        self._populate_issue_tree()
        if (
            self.only_flagged_var.get()
            or self.search_var.get().strip()
            or _type_filter_value(self.type_filter_var.get()) is not None
        ):
            # Keep filtered views accurate while editing.
            self._populate_question_tree()
        else:
            self._update_current_tree_row()
        self._update_editor_header()
        self._set_status(self._default_status())

    def _refresh_all(self) -> None:
        self._cancel_refresh_job()
        if self.session is None:
            return
        self._update_summary()
        self._populate_question_tree()
        self._populate_issue_tree()
        self._update_editor_header()
        self._set_status(self._default_status())
        self._update_toolbar_state()

    def _update_summary(self) -> None:
        session = self.session
        if session is None:
            self.file_label.configure(text=tr('尚未打开文档'))
            self.doc_badge.pack_forget()
            for label in self.stat_labels.values():
                label.configure(text="–")
            self.issue_count_label.configure(text="")
            return
        stats = session.stats()
        self.file_label.configure(text=_short(session.source_name, 34))
        complete_text = tr('✓ 全部无误')
        if stats["issues"] == 0 and stats.get("no_answer_cards"):
            complete_text = tr('✓ 可保存 · 无答案卡片 {0} 张', stats['no_answer_cards'])
        self.doc_badge.configure(
            text=complete_text if stats["issues"] == 0 else tr('待处理 {0} 条', stats['issues']),
            bg=T.SUCCESS_SOFT if stats["issues"] == 0 else T.WARNING_SOFT,
            fg=T.SUCCESS if stats["issues"] == 0 else T.WARNING,
        )
        self.doc_badge.pack(anchor="w", pady=(self._px(4), 0))
        self.stat_labels["total"].configure(text=str(stats["total"]))
        self.stat_labels["single"].configure(text=str(stats["single"]))
        self.stat_labels["multiple"].configure(text=str(stats["multiple"]))
        self.stat_labels["judge"].configure(text=str(stats["judge"]))
        self.stat_labels["reference"].configure(text=str(stats["reference_total"]))
        self.stat_labels["flagged"].configure(
            text=str(stats["flagged_questions"]),
            fg=T.WARNING if stats["flagged_questions"] else T.SUCCESS,
        )
        self.issue_count_label.configure(text=tr('{0} 条', stats['issues']) if stats["issues"] else tr('0 条'))

    def _populate_issue_tree(self) -> None:
        tree = self.issue_tree
        self._suppress_select = True
        try:
            tree.delete(*tree.get_children())
            self._issue_entries = []
            if self.session is None:
                return
            issues = self.session.issues()
            for index, issue in enumerate(issues):
                iid = str(index)
                where = tr('第 {0} 题', issue.question_no) if issue.question_no else tr('文档')
                tree.insert(
                    "",
                    "end",
                    iid=iid,
                    values=(where, issue.message),
                    tags=("question" if issue.question_no else "doc",),
                )
                self._issue_entries.append(issue)
            if issues:
                self.issue_empty_label.place_forget()
            else:
                self.issue_empty_label.place(relx=0.5, rely=0.58, anchor="center")
        finally:
            self._suppress_select = False

    def _populate_question_tree(self) -> None:
        session = self.session
        tree = self.question_tree
        if session is None:
            self._suppress_select = True
            try:
                tree.delete(*tree.get_children())
            finally:
                self._suppress_select = False
            self.qlist_count_label.configure(text="")
            return

        search = self.search_var.get().strip().lower()
        type_filter = _type_filter_value(self.type_filter_var.get())
        only_flagged = self.only_flagged_var.get()

        self._suppress_select = True
        try:
            tree.delete(*tree.get_children())
            shown = 0
            for index, question in enumerate(session.questions):
                if type_filter is not None and question.type != type_filter:
                    continue
                flagged = session.question_has_issues(index)
                if only_flagged and not flagged:
                    continue
                if search:
                    haystack = " ".join(
                        [
                            question.stem,
                            question.chapter,
                            question.material,
                            question.category,
                            question.reference_answer,
                            " ".join(o.text for o in question.options),
                        ]
                    ).lower()
                    if search not in haystack:
                        continue
                values = (
                    f"{index + 1}{' ⚠' if flagged else ''}",
                    tr(TYPE_LABELS.get(question.type, question.type)),
                    _short(question.stem, 46),
                )
                tree.insert("", "end", iid=str(index), values=values, tags=("flagged" if flagged else "normal",))
                shown += 1
            total = len(session.questions)
            self.qlist_count_label.configure(text=tr('{0} / {1} 题', shown, total) if shown != total else tr('{0} 题', total))
            iid = str(self.current_index)
            if self.current_index >= 0 and iid in tree.get_children():
                tree.selection_set(iid)
                tree.focus(iid)
                tree.see(iid)
        finally:
            self._suppress_select = False

    def _update_current_tree_row(self) -> None:
        session = self.session
        tree = self.question_tree
        if session is None or self.current_index < 0:
            return
        iid = str(self.current_index)
        if iid not in tree.get_children():
            return
        question = session.questions[self.current_index]
        flagged = session.question_has_issues(self.current_index)
        tree.item(
            iid,
            values=(
                f"{self.current_index + 1}{' ⚠' if flagged else ''}",
                tr(TYPE_LABELS.get(question.type, question.type)),
                _short(question.stem, 46),
            ),
            tags=("flagged" if flagged else "normal",),
        )

    def _on_filter_changed(self, *_args) -> None:
        if self._loading or self._loading_filters or self.session is None:
            return
        self._populate_question_tree()

    def _on_filter_toggle(self) -> None:
        if self._loading or self._loading_filters or self.session is None:
            return
        self._populate_question_tree()

    def _reset_filters(self) -> None:
        self._loading_filters = True
        try:
            self.search_var.set("")
            self.type_filter_var.set(tr('全部题型'))
            self.only_flagged_var.set(False)
        finally:
            self._loading_filters = False

    def _open_dialog(self) -> None:
        if self._scanning:
            return
        if not self._confirm_discard():
            return
        if self.session is not None and self.session.source_path:
            initial = str(Path(self.session.source_path).parent)
        else:
            initial = str(Path.home() / "Desktop")
        path = dialogs.ask_open_file(
            self,
            tr("选择题库文档"),
            initialdir=initial,
            filetypes=[
                (tr("支持的文档"), "*.docx *.doc *.pdf"),
                (tr("Word 文档"), "*.docx *.doc"),
                (tr("PDF 文档"), "*.pdf"),
                (tr("所有文件"), "*.*"),
            ],
        )
        if path:
            self.open_path(Path(path))

    def _confirm_discard(self) -> bool:
        if self.session is not None and self.session.dirty:
            return dialogs.ask_yes_no(
                tr('尚未保存'),
                tr('当前题库还有尚未保存为 JSON 的修改。\n继续操作将丢弃这些未导出的修改，确定继续吗？'),
                parent=self
            )
        return True

    def open_path(self, path: str | Path) -> None:
        """Start background extraction of a document (also used by tests/CLI)."""

        if self._scanning:
            return
        if self.current_page != "review":
            self.show_page("review")
        source = Path(path)
        self._scanning = True
        self._scan_token += 1
        token = self._scan_token
        self._scan_cancel_event = None
        scan_queue: queue.Queue = queue.Queue()
        self._scan_queue = scan_queue

        self.progress_label.configure(text=tr('正在读取并解析：{0} …', source.name))
        self.progress_frame.grid(row=1, column=0, sticky="ew")
        self.progress_bar.start(12)
        self._update_toolbar_state()
        self._set_status(tr('正在处理 {0} …', source.name))
        self.update_idletasks()

        def worker() -> None:
            try:
                result = extract_file(source)
                scan_queue.put(("done", token, result))
            except Exception as exc:  # report readable errors in the UI
                scan_queue.put(("error", token, str(exc)))

        threading.Thread(target=worker, daemon=True, name="lazyquiz-scan").start()
        self.after(80, lambda: self._poll_scan(token))

    def _poll_scan(self, token: int) -> None:
        if not self._scanning or token != self._scan_token or self._scan_queue is None:
            return
        try:
            kind, _tok, payload = self._scan_queue.get_nowait()
        except queue.Empty:
            self.after(80, lambda: self._poll_scan(token))
            return
        if kind == "progress":
            self.progress_label.configure(text=str(payload))
            self.after(80, lambda: self._poll_scan(token))
            return
        self._scanning = False
        self.progress_bar.stop()
        self.progress_frame.grid_remove()
        self._update_toolbar_state()
        if kind == "done":
            self._finish_scan_success(payload)
        else:
            self._finish_scan_error(str(payload))

    def _cancel_scan(self) -> None:
        if not self._scanning:
            return
        self._scanning = False
        self._scan_token += 1
        if self._scan_cancel_event is not None:
            self._scan_cancel_event.set()
        self.progress_bar.stop()
        self.progress_frame.grid_remove()
        self._update_toolbar_state()
        self._set_status(tr('已取消读取'))
        self._set_status(self._default_status())

    def _finish_scan_error(self, message: str) -> None:
        self._update_toolbar_state()
        self._set_status(self._default_status())
        dialogs.show_error(tr('无法读取文档'), message, parent=self)

    def _finish_scan_success(self, result: ExtractionResult) -> None:
        if not result.questions:
            lines = [f"· {issue.message}" for issue in result.issues[:5]]
            detail = "\n".join(lines) if lines else tr('文档中没有找到符合格式的题目。')
            dialogs.show_warning(
                tr('没有识别到题目'),
                tr('没有从这份文档中识别到任何题目。\n\n{0}\n\n请检查文档是否为支持的 .docx / .doc / PDF（文字层），或把这份文档反馈给开发者。', detail),
                parent=self,
            )
            self._set_status(self._default_status())
            return

        if self.current_page != "review":
            self.show_page("review")
        self.session = ReviewSession(result)
        self.current_index = -1
        self._loading = True
        try:
            self.name_var.set(self.session.name)
            self.subject_var.set(subject_display(self.session.bank.subject))
            self.subject_combo.configure(values=subject_choices(self.session.bank.subject))
        finally:
            self._loading = False
        self._populate_question_tree()
        if self.session.issues():
            self._reset_filters()
        self._refresh_all()
        self._show_editor()

        first = next(
            (index for index in range(len(self.session.questions)) if self.session.question_has_issues(index)),
            0,
        )
        self._select_question(first, reset_filters=True)
        stats = self.session.stats()
        if result.stats.get("ai_mode"):
            self._set_status(
                tr('AI 识别完成：{0} · 共 {1} 题 · {2} 条待处理提示，请逐题核对后再保存', self.session.source_name, stats['total'], stats['issues'])
            )
        elif stats["issues"]:
            self._set_status(
                tr('已载入 {0} · 发现 {1} 条待处理提示，点击左侧提示可逐条处理', self.session.source_name, stats['issues'])
            )
        else:
            self._set_status(tr('已载入 {0} · 没有待处理提示', self.session.source_name))

    def _select_question(self, index: int, *, reset_filters: bool = False) -> None:
        session = self.session
        if session is None or not 0 <= index < len(session.questions):
            return
        iid = str(index)
        tree = self.question_tree
        if iid not in tree.get_children() and reset_filters:
            self._reset_filters()
            self._populate_question_tree()
        self._suppress_select = True
        try:
            if iid in tree.get_children():
                tree.selection_set(iid)
                tree.focus(iid)
                tree.see(iid)
            elif tree.selection():
                tree.selection_remove(*tree.selection())
        finally:
            self._suppress_select = False
        self._load_question(index)

    def _go_relative(self, delta: int) -> None:
        if self.session is None or self.current_index < 0:
            return
        target = self.current_index + delta
        if 0 <= target < len(self.session.questions):
            self._select_question(target)

    def _on_question_select(self, _event=None) -> None:
        if self._suppress_select or self.session is None:
            return
        selection = self.question_tree.selection()
        if not selection:
            return
        focus = self.question_tree.focus()
        iid = focus if focus in selection else selection[0]
        try:
            index = int(iid)
        except ValueError:
            return
        if index != self.current_index:
            self._load_question(index)

    def _selected_question_indices(self) -> list[int] | None:
        if self.session is None:
            return None
        selection = self.question_tree.selection()
        indices: list[int] = []
        for iid in selection:
            try:
                index = int(iid)
            except ValueError:
                continue
            if 0 <= index < len(self.session.questions):
                indices.append(index)
        if not indices:
            dialogs.show_info(
                tr('提示'),
                tr('请先在题目列表中选中要修改的题目（Ctrl / Shift 可多选），或点击“全选当前列表”。'),
                parent=self,
            )
            return None
        return sorted(set(indices))

    def _on_select_all_questions(self) -> None:
        if self.session is None:
            return
        children = self.question_tree.get_children()
        if not children:
            return
        self._suppress_select = True
        try:
            self.question_tree.selection_set(children)
        finally:
            self._suppress_select = False
        self._set_status(tr('已选中当前列表的 {0} 道题', len(children)))

    def _on_batch_chapter(self) -> None:
        if self.session is None:
            return
        indices = self._selected_question_indices()
        if indices is None:
            return
        session = self.session
        current = session.questions[indices[0]].chapter
        values = sorted({q.chapter for q in session.questions if q.chapter})
        if current and current not in values:
            values.append(current)
        dialog = dialogs.InputDialog(
            self,
            tr('批量修改章节'),
            tr('将选中的 {0} 道题设置为章节：', len(indices)),
            value=current,
            values=values,
            hint=tr('留空表示清空章节。'),
        )
        if dialog.result is None:
            return
        changed = session.set_chapter_for(indices, dialog.result)
        if changed:
            self._refresh_all()
            self._set_status(tr('已批量修改 {0} 道题的章节', changed))
        else:
            self._set_status(tr('章节没有变化'))

    def _on_batch_type(self) -> None:
        if self.session is None:
            return
        indices = self._selected_question_indices()
        if indices is None:
            return
        session = self.session
        type_by_label = {
            tr(RADIO_TYPE_LABELS.get(key, TYPE_LABELS.get(key, key))): key for key in TYPE_KEYS
        }
        current = session.questions[indices[0]].type
        current_label = tr(RADIO_TYPE_LABELS.get(current, TYPE_LABELS.get(current, current)))
        dialog = dialogs.InputDialog(
            self,
            tr('批量修改题型'),
            tr('将选中的 {0} 道题设置为题型：', len(indices)),
            value=current_label,
            values=list(type_by_label),
            hint=tr('客观题与对照卡片互转时，会清空不兼容的选项 / 答案 / 要点，请核对。'),
        )
        if dialog.result is None:
            return
        choice = dialog.result.strip()
        new_type = type_by_label.get(choice)
        if new_type is None and choice.lower() in TYPE_KEYS:
            new_type = choice.lower()
        if new_type is None:
            dialogs.show_warning(tr('提示'), tr('无法识别题型：{0}', choice), parent=self)
            return
        if all(session.questions[index].type == new_type for index in indices):
            self._set_status(tr('题型没有变化'))
            return
        if not dialogs.ask_yes_no(
            tr('批量修改题型'),
            tr(
                '将 {0} 道题的题型改为“{1}”。\n\n题型转换可能清空与旧题型不兼容的选项、答案或参考答案要点，是否继续？',
                len(indices),
                tr(TYPE_LABELS.get(new_type, new_type)),
            ),
            parent=self,
            yes_label=tr('继续'),
            no_label=tr('取消'),
        ):
            return
        changed = session.change_type_for(indices, new_type)
        if changed:
            self._refresh_all()
            self._set_status(tr('已批量修改 {0} 道题的题型', changed))
        else:
            self._set_status(tr('题型没有变化'))

    def _on_acknowledge_all(self) -> None:
        if self.session is None:
            return
        session = self.session
        candidates = session.advisory_acknowledgeable()
        if not candidates:
            dialogs.show_info(
                tr('提示'),
                tr('当前没有可批量确认的建议提示（仍有内容问题的题目需先修正）。'),
                parent=self,
            )
            return
        note_count = sum(len(session.advisory_issues_for(index)) for index in candidates)
        if not dialogs.ask_yes_no(
            tr('批量确认建议提示'),
            tr(
                '将确认 {0} 道题的 {1} 条建议类提示。\n\n这些提示来自解析器推测（如题型自动调整等），确认前请确保已核对相关题目。',
                len(candidates),
                note_count,
            ),
            parent=self,
            yes_label=tr('确认'),
            no_label=tr('取消'),
        ):
            return
        changed = session.acknowledge_all_advisories()
        self._refresh_after_edit()
        self._set_status(tr('已批量确认 {0} 道题的建议提示', changed))

    def _on_issue_select(self, _event=None) -> None:
        if self._suppress_select or self.session is None:
            return
        selection = self.issue_tree.selection()
        if not selection:
            return
        try:
            issue = self._issue_entries[int(selection[0])]
        except (ValueError, IndexError):
            return
        if issue.question_no and 1 <= issue.question_no <= len(self.session.questions):
            self._select_question(issue.question_no - 1, reset_filters=True)
        else:
            self._set_status(tr('文档提示：{0}', issue.message))


    def _on_name_changed(self, *_args) -> None:
        if self._loading or self.session is None:
            return
        self.session.set_name(self.name_var.get())
        self._set_status(self._default_status())

    def _on_subject_changed(self, *_args) -> None:
        if self._loading or self.session is None:
            return
        canonical = subject_from_display(self.subject_var.get())
        if canonical != self.session.bank.subject:
            self.session.set_subject(canonical)
            self._set_status(self._default_status())


    def _close_review_session(self) -> None:
        """Forget the current review document and show the selection screen."""

        self._cancel_refresh_job()
        self.session = None
        self.current_index = -1
        self._loading = True
        try:
            self.name_var.set("")
            self.subject_var.set(subject_display(""))
            self.subject_combo.configure(values=subject_choices(""))
        finally:
            self._loading = False
        self._reset_filters()
        self._suppress_select = True
        try:
            self.question_tree.delete(*self.question_tree.get_children())
            self.issue_tree.delete(*self.issue_tree.get_children())
        finally:
            self._suppress_select = False
        self.qlist_count_label.configure(text="")
        self.issue_count_label.configure(text="")
        self.issue_empty_label.place_forget()
        self.file_label.configure(text=tr("尚未打开文档"))
        self.doc_badge.pack_forget()
        for label in self.stat_labels.values():
            label.configure(text="–")
        self._show_empty_state()
        self._update_toolbar_state()
        self._set_status(self._default_status())

    def _on_close_document(self) -> None:
        if self._scanning or self.session is None:
            return
        if self.session.dirty:
            if not dialogs.ask_yes_no(
                tr("关闭文档"),
                tr(
                    "当前题库还有尚未保存为 JSON 的修改。\n"
                    "确定关闭文档并返回选择界面吗？未保存的修改将丢失。"
                ),
                parent=self,
                yes_label=tr("关闭并放弃"),
                no_label=tr("取消"),
            ):
                return
        self._close_review_session()
