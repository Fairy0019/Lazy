"""Home page mixin: bank picker, practice-mode cards and launch actions."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .. import i18n
from ..i18n import subject_display, tr
from ..library import flatten_questions
from ..logging_setup import get_logger
from ..schema import OBJECTIVE_TYPES
from ..study import (
    ALL_CHAPTERS,
    MODE_LABELS,
    chapters_for,
    filter_by_chapter,
    pick_questions,
    stored_item_to_question,
)
from . import dialogs
from . import theme as T
from .page_constants import STUDY_MODE_CARDS
from .theme import (
    RoundedCombobox,
    RoundedSpinbox,
    bind_click,
    make_badge,
    make_button,
    px,
)

logger = get_logger(__name__)


class HomePageMixin:
    """Page mixin for LazyApp."""

    def _build_home_page(self) -> tk.Frame:
        page = tk.Frame(self.page_container, bg=T.BG)
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(2, weight=1)
        self._build_home_bank_card(page)
        self._build_home_mode_card(page)
        return page

    def _build_home_bank_card(self, page: tk.Frame) -> None:
        # --- Bank picker (full width, no redundant summary card) --------
        bank_card = self._card(page)
        bank_card.grid(
            row=0, column=0, sticky="ew", padx=px(self, 18), pady=(px(self, 14), px(self, 8))
        )
        bank_head = tk.Frame(bank_card, bg=T.SURFACE)
        bank_head.pack(fill="x", padx=px(self, 16), pady=(px(self, 12), px(self, 8)))
        head_left = tk.Frame(bank_head, bg=T.SURFACE)
        head_left.pack(side="left")
        tk.Label(
            head_left, text=tr('选择题库'), bg=T.SURFACE, fg=T.TEXT, font=self._font(11, "bold")
        ).pack(side="left")
        tk.Label(
            head_left,
            text=tr('从本地题库中选一份开始复习'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(9),
        ).pack(side="left", padx=(px(self, 10), 0))
        make_button(
            bank_head,
            tr('管理题库 →'),
            lambda: self.show_page("banks"),
            kind="ghost",
            size=8,
            takefocus=0,
        ).pack(side="right")
        make_button(
            bank_head,
            tr("修改科目"),
            self._on_edit_home_bank_subject,
            kind="ghost",
            size=8,
            takefocus=0,
        ).pack(side="right", padx=(0, px(self, 4)))

        self.home_bank_frame = tk.Frame(bank_card, bg=T.SURFACE)
        self.home_bank_frame.grid_rowconfigure(0, weight=1)
        self.home_bank_frame.grid_columnconfigure(0, weight=1)
        self.home_bank_tree = ttk.Treeview(
            self.home_bank_frame,
            columns=("name", "subject", "objective", "reference"),
            show="headings",
            selectmode="browse",
            height=2,
        )
        self.home_bank_tree.heading("name", text=tr('题库名称'), anchor="w")
        self.home_bank_tree.heading("subject", text=tr('科目'), anchor="w")
        self.home_bank_tree.heading("objective", text=tr('客观题'), anchor="center")
        self.home_bank_tree.heading("reference", text=tr('对照卡'), anchor="center")
        self.home_bank_tree.column(
            "name", width=px(self, 430), minwidth=px(self, 220), anchor="w", stretch=True
        )
        self.home_bank_tree.column(
            "subject", width=px(self, 150), minwidth=px(self, 90), anchor="w", stretch=False
        )
        self.home_bank_tree.column(
            "objective", width=px(self, 100), minwidth=px(self, 80), anchor="center", stretch=False
        )
        self.home_bank_tree.column(
            "reference", width=px(self, 100), minwidth=px(self, 80), anchor="center", stretch=False
        )
        self.home_bank_tree.grid(row=0, column=0, sticky="nsew")
        home_scroll = ttk.Scrollbar(self.home_bank_frame, orient="vertical", command=self.home_bank_tree.yview)
        self.home_bank_tree.configure(yscrollcommand=home_scroll.set)
        home_scroll.grid(row=0, column=1, sticky="ns")
        self.home_bank_tree.bind("<<TreeviewSelect>>", self._on_home_bank_select)

        self.home_empty_frame = tk.Frame(bank_card, bg=T.SURFACE)
        tk.Label(
            self.home_empty_frame,
            text=tr('还没有题库。先导入一份题库 JSON，或把 Word / PDF 文档交给“导入审校”变成题库。'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(10),
            anchor="w",
        ).pack(anchor="w", pady=(0, px(self, 8)))
        empty_buttons = tk.Frame(self.home_empty_frame, bg=T.SURFACE)
        empty_buttons.pack(anchor="w")
        make_button(empty_buttons, tr('导入 JSON 题库…'), self._on_import_json, kind="primary", size=9).pack(
            side="left"
        )
        make_button(empty_buttons, tr('去导入审校文档'), self._on_go_review_import, kind="secondary", size=9).pack(
            side="left", padx=(px(self, 8), 0)
        )


    def _build_home_mode_card(self, page: tk.Frame) -> None:
        # --- Practice modes: one panel, two equal columns of rows -------
        mode_card = self._card(page)
        mode_card.grid(
            row=1, column=0, sticky="ew", padx=px(self, 18), pady=(px(self, 4), px(self, 10))
        )
        mode_inner = tk.Frame(mode_card, bg=T.SURFACE)
        mode_inner.pack(fill="x", padx=px(self, 16), pady=px(self, 12))
        mode_head = tk.Frame(mode_inner, bg=T.SURFACE)
        mode_head.pack(fill="x")
        mode_title = tk.Frame(mode_head, bg=T.SURFACE)
        mode_title.pack(side="left")
        tk.Label(
            mode_title, text=tr('选择练习模式'), bg=T.SURFACE, fg=T.TEXT, font=self._font(11, "bold")
        ).pack(side="left")
        tk.Label(
            mode_title, text=tr('点一下即可开始'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9)
        ).pack(side="left", padx=(px(self, 10), 0))
        count_frame = tk.Frame(mode_head, bg=T.SURFACE)
        count_frame.pack(side="right")
        tk.Label(count_frame, text=tr('本次题量'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9)).pack(side="left")
        self.practice_count_var = tk.StringVar(value=str(self.settings.practice_count))
        self.practice_count_spin = RoundedSpinbox(
            count_frame, from_=0, to=9999, textvariable=self.practice_count_var, width=6, font=self._font(9)
        )
        self.practice_count_spin.pack(side="left", padx=(px(self, 6), px(self, 4)))
        tk.Label(count_frame, text=tr('0 = 全部'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9)).pack(side="left")

        chapter_frame = tk.Frame(mode_head, bg=T.SURFACE)
        chapter_frame.pack(side="right", padx=(0, px(self, 14)))
        tk.Label(chapter_frame, text=tr('章节'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9)).pack(side="left")
        self.home_chapter_var = tk.StringVar(value=tr(ALL_CHAPTERS))
        self.home_chapter_combo = RoundedCombobox(
            chapter_frame,
            textvariable=self.home_chapter_var,
            values=[tr(ALL_CHAPTERS)],
            state="readonly",
            width=16,
            font=self._font(9),
        )
        self.home_chapter_combo.pack(side="left", padx=(px(self, 5), 0))

        tk.Frame(mode_inner, bg=T.BORDER, height=1).pack(fill="x", pady=(px(self, 10), px(self, 4)))
        grid_frame = tk.Frame(mode_inner, bg=T.SURFACE)
        grid_frame.pack(fill="x")
        grid_frame.grid_columnconfigure(0, weight=1, uniform="mode")
        grid_frame.grid_columnconfigure(1, weight=0, minsize=1)
        grid_frame.grid_columnconfigure(2, weight=1, uniform="mode")
        tk.Frame(grid_frame, bg=T.BORDER, width=1).grid(
            row=0, column=1, rowspan=3, sticky="ns", pady=px(self, 6)
        )
        icon_colors = T.mode_icon_colors()
        for index, (key, title, desc, char) in enumerate(STUDY_MODE_CARDS):
            icon_bg, icon_fg = icon_colors[key]
            column = 0 if index < 3 else 2
            row = index % 3
            if i18n.get_language() == "en":
                badge = {"快": "Q", "序": "S", "随": "R", "考": "E", "错": "W", "背": "M"}.get(char, char)
            else:
                badge = tr(char)
            cell = self._make_mode_row(grid_frame, tr(title), tr(desc), badge, icon_bg, icon_fg, key)
            cell.grid(row=row, column=column, sticky="ew")

        tk.Frame(mode_inner, bg=T.BORDER, height=1).pack(fill="x", pady=(px(self, 4), px(self, 2)))
        tk.Label(
            mode_inner,
            text=tr('本页只练客观题（单选 / 多选 / 判断）；主观题、翻译、填空与对照卡片请到左侧「主观题」页学习。'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(9),
            anchor="w",
        ).pack(anchor="w", pady=(px(self, 6), 0))

    def _make_mode_row(
        self, parent, title: str, desc: str, char: str, icon_bg: str, icon_fg: str, key: str
    ) -> tk.Frame:
        cell = tk.Frame(
            parent,
            bg=T.SURFACE,
            cursor="hand2",
            height=int(round(px(self, 62) * T.get_font_scale())),
        )
        cell.grid_propagate(False)
        inner = tk.Frame(cell, bg=T.SURFACE)
        inner.pack(fill="both", expand=True, padx=px(self, 8), pady=px(self, 6))

        badge = make_badge(
            inner,
            char,
            icon_bg,
            icon_fg,
            size=36,
            radius=10,
            font=self._font(13, "bold"),
        )
        badge.pack(side="left")

        arrow = tk.Label(
            inner, text="→", bg=T.SURFACE, fg=T.MUTED, font=self._font(12, "bold")
        )
        arrow.pack(side="right", padx=(px(self, 6), px(self, 4)))

        text = tk.Frame(inner, bg=T.SURFACE)
        text.pack(side="left", fill="both", expand=True, padx=(px(self, 10), 0))
        title_label = tk.Label(
            text, text=title, bg=T.SURFACE, fg=T.TEXT, font=self._font(11, "bold"), anchor="w"
        )
        title_label.pack(anchor="w")
        tk.Label(
            text,
            text=desc,
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(9),
            anchor="w",
            justify="left",
        ).pack(anchor="w", pady=(px(self, 1), 0))

        hover_widgets = [
            cell,
            inner,
            badge,
            arrow,
            text,
            title_label,
            *text.winfo_children(),
        ]
        self._bind_mode_hover(cell, title_label, arrow, hover_widgets)
        bind_click(cell, lambda: self._home_start_mode(key))
        return cell

    def _bind_mode_hover(
        self, cell: tk.Frame, title_label: tk.Label, arrow: tk.Label, widgets: list
    ) -> None:
        def on_enter(_event=None) -> None:
            title_label.configure(fg=T.PRIMARY)
            arrow.configure(fg=T.PRIMARY)

        def on_leave(_event=None) -> None:
            try:
                px_x, px_y = cell.winfo_pointerxy()
                left, top = cell.winfo_rootx(), cell.winfo_rooty()
                if (
                    left <= px_x < left + cell.winfo_width()
                    and top <= px_y < top + cell.winfo_height()
                ):
                    return
                title_label.configure(fg=T.TEXT)
                arrow.configure(fg=T.MUTED)
            except Exception as exc:
                logger.debug("更新模式卡片悬停状态失败：%s", exc)

        for widget in widgets:
            widget.bind("<Enter>", on_enter, add="+")
            widget.bind("<Leave>", on_leave, add="+")

    def _refresh_home_chapters(self) -> None:
        bank = self._bank_by_file(self.home_selected_bank_file)
        values = [tr(ALL_CHAPTERS)]
        if bank is not None:
            values.extend(chapters_for(bank.questions, types=OBJECTIVE_TYPES))
        try:
            self.home_chapter_combo.configure(values=values)
            if self.home_chapter_var.get() not in values:
                self.home_chapter_var.set(tr(ALL_CHAPTERS))
        except Exception:
            pass

    def _refresh_home_page(self) -> None:
        self._reload_library()
        tree = self.home_bank_tree
        tree.delete(*tree.get_children())
        for bank in self.banks:
            tree.insert(
                "",
                "end",
                iid=bank.path.name,
                values=(
                    bank.name,
                    subject_display(bank.subject),
                    tr('{0} 道', bank.objective_count),
                    tr('{0} 张', bank.reference_count),
                ),
            )
        if self.banks:
            tree.configure(height=max(2, min(len(self.banks), 5)))
            self.home_empty_frame.pack_forget()
            if not self.home_bank_frame.winfo_manager():
                self.home_bank_frame.pack(fill="x", padx=px(self, 12), pady=(0, px(self, 12)))
            selected = self.home_selected_bank_file
            if selected in tree.get_children():
                tree.selection_set(selected)
                tree.focus(selected)
                tree.see(selected)
            self._refresh_home_chapters()
        else:
            self.home_bank_frame.pack_forget()
            if not self.home_empty_frame.winfo_manager():
                self.home_empty_frame.pack(fill="x", padx=px(self, 16), pady=(0, px(self, 14)))
            self._refresh_home_chapters()
        self.practice_count_var.set(str(self.settings.practice_count))

    def _on_home_bank_select(self, _event=None) -> None:
        selection = self.home_bank_tree.selection()
        if not selection:
            return
        self.home_selected_bank_file = selection[0]
        self._refresh_home_chapters()

    def _on_edit_home_bank_subject(self) -> None:
        bank = self._bank_by_file(self.home_selected_bank_file)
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
        self.home_selected_bank_file = bank.path.name
        self._refresh_home_page()
        self._set_status(
            tr("已更新科目：{name} → {subject}", name=bank.name, subject=subject_display(subject))
        )

    def _read_practice_count(self) -> int:
        try:
            return max(0, int(str(self.practice_count_var.get()).strip()))
        except (TypeError, ValueError):
            return 20

    def _home_start_mode(self, mode: str) -> None:
        count = self._read_practice_count()
        self.settings.practice_count = count
        self._persist_settings()
        if mode == "exam":
            bank = self._bank_by_file(self.home_selected_bank_file)
            self._exam_preselect_file = bank.path.name if bank else None
            chapter = self.home_chapter_var.get()
            self._exam_preselect_chapter = (
                chapter if chapter not in (ALL_CHAPTERS, tr(ALL_CHAPTERS)) else None
            )
            self.show_page("exam")
            return
        if mode == "wrong":
            wrong_items = self.history.wrong_questions(limit=500)
            if not wrong_items:
                dialogs.show_info(tr('提示'), tr('当前没有错题，先去练习吧。'), parent=self)
                return
            questions = [stored_item_to_question(item) for item in wrong_items]
            questions = pick_questions(questions, "wrong", count)
            self._start_study(questions, "wrong", tr('错题练习'), record_mode="wrong")
            return
        bank = self._bank_by_file(self.home_selected_bank_file)
        if bank is None:
            dialogs.show_info(tr('提示'), tr('请先选择一个题库；如果还没有题库，请到“题库管理”或“导入审校”导入。'), parent=self)
            return
        pool = [
            question
            for question in flatten_questions([bank])
            if question.get("type") in OBJECTIVE_TYPES
        ]
        if not pool:
            dialogs.show_info(
                tr('提示'),
                tr('这个题库里没有客观题（单选 / 多选 / 判断）。\n主观题与对照题请到“主观题”页面学习。'),
                parent=self,
            )
            return
        pool = filter_by_chapter(pool, self.home_chapter_var.get())
        if not pool:
            dialogs.show_info(
                tr('提示'), tr('当前章节没有可练习的客观题，请换一个章节或题库。'), parent=self
            )
            return
        questions = pick_questions(pool, mode, count)
        self._start_study(questions, mode, tr(MODE_LABELS.get(mode, mode)), record_mode=mode)
