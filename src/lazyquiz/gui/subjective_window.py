"""Subjective / reference-card study window (A browse, B recall, C 待巩固)."""

from __future__ import annotations

import copy
import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox, ttk

from ..cards import (
    RATING_LABELS,
    RATING_ORDER,
    due_display,
    merge_progress_into_item,
    normalize_intervals,
    type_display_label,
)
from ..reference import coverage_for_points
from . import theme as T
from .study_window import ScrollArea, fit_window
from .theme import apply_icon, make_button, make_card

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

        self.configure(bg=T.BG)
        self.title(title or MODE_TITLES[self.mode])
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
            text=MODE_TITLES[self.mode],
            bg=T.SURFACE,
            fg=T.TEXT,
            font=T.font(self, 14, "bold"),
        )
        self.title_label.pack(side="left", padx=(T.px(self, 8), 0))
        if self.cram:
            tk.Label(
                title_row,
                text="冲刺模式 · 忽略到期日",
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
        make_button(right, "关闭", self.destroy, kind="secondary", size=9, takefocus=0).pack(
            side="left"
        )
        tk.Frame(self, bg=T.BORDER, height=1).grid(row=0, column=0, sticky="sew")

        # Controls (input method + hints) --------------------------------
        controls = tk.Frame(self, bg=T.BG)
        controls.grid(row=1, column=0, sticky="ew", padx=T.px(self, 20), pady=(T.px(self, 10), 0))
        self.input_controls = tk.Frame(controls, bg=T.BG)
        self.input_controls.pack(side="left")
        tk.Label(
            self.input_controls, text="作答方式", bg=T.BG, fg=T.MUTED, font=T.font(self, 9)
        ).pack(side="left", padx=(0, T.px(self, 6)))
        self.input_radios: list[tk.Radiobutton] = []
        for value, label in (("paper", "纸笔（先写在纸上）"), ("keyboard", "键盘（在这里打字）")):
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
            text="显示关键词提示",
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
            stem_inner, text="题目", bg=T.SURFACE, fg=T.MUTED, font=T.font(self, 8, "bold")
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
            text="纸笔模式：先在纸上写下要点，再点击右下角“显示参考答案（空格）”。",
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
            text="你的作答（只在本机用于关键词字面提示，不上传、不判分）",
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
            footer_actions, "← 上一张", self._prev, kind="secondary", size=9, takefocus=0
        )
        self.prev_btn.pack(side="left")
        self.next_btn = make_button(
            footer_actions, "跳过 →", self._next, kind="secondary", size=9, takefocus=0
        )
        self.next_btn.pack(side="left", padx=(T.px(self, 8), 0))

        self.reveal_btn = make_button(
            footer_actions,
            "显示参考答案（空格）",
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
            ("unknown", "不会 (1)"),
            ("fuzzy", "模糊 (2)"),
            ("mastered", "掌握 (3)"),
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
            self.next_btn.configure(text="下一张 →")
        self._apply_input_mode()

    # ------------------------------------------------------------------
    # Card state
    # ------------------------------------------------------------------

    def _current(self) -> dict:
        return self.questions[self.index]

    def _load_card(self) -> None:
        if not self.questions:
            return
        question = self._current()
        self.revealed = False
        self._typed_text = None
        self._coverage = None
        self._set_readonly(self.stem_text, str(question.get("stem") or ""))
        self.progress_label.configure(text=f"第 {self.index + 1} / {self.total} 张")
        self._update_meta()
        self._clear_answer()
        # Reset input box + input controls.
        self.answer_input.configure(state="normal")
        self.answer_input.delete("1.0", "end")
        for radio in self.input_radios:
            radio.configure(state="normal")
        if self.mode == "browse":
            self.input_frame.grid_remove()
        else:
            self.input_frame.grid()
            self._apply_input_mode()
        already_rated = self.index in self.ratings
        if self.mode == "browse" or already_rated:
            self.revealed = True
            if already_rated:
                self.input_frame.grid_remove()
                for radio in self.input_radios:
                    radio.configure(state="disabled")
            self._render_answer()
        self._update_footer()
        self._after_load_focus()

    def _after_load_focus(self) -> None:
        try:
            if (
                self.mode != "browse"
                and self.index not in self.ratings
                and self.input_var.get() == "keyboard"
            ):
                self.answer_input.focus_set()
            else:
                self.focus_set()
        except Exception:
            pass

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
            parts.append(f"状态：{status}")
        if self.mode != "browse" and progress.get("review_count"):
            due_text = due_display(progress, cram=self.cram)
            if due_text != "—":
                parts.append(f"下次复习：{due_text}")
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
        if self.mode == "browse":
            return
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
        self._after_load_focus()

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
            heading, text="参考答案", bg=T.SURFACE, fg=T.TEXT, font=T.font(self, 11, "bold")
        ).pack(side="left")
        tk.Label(
            heading,
            text="完整展示 · 系统不自动判分",
            bg=T.SURFACE,
            fg=T.MUTED,
            font=T.font(self, 8),
        ).pack(side="left", padx=(T.px(self, 8), 0))

        reference = str(question.get("reference_answer") or "").strip()
        if reference:
            ref_label = tk.Label(
                self.answer_body,
                text=reference,
                bg=T.SURFACE,
                fg=T.TEXT,
                font=T.font(self, 11),
                justify="left",
                anchor="w",
                wraplength=wrap,
            )
            ref_label.pack(fill="x", anchor="w")
            self._wrap_labels.append(ref_label)
        else:
            tk.Label(
                self.answer_body,
                text="原文未提供参考答案。这是一张“无答案卡片”，仍可自评；"
                "之后可在主观题页点击“编辑题库…”补充参考答案。",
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
                text="解析：" + analysis,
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
                text="答案要点与关键词提示",
                bg=T.SURFACE,
                fg=T.TEXT,
                font=T.font(self, 10, "bold"),
            ).pack(anchor="w")
            tk.Label(
                self.answer_body,
                text="关键词仅供回忆时自查，不等于评分；参考答案始终完整显示在上方。",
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
                    text=f"要点 {point_index}",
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
                            f"已提及 {coverage_entry['hit_count']} / {coverage_entry['keyword_count']} "
                            "个关键词（仅字面提示）"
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
                text="✓ 表示你的作答中出现了该关键词（含用 | 配置的同义写法）；○ 表示没有出现。",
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
        if self.input_var.get() == "keyboard":
            self._typed_text = self.answer_input.get("1.0", "end-1c")
        else:
            self._typed_text = None
        self.answer_input.configure(state="disabled")
        for radio in self.input_radios:
            radio.configure(state="disabled")
        self.input_frame.grid_remove()
        points = [point for point in question.get("answer_points") or [] if isinstance(point, dict)]
        if self._typed_text is not None and points:
            self._coverage = coverage_for_points(self._typed_text, points)
        else:
            self._coverage = None
        self._render_answer()
        self._update_footer()
        self.focus_set()

    def _rate(self, rating: str) -> None:
        if self.mode == "browse" or not self.revealed:
            return
        if self.index in self.ratings or rating not in RATING_LABELS:
            return
        question = self._current()
        try:
            record = self.deck.rate(
                question,
                rating,
                mode=self.mode,
                intervals=self.intervals,
            )
        except Exception as exc:
            messagebox.showerror("保存进度失败", f"无法保存自评：{exc}", parent=self)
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
            self._after_load_focus()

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
            self.next_btn.configure(text="下一张 →")
            self.reveal_btn.pack_forget()
            self.rating_frame.pack_forget()
            self.rated_label.pack_forget()
            self.hint_label.configure(
                text="浏览模式不记录进度 · ← / → 切换卡片 · 空格切换关键词提示"
            )
            return

        rated = self.ratings.get(self.index)
        if rated:
            self.reveal_btn.pack_forget()
            self.rating_frame.pack_forget()
            self.rated_label.configure(
                text=f"本次已自评：{RATING_LABELS[rated]}（不重复记录）"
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

        self.next_btn.configure(text="下一张 →" if self.revealed else "跳过 →")
        if self._all_done():
            counts = {key: 0 for key in RATING_ORDER}
            for value in self.ratings.values():
                counts[value] += 1
            self.hint_label.configure(
                text=(
                    "本组完成："
                    f"不会 {counts['unknown']} · 模糊 {counts['fuzzy']} · 掌握 {counts['mastered']}"
                    " · 点击右上角“关闭”返回主观题页面"
                )
            )
            return
        if rated:
            if at_end:
                self.hint_label.configure(text="最后一张已记录；可点“← 上一张”补做未评的卡片。")
            else:
                self.hint_label.configure(text="本题本次已记录，点“下一张 →”继续。")
        elif self.revealed:
            if at_end:
                self.hint_label.configure(text="自评：1 不会 · 2 模糊 · 3 掌握（本题是最后一张）")
            else:
                self.hint_label.configure(text="自评：1 不会 · 2 模糊 · 3 掌握")
        else:
            if self.input_var.get() == "keyboard":
                self.hint_label.configure(
                    text="在输入框里作答后，点右下角「显示参考答案」或按 Ctrl+Enter · ←/→ 跳过"
                )
            else:
                self.hint_label.configure(
                    text="先在纸上作答，再点右下角「显示参考答案」或按空格 / 回车 · ←/→ 跳过"
                )

    # ------------------------------------------------------------------
    # Keyboard shortcuts
    # ------------------------------------------------------------------

    def _on_key(self, event):
        widget = event.widget
        if widget is self.answer_input:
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
