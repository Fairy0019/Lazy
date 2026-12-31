"""Wrong-answer book page mixin: filtering, detail view and retry."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..i18n import tr
from ..study import (
    ALL_CHAPTERS,
    display_answer,
    format_question_text,
    pick_questions,
    stored_item_to_question,
)
from . import dialogs
from . import theme as T
from .theme import (
    RoundedCombobox,
    RoundedEntry,
    make_button,
    px,
)


class WrongPageMixin:
    """Page mixin for LazyApp."""

    def _build_wrong_page(self) -> tk.Frame:
        page = tk.Frame(self.page_container, bg=T.BG)
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(2, weight=1)
        self._wrong_items: list[dict] = []
        self._wrong_all_items: list[dict] = []

        toolbar = tk.Frame(page, bg=T.BG)
        toolbar.grid(row=0, column=0, sticky="ew", padx=px(self, 18), pady=(px(self, 14), px(self, 6)))
        make_button(toolbar, tr('重练错题'), self._on_wrong_practice, kind="primary", size=9).pack(side="left")
        make_button(toolbar, tr('刷新'), self._refresh_wrong_page, kind="secondary", size=9).pack(
            side="left", padx=(px(self, 8), 0)
        )
        tk.Label(toolbar, text=tr('题库'), bg=T.BG, fg=T.MUTED, font=self._font(9)).pack(
            side="left", padx=(px(self, 14), 0)
        )
        self.wrong_bank_var = tk.StringVar(value=tr('全部题库'))
        self.wrong_bank_combo = RoundedCombobox(
            toolbar,
            textvariable=self.wrong_bank_var,
            values=[tr('全部题库')],
            state="readonly",
            width=14,
            font=self._font(9),
        )
        self.wrong_bank_combo.pack(side="left", padx=(px(self, 5), px(self, 8)))
        self.wrong_bank_combo.bind("<<ComboboxSelected>>", self._on_wrong_filter_changed)
        tk.Label(toolbar, text=tr('章节'), bg=T.BG, fg=T.MUTED, font=self._font(9)).pack(side="left")
        self.wrong_chapter_var = tk.StringVar(value=tr(ALL_CHAPTERS))
        self.wrong_chapter_combo = RoundedCombobox(
            toolbar,
            textvariable=self.wrong_chapter_var,
            values=[tr(ALL_CHAPTERS)],
            state="readonly",
            width=14,
            font=self._font(9),
        )
        self.wrong_chapter_combo.pack(side="left", padx=(px(self, 5), px(self, 8)))
        self.wrong_chapter_combo.bind("<<ComboboxSelected>>", self._on_wrong_filter_changed)
        tk.Label(toolbar, text=tr('搜索'), bg=T.BG, fg=T.MUTED, font=self._font(9)).pack(
            side="left", padx=(px(self, 4), px(self, 4))
        )
        self.wrong_search_var = tk.StringVar(value="")
        self.wrong_search_var.trace_add("write", self._on_wrong_filter_changed)
        self.wrong_search_entry = RoundedEntry(
            toolbar, textvariable=self.wrong_search_var, width=18, font=self._font(9)
        )
        self.wrong_search_entry.pack(side="left", padx=(0, px(self, 8)))
        self.wrong_count_label = tk.Label(toolbar, text="", bg=T.BG, fg=T.MUTED, font=self._font(9))
        self.wrong_count_label.pack(side="right")

        card = self._card(page)
        card.grid(row=1, column=0, sticky="nsew", padx=px(self, 18), pady=(0, px(self, 8)))
        card.grid_rowconfigure(0, weight=1)
        card.grid_columnconfigure(0, weight=1)
        tree_frame = tk.Frame(card, bg=T.SURFACE)
        tree_frame.grid(row=0, column=0, sticky="nsew", padx=px(self, 10), pady=px(self, 10))
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)
        columns = ("bank", "type", "stem", "answer")
        self.wrong_tree = ttk.Treeview(tree_frame, columns=columns, show="headings", selectmode="browse")
        for column, heading, width, anchor in (
            ("bank", tr('来源题库'), 190, "w"),
            ("type", tr('题型'), 58, "center"),
            ("stem", tr('题干'), 560, "w"),
            ("answer", tr('正确答案'), 100, "center"),
        ):
            self.wrong_tree.heading(column, text=heading, anchor=anchor)
            self.wrong_tree.column(column, width=px(self, width), anchor=anchor, stretch=(column == "stem"))
        wrong_scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.wrong_tree.yview)
        self.wrong_tree.configure(yscrollcommand=wrong_scroll.set)
        self.wrong_tree.grid(row=0, column=0, sticky="nsew")
        wrong_scroll.grid(row=0, column=1, sticky="ns")
        self.wrong_tree.bind("<<TreeviewSelect>>", self._on_wrong_select)
        self.wrong_detail = tk.Text(
            page,
            height=9,
            wrap="char",
            font=self._font(10),
            bg=T.SURFACE,
            fg=T.TEXT,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=T.BORDER,
            padx=px(self, 10),
            pady=px(self, 8),
            state="disabled",
        )
        self.wrong_detail.grid(row=2, column=0, sticky="nsew", padx=px(self, 18), pady=(0, px(self, 14)))
        return page

    def _update_wrong_filters(self) -> None:
        banks: list[str] = []
        chapters: list[str] = []
        for item in self._wrong_all_items:
            bank = str(item.get("bank_name") or "").strip()
            if bank and bank not in banks:
                banks.append(bank)
            chapter = str(item.get("chapter") or "").strip()
            if chapter and chapter not in chapters:
                chapters.append(chapter)
        bank_values = [tr('全部题库'), *banks]
        chapter_values = [tr(ALL_CHAPTERS), *chapters]
        self.wrong_bank_combo.configure(values=bank_values)
        self.wrong_chapter_combo.configure(values=chapter_values)
        if self.wrong_bank_var.get() not in bank_values:
            self.wrong_bank_var.set(tr('全部题库'))
        if self.wrong_chapter_var.get() not in chapter_values:
            self.wrong_chapter_var.set(tr(ALL_CHAPTERS))

    def _apply_wrong_filters(self) -> None:
        bank = self.wrong_bank_var.get().strip()
        chapter = self.wrong_chapter_var.get().strip()
        items = list(self._wrong_all_items)
        if bank and bank != tr('全部题库'):
            items = [
                item for item in items if str(item.get("bank_name") or "").strip() == bank
            ]
        if chapter and chapter != tr(ALL_CHAPTERS):
            items = [
                item for item in items if str(item.get("chapter") or "").strip() == chapter
            ]
        query = self.wrong_search_var.get().strip().lower()
        if query:
            def matches(item: dict) -> bool:
                parts = [
                    str(item.get("stem") or ""),
                    str(item.get("bank_name") or ""),
                    str(item.get("chapter") or ""),
                    str(item.get("analysis") or ""),
                    str(item.get("material") or ""),
                    str(item.get("category") or ""),
                    " ".join(str(option.get("text") or "") for option in item.get("options") or []),
                    " ".join(str(letter) for letter in item.get("answer") or []),
                    display_answer(str(item.get("type") or ""), item.get("answer") or []),
                ]
                return query in " ".join(parts).lower()

            items = [item for item in items if matches(item)]
        self._wrong_items = items

    def _populate_wrong_tree(self, *, error: str = "") -> None:
        tree = self.wrong_tree
        tree.delete(*tree.get_children())
        for index, item in enumerate(self._wrong_items):
            qtype = item.get("type", "")
            tree.insert(
                "",
                "end",
                iid=str(index),
                values=(
                    item.get("bank_name") or "—",
                    {"single": tr('单选'), "multiple": tr('多选'), "judge": tr('判断')}.get(qtype, qtype),
                    " ".join(str(item.get("stem", "")).split())[:72],
                    display_answer(qtype, item.get("answer", [])),
                ),
            )
        if error:
            self.wrong_count_label.configure(text=tr('读取失败：{0}', error))
        elif len(self._wrong_items) != len(self._wrong_all_items):
            self.wrong_count_label.configure(
                text=tr('当前错题 {0} 道（全部 {1} 道）', len(self._wrong_items), len(self._wrong_all_items))
            )
        else:
            self.wrong_count_label.configure(text=tr('当前错题 {0} 道', len(self._wrong_items)))
        self._set_wrong_detail(tr('点击上面的题目查看详情；点击“重练错题”开始重做。'))

    def _on_wrong_filter_changed(self, *_args) -> None:
        self._apply_wrong_filters()
        self._populate_wrong_tree()

    def _refresh_wrong_page(self) -> None:
        self._reload_library()
        error = ""
        try:
            self._wrong_all_items = self.history.wrong_questions(limit=500)
        except Exception as exc:
            self._wrong_all_items = []
            error = str(exc)
        self._update_wrong_filters()
        self._apply_wrong_filters()
        self._populate_wrong_tree(error=error)

    def _set_wrong_detail(self, text: str) -> None:
        self.wrong_detail.configure(state="normal")
        self.wrong_detail.delete("1.0", "end")
        self.wrong_detail.insert("1.0", text)
        self.wrong_detail.configure(state="disabled")

    def _on_wrong_select(self, _event=None) -> None:
        selection = self.wrong_tree.selection()
        if not selection:
            return
        try:
            item = self._wrong_items[int(selection[0])]
        except (ValueError, IndexError):
            return
        text = format_question_text(
            item,
            user_answer=item.get("user_answer"),
            wrong_count=item.get("wrong_count"),
        )
        self._set_wrong_detail(text)

    def _on_wrong_practice(self) -> None:
        if not self._wrong_items:
            if self._wrong_all_items:
                dialogs.show_info(tr('提示'), tr('当前筛选条件下没有错题，请调整题库 / 章节筛选。'), parent=self)
            else:
                dialogs.show_info(tr('提示'), tr('现在没有错题，先去练习吧。'), parent=self)
            return
        questions = [stored_item_to_question(item) for item in self._wrong_items]
        questions = pick_questions(questions, "wrong", 0)
        self._start_study(questions, "wrong", tr('错题练习'), record_mode="wrong")
