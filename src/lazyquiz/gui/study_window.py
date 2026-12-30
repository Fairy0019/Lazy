"""Practice / exam / recitation windows and result / bank-preview dialogs."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..i18n import tr
from ..schema import REFERENCE_TYPES, TYPE_LABELS
from ..study import (
    AUTO_ADVANCE_MODES,
    MODE_LABELS,
    StudyError,
    StudySession,
    display_answer,
    format_duration,
    format_question_text,
    summarize,
)
from . import dialogs
from . import theme as T
from .theme import RoundedCard, apply_icon, bind_click, make_button, make_card, px
from .theme import font as ui_font


def fit_window(window: tk.Misc, width: int, height: int, min_width: int = 760, min_height: int = 520) -> None:
    """Size and center a Toplevel while keeping it inside the screen."""

    screen_w, screen_h = window.winfo_screenwidth(), window.winfo_screenheight()
    target_w = min(px(window, width), max(px(window, min_width), screen_w - px(window, 70)))
    target_h = min(px(window, height), max(px(window, min_height), screen_h - px(window, 100)))
    target_w = min(target_w, screen_w)
    target_h = min(target_h, max(px(window, 420), screen_h - px(window, 50)))
    window.geometry(f"{target_w}x{target_h}")
    window.minsize(min(px(window, min_width), target_w), min(px(window, min_height), target_h))
    try:
        window.update_idletasks()
        left = max(0, (screen_w - target_w) // 2)
        top = max(0, (screen_h - target_h) // 3)
        window.geometry(f"{target_w}x{target_h}+{left}+{top}")
    except Exception:
        pass


class ScrollArea(tk.Frame):
    """A simple vertically scrollable frame."""

    def __init__(self, master, bg: str | None = None) -> None:
        bg = bg or T.SURFACE
        super().__init__(master, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0)
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.vsb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.bind("<Configure>", self._on_canvas)
        self.canvas.bind("<MouseWheel>", self._on_wheel, add="+")
        self.canvas.bind("<Button-4>", lambda _e: self.canvas.yview_scroll(-1, "units"), add="+")
        self.canvas.bind("<Button-5>", lambda _e: self.canvas.yview_scroll(1, "units"), add="+")

    def _on_inner(self, _event=None) -> None:
        try:
            self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        except Exception:
            pass

    def _on_canvas(self, event) -> None:
        try:
            self.canvas.itemconfigure(self._win, width=event.width)
        except Exception:
            pass

    def scroll_top(self) -> None:
        try:
            self.canvas.yview_moveto(0)
        except Exception:
            pass

    def _on_wheel(self, event):
        delta = getattr(event, "delta", 0)
        if delta:
            self.canvas.yview_scroll(int(-delta / 120), "units")
        return "break"

    def bind_wheel(self, widget=None) -> None:
        widget = widget or self.inner
        widget.bind("<MouseWheel>", self._on_wheel, add="+")
        widget.bind("<Button-4>", lambda _e: self.canvas.yview_scroll(-1, "units"), add="+")
        widget.bind("<Button-5>", lambda _e: self.canvas.yview_scroll(1, "units"), add="+")
        for child in widget.winfo_children():
            self.bind_wheel(child)


def _readonly_text(parent, height: int) -> tk.Text:
    widget = tk.Text(
        parent,
        height=height,
        wrap="char",
        font=ui_font(parent, 10),
        bg=T.SURFACE,
        fg=T.TEXT,
        relief="flat",
        bd=0,
        highlightthickness=1,
        highlightbackground=T.BORDER,
        highlightcolor=T.BORDER,
        padx=px(parent, 8),
        pady=px(parent, 6),
        state="disabled",
    )
    return widget


def _set_readonly(widget: tk.Text, text: str) -> None:
    widget.configure(state="normal")
    widget.delete("1.0", "end")
    widget.insert("1.0", text)
    widget.configure(state="disabled")


# ---------------------------------------------------------------------------
# Result window
# ---------------------------------------------------------------------------


class ResultWindow(tk.Toplevel):
    """Summary table + per-question review for an attempt."""

    def __init__(
        self,
        parent,
        items: list[dict],
        *,
        title: str = "",
        elapsed: int | None = None,
        mode: str = "quick",
    ) -> None:
        super().__init__(parent)
        self.items = list(items)
        self.configure(bg=T.BG)
        title = title or tr("练习结果")
        self.title(title)
        apply_icon(self)
        fit_window(self, 1000, 720, 800, 560)
        try:
            self.transient(parent.winfo_toplevel())
        except Exception:
            pass
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        summary = summarize(self.items)
        header = tk.Frame(self, bg=T.BG)
        header.pack(fill="x", padx=px(self, 22), pady=(px(self, 18), px(self, 4)))
        tk.Label(header, text=title, bg=T.BG, fg=T.TEXT, font=ui_font(self, 16, "bold")).pack(side="left")
        info_bits = [tr('答对 {0} / {1}', summary['correct'], summary['total'])]
        if elapsed is not None:
            info_bits.append(tr('用时 {0}', format_duration(elapsed)))
        mode_label = MODE_LABELS.get(mode)
        if mode_label:
            info_bits.append(tr(mode_label))
        tk.Label(
            header,
            text="　·　".join(info_bits),
            bg=T.BG,
            fg=T.MUTED,
            font=ui_font(self, 10),
        ).pack(side="right")

        score_row = tk.Frame(self, bg=T.BG)
        score_row.pack(fill="x", padx=px(self, 22), pady=(px(self, 2), px(self, 8)))
        color = T.SUCCESS if summary["score"] >= 60 else T.DANGER
        tk.Label(
            score_row,
            text=tr('{0} 分', summary['score']),
            bg=T.BG,
            fg=color,
            font=ui_font(self, 26, "bold"),
        ).pack(side="left")
        extras = tr('正确率 {0}%', summary['score'])
        if summary["unanswered"]:
            extras += tr('\u3000·\u3000未作答 {0} 题', summary['unanswered'])
        tk.Label(score_row, text=extras, bg=T.BG, fg=T.MUTED, font=ui_font(self, 10)).pack(
            side="left", padx=(px(self, 14), 0), pady=(px(self, 14), 0)
        )

        card = make_card(self)
        card.pack(fill="both", expand=True, padx=px(self, 22), pady=(0, px(self, 8)))
        tree_frame = tk.Frame(card, bg=T.SURFACE)
        tree_frame.pack(fill="both", expand=True, padx=px(self, 10), pady=px(self, 10))
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)
        columns = ("result", "type", "stem", "your", "correct")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="headings", selectmode="browse")
        for column, heading, width, anchor in (
            ("result", tr('结果'), 54, "center"),
            ("type", tr('题型'), 56, "center"),
            ("stem", tr('题干'), 470, "w"),
            ("your", tr('你的答案'), 110, "center"),
            ("correct", tr('正确答案'), 110, "center"),
        ):
            self.tree.heading(column, text=heading, anchor=anchor)
            self.tree.column(column, width=px(self, width), anchor=anchor, stretch=(column == "stem"))
        self.tree.tag_configure("ok", foreground=T.SUCCESS)
        self.tree.tag_configure("bad", foreground=T.DANGER)
        scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        self.detail = _readonly_text(self, 10)
        self.detail.pack(fill="x", padx=px(self, 22), pady=(px(self, 8), 0))

        bottom = tk.Frame(self, bg=T.BG)
        bottom.pack(fill="x", padx=px(self, 22), pady=px(self, 12))
        make_button(bottom, tr('关闭'), self.destroy, kind="secondary").pack(side="right")

        for index, item in enumerate(self.items):
            correct = bool(item.get("is_correct"))
            qtype = item.get("type", "")
            self.tree.insert(
                "",
                "end",
                iid=str(index),
                tags=("ok" if correct else "bad",),
                values=(
                    "✓" if correct else "✗",
                    tr(TYPE_LABELS.get(qtype, qtype)),
                    " ".join(str(item.get("stem", "")).split())[:70],
                    display_answer(qtype, item.get("user_answer", [])),
                    display_answer(qtype, item.get("answer", [])),
                ),
            )
        # Never auto-select / focus the first row: opening the result window
        # must not make the selection cursor jump.  The user clicks a row.
        if self.items:
            _set_readonly(self.detail, tr('点击上方任意题目查看详情。'))
        else:
            _set_readonly(self.detail, tr('本次没有已提交的作答。'))

    def _on_select(self, _event=None) -> None:
        selection = self.tree.selection()
        if not selection:
            return
        try:
            item = self.items[int(selection[0])]
        except (ValueError, IndexError):
            return
        text = format_question_text(item, user_answer=item.get("user_answer", []))
        prefix = tr('结果：正确') if item.get("is_correct") else tr('结果：错误')
        _set_readonly(self.detail, prefix + "\n\n" + text)

    def destroy(self) -> None:
        try:
            self.grab_release()
        except Exception:
            pass
        super().destroy()


# ---------------------------------------------------------------------------
# Bank preview window
# ---------------------------------------------------------------------------


class BankPreviewWindow(tk.Toplevel):
    """Read-only question list for one bank in the library."""

    def __init__(self, parent, bank) -> None:  # noqa: ANN001 - LoadedBank
        super().__init__(parent)
        self.bank = bank
        self.configure(bg=T.BG)
        self.title(tr('题目预览 · {0}', bank.name))
        apply_icon(self)
        fit_window(self, 980, 680, 780, 520)
        try:
            self.transient(parent.winfo_toplevel())
        except Exception:
            pass
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        head = tk.Frame(self, bg=T.BG)
        head.pack(fill="x", padx=px(self, 18), pady=(px(self, 14), px(self, 8)))
        tk.Label(head, text=bank.name, bg=T.BG, fg=T.TEXT, font=ui_font(self, 14, "bold")).pack(side="left")
        tk.Label(
            head,
            text=tr('共 {0} 题（只读预览）', len(bank.questions)),
            bg=T.BG,
            fg=T.MUTED,
            font=ui_font(self, 10),
        ).pack(side="left", padx=(px(self, 10), 0), pady=(px(self, 6), 0))

        card = make_card(self)
        card.pack(fill="both", expand=True, padx=px(self, 18), pady=(0, px(self, 8)))
        tree_frame = tk.Frame(card, bg=T.SURFACE)
        tree_frame.pack(fill="both", expand=True, padx=px(self, 10), pady=px(self, 10))
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(
            tree_frame, columns=("no", "type", "stem", "answer"), show="headings", selectmode="browse"
        )
        for column, heading, width, anchor in (
            ("no", tr('题号'), 54, "center"),
            ("type", tr('题型'), 56, "center"),
            ("stem", tr('题干'), 560, "w"),
            ("answer", tr('答案'), 100, "center"),
        ):
            self.tree.heading(column, text=heading, anchor=anchor)
            self.tree.column(column, width=px(self, width), anchor=anchor, stretch=(column == "stem"))
        scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.detail = _readonly_text(self, 10)
        self.detail.pack(fill="x", padx=px(self, 18), pady=(px(self, 8), px(self, 2)))
        bottom = tk.Frame(self, bg=T.BG)
        bottom.pack(fill="x", padx=px(self, 18), pady=px(self, 10))
        make_button(bottom, tr('关闭'), self.destroy, kind="secondary").pack(side="right")
        _set_readonly(self.detail, tr('点击上面的题目查看完整内容。'))

        for index, question in enumerate(bank.questions):
            qtype = question.get("type", "")
            if qtype in REFERENCE_TYPES:
                category = str(question.get("category") or "").strip()
                type_text = category or tr(TYPE_LABELS.get(qtype, qtype))
                answer_text = (
                    tr('有参考答案')
                    if str(question.get("reference_answer") or "").strip()
                    else tr('无答案卡片')
                )
            else:
                type_text = tr(TYPE_LABELS.get(qtype, qtype))
                answer_text = display_answer(qtype, question.get("answer", []))
            self.tree.insert(
                "",
                "end",
                iid=str(index),
                values=(
                    str(question.get("no", index + 1)),
                    type_text,
                    " ".join(str(question.get("stem", "")).split())[:72],
                    answer_text,
                ),
            )
        # No grab_set(): opening the preview should not steal keyboard focus.

    def _on_select(self, _event=None) -> None:
        selection = self.tree.selection()
        if not selection:
            return
        try:
            question = self.bank.questions[int(selection[0])]
        except (ValueError, IndexError):
            return
        item = dict(question, bank_name=self.bank.name)
        _set_readonly(self.detail, format_question_text(item))

    def destroy(self) -> None:
        try:
            self.grab_release()
        except Exception:
            pass
        super().destroy()


class ChapterStatsWindow(tk.Toplevel):
    """Read-only latest-attempt accuracy grouped by bank and chapter."""

    def __init__(self, parent, rows: list[dict]) -> None:
        super().__init__(parent)
        self.rows = list(rows)
        self.configure(bg=T.BG)
        self.title(tr('章节统计 · LazyQuiz'))
        apply_icon(self)
        fit_window(self, 780, 560, 620, 420)
        try:
            self.transient(parent.winfo_toplevel())
        except Exception:
            pass
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        head = tk.Frame(self, bg=T.BG)
        head.pack(fill="x", padx=px(self, 20), pady=(px(self, 16), px(self, 8)))
        tk.Label(
            head,
            text=tr('章节统计'),
            bg=T.BG,
            fg=T.TEXT,
            font=ui_font(self, 15, "bold"),
        ).pack(side="left")
        tk.Label(
            head,
            text=tr('按每题最近一次作答统计 · 仅作复习参考'),
            bg=T.BG,
            fg=T.MUTED,
            font=ui_font(self, 9),
        ).pack(side="left", padx=(px(self, 10), 0), pady=(px(self, 4), 0))

        card = make_card(self)
        card.pack(fill="both", expand=True, padx=px(self, 20), pady=(0, px(self, 10)))
        tree_frame = tk.Frame(card, bg=T.SURFACE)
        tree_frame.pack(fill="both", expand=True, padx=px(self, 10), pady=px(self, 10))
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)
        columns = ("bank", "chapter", "total", "correct", "accuracy")
        self.tree = ttk.Treeview(
            tree_frame, columns=columns, show="headings", selectmode="browse"
        )
        for column, heading, width, anchor in (
            ("bank", tr('题库'), 180, "w"),
            ("chapter", tr('章节'), 250, "w"),
            ("total", tr('已练'), 64, "center"),
            ("correct", tr('正确'), 64, "center"),
            ("accuracy", tr('正确率'), 78, "center"),
        ):
            self.tree.heading(column, text=heading, anchor=anchor)
            self.tree.column(
                column,
                width=px(self, width),
                anchor=anchor,
                stretch=(column == "chapter"),
            )
        self.tree.tag_configure("ok", foreground=T.SUCCESS)
        self.tree.tag_configure("bad", foreground=T.WARNING)
        scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")

        for index, row in enumerate(self.rows):
            accuracy = int(row.get("accuracy") or 0)
            self.tree.insert(
                "",
                "end",
                iid=str(index),
                values=(
                    row.get("bank_name") or "—",
                    row.get("chapter") or tr('未分章节'),
                    row.get("total", 0),
                    row.get("correct", 0),
                    f"{accuracy}%",
                ),
                tags=("ok" if accuracy >= 60 else "bad",),
            )

        bottom = tk.Frame(self, bg=T.BG)
        bottom.pack(fill="x", padx=px(self, 20), pady=px(self, 12))
        make_button(bottom, tr('关闭'), self.destroy, kind="secondary").pack(side="right")


# ---------------------------------------------------------------------------
# Study window
# ---------------------------------------------------------------------------


class StudyWindow(tk.Toplevel):
    """One practice / exam / recitation session."""

    def __init__(
        self,
        parent,
        *,
        questions: list[dict],
        mode: str,
        title: str | None = None,
        minutes: int = 0,
        record_mode: str | None = None,
        on_finish=None,
    ) -> None:
        super().__init__(parent)
        self.parent_app = parent
        self.mode = mode
        self.record_mode = record_mode or mode
        self.title_text = title or tr(MODE_LABELS.get(mode, mode))
        self.on_finish = on_finish
        self.study = StudySession(questions, mode, minutes=minutes)
        self.questions = self.study.questions
        self.idx = 0
        self.finished = False
        self._advance_job: str | None = None
        self._tick_job: str | None = None
        self._option_rows: dict[str, dict] = {}
        self._confirm_btn: tk.Button | None = None

        self.configure(bg=T.BG)
        self.title(f"{self.title_text} · LazyQuiz")
        apply_icon(self)
        fit_window(self, 980, 760, 820, 600)
        try:
            self.transient(parent.winfo_toplevel())
        except Exception:
            pass
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._build()
        self._render()
        self._tick()
        try:
            self.grab_set()
        except Exception:
            pass

    # -- construction ------------------------------------------------------

    def _build(self) -> None:
        top = tk.Frame(self, bg=T.BG)
        top.pack(fill="x", padx=px(self, 22), pady=(px(self, 16), px(self, 6)))
        tk.Label(
            top,
            text=self.title_text,
            bg=T.PRIMARY_SOFT,
            fg=T.PRIMARY_DARK,
            font=ui_font(self, 9, "bold"),
            padx=px(self, 9),
            pady=px(self, 3),
        ).pack(side="left")
        self.progress_label = tk.Label(top, text="", bg=T.BG, fg=T.TEXT, font=ui_font(self, 11, "bold"))
        self.progress_label.pack(side="left", padx=(px(self, 12), 0))
        self.timer_label = tk.Label(top, text="", bg=T.BG, fg=T.MUTED, font=ui_font(self, 10, "bold"))
        self.timer_label.pack(side="right")

        self.progress_bar = ttk.Progressbar(
            self, style="Accent.Horizontal.TProgressbar", maximum=max(1, len(self.questions)), value=0
        )
        self.progress_bar.pack(fill="x", padx=px(self, 22), pady=(0, px(self, 10)))

        self.card = make_card(self)
        self.card.pack(fill="both", expand=True, padx=px(self, 22), pady=(0, px(self, 8)))
        self.scroll = ScrollArea(self.card, bg=T.SURFACE)
        self.scroll.pack(fill="both", expand=True, padx=px(self, 14), pady=px(self, 14))

        bottom = tk.Frame(self, bg=T.BG)
        bottom.pack(fill="x", padx=px(self, 22), pady=(px(self, 6), px(self, 16)))
        self.answered_label = tk.Label(bottom, text="", bg=T.BG, fg=T.MUTED, font=ui_font(self, 9))
        self.answered_label.pack(side="left")
        self.end_btn = make_button(bottom, tr('交卷') if self.mode == "exam" else tr('结束'), self._on_end, kind="primary")
        self.end_btn.pack(side="right")
        self.next_btn = make_button(bottom, tr('下一题 →'), self._next, kind="secondary")
        self.next_btn.pack(side="right", padx=(0, px(self, 8)))
        self.prev_btn = make_button(bottom, tr('← 上一题'), self._prev, kind="secondary")
        self.prev_btn.pack(side="right", padx=(0, px(self, 8)))

    # -- rendering ---------------------------------------------------------

    def _cancel_jobs(self) -> None:
        for attr in ("_advance_job", "_tick_job"):
            job = getattr(self, attr)
            if job is not None:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
                setattr(self, attr, None)

    def _render(self) -> None:
        self._cancel_advance()
        self._option_rows = {}
        self._confirm_btn = None
        for child in self.scroll.inner.winfo_children():
            child.destroy()

        question = self.questions[self.idx]
        qtype = question.get("type", "single")
        inner = self.scroll.inner

        head = tk.Frame(inner, bg=T.SURFACE)
        head.pack(fill="x", padx=px(self, 4), pady=(px(self, 4), px(self, 8)))
        tk.Label(
            head,
            text=tr(TYPE_LABELS.get(qtype, qtype)),
            bg=T.PRIMARY_SOFT,
            fg=T.PRIMARY_DARK,
            font=ui_font(self, 9, "bold"),
            padx=px(self, 8),
            pady=px(self, 3),
        ).pack(side="left")
        if question.get("chapter"):
            tk.Label(head, text=question["chapter"], bg=T.SURFACE, fg=T.MUTED, font=ui_font(self, 9)).pack(
                side="left", padx=(px(self, 10), 0)
            )
        if question.get("bank_name"):
            tk.Label(head, text=question["bank_name"], bg=T.SURFACE, fg=T.MUTED, font=ui_font(self, 9)).pack(
                side="right"
            )

        material = str(question.get("material") or "").strip()
        if material:
            material_card = RoundedCard(
                inner, fill=T.HEADER_BG, outline=T.BORDER, radius=10
            )
            material_card.pack(fill="x", padx=px(self, 4), pady=(px(self, 0), px(self, 10)))
            material_pad = tk.Frame(material_card, bg=T.HEADER_BG)
            material_pad.pack(fill="x", padx=px(self, 12), pady=px(self, 9))
            tk.Label(
                material_pad,
                text=tr('材料'),
                bg=T.HEADER_BG,
                fg=T.PRIMARY_DARK,
                font=ui_font(self, 9, "bold"),
                anchor="w",
            ).pack(anchor="w")
            tk.Label(
                material_pad,
                text=material,
                bg=T.HEADER_BG,
                fg=T.TEXT,
                font=T.content_font(self, 10, material),
                wraplength=px(self, 690),
                justify="left",
                anchor="w",
            ).pack(anchor="w", pady=(px(self, 3), 0))

        stem_text = str(question.get("stem", ""))
        tk.Label(
            inner,
            text=stem_text,
            bg=T.SURFACE,
            fg=T.TEXT,
            font=T.content_font(self, 13, stem_text),
            wraplength=px(self, 720),
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=px(self, 4), pady=(px(self, 2), px(self, 10)))

        options_frame = tk.Frame(inner, bg=T.SURFACE)
        options_frame.pack(fill="x", padx=px(self, 4))
        options = question.get("options") or []
        for option in options:
            key = str(option.get("key", "?"))
            row = RoundedCard(options_frame, fill=T.SURFACE, outline=T.BORDER, radius=10, cursor="hand2")
            row.pack(fill="x", pady=px(self, 5))
            key_label = tk.Label(
                row,
                text=key,
                width=2,
                bg=T.PRIMARY_SOFT,
                fg=T.PRIMARY_DARK,
                font=ui_font(self, 10, "bold"),
                padx=px(self, 6),
                pady=px(self, 4),
            )
            key_label.pack(side="left", padx=(px(self, 10), px(self, 6)), pady=px(self, 8))
            option_text = str(option.get("text", ""))
            text_label = tk.Label(
                row,
                text=option_text,
                bg=T.SURFACE,
                fg=T.TEXT,
                font=T.content_font(self, 11, option_text),
                justify="left",
                anchor="w",
                wraplength=px(self, 630),
            )
            text_label.pack(side="left", fill="x", expand=True, padx=(0, px(self, 10)), pady=px(self, 8))
            bind_click(row, lambda k=key: self._on_option_click(k))
            self._option_rows[key] = {"frame": row, "key": key_label, "text": text_label}

        if (
            qtype == "multiple"
            and self.study.is_instant
            and not self.study.is_submitted(self.idx)
        ):
            self._confirm_btn = make_button(
                options_frame, tr('确认作答'), self._confirm_multi, kind="primary", size=9
            )
            self._confirm_btn.pack(anchor="e", pady=(px(self, 8), 0))

        self.feedback_frame = tk.Frame(inner, bg=T.SURFACE)
        self.feedback_frame.pack(fill="x", padx=px(self, 4), pady=(px(self, 10), px(self, 4)))

        session = self.study
        if self.mode == "recite":
            self._apply_feedback_styles(recite=True)
            self._show_feedback(recite=True)
        elif self.mode != "exam" and session.is_submitted(self.idx):
            self._apply_feedback_styles(correct=session.submit_answer(self.idx))
            self._show_feedback(correct=session.submit_answer(self.idx))
        else:
            self._apply_selection_styles()
            if self._confirm_btn is not None:
                self._confirm_btn.configure(state="normal" if session.answer_for(self.idx) else "disabled")

        self._update_nav_labels()
        self.scroll.inner.update_idletasks()
        self.scroll._on_inner()
        self.scroll.scroll_top()
        self.scroll.bind_wheel(self.scroll.inner)

    def _style_option(self, key: str, state: str) -> None:
        row = self._option_rows.get(key)
        if not row:
            return
        palette = {
            "idle": (T.SURFACE, T.BORDER, T.PRIMARY_SOFT, T.PRIMARY_DARK, T.TEXT),
            "selected": (T.SELECT_BG, T.PRIMARY, T.PRIMARY, T.ON_PRIMARY, T.PRIMARY_DARK),
            "correct": (T.SUCCESS_SOFT, T.SUCCESS, T.SUCCESS, T.ON_PRIMARY, T.SUCCESS),
            "wrong": (T.DANGER_SOFT, T.DANGER, T.DANGER, T.ON_PRIMARY, T.DANGER),
            "dim": (T.SURFACE, T.BORDER, T.PRIMARY_SOFT, T.PRIMARY_DARK, T.MUTED),
        }
        bg, border, key_bg, key_fg, text_fg = palette.get(state, palette["idle"])
        row["frame"].configure(bg=bg, highlightbackground=border, highlightcolor=border)
        row["key"].configure(bg=key_bg, fg=key_fg)
        row["text"].configure(bg=bg, fg=text_fg)

    def _apply_selection_styles(self) -> None:
        selected = set(self.study.answer_for(self.idx))
        for key in self._option_rows:
            self._style_option(key, "selected" if key in selected else "idle")

    def _apply_feedback_styles(self, *, correct: bool = False, recite: bool = False) -> None:
        question = self.questions[self.idx]
        expected = set(question.get("answer", []))
        if self.mode == "recite":
            for key in self._option_rows:
                self._style_option(key, "correct" if key in expected else "dim")
            return
        user = set(self.study.answer_for(self.idx))
        for key in self._option_rows:
            if key in expected:
                self._style_option(key, "correct")
            elif key in user:
                self._style_option(key, "wrong")
            else:
                self._style_option(key, "dim")

    def _show_feedback(self, *, correct: bool = False, recite: bool = False) -> None:
        for child in self.feedback_frame.winfo_children():
            child.destroy()
        question = self.questions[self.idx]
        qtype = question.get("type", "")
        if recite:
            text = tr('正确答案：') + display_answer(qtype, question.get("answer", []))
            bg, fg = T.PRIMARY_SOFT, T.PRIMARY_DARK
        elif correct:
            text = tr('回答正确')
            bg, fg = T.SUCCESS_SOFT, T.SUCCESS
        else:
            text = tr('回答错误\u3000正确答案：') + display_answer(qtype, question.get("answer", []))
            bg, fg = T.DANGER_SOFT, T.DANGER
        banner = RoundedCard(self.feedback_frame, fill=bg, outline=bg, radius=10)
        banner.pack(fill="x")
        tk.Label(
            banner,
            text=text,
            bg=bg,
            fg=fg,
            font=ui_font(self, 10, "bold"),
            anchor="w",
            justify="left",
            wraplength=px(self, 660),
        ).pack(fill="x", padx=px(self, 12), pady=(px(self, 8), px(self, 4)))
        if question.get("analysis"):
            tk.Label(
                banner,
                text=tr('解析：') + str(question["analysis"]),
                bg=bg,
                fg=T.TEXT,
                font=ui_font(self, 10),
                anchor="w",
                justify="left",
                wraplength=px(self, 660),
            ).pack(fill="x", padx=px(self, 12), pady=(0, px(self, 8)))
        else:
            banner.pack_configure(pady=(0, 0))

    def _update_nav_labels(self) -> None:
        total = len(self.questions)
        self.progress_label.configure(text=tr('第 {0} / {1} 题', self.idx + 1, total))
        self.progress_bar.configure(maximum=max(1, total), value=self.idx + 1)
        if self.mode == "recite":
            self.answered_label.configure(text=tr('共 {0} 题 · 背题模式不记录成绩', total))
        else:
            self.answered_label.configure(text=tr('已答 {0} / {1}', self.study.answered_count(), total))
        self.prev_btn.configure(state="normal" if self.idx > 0 else "disabled")
        self.next_btn.configure(state="normal" if self.idx < total - 1 else "disabled")

    # -- interaction -------------------------------------------------------

    def _on_option_click(self, key: str) -> None:
        if self.finished or self.mode == "recite":
            return
        session = self.study
        question = self.questions[self.idx]
        qtype = question.get("type", "single")
        if self.mode == "exam":
            try:
                session.choose(self.idx, key, toggle=(qtype == "multiple"))
            except StudyError:
                return
            self._apply_selection_styles()
            self._update_nav_labels()
            return
        if session.is_submitted(self.idx):
            return
        if qtype == "multiple":
            session.choose(self.idx, key, toggle=True)
            self._apply_selection_styles()
            if self._confirm_btn is not None:
                self._confirm_btn.configure(state="normal" if session.answer_for(self.idx) else "disabled")
            self._update_nav_labels()
            return
        session.choose(self.idx, key)
        self._submit_current()

    def _confirm_multi(self) -> None:
        if self.finished or self.study.is_submitted(self.idx):
            return
        if not self.study.answer_for(self.idx):
            dialogs.show_info(tr('提示'), tr('请至少选择一个选项。'), parent=self)
            return
        self._submit_current()

    def _submit_current(self) -> None:
        try:
            correct = self.study.submit_answer(self.idx)
        except StudyError as exc:
            dialogs.show_info(tr('提示'), str(exc), parent=self)
            return
        self._apply_feedback_styles(correct=correct)
        self._show_feedback(correct=correct)
        if self._confirm_btn is not None:
            try:
                self._confirm_btn.destroy()
            except Exception:
                pass
            self._confirm_btn = None
        self._update_nav_labels()
        if self.mode in AUTO_ADVANCE_MODES:
            self._advance_job = self.after(1000, self._auto_advance)

    def _cancel_advance(self) -> None:
        if self._advance_job is not None:
            try:
                self.after_cancel(self._advance_job)
            except Exception:
                pass
            self._advance_job = None

    def _auto_advance(self) -> None:
        self._advance_job = None
        if self.finished:
            return
        if self.idx < len(self.questions) - 1:
            self.idx += 1
            self._render()
            return
        self._finish(save=True)

    def _next(self) -> None:
        if self.finished:
            return
        if self.idx < len(self.questions) - 1:
            self._cancel_advance()
            self.idx += 1
            self._render()

    def _prev(self) -> None:
        if self.finished:
            return
        if self.idx > 0:
            self._cancel_advance()
            self.idx -= 1
            self._render()

    # -- timer -------------------------------------------------------------

    def _tick(self) -> None:
        if self.finished:
            return
        try:
            remaining = self.study.remaining_seconds()
            if remaining is not None:
                if remaining <= 0 or self.study.is_expired():
                    self.timer_label.configure(text=tr('时间到'))
                    self._finish(save=True)
                    return
                self.timer_label.configure(text=tr('剩余 {0}', format_duration(remaining)))
            else:
                self.timer_label.configure(text=tr('用时 {0}', format_duration(self.study.elapsed_seconds())))
        except Exception:
            pass
        self._tick_job = self.after(500, self._tick)

    # -- finishing ---------------------------------------------------------

    def _on_end(self) -> None:
        if self.finished:
            return
        if self.mode == "recite":
            if dialogs.ask_yes_no(tr('结束背题'), tr('确定结束背题吗？'), parent=self):
                self._finish(save=False)
            return
        total = len(self.questions)
        unanswered = total - self.study.answered_count()
        if self.mode == "exam":
            if unanswered and not dialogs.ask_yes_no(
                tr('确认交卷'), tr('还有 {0} 道题未作答，确定交卷吗？', unanswered), parent=self
            ):
                return
            self._finish(save=True)
            return
        if unanswered and not dialogs.ask_yes_no(
            tr('结束练习'),
            tr('还有 {0} 道题未作答，确定结束吗？\n已提交的题目会保存到历史记录与错题本。', unanswered),
            parent=self
        ):
            return
        self._finish(save=True)

    def _finish(self, *, save: bool = True) -> None:
        if self.finished:
            return
        self.finished = True
        self._cancel_jobs()
        elapsed = self.study.elapsed_seconds()
        started_at = self.study.started_at
        items: list[dict] = []
        if save:
            items = self.study.finish()
        try:
            self.grab_release()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass
        if not save or self.on_finish is None or self.mode == "recite":
            return
        bank_names: list[str] = []
        if self.mode == "exam":
            source_questions = self.questions
        else:
            source_questions = []
            submitted_keys = {item.get("qkey") for item in items}
            for question in self.questions:
                if question.get("qkey") in submitted_keys:
                    source_questions.append(question)
        for question in source_questions:
            name = question.get("bank_name") or ""
            if name and name not in bank_names:
                bank_names.append(name)
        meta = {
            "mode": self.mode,
            "record_mode": self.record_mode,
            "title": self.title_text,
            "started_at": started_at,
            "started_iso": started_at.isoformat(timespec="seconds"),
            "elapsed": elapsed,
            "bank_names": bank_names,
        }
        self.on_finish(items, meta)

    def _on_close(self) -> None:
        if self.finished:
            return
        if self.mode == "exam":
            if dialogs.ask_yes_no(tr('退出考试'), tr('确定退出吗？本次考试不会保存。'), parent=self):
                self._finish(save=False)
            return
        if self.mode == "recite":
            if dialogs.ask_yes_no(tr('退出背题'), tr('确定退出背题吗？'), parent=self):
                self._finish(save=False)
            return
        answer = dialogs.ask_yes_no_cancel(
            tr('退出练习'),
            tr('已提交的题目要保存到历史记录与错题本吗？'),
            parent=self,
            yes_label=tr('保存'),
            no_label=tr('不保存'),
            cancel_label=tr('取消'),
        )
        if answer is None:
            return
        self._finish(save=bool(answer))

    def destroy(self) -> None:
        self._cancel_jobs()
        super().destroy()
