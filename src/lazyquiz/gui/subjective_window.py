"""Subjective / reference-card study window (A browse, B recall, C 待巩固)."""

from __future__ import annotations

import copy
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from ..auto_grade import (
    format_numeric_expected,
    grade_cloze,
    grade_numeric,
    numeric_is_configured,
)
from ..cards import (
    RATING_LABELS,
    RATING_ORDER,
    due_display,
    merge_progress_into_item,
    normalize_intervals,
    type_display_label,
)
from ..i18n import tr
from ..reference import coverage_for_points
from . import dialogs
from . import theme as T
from .study_window import ScrollArea, fit_window
from .theme import RoundedEntry, apply_icon, make_button, make_card

MODE_TITLES = {
    "browse": "A · 浏览背诵",
    "recall": "B · 回忆自评",
    "review": "C · 待巩固",
}
MODE_BADGES = {
    "browse": "A",
    "recall": "B",
    "review": "C",
}


class SubjectiveCardWindow(tk.Toplevel):
    """One subjective-card session.

    * ``browse`` (A): question + full reference answer visible, no progress
      is written;
    * ``recall`` (B): recall first (paper or keyboard), reveal the full
      reference answer, inspect literal keyword hints, then self-rate;
    * ``review`` (C): same recall flow over the "待巩固" deck only.
    """

    def __init__(
        self,
        parent,
        *,
        questions: list[dict],
        mode: str = "recall",
        deck,
        intervals=None,
        cram: bool = False,
        title: str | None = None,
        on_change=None,
        start_index: int = 0,
    ) -> None:
        super().__init__(parent)
        self.deck = deck
        self.intervals = normalize_intervals(intervals)
        self.cram = bool(cram)
        self.mode = mode if mode in MODE_TITLES else "recall"
        self.questions = [copy.deepcopy(question) for question in questions]
        self.on_change = on_change
        self.total = len(self.questions)
        self.index = max(0, min(int(start_index), max(0, self.total - 1)))
        self.ratings: dict[int, str] = {}
        self.revealed = False
        self._typed_text: str | None = None
        self._coverage: list[dict] | None = None
        self._wrap_labels: list[tk.Label] = []
        self._cloze_results: dict[int, list[dict]] = {}
        self._numeric_results: dict[int, dict] = {}
        self._cloze_entries: list[RoundedEntry] = []
        self._numeric_entry: RoundedEntry | None = None
        self._cloze_result: list[dict] | None = None
        self._numeric_result: dict | None = None

        self.configure(bg=T.BG)
        self.title(title or tr(MODE_TITLES[self.mode]))
        apply_icon(self)
        fit_window(self, 1020, 800, 840, 640)
        try:
            self.transient(parent.winfo_toplevel())
        except Exception:
            pass
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        self.input_var = tk.StringVar(value="paper")
        self.hints_var = tk.BooleanVar(value=True)
        self._build()
        self.bind("<Key>", self._on_key)
        self.bind("<Configure>", self._on_resize, add="+")
        if self.total:
            self._load_card()
        else:
            self.destroy()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def _build(self) -> None:
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=0)
        self.grid_rowconfigure(2, weight=0)
        self.grid_rowconfigure(3, weight=0)
        self.grid_rowconfigure(4, weight=1)
        self.grid_rowconfigure(5, weight=0)
        self.grid_columnconfigure(0, weight=1)

        # Header ---------------------------------------------------------
        header = tk.Frame(self, bg=T.SURFACE)
        header.grid(row=0, column=0, sticky="ew")
        head_inner = tk.Frame(header, bg=T.SURFACE)
        head_inner.pack(fill="x", padx=T.px(self, 20), pady=T.px(self, 12))
        left = tk.Frame(head_inner, bg=T.SURFACE)
        left.pack(side="left", fill="x", expand=True)
        title_row = tk.Frame(left, bg=T.SURFACE)
        title_row.pack(anchor="w")
        self.badge_label = tk.Label(
            title_row,
            text=MODE_BADGES[self.mode],
            bg=T.PRIMARY_SOFT,
            fg=T.PRIMARY_DARK,
            font=T.font(self, 11, "bold"),
            padx=T.px(self, 9),
            pady=T.px(self, 2),
        )
        self.badge_label.pack(side="left")
        self.title_label = tk.Label(
            title_row,
            text=tr(MODE_TITLES[self.mode]),
            bg=T.SURFACE,
            fg=T.TEXT,
            font=T.font(self, 14, "bold"),
        )
        self.title_label.pack(side="left", padx=(T.px(self, 8), 0))
        if self.cram:
            tk.Label(
                title_row,
                text=tr('冲刺模式 · 忽略到期日'),
                bg=T.WARNING_SOFT,
                fg=T.WARNING,
                font=T.font(self, 8, "bold"),
                padx=T.px(self, 7),
                pady=T.px(self, 2),
            ).pack(side="left", padx=(T.px(self, 8), 0))
        self.meta_label = tk.Label(
            left, text="", bg=T.SURFACE, fg=T.MUTED, font=T.font(self, 9), anchor="w", justify="left"
        )
        self.meta_label.pack(anchor="w", pady=(T.px(self, 5), 0))

        right = tk.Frame(head_inner, bg=T.SURFACE)
        right.pack(side="right", anchor="n")
        self.progress_label = tk.Label(
            right, text="", bg=T.SURFACE, fg=T.TEXT, font=T.font(self, 10, "bold")
        )
        self.progress_label.pack(side="left", padx=(0, T.px(self, 12)))
        make_button(right, tr('关闭'), self.destroy, kind="secondary", size=9, takefocus=0).pack(
            side="left"
        )
        tk.Frame(self, bg=T.BORDER, height=1).grid(row=0, column=0, sticky="sew")

        # Controls (input method + hints) --------------------------------
        controls = tk.Frame(self, bg=T.BG)
        controls.grid(row=1, column=0, sticky="ew", padx=T.px(self, 20), pady=(T.px(self, 10), 0))
        self.input_controls = tk.Frame(controls, bg=T.BG)
        self.input_controls.pack(side="left")
        tk.Label(
            self.input_controls, text=tr('作答方式'), bg=T.BG, fg=T.MUTED, font=T.font(self, 9)
        ).pack(side="left", padx=(0, T.px(self, 6)))
        self.input_radios: list[tk.Radiobutton] = []
        for value, label in (("paper", tr('纸笔（先写在纸上）')), ("keyboard", tr('键盘（在这里打字）'))):
            radio = tk.Radiobutton(
                self.input_controls,
                text=label,
                value=value,
                variable=self.input_var,
                command=self._on_input_mode_changed,
                bg=T.BG,
                activebackground=T.BG,
                fg=T.TEXT,
                selectcolor=T.BG,
                highlightthickness=0,
                bd=0,
                font=T.font(self, 9),
                cursor="hand2",
                takefocus=0,
            )
            radio.pack(side="left", padx=(0, T.px(self, 10)))
            self.input_radios.append(radio)

        self.hints_check = tk.Checkbutton(
            controls,
            text=tr('显示关键词提示'),
            variable=self.hints_var,
            command=self._on_hints_changed,
            bg=T.BG,
            activebackground=T.BG,
            fg=T.TEXT,
            selectcolor=T.BG,
            highlightthickness=0,
            bd=0,
            font=T.font(self, 9),
            cursor="hand2",
            takefocus=0,
        )
        self.hints_check.pack(side="right")
        if self.mode == "browse":
            self.input_controls.pack_forget()

        # Stem -----------------------------------------------------------
        stem_card = make_card(self)
        stem_card.grid(row=2, column=0, sticky="ew", padx=T.px(self, 20), pady=(T.px(self, 8), T.px(self, 6)))
        stem_inner = tk.Frame(stem_card, bg=T.SURFACE)
        stem_inner.pack(fill="x", padx=T.px(self, 14), pady=T.px(self, 10))
        tk.Label(
            stem_inner, text=tr('题目'), bg=T.SURFACE, fg=T.MUTED, font=T.font(self, 8, "bold")
        ).pack(anchor="w")
        self.stem_text = tk.Text(
            stem_inner,
            height=4,
            wrap="char",
            font=T.font(self, 12, "bold"),
            bg=T.SURFACE,
            fg=T.TEXT,
            relief="flat",
            bd=0,
            highlightthickness=0,
            padx=0,
            pady=T.px(self, 3),
            state="disabled",
        )
        self.stem_text.pack(fill="x")

        # Input area (paper hint / keyboard box) -------------------------
        self.input_frame = tk.Frame(self, bg=T.BG)
        self.input_frame.grid(row=3, column=0, sticky="ew", padx=T.px(self, 20), pady=(0, T.px(self, 4)))
        self.input_frame.grid_columnconfigure(0, weight=1)
        self.paper_hint_card = make_card(self.input_frame)
        self.paper_hint_card.grid(row=0, column=0, sticky="ew")
        tk.Label(
            self.paper_hint_card,
            text=tr('纸笔模式：先在纸上写下要点，再点击右下角“显示参考答案（空格）”。'),
            bg=T.SURFACE,
            fg=T.PRIMARY_DARK,
            font=T.font(self, 10),
            anchor="w",
            padx=T.px(self, 14),
            pady=T.px(self, 12),
        ).pack(fill="x")

        self.keyboard_frame = tk.Frame(self.input_frame, bg=T.BG)
        self.keyboard_frame.grid(row=0, column=0, sticky="ew")
        self.keyboard_frame.grid_columnconfigure(0, weight=1)
        tk.Label(
            self.keyboard_frame,
            text=tr('你的作答（只在本机用于关键词字面提示，不上传、不判分）'),
            bg=T.BG,
            fg=T.MUTED,
            font=T.font(self, 9),
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(0, T.px(self, 3)))
        input_card = make_card(self.keyboard_frame)
        input_card.grid(row=1, column=0, sticky="ew")
        input_card.grid_columnconfigure(0, weight=1)
        self.answer_input = tk.Text(
            input_card,
            height=4,
            wrap="char",
            font=T.font(self, 10),
            bg=T.SURFACE,
            fg=T.TEXT,
            relief="flat",
            bd=0,
            highlightthickness=0,
            padx=T.px(self, 10),
            pady=T.px(self, 8),
            undo=True,
        )
        self.answer_input.grid(row=0, column=0, sticky="ew")
        input_scroll = ttk.Scrollbar(input_card, orient="vertical", command=self.answer_input.yview)
        self.answer_input.configure(yscrollcommand=input_scroll.set)
        input_scroll.grid(row=0, column=1, sticky="ns")
        self.keyboard_frame.grid_remove()

        # Dedicated auto-graded inputs (configured cloze / numeric cards) --
        self.cloze_frame = tk.Frame(self.input_frame, bg=T.BG)
        self.cloze_frame.grid(row=0, column=0, sticky="ew")
        self.cloze_frame.grid_columnconfigure(0, weight=1)
        self.cloze_frame.grid_remove()

        # Answer area (scrollable) ---------------------------------------
        self.answer_scroll = ScrollArea(self, bg=T.BG)
        self.answer_scroll.grid(row=4, column=0, sticky="nsew", padx=T.px(self, 20), pady=(T.px(self, 4), T.px(self, 6)))
        self.answer_card = make_card(self.answer_scroll.inner)
        self.answer_card.pack(fill="x", expand=True, pady=T.px(self, 2))
        self.answer_body = tk.Frame(self.answer_card, bg=T.SURFACE)
        self.answer_body.pack(fill="x", expand=True, padx=T.px(self, 16), pady=T.px(self, 12))
        self.answer_scroll.grid_remove()

        # Bottom bar -----------------------------------------------------
        footer = tk.Frame(self, bg=T.SURFACE)
        footer.grid(row=5, column=0, sticky="ew")
        tk.Frame(footer, bg=T.BORDER, height=1).pack(fill="x", side="top")
        footer_inner = tk.Frame(footer, bg=T.SURFACE)
        footer_inner.pack(fill="x", padx=T.px(self, 20), pady=T.px(self, 10))
        footer_actions = tk.Frame(footer_inner, bg=T.SURFACE)
        footer_actions.pack(fill="x")
        self.prev_btn = make_button(
            footer_actions, tr('← 上一张'), self._prev, kind="secondary", size=9, takefocus=0
        )
        self.prev_btn.pack(side="left")
        self.next_btn = make_button(
            footer_actions, tr('跳过 →'), self._next, kind="secondary", size=9, takefocus=0
        )
        self.next_btn.pack(side="left", padx=(T.px(self, 8), 0))

        self.reveal_btn = make_button(
            footer_actions,
            tr('显示参考答案（空格）'),
            self._reveal,
            kind="primary",
            size=10,
            takefocus=0,
        )
        self.reveal_btn.pack(side="right")

        self.rated_label = tk.Label(
            footer_actions, text="", bg=T.SURFACE, fg=T.PRIMARY_DARK, font=T.font(self, 10, "bold")
        )
        self.rating_frame = tk.Frame(footer_actions, bg=T.SURFACE)
        self.rating_frame.pack(side="right")
        self.rating_buttons: dict[str, tk.Button] = {}
        for rating, label in (
            ("unknown", tr('不会 (1)')),
            ("fuzzy", tr('模糊 (2)')),
            ("mastered", tr('掌握 (3)')),
        ):
            kind = {"unknown": "danger", "fuzzy": "secondary", "mastered": "primary"}[rating]
            button = make_button(
                self.rating_frame,
                label,
                lambda value=rating: self._rate(value),
                kind=kind,
                size=10,
                takefocus=0,
            )
            button.pack(side="left", padx=(T.px(self, 6), 0))
            self.rating_buttons[rating] = button
        self.rating_frame.pack_forget()
        self.hint_label = tk.Label(
            footer_inner,
            text="",
            bg=T.SURFACE,
            fg=T.MUTED,
            font=T.font(self, 9),
            anchor="center",
            justify="center",
            wraplength=T.px(self, 940),
        )
        self.hint_label.pack(fill="x", pady=(T.px(self, 6), 0))

        # Initial visibility; _load_card updates everything per card.
        if self.mode == "browse":
            self.next_btn.configure(text=tr('下一张 →'))
        self._apply_input_mode()

    # ------------------------------------------------------------------
    # Card state
    # ------------------------------------------------------------------

    def _current(self) -> dict:
        return self.questions[self.index]

    @staticmethod
    def _cloze_blanks(question: dict) -> list[dict]:
        if question.get("type") != "cloze":
            return []
        blanks: list[dict] = []
        for blank in question.get("blanks") or []:
            if not isinstance(blank, dict):
                continue
            answers = [str(a).strip() for a in blank.get("answers") or [] if str(a).strip()]
            if answers:
                blanks.append(
                    {"answers": answers, "case_sensitive": bool(blank.get("case_sensitive"))}
                )
        return blanks

    def _has_auto_input(self, question: dict) -> bool:
        if self._cloze_blanks(question):
            return True
        return question.get("type") == "numeric" and numeric_is_configured(question)

    def _build_auto_inputs(self, question: dict) -> None:
        for child in self.cloze_frame.winfo_children():
            child.destroy()
        self._cloze_entries = []
        self._numeric_entry = None
        blanks = self._cloze_blanks(question)
        if blanks:
            tk.Label(
                self.cloze_frame,
                text=tr('逐空作答（键盘）：填写每个空，揭晓后自动逐空批改（大小写 / 首尾标点 / 多余空格不敏感）'),
                bg=T.BG,
                fg=T.MUTED,
                font=T.font(self, 9),
                anchor="w",
            ).grid(row=0, column=0, sticky="w", pady=(0, T.px(self, 4)))
            for idx in range(len(blanks)):
                row = tk.Frame(self.cloze_frame, bg=T.BG)
                row.grid(row=idx + 1, column=0, sticky="ew", pady=T.px(self, 2))
                row.grid_columnconfigure(1, weight=1)
                tk.Label(
                    row,
                    text=tr('第 {0} 空', idx + 1),
                    bg=T.BG,
                    fg=T.TEXT,
                    font=T.font(self, 9, "bold"),
                    width=7,
                    anchor="w",
                ).grid(row=0, column=0, sticky="w")
                entry = RoundedEntry(row, width=24, font=T.font(self, 10))
                entry.grid(row=0, column=1, sticky="ew")
                self._cloze_entries.append(entry)
            return
        if question.get("type") == "numeric" and numeric_is_configured(question):
            tolerance = float(question.get("numeric_tolerance") or 0)
            unit = str(question.get("numeric_unit") or "").strip()
            extra = []
            if tolerance > 0:
                extra.append(tr('允许误差 ±{0}', format(tolerance, 'g')))
            if unit:
                extra.append(tr('单位 {0}', unit))
            hint = tr('数值作答（键盘）：揭晓后按绝对误差自动批改')
            if extra:
                hint += " · " + " · ".join(extra)
            tk.Label(
                self.cloze_frame,
                text=hint,
                bg=T.BG,
                fg=T.MUTED,
                font=T.font(self, 9),
                anchor="w",
            ).grid(row=0, column=0, sticky="w", pady=(0, T.px(self, 4)))
            row = tk.Frame(self.cloze_frame, bg=T.BG)
            row.grid(row=1, column=0, sticky="ew", pady=T.px(self, 2))
            row.grid_columnconfigure(1, weight=1)
            tk.Label(
                row,
                text=tr('你的答案'),
                bg=T.BG,
                fg=T.TEXT,
                font=T.font(self, 9, "bold"),
                width=7,
                anchor="w",
            ).grid(row=0, column=0, sticky="w")
            entry = RoundedEntry(row, width=18, font=T.font(self, 10))
            entry.grid(row=0, column=1, sticky="ew")
            self._numeric_entry = entry
            if unit:
                tk.Label(
                    row,
                    text=unit,
                    bg=T.BG,
                    fg=T.MUTED,
                    font=T.font(self, 9),
                ).grid(row=0, column=2, sticky="w", padx=(T.px(self, 6), 0))

    def _load_card(self) -> None:
        if not self.questions:
            return
        question = self._current()
        self.revealed = False
        self._typed_text = None
        self._coverage = None
        self._cloze_result = None
        self._numeric_result = None
        self._set_readonly(self.stem_text, str(question.get("stem") or ""))
        self.progress_label.configure(text=tr('第 {0} / {1} 张', self.index + 1, self.total))
        self._update_meta()
        self._clear_answer()
        # Reset input box + input controls.
        self.answer_input.configure(state="normal")
        self.answer_input.delete("1.0", "end")
        for radio in self.input_radios:
            radio.configure(state="normal")
        self._build_auto_inputs(question)
        if self.mode == "browse":
            self.input_frame.grid_remove()
        else:
            self.input_frame.grid()
            self._apply_input_mode()
        already_rated = self.index in self.ratings
        if already_rated:
            self._cloze_result = self._cloze_results.get(self.index)
            self._numeric_result = self._numeric_results.get(self.index)
        if self.mode == "browse" or already_rated:
            self.revealed = True
            if already_rated:
                self.input_frame.grid_remove()
                for radio in self.input_radios:
                    radio.configure(state="disabled")
            self._render_answer()
        self._update_footer()

    def _update_meta(self) -> None:
        question = self._current()
        parts = [type_display_label(question)]
        chapter = str(question.get("chapter") or "").strip()
        if chapter:
            parts.append(chapter)
        bank = str(question.get("bank_name") or "").strip()
        if bank:
            parts.append(bank)
        progress = question.get("_progress") or {}
        status = str(question.get("_status_label") or "")
        if self.mode != "browse" and status:
            parts.append(tr('状态：{0}', status))
        if self.mode != "browse" and progress.get("review_count"):
            due_text = due_display(progress, cram=self.cram)
            if due_text != "—":
                parts.append(tr('下次复习：{0}', due_text))
        self.meta_label.configure(text="  ·  ".join(part for part in parts if part))

    def _set_readonly(self, widget: tk.Text, text: str) -> None:
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")

    def _clear_answer(self) -> None:
        for child in self.answer_body.winfo_children():
            child.destroy()
        self._wrap_labels = []
        self.answer_scroll.grid_remove()

    def _apply_input_mode(self) -> None:
        if self.mode == "browse" or not self.questions:
            return
        question = self._current()
        if self._has_auto_input(question):
            self.paper_hint_card.grid_remove()
            self.keyboard_frame.grid_remove()
            self.cloze_frame.grid()
            try:
                self.input_controls.pack_forget()
            except Exception:
                pass
            return
        self.cloze_frame.grid_remove()
        try:
            if not self.input_controls.winfo_manager():
                self.input_controls.pack(side="left")
        except Exception:
            pass
        if self.input_var.get() == "keyboard":
            self.paper_hint_card.grid_remove()
            self.keyboard_frame.grid()
        else:
            self.keyboard_frame.grid_remove()
            self.paper_hint_card.grid()
        if self.index in self.ratings or self.revealed:
            for radio in self.input_radios:
                radio.configure(state="disabled")

    def _on_input_mode_changed(self) -> None:
        if self.revealed:
            return
        self._apply_input_mode()

    def _on_hints_changed(self) -> None:
        if self.revealed:
            self._render_answer()

    # ------------------------------------------------------------------
    # Answer rendering
    # ------------------------------------------------------------------

    def _render_answer(self) -> None:
        if not self.revealed:
            self._clear_answer()
            return
        for child in self.answer_body.winfo_children():
            child.destroy()
        self._wrap_labels = []
        question = self._current()
        self.answer_scroll.grid()
        wrap = max(T.px(self, 420), (self.winfo_width() or T.px(self, 960)) - T.px(self, 110))

        heading = tk.Frame(self.answer_body, bg=T.SURFACE)
        heading.pack(fill="x", pady=(0, T.px(self, 4)))
        tk.Label(
            heading, text=tr('参考答案'), bg=T.SURFACE, fg=T.TEXT, font=T.font(self, 11, "bold")
        ).pack(side="left")
        auto_configured = bool(self._cloze_blanks(question)) or (
            question.get("type") == "numeric" and numeric_is_configured(question)
        )
        tk.Label(
            heading,
            text=tr('完整展示 · 客观题自动批改') if auto_configured else tr('完整展示 · 系统不自动判分'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=T.font(self, 8),
        ).pack(side="left", padx=(T.px(self, 8), 0))

        self._render_auto_result(question, wrap)

        reference = str(question.get("reference_answer") or "").strip()
        if reference:
            ref_label = tk.Label(
                self.answer_body,
                text=reference,
                bg=T.SURFACE,
                fg=T.TEXT,
                font=T.content_font(self, 11, reference),
                justify="left",
                anchor="w",
                wraplength=wrap,
            )
            ref_label.pack(fill="x", anchor="w")
            self._wrap_labels.append(ref_label)
        else:
            tk.Label(
                self.answer_body,
                text=tr('原文未提供参考答案。这是一张“无答案卡片”，仍可自评；之后可在主观题页点击“编辑题库…”补充参考答案。'),
                bg=T.WARNING_SOFT,
                fg=T.WARNING,
                font=T.font(self, 10),
                justify="left",
                anchor="w",
                wraplength=wrap,
                padx=T.px(self, 10),
                pady=T.px(self, 8),
            ).pack(fill="x", anchor="w", pady=(T.px(self, 4), T.px(self, 2)))

        analysis = str(question.get("analysis") or "").strip()
        if analysis:
            analysis_label = tk.Label(
                self.answer_body,
                text=tr('解析：') + analysis,
                bg=T.SURFACE,
                fg=T.MUTED,
                font=T.font(self, 9),
                justify="left",
                anchor="w",
                wraplength=wrap,
            )
            analysis_label.pack(fill="x", anchor="w", pady=(T.px(self, 6), 0))
            self._wrap_labels.append(analysis_label)

        points = [point for point in question.get("answer_points") or [] if isinstance(point, dict)]
        show_hints = bool(self.hints_var.get())
        keyboard_coverage = (
            self.mode != "browse"
            and self.input_var.get() == "keyboard"
            and self._typed_text is not None
        )
        if points:
            tk.Frame(self.answer_body, bg=T.BORDER, height=1).pack(fill="x", pady=T.px(self, 10))
            tk.Label(
                self.answer_body,
                text=tr('答案要点与关键词提示'),
                bg=T.SURFACE,
                fg=T.TEXT,
                font=T.font(self, 10, "bold"),
            ).pack(anchor="w")
            tk.Label(
                self.answer_body,
                text=tr('关键词仅供回忆时自查，不等于评分；参考答案始终完整显示在上方。'),
                bg=T.SURFACE,
                fg=T.MUTED,
                font=T.font(self, 8),
                anchor="w",
            ).pack(anchor="w", pady=(T.px(self, 2), T.px(self, 6)))

            coverage = self._coverage if keyboard_coverage else None
            for point_index, point in enumerate(points, start=1):
                block = tk.Frame(self.answer_body, bg=T.SURFACE)
                block.pack(fill="x", pady=(T.px(self, 6), 0))
                point_header = tk.Frame(block, bg=T.SURFACE)
                point_header.pack(fill="x")
                tk.Label(
                    point_header,
                    text=tr('要点 {0}', point_index),
                    bg=T.PRIMARY_SOFT,
                    fg=T.PRIMARY_DARK,
                    font=T.font(self, 8, "bold"),
                    padx=T.px(self, 6),
                    pady=T.px(self, 1),
                ).pack(side="left")
                coverage_entry = None
                if coverage is not None and point_index - 1 < len(coverage):
                    coverage_entry = coverage[point_index - 1]
                if show_hints and coverage_entry and coverage_entry.get("keyword_count", 0) > 0:
                    tk.Label(
                        point_header,
                        text=(
                            tr('已提及 {0} / {1} 个关键词（仅字面提示）', coverage_entry['hit_count'], coverage_entry['keyword_count'])
                        ),
                        bg=T.SURFACE,
                        fg=T.MUTED,
                        font=T.font(self, 8),
                    ).pack(side="left", padx=(T.px(self, 8), 0))
                point_text = str(point.get("text") or "").strip()
                if point_text:
                    label = tk.Label(
                        block,
                        text=point_text,
                        bg=T.SURFACE,
                        fg=T.TEXT,
                        font=T.font(self, 10),
                        justify="left",
                        anchor="w",
                        wraplength=wrap,
                    )
                    label.pack(fill="x", anchor="w", pady=(T.px(self, 2), 0))
                    self._wrap_labels.append(label)
                keywords = [str(keyword) for keyword in point.get("keywords") or [] if str(keyword).strip()]
                if show_hints and keywords:
                    self._render_chips(block, keywords, coverage_entry)

        if show_hints and points and keyboard_coverage:
            tk.Label(
                self.answer_body,
                text=tr('✓ 表示你的作答中出现了该关键词（含用 | 配置的同义写法）；○ 表示没有出现。'),
                bg=T.SURFACE,
                fg=T.MUTED,
                font=T.font(self, 8),
                anchor="w",
                justify="left",
                wraplength=wrap,
            ).pack(fill="x", anchor="w", pady=(T.px(self, 8), 0))

        self.answer_scroll.inner.update_idletasks()
        self.answer_scroll.scroll_top()
        self.answer_scroll.bind_wheel(self.answer_body)

    def _render_auto_result(self, question: dict, wrap: int) -> None:
        blanks = self._cloze_blanks(question)
        numeric_configured = (
            question.get("type") == "numeric" and numeric_is_configured(question)
        )
        if not blanks and not numeric_configured:
            return
        card = make_card(self.answer_body, fill=T.HEADER_BG, outline=T.BORDER, radius=10)
        card.pack(fill="x", anchor="w", pady=(T.px(self, 4), T.px(self, 8)))
        body = tk.Frame(card, bg=T.HEADER_BG)
        body.pack(fill="x", padx=T.px(self, 10), pady=T.px(self, 8))
        inner_wrap = max(T.px(self, 300), wrap - T.px(self, 36))

        def add_label(
            text: str,
            *,
            fg: str = T.TEXT,
            bold: bool = False,
            size: int = 10,
            pady: int = 0,
        ) -> None:
            widget = tk.Label(
                body,
                text=text,
                bg=T.HEADER_BG,
                fg=fg,
                font=T.font(self, size, "bold" if bold else "normal"),
                justify="left",
                anchor="w",
                wraplength=inner_wrap,
            )
            widget.pack(fill="x", anchor="w", pady=(0, T.px(self, pady)) if pady else 0)
            self._wrap_labels.append(widget)

        if blanks:
            results = self._cloze_result if self.mode != "browse" else None
            if results is not None:
                correct_count = sum(1 for item in results if item["correct"])
                all_ok = correct_count == len(results)
                add_label(
                    tr('逐空批改：{0} / {1} 空正确', correct_count, len(results)),
                    fg=T.SUCCESS if all_ok else T.WARNING,
                    bold=True,
                    size=11,
                    pady=2,
                )
                add_label(
                    tr('按规范化字面 / 配置的同义答案比较；仅自动批改填空，参考答案仍完整展示。'),
                    fg=T.MUTED,
                    size=8,
                    pady=4,
                )
                for item in results:
                    if item["correct"]:
                        add_label(
                            tr('第 {0} 空：✓ 正确（{1}）', item['index'], item['user']),
                            fg=T.SUCCESS,
                            pady=1,
                        )
                    else:
                        user = item["user"] or tr('未作答')
                        answers = " / ".join(item["answers"])
                        add_label(
                            tr('第 {0} 空：✗ 你的答案：{1} · 参考答案：{2}', item['index'], user, answers),
                            fg=T.DANGER,
                            pady=1,
                        )
            else:
                add_label(
                    tr('逐空参考答案（B / C 模式下逐空自动批改）'), bold=True, pady=2
                )
                for index, blank in enumerate(blanks, start=1):
                    add_label(tr('第 {0} 空：{1}', index, ' / '.join(blank['answers'])), pady=1)
            return

        result = self._numeric_result if self.mode != "browse" else None
        if result is not None:
            if result["correct"]:
                add_label(tr('数值批改：✓ 正确'), fg=T.SUCCESS, bold=True, size=11, pady=2)
            else:
                add_label(tr('数值批改：✗ 错误'), fg=T.DANGER, bold=True, size=11, pady=2)
                if result.get("parsed_user") is None:
                    detail = tr('你的答案：{0}（无法识别为数字）', result.get('user') or '未作答')
                else:
                    detail = (
                        tr('你的答案：{0} · 参考答案：{1}', result.get('user') or '未作答', result.get('expected_text'))
                    )
                add_label(detail, fg=T.DANGER, pady=2)
            tolerance = float(result.get("tolerance") or 0)
            note = (
                tr('按绝对误差比较（允许误差 ±{0}）', format(tolerance, 'g'))
                if tolerance > 0
                else tr('精确匹配（允许误差 0）')
            )
            add_label(note + tr('；参考答案仍完整展示。'), fg=T.MUTED, size=8, pady=3)
        else:
            add_label(tr('数值参考答案（B / C 模式下自动批改）'), bold=True, pady=2)
            add_label(format_numeric_expected(question), size=11, pady=2)

    def _render_chips(self, parent, keywords: list[str], coverage_entry: dict | None) -> None:
        hit_map: dict[str, bool] = {}
        if coverage_entry:
            hit_map = {
                str(item.get("term")): bool(item.get("hit"))
                for item in coverage_entry.get("hits") or []
            }
        wrap_width = max(T.px(self, 360), (self.winfo_width() or T.px(self, 960)) - T.px(self, 170))
        chip_font = tkfont.Font(font=T.font(self, 9, "bold"))
        row = tk.Frame(parent, bg=T.SURFACE)
        row.pack(fill="x", anchor="w", pady=(T.px(self, 5), 0))
        used = 0
        for keyword in keywords:
            if keyword in hit_map:
                hit = hit_map[keyword]
                text = f"✓ {keyword}" if hit else f"○ {keyword}"
                bg, fg = (T.SUCCESS_SOFT, T.SUCCESS) if hit else (T.HEADER_BG, T.MUTED)
            else:
                text = f"· {keyword}"
                bg, fg = (T.PRIMARY_SOFT, T.PRIMARY_DARK)
            chip_width = chip_font.measure(text) + T.px(self, 18)
            if used and used + chip_width > wrap_width:
                row = tk.Frame(parent, bg=T.SURFACE)
                row.pack(fill="x", anchor="w", pady=(T.px(self, 4), 0))
                used = 0
            tk.Label(
                row,
                text=text,
                bg=bg,
                fg=fg,
                font=T.font(self, 9, "bold"),
                padx=T.px(self, 7),
                pady=T.px(self, 2),
            ).pack(side="left", padx=(0, T.px(self, 6)))
            used += chip_width + T.px(self, 6)

    def _on_resize(self, event) -> None:
        if getattr(event, "widget", None) is not self:
            return
        wrap = max(T.px(self, 420), event.width - T.px(self, 110))
        for label in self._wrap_labels:
            try:
                label.configure(wraplength=wrap)
            except Exception:
                pass
        try:
            self.hint_label.configure(wraplength=max(T.px(self, 320), event.width - T.px(self, 60)))
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _reveal(self) -> None:
        if self.revealed or self.mode == "browse" or self.index in self.ratings:
            return
        question = self._current()
        self.revealed = True
        blanks = self._cloze_blanks(question)
        numeric_configured = (
            question.get("type") == "numeric" and numeric_is_configured(question)
        )
        self._typed_text = None
        self._coverage = None
        if blanks:
            values = [entry.get() for entry in self._cloze_entries]
            self._cloze_result = grade_cloze(blanks, values)
        elif numeric_configured:
            value = self._numeric_entry.get() if self._numeric_entry is not None else ""
            self._numeric_result = grade_numeric(question, value)
        else:
            if self.input_var.get() == "keyboard":
                self._typed_text = self.answer_input.get("1.0", "end-1c")
            points = [
                point for point in question.get("answer_points") or [] if isinstance(point, dict)
            ]
            if self._typed_text is not None and points:
                self._coverage = coverage_for_points(self._typed_text, points)
        self.answer_input.configure(state="disabled")
        for radio in self.input_radios:
            radio.configure(state="disabled")
        self.input_frame.grid_remove()
        self._render_answer()
        self._update_footer()

    def _rate(self, rating: str) -> None:
        if self.mode == "browse" or not self.revealed:
            return
        if self.index in self.ratings or rating not in RATING_LABELS:
            return
        question = self._current()
        if self._cloze_result is not None:
            self._cloze_results[self.index] = self._cloze_result
        if self._numeric_result is not None:
            self._numeric_results[self.index] = self._numeric_result
        try:
            record = self.deck.rate(
                question,
                rating,
                mode=self.mode,
                intervals=self.intervals,
            )
        except Exception as exc:
            dialogs.show_error(tr('保存进度失败'), tr('无法保存自评：{0}', exc), parent=self)
            return
        self.ratings[self.index] = rating
        self.questions[self.index] = merge_progress_into_item(
            question, record, cram=self.cram
        )
        if callable(self.on_change):
            try:
                self.on_change()
            except Exception:
                pass
        if self.index < self.total - 1:
            self.index += 1
            self._load_card()
        else:
            self._update_meta()
            self._update_footer()

    def _prev(self) -> None:
        if self.index > 0:
            self.index -= 1
            self._load_card()

    def _next(self) -> None:
        if self.index < self.total - 1:
            self.index += 1
            self._load_card()

    def _all_done(self) -> bool:
        return bool(self.questions) and all(index in self.ratings for index in range(self.total))

    def _update_footer(self) -> None:
        self.prev_btn.configure(state="normal" if self.index > 0 else "disabled")
        at_end = self.index >= self.total - 1
        self.next_btn.configure(state="disabled" if at_end else "normal")
        if self.mode == "browse":
            self.next_btn.configure(text=tr('下一张 →'))
            self.reveal_btn.pack_forget()
            self.rating_frame.pack_forget()
            self.rated_label.pack_forget()
            self.hint_label.configure(
                text=tr('浏览模式不记录进度 · ← / → 切换卡片 · 空格切换关键词提示')
            )
            return

        rated = self.ratings.get(self.index)
        if rated:
            self.reveal_btn.pack_forget()
            self.rating_frame.pack_forget()
            self.rated_label.configure(
                text=tr('本次已自评：{0}（不重复记录）', tr(RATING_LABELS[rated]))
            )
            self.rated_label.pack(side="right")
        elif self.revealed:
            self.reveal_btn.pack_forget()
            self.rated_label.pack_forget()
            self.rating_frame.pack(side="right")
        else:
            self.rating_frame.pack_forget()
            self.rated_label.pack_forget()
            self.reveal_btn.pack_forget()
            self.reveal_btn.pack(side="right")

        self.next_btn.configure(text=tr('下一张 →') if self.revealed else tr('跳过 →'))
        if self._all_done():
            counts = {key: 0 for key in RATING_ORDER}
            for value in self.ratings.values():
                counts[value] += 1
            self.hint_label.configure(
                text=(
                    tr('本组完成：不会 {0} · 模糊 {1} · 掌握 {2} · 点击右上角“关闭”返回主观题页面', counts['unknown'], counts['fuzzy'], counts['mastered'])
                )
            )
            return
        if rated:
            if at_end:
                self.hint_label.configure(text=tr('最后一张已记录；可点“← 上一张”补做未评的卡片。'))
            else:
                self.hint_label.configure(text=tr('本题本次已记录，点“下一张 →”继续。'))
        elif self.revealed:
            if at_end:
                self.hint_label.configure(text=tr('自评：1 不会 · 2 模糊 · 3 掌握（本题是最后一张）'))
            else:
                self.hint_label.configure(text=tr('自评：1 不会 · 2 模糊 · 3 掌握'))
        elif self._has_auto_input(self._current()):
            self.hint_label.configure(
                text=tr('填写后点右下角「显示参考答案」或按 Ctrl+Enter 自动批改 · ←/→ 跳过')
            )
        else:
            if self.input_var.get() == "keyboard":
                self.hint_label.configure(
                    text=tr('在输入框里作答后，点右下角「显示参考答案」或按 Ctrl+Enter · ←/→ 跳过')
                )
            else:
                self.hint_label.configure(
                    text=tr('先在纸上作答，再点右下角「显示参考答案」或按空格 / 回车 · ←/→ 跳过')
                )

    # ------------------------------------------------------------------
    # Keyboard shortcuts
    # ------------------------------------------------------------------

    def _is_auto_entry_widget(self, widget) -> bool:
        entries = list(self._cloze_entries)
        if self._numeric_entry is not None:
            entries.append(self._numeric_entry)
        return any(getattr(entry, "_entry", None) is widget for entry in entries)

    def _on_key(self, event):
        widget = event.widget
        if widget is self.answer_input or self._is_auto_entry_widget(widget):
            if event.keysym == "Return" and (event.state & 0x4):
                self._reveal()
                return "break"
            return None
        keysym = event.keysym
        if keysym == "Escape":
            self.destroy()
            return "break"
        if keysym in ("space", "Return"):
            if self.mode == "browse":
                if keysym == "space":
                    self._toggle_hints()
                return "break"
            if not self.revealed:
                self._reveal()
            return "break"
        if keysym == "Left":
            self._prev()
            return "break"
        if keysym == "Right":
            self._next()
            return "break"
        if keysym in ("1", "2", "3") and self.mode != "browse" and self.revealed:
            mapping = {"1": "unknown", "2": "fuzzy", "3": "mastered"}
            self._rate(mapping[keysym])
            return "break"
        return None

    def _toggle_hints(self) -> None:
        self.hints_var.set(not self.hints_var.get())
        self._on_hints_changed()
