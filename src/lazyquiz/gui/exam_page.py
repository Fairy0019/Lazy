"""Exam builder page mixin: bank/type/chapter selection and exam launch."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..i18n import tr
from ..library import LoadedBank, flatten_questions
from ..schema import OBJECTIVE_TYPES
from ..study import (
    ALL_CHAPTERS,
    chapters_for,
    filter_by_chapter,
    sample_exam,
)
from . import dialogs
from . import theme as T
from .theme import (
    RoundedCombobox,
    RoundedSpinbox,
    make_button,
    px,
)


class ExamPageMixin:
    """Page mixin for LazyApp."""

    def _build_exam_page(self) -> tk.Frame:
        page = tk.Frame(self.page_container, bg=T.BG)
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(0, weight=1)
        body = tk.Frame(page, bg=T.BG)
        body.grid(row=0, column=0, sticky="nsew", padx=px(self, 18), pady=px(self, 14))
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(0, weight=1)
        self._build_exam_bank_card(body)
        self._build_exam_settings_card(body)
        return page

    def _build_exam_bank_card(self, body: tk.Frame) -> None:
        left = self._card(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, px(self, 12)))
        left.grid_rowconfigure(1, weight=1)
        left.grid_columnconfigure(0, weight=1)
        tk.Label(
            left, text=tr('选择题库（可多选）'), bg=T.SURFACE, fg=T.TEXT, font=self._font(11, "bold"), anchor="w"
        ).grid(row=0, column=0, sticky="w", padx=px(self, 16), pady=(px(self, 14), px(self, 4)))
        tk.Label(
            left, text=tr('按住 Ctrl 可多选；不选题型则不能开始考试。'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9), anchor="w"
        ).grid(row=1, column=0, sticky="nw", padx=px(self, 16))

        list_frame = tk.Frame(left, bg=T.SURFACE)
        list_frame.grid(row=2, column=0, sticky="nsew", padx=px(self, 16), pady=(px(self, 28), px(self, 14)))
        list_frame.grid_rowconfigure(0, weight=1)
        list_frame.grid_columnconfigure(0, weight=1)
        self.exam_bank_list = tk.Listbox(
            list_frame,
            selectmode="extended",
            exportselection=False,
            height=14,
            font=self._font(10),
            bg=T.SURFACE,
            fg=T.TEXT,
            selectbackground=T.PRIMARY_SOFT,
            selectforeground=T.PRIMARY_DARK,
            highlightthickness=1,
            highlightbackground=T.BORDER,
            highlightcolor=T.PRIMARY,
            relief="flat",
            bd=0,
            activestyle="none",
            cursor="hand2",
        )
        exam_scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.exam_bank_list.yview)
        self.exam_bank_list.configure(yscrollcommand=exam_scroll.set)
        self.exam_bank_list.grid(row=0, column=0, sticky="nsew")
        exam_scroll.grid(row=0, column=1, sticky="ns")
        self.exam_bank_list.bind("<<ListboxSelect>>", self._on_exam_bank_select)


    def _build_exam_settings_card(self, body: tk.Frame) -> None:
        right = self._card(body)
        right.grid(row=0, column=1, sticky="ns")
        inner = tk.Frame(right, bg=T.SURFACE)
        inner.pack(fill="both", expand=True, padx=px(self, 16), pady=px(self, 14))
        tk.Label(inner, text=tr('考试设置'), bg=T.SURFACE, fg=T.TEXT, font=self._font(11, "bold")).pack(anchor="w")
        tk.Label(inner, text=tr('题型（至少选一种）'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9)).pack(
            anchor="w", pady=(px(self, 10), px(self, 2))
        )
        self.exam_type_vars: dict[str, tk.BooleanVar] = {}
        type_row = tk.Frame(inner, bg=T.SURFACE)
        type_row.pack(anchor="w")
        for key, label in (("single", tr('单选')), ("multiple", tr('多选')), ("judge", tr('判断'))):
            var = tk.BooleanVar(value=True)
            self.exam_type_vars[key] = var
            tk.Checkbutton(
                type_row,
                text=label,
                variable=var,
                command=self._update_exam_available,
                bg=T.SURFACE,
                activebackground=T.SURFACE,
                fg=T.TEXT,
                selectcolor=T.SURFACE,
                highlightthickness=0,
                bd=0,
                font=self._font(10),
                cursor="hand2",
            ).pack(side="left", padx=(0, px(self, 10)))

        tk.Label(inner, text=tr('章节'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9)).pack(
            anchor="w", pady=(px(self, 12), px(self, 2))
        )
        self.exam_chapter_var = tk.StringVar(value=tr(ALL_CHAPTERS))
        self.exam_chapter_combo = RoundedCombobox(
            inner,
            textvariable=self.exam_chapter_var,
            values=[tr(ALL_CHAPTERS)],
            state="readonly",
            width=18,
            font=self._font(9),
        )
        self.exam_chapter_combo.pack(anchor="w")
        self.exam_chapter_combo.bind(
            "<<ComboboxSelected>>", lambda _event: self._update_exam_available()
        )

        tk.Label(inner, text=tr('题目数量'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9)).pack(
            anchor="w", pady=(px(self, 12), px(self, 2))
        )
        self.exam_count_var = tk.StringVar(value=str(self.settings.exam_count))
        self.exam_count_spin = RoundedSpinbox(
            inner, from_=1, to=9999, textvariable=self.exam_count_var, width=8, font=self._font(10)
        )
        self.exam_count_spin.pack(anchor="w")

        tk.Label(inner, text=tr('时长（分钟）'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9)).pack(
            anchor="w", pady=(px(self, 12), px(self, 2))
        )
        self.exam_minutes_var = tk.StringVar(value=str(self.settings.exam_minutes))
        self.exam_minutes_spin = RoundedSpinbox(
            inner, from_=0, to=600, textvariable=self.exam_minutes_var, width=8, font=self._font(10)
        )
        self.exam_minutes_spin.pack(anchor="w")
        tk.Label(inner, text=tr('0 = 不限时'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9)).pack(
            anchor="w", pady=(px(self, 2), 0)
        )

        self.exam_available_label = tk.Label(
            inner, text=tr('当前可用：0 道题'), bg=T.SURFACE, fg=T.TEXT, font=self._font(10, "bold")
        )
        self.exam_available_label.pack(anchor="w", pady=(px(self, 14), px(self, 6)))
        make_button(inner, tr('开始考试'), self._on_start_exam, kind="primary").pack(fill="x", pady=(0, px(self, 6)))
        tk.Label(
            inner,
            text=tr('交卷后自动判分\n做错的题会进入错题本'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(9),
            justify="left",
        ).pack(anchor="w")

    def _on_exam_bank_select(self, _event=None) -> None:
        self._refresh_exam_chapters()
        self._update_exam_available()

    def _refresh_exam_chapters(self, preferred: str | None = None) -> None:
        indices = self.exam_bank_list.curselection()
        selected = [self.banks[index] for index in indices if 0 <= index < len(self.banks)]
        chapter_questions: list[dict] = []
        for bank in selected:
            chapter_questions.extend(bank.questions)
        chapters = chapters_for(chapter_questions, types=OBJECTIVE_TYPES)
        values = [tr(ALL_CHAPTERS), *chapters]
        try:
            self.exam_chapter_combo.configure(values=values)
            current = self.exam_chapter_var.get()
            if preferred and preferred in values:
                self.exam_chapter_var.set(preferred)
            elif current not in values:
                self.exam_chapter_var.set(tr(ALL_CHAPTERS))
        except Exception:
            pass

    def _refresh_exam_page(self) -> None:
        self._reload_library()
        listbox = self.exam_bank_list
        previous: set[str] = set()
        for index in listbox.curselection():
            if 0 <= index < len(self.banks):
                previous.add(self.banks[index].path.name)
        preferred_chapter = getattr(self, "_exam_preselect_chapter", None)
        if self._exam_preselect_file:
            previous = {self._exam_preselect_file}
            self._exam_preselect_file = None
        self._exam_preselect_chapter = None
        listbox.delete(0, "end")
        for bank in self.banks:
            listbox.insert(
                "end",
                tr('{0}（客观题 {1} 道', bank.name, bank.objective_count)
                + (tr('，对照卡片 {0} 张', bank.reference_count) if bank.reference_count else "")
                + tr("）"),
            )
        for index, bank in enumerate(self.banks):
            if bank.path.name in previous:
                listbox.selection_set(index)
        if self.banks and not listbox.curselection():
            listbox.selection_set(0, "end")
        self._refresh_exam_chapters(preferred=preferred_chapter)
        self.exam_count_var.set(str(self.settings.exam_count))
        self.exam_minutes_var.set(str(self.settings.exam_minutes))
        self._update_exam_available()

    def _exam_pool(self) -> tuple[list[dict], set[str], list[LoadedBank]]:
        indices = self.exam_bank_list.curselection()
        types = {key for key, var in self.exam_type_vars.items() if var.get()}
        selected_banks = [self.banks[index] for index in indices if 0 <= index < len(self.banks)]
        types = types & set(OBJECTIVE_TYPES)
        pool = [q for q in flatten_questions(selected_banks) if q.get("type") in types] if types else []
        try:
            chapter = self.exam_chapter_var.get()
        except Exception:
            chapter = tr(ALL_CHAPTERS)
        pool = filter_by_chapter(pool, chapter)
        return pool, types, selected_banks

    def _update_exam_available(self) -> None:
        pool, _types, _banks = self._exam_pool()
        total = len(pool)
        self.exam_available_label.configure(text=tr('当前可用：{0} 道题', total))
        self.exam_count_spin.configure(to=max(1, total))
        if total > 0:
            try:
                current = int(str(self.exam_count_var.get()).strip())
            except (TypeError, ValueError):
                current = 20
            if current > total:
                self.exam_count_var.set(str(total))
            elif current < 1:
                self.exam_count_var.set("1")

    def _on_start_exam(self) -> None:
        indices = self.exam_bank_list.curselection()
        if not indices:
            dialogs.show_info(tr('提示'), tr('请先选择至少一个题库。'), parent=self)
            return
        types = {key for key, var in self.exam_type_vars.items() if var.get()}
        if not types:
            dialogs.show_info(tr('提示'), tr('请至少勾选一种题型。'), parent=self)
            return
        pool, _types, selected_banks = self._exam_pool()
        if not pool:
            dialogs.show_info(tr('提示'), tr('所选题库中没有符合题型 / 章节筛选的题目。'), parent=self)
            return
        try:
            count = int(str(self.exam_count_var.get()).strip())
        except (TypeError, ValueError):
            count = 20
        count = max(1, min(count, len(pool)))
        try:
            minutes = int(str(self.exam_minutes_var.get()).strip())
        except (TypeError, ValueError):
            minutes = 0
        minutes = max(0, minutes)
        self.settings.exam_count = count
        self.settings.exam_minutes = minutes
        self._persist_settings()
        questions = sample_exam(pool, count, types)
        self._start_study(questions, "exam", tr('模拟考试'), minutes=minutes, record_mode="exam")
