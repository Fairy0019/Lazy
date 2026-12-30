"""The sidebar 「主观题」 page: deck overview, A/B/C study modes, export."""

from __future__ import annotations

import datetime as _dt
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from ..cards import (
    SCOPE_ALL,
    SCOPE_DUE,
    SCOPE_NEEDS_WORK,
    SCOPE_NEW,
    build_deck,
    deck_stats,
    due_display,
    filter_deck,
    format_intervals,
    type_display_label,
)
from ..i18n import tr
from ..library import flatten_questions
from ..reference_export import write_export
from ..review import session_from_bank_file
from ..schema import REFERENCE_TYPES
from ..storage import safe_filename
from ..study import ALL_CHAPTERS
from . import dialogs
from . import theme as T
from .subjective_window import SubjectiveCardWindow
from .theme import (
    RoundedButton,
    RoundedCombobox,
    RoundedEntry,
    make_badge,
    make_button,
    make_card,
)

SUBJECTIVE_TYPE_FILTERS: dict[str, str | None] = {
    "全部对照题": None,
    "主观题": "subjective",
    "翻译": "translation",
    "填空": "cloze",
    "数值题": "numeric",
    "对照题": "reference",
}


def _subjective_type_labels() -> list[str]:
    return [tr(key) for key in SUBJECTIVE_TYPE_FILTERS]


def _subjective_type_value(label: object) -> str | None:
    text = str(label or "")
    for key, value in SUBJECTIVE_TYPE_FILTERS.items():
        if text in (key, tr(key)):
            return value
    return None

# Scopes shown as tabs above the card list.
SUBJECTIVE_TABS: tuple[tuple[str, str], ...] = (
    (SCOPE_ALL, "全部卡片"),
    (SCOPE_NEEDS_WORK, "待巩固"),
    (SCOPE_DUE, "今日到期"),
    (SCOPE_NEW, "新卡"),
)

SUBJECTIVE_MODE_DEFS = (
    (
        "browse",
        "A",
        "浏览背诵",
        "题目和参考答案直接看，翻卡浏览；不记录任何进度。",
        "开始 A 浏览",
    ),
    (
        "recall",
        "B",
        "回忆自评",
        "先回忆或作答（纸笔 / 键盘），再看参考答案并自评 不会 / 模糊 / 掌握。",
        "开始 B 回忆",
    ),
    (
        "review",
        "C",
        "待巩固",
        "只练标记为“不会 / 模糊”的卡片；掌握后移出，并按间隔安排下次复习。",
        "开始 C 待巩固",
    ),
)

EXPORT_FORMATS = {
    "md": ("Markdown 卡片", ".md", "Markdown 文件（*.md）"),
    "html": ("可打印 HTML", ".html", "HTML 文件（*.html）"),
    "txt": ("纯文本", ".txt", "文本文件（*.txt）"),
}


def _short(text: object, limit: int = 80) -> str:
    flat = " ".join(str(text or "").split())
    if len(flat) <= limit:
        return flat
    return flat[: limit - 1] + "…"


def _rating_label(rating: object) -> str:
    from ..cards import RATING_LABELS

    return tr(RATING_LABELS.get(str(rating or ""), ""))


class SubjectivePagesMixin:
    """Mixin for :class:`lazyquiz.gui.app.LazyApp` implementing the 主观题 page."""

    # ------------------------------------------------------------------
    # Page construction
    # ------------------------------------------------------------------

    def _build_subjective_page(self) -> tk.Frame:
        page = tk.Frame(self.page_container, bg=T.BG)
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(2, weight=1)
        self._subjective_items: list[dict] = []
        self._subjective_by_key: dict[str, dict] = {}
        self._subjective_scope = SCOPE_ALL
        self._subjective_tree_keys: list[str] = []

        # Toolbar --------------------------------------------------------
        toolbar = tk.Frame(page, bg=T.BG)
        toolbar.grid(row=0, column=0, sticky="ew", padx=T.px(self, 18), pady=(T.px(self, 14), T.px(self, 4)))
        tk.Label(toolbar, text=tr('题库'), bg=T.BG, fg=T.MUTED, font=T.font(self, 9)).pack(side="left")
        self.subjective_bank_var = tk.StringVar(value=tr('全部题库'))
        self.subjective_bank_combo = RoundedCombobox(
            toolbar,
            textvariable=self.subjective_bank_var,
            values=[tr('全部题库')],
            state="readonly",
            width=16,
            font=T.font(self, 9),
        )
        self.subjective_bank_combo.pack(side="left", padx=(T.px(self, 5), T.px(self, 8)))
        self.subjective_bank_combo.bind("<<ComboboxSelected>>", self._on_subjective_filter_changed)
        tk.Label(toolbar, text=tr('题型'), bg=T.BG, fg=T.MUTED, font=T.font(self, 9)).pack(side="left")
        self.subjective_type_var = tk.StringVar(value=tr('全部对照题'))
        self.subjective_type_combo = RoundedCombobox(
            toolbar,
            textvariable=self.subjective_type_var,
            values=_subjective_type_labels(),
            state="readonly",
            width=16,
            font=T.font(self, 9),
        )
        self.subjective_type_combo.pack(side="left", padx=(T.px(self, 5), T.px(self, 8)))
        self.subjective_type_combo.bind("<<ComboboxSelected>>", self._on_subjective_filter_changed)
        tk.Label(toolbar, text=tr('章节'), bg=T.BG, fg=T.MUTED, font=T.font(self, 9)).pack(side="left")
        self.subjective_chapter_var = tk.StringVar(value=tr(ALL_CHAPTERS))
        self.subjective_chapter_combo = RoundedCombobox(
            toolbar,
            textvariable=self.subjective_chapter_var,
            values=[tr(ALL_CHAPTERS)],
            state="readonly",
            width=12,
            font=T.font(self, 9),
        )
        self.subjective_chapter_combo.pack(side="left", padx=(T.px(self, 5), T.px(self, 8)))
        self.subjective_chapter_combo.bind(
            "<<ComboboxSelected>>", self._on_subjective_filter_changed
        )
        tk.Label(toolbar, text=tr('搜索'), bg=T.BG, fg=T.MUTED, font=T.font(self, 9)).pack(side="left")
        self.subjective_search_var = tk.StringVar(value="")
        self.subjective_search_var.trace_add("write", self._on_subjective_filter_changed)
        self.subjective_search_entry = RoundedEntry(
            toolbar, textvariable=self.subjective_search_var, width=10, font=T.font(self, 9)
        )
        self.subjective_search_entry.pack(side="left", padx=(T.px(self, 5), T.px(self, 8)), fill="x", expand=True)
        make_button(toolbar, tr('刷新'), self._refresh_subjective_page, kind="ghost", size=9).pack(side="left")
        make_button(
            toolbar, tr('编辑题库…'), self._on_edit_subjective_bank, kind="secondary", size=9
        ).pack(side="left", padx=(T.px(self, 4), 0))
        self.subjective_export_btn = make_button(
            toolbar,
            tr('导出卡片 ▾'),
            self._on_export_menu_click,
            kind="secondary",
            size=9,
        )
        self.subjective_export_btn.pack(side="left", padx=(T.px(self, 8), 0))
        self._subjective_export_menu = tk.Menu(
            self,
            tearoff=False,
            bg=T.SURFACE,
            fg=T.TEXT,
            activebackground=T.PRIMARY_SOFT,
            activeforeground=T.PRIMARY_DARK,
            font=T.font(self, 9),
        )
        self._subjective_export_menu.add_command(
            label=tr("Markdown（.md）"), command=lambda: self._on_export_subjective("md")
        )
        self._subjective_export_menu.add_command(
            label=tr('可打印 HTML（.html）'), command=lambda: self._on_export_subjective("html")
        )
        self._subjective_export_menu.add_command(
            label=tr('纯文本（.txt）'), command=lambda: self._on_export_subjective("txt")
        )

        # Mode cards -----------------------------------------------------
        modes_frame = tk.Frame(page, bg=T.BG)
        modes_frame.grid(row=1, column=0, sticky="ew", padx=T.px(self, 12), pady=(T.px(self, 4), T.px(self, 6)))
        for column in range(3):
            modes_frame.grid_columnconfigure(column, weight=1, uniform="subj_mode")
        for index, (mode, badge, title, desc, action) in enumerate(SUBJECTIVE_MODE_DEFS):
            card = make_card(modes_frame)
            card.grid(row=0, column=index, sticky="nsew", padx=T.px(self, 6), pady=T.px(self, 2))
            inner = tk.Frame(card, bg=T.SURFACE)
            inner.pack(fill="both", expand=True, padx=T.px(self, 12), pady=T.px(self, 9))
            top = tk.Frame(inner, bg=T.SURFACE)
            top.pack(fill="x")
            make_badge(
                top,
                badge,
                T.PRIMARY_SOFT,
                T.PRIMARY_DARK,
                size=30,
                radius=8,
                font=T.font(self, 11, "bold"),
            ).pack(side="left")
            tk.Label(top, text=tr(title), bg=T.SURFACE, fg=T.TEXT, font=T.font(self, 11, "bold")).pack(
                side="left", padx=(T.px(self, 8), 0)
            )
            tk.Label(
                inner,
                text=tr(desc),
                bg=T.SURFACE,
                fg=T.MUTED,
                font=T.font(self, 9),
                justify="left",
                anchor="w",
                wraplength=T.px(self, 340),
            ).pack(fill="x", anchor="w", pady=(T.px(self, 4), T.px(self, 6)))
            make_button(
                inner,
                tr(action),
                lambda value=mode: self._on_start_subjective_mode(value),
                kind="primary" if mode == "recall" else "secondary",
                size=9,
            ).pack(anchor="w")

        # Deck card ------------------------------------------------------
        card = make_card(page)
        card.grid(row=2, column=0, sticky="nsew", padx=T.px(self, 18), pady=(0, T.px(self, 14)))
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(1, weight=1)

        head = tk.Frame(card, bg=T.SURFACE)
        head.grid(row=0, column=0, sticky="ew", padx=T.px(self, 12), pady=(T.px(self, 9), T.px(self, 3)))
        tabs = tk.Frame(head, bg=T.SURFACE)
        tabs.pack(side="left")
        self.subjective_tab_buttons: dict[str, RoundedButton] = {}
        for scope, label in SUBJECTIVE_TABS:
            button = RoundedButton(
                tabs,
                text=tr(label),
                command=lambda value=scope: self._set_subjective_scope(value),
                bg=T.SURFACE,
                fg=T.MUTED,
                activebackground=T.HOVER_BG,
                activeforeground=T.PRIMARY_DARK,
                font=T.font(self, 10),
                padx=T.px(self, 10),
                pady=T.px(self, 5),
                radius=8,
                cursor="hand2",
            )
            button.pack(side="left", padx=(0, T.px(self, 4)))
            self.subjective_tab_buttons[scope] = button
        self.subjective_stats_label = tk.Label(
            head, text="", bg=T.SURFACE, fg=T.MUTED, font=T.font(self, 9)
        )
        self.subjective_stats_label.pack(side="right")

        # Master-detail body: compact card list on the left, spacious
        # reference-answer panel on the right.
        body = tk.Frame(card, bg=T.SURFACE)
        body.grid(
            row=1,
            column=0,
            sticky="nsew",
            padx=T.px(self, 10),
            pady=(T.px(self, 4), T.px(self, 10)),
        )
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=3, minsize=T.px(self, 360))
        body.grid_columnconfigure(1, weight=0, minsize=1)
        body.grid_columnconfigure(2, weight=2, minsize=T.px(self, 320))

        tree_frame = tk.Frame(body, bg=T.SURFACE)
        tree_frame.grid(row=0, column=0, sticky="nsew")
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)
        columns = ("status", "type", "stem", "due")
        self.subjective_tree = ttk.Treeview(
            tree_frame, columns=columns, show="headings", selectmode="browse", height=10
        )
        for column, heading, width, anchor in (
            ("status", tr('状态'), 70, "center"),
            ("type", tr('题型'), 82, "center"),
            ("stem", tr('题干'), 280, "w"),
            ("due", tr('下次复习'), 104, "center"),
        ):
            self.subjective_tree.heading(column, text=heading, anchor=anchor)
            self.subjective_tree.column(
                column,
                width=T.px(self, width),
                anchor=anchor,
                stretch=(column == "stem"),
                minwidth=T.px(self, 56),
            )
        self.subjective_tree.tag_configure("warn", foreground=T.WARNING)
        self.subjective_tree.tag_configure("ok", foreground=T.SUCCESS)
        self.subjective_tree.tag_configure("muted", foreground=T.MUTED)
        self.subjective_tree.tag_configure("normal", foreground=T.TEXT)
        tree_scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.subjective_tree.yview)
        self.subjective_tree.configure(yscrollcommand=tree_scroll.set)
        self.subjective_tree.grid(row=0, column=0, sticky="nsew")
        tree_scroll.grid(row=0, column=1, sticky="ns")
        self.subjective_tree.bind("<<TreeviewSelect>>", self._on_subjective_select)
        self.subjective_tree.bind("<Double-1>", self._on_subjective_open_selected)

        tk.Frame(body, bg=T.BORDER, width=1).grid(
            row=0, column=1, sticky="ns", padx=T.px(self, 10)
        )

        self._subjective_detail_qkey: str | None = None
        detail_card = make_card(body, fill=T.HEADER_BG, outline=T.BORDER, radius=12)
        detail_card.grid(row=0, column=2, sticky="nsew")
        self._subjective_detail_card = detail_card
        detail = tk.Frame(detail_card, bg=T.HEADER_BG)
        detail.pack(fill="both", expand=True, padx=T.px(self, 14), pady=T.px(self, 12))
        detail.grid_columnconfigure(0, weight=1)
        detail.grid_rowconfigure(4, weight=1)

        detail_top = tk.Frame(detail, bg=T.HEADER_BG)
        detail_top.grid(row=0, column=0, sticky="ew")
        self.subjective_detail_status = tk.Label(
            detail_top,
            text="",
            bg=T.HEADER_BG,
            fg=T.MUTED,
            font=T.font(self, 9, "bold"),
            anchor="w",
        )
        self.subjective_detail_status.pack(side="left")
        self.subjective_detail_due = tk.Label(
            detail_top,
            text="",
            bg=T.HEADER_BG,
            fg=T.MUTED,
            font=T.font(self, 8),
            anchor="e",
        )
        self.subjective_detail_due.pack(side="right")

        self.subjective_detail_title = tk.Label(
            detail,
            text="",
            bg=T.HEADER_BG,
            fg=T.TEXT,
            font=T.font(self, 12, "bold"),
            anchor="w",
            justify="left",
            wraplength=T.px(self, 320),
        )
        self.subjective_detail_title.grid(row=1, column=0, sticky="ew", pady=(T.px(self, 4), T.px(self, 2)))
        self.subjective_detail_meta = tk.Label(
            detail,
            text="",
            bg=T.HEADER_BG,
            fg=T.MUTED,
            font=T.font(self, 9),
            anchor="w",
            justify="left",
            wraplength=T.px(self, 320),
        )
        self.subjective_detail_meta.grid(row=2, column=0, sticky="ew")

        answer_head = tk.Frame(detail, bg=T.HEADER_BG)
        answer_head.grid(row=3, column=0, sticky="ew", pady=(T.px(self, 10), T.px(self, 4)))
        tk.Label(
            answer_head, text=tr('参考答案'), bg=T.HEADER_BG, fg=T.TEXT, font=T.font(self, 10, "bold")
        ).pack(side="left")
        tk.Label(
            answer_head,
            text=tr('完整展示 · 不自动判分'),
            bg=T.HEADER_BG,
            fg=T.MUTED,
            font=T.font(self, 8),
        ).pack(side="left", padx=(T.px(self, 8), 0))

        answer_frame = tk.Frame(detail, bg=T.HEADER_BG)
        answer_frame.grid(row=4, column=0, sticky="nsew")
        answer_frame.grid_rowconfigure(0, weight=1)
        answer_frame.grid_columnconfigure(0, weight=1)
        self.subjective_detail_answer = tk.Text(
            answer_frame,
            height=6,
            wrap="char",
            font=T.font(self, 10),
            bg=T.HEADER_BG,
            fg=T.TEXT,
            relief="flat",
            bd=0,
            highlightthickness=0,
            padx=0,
            pady=T.px(self, 2),
            spacing1=T.px(self, 2),
            spacing3=T.px(self, 4),
            state="disabled",
            cursor="arrow",
        )
        self.subjective_detail_answer.grid(row=0, column=0, sticky="nsew")
        answer_scroll = ttk.Scrollbar(
            answer_frame, orient="vertical", command=self.subjective_detail_answer.yview
        )
        self.subjective_detail_answer.configure(yscrollcommand=answer_scroll.set)
        answer_scroll.grid(row=0, column=1, sticky="ns")

        actions = tk.Frame(detail, bg=T.HEADER_BG)
        actions.grid(row=5, column=0, sticky="ew", pady=(T.px(self, 8), 0))
        self.subjective_detail_browse_btn = make_button(
            actions,
            tr('A 浏览'),
            lambda: self._on_subjective_start_from_detail("browse"),
            kind="secondary",
            size=8,
        )
        self.subjective_detail_browse_btn.pack(side="right", padx=(T.px(self, 6), 0))
        self.subjective_detail_recall_btn = make_button(
            actions,
            tr('B 从这张回忆'),
            lambda: self._on_subjective_start_from_detail("recall"),
            kind="primary",
            size=8,
        )
        self.subjective_detail_recall_btn.pack(side="right")
        tk.Label(
            actions,
            text=tr('双击列表也可开始'),
            bg=T.HEADER_BG,
            fg=T.MUTED,
            font=T.font(self, 8),
        ).pack(side="left")

        detail_card.bind(
            "<Configure>",
            lambda event: self._resize_subjective_detail(max(T.px(self, 180), event.width - T.px(self, 30))),
            add="+",
        )
        self._show_subjective_detail(None)
        self._update_subjective_tabs()
        return page

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _resize_subjective_detail(self, width: int) -> None:
        for attr in ("subjective_detail_title", "subjective_detail_meta"):
            widget = getattr(self, attr, None)
            if widget is not None:
                try:
                    widget.configure(wraplength=width)
                except Exception:
                    pass

    def _set_subjective_answer_text(self, text: str) -> None:
        widget = self.subjective_detail_answer
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")
        widget.yview_moveto(0)

    def _show_subjective_detail(self, item: dict | None) -> None:
        if item is None:
            self._subjective_detail_qkey = None
            self.subjective_detail_status.configure(text=tr('未选择卡片'), fg=T.MUTED)
            self.subjective_detail_due.configure(text="")
            self.subjective_detail_title.configure(text=tr('选择左侧卡片查看参考答案'))
            self.subjective_detail_meta.configure(text=tr('单击查看 · 双击从该卡开始回忆自评'))
            self._set_subjective_answer_text(
                tr('点击左侧任意一张卡片，这里会完整显示题干和参考答案。\n\nA 浏览不记录进度；B 回忆用「不会 / 模糊 / 掌握」自评；C 只练待巩固卡片。')
            )
            self.subjective_detail_recall_btn.configure(state="disabled")
            self.subjective_detail_browse_btn.configure(state="disabled")
            return

        cram = bool(self.settings.subjective_cram)
        progress = item.get("_progress") or {}
        status = str(item.get("_status") or "")
        status_fg = {
            "needs_work": T.WARNING,
            "due": T.WARNING,
            "scheduled": T.SUCCESS,
            "new": T.MUTED,
        }.get(status, T.MUTED)
        self._subjective_detail_qkey = str(item.get("qkey") or "")
        self.subjective_detail_status.configure(
            text=f"{item.get('_status_label', '')} · {type_display_label(item)}",
            fg=status_fg,
        )
        if progress.get("review_count") or progress.get("needs_work"):
            self.subjective_detail_due.configure(
                text=tr('下次复习：{0}', due_display(progress, cram=cram))
            )
        else:
            self.subjective_detail_due.configure(text=tr('尚未学习'))

        meta_parts: list[str] = []
        if item.get("bank_name"):
            meta_parts.append(str(item["bank_name"]))
        if item.get("chapter"):
            meta_parts.append(str(item["chapter"]))
        if progress.get("review_count"):
            rating = _rating_label(progress.get("last_rating"))
            text = tr('已复习 {0} 次', int(progress.get('review_count') or 0))
            if rating:
                text += tr(' · 上次：{0}', rating)
            meta_parts.append(text)
        self.subjective_detail_title.configure(text=str(item.get("stem") or ""))
        self.subjective_detail_meta.configure(text="  ·  ".join(meta_parts))
        reference = str(item.get("reference_answer") or "").strip()
        if reference:
            answer_text = reference
        else:
            answer_text = (
                tr('原文未提供参考答案。\n\n这是一张无答案卡片；可点击上方“编辑题库…”补充参考答案，仍然可以在 A / B / C 中使用。')
            )
        self._set_subjective_answer_text(answer_text)
        self.subjective_detail_recall_btn.configure(state="normal")
        self.subjective_detail_browse_btn.configure(state="normal")

    def _on_subjective_start_from_detail(self, mode: str) -> None:
        qkey = getattr(self, "_subjective_detail_qkey", None)
        if not qkey:
            return
        keys = [str(item.get("qkey") or "") for item in self._subjective_items]
        if qkey not in keys:
            return
        self._open_subjective_window(mode, self._subjective_items, start_index=keys.index(qkey))

    def _all_reference_questions(self) -> list[dict]:
        return [
            question
            for question in flatten_questions(self.banks)
            if question.get("type") in REFERENCE_TYPES
        ]

    def _refresh_subjective_chapters(self) -> None:
        if not hasattr(self, "subjective_chapter_combo"):
            return
        bank_name = self.subjective_bank_var.get().strip()
        questions = self._all_reference_questions()
        if bank_name not in ("", tr('全部题库')):
            questions = [q for q in questions if str(q.get("bank_name") or "") == bank_name]
        chapters: list[str] = []
        for question in questions:
            chapter = str(question.get("chapter") or "").strip()
            if chapter and chapter not in chapters:
                chapters.append(chapter)
        values = [tr(ALL_CHAPTERS), *chapters]
        try:
            self.subjective_chapter_combo.configure(values=values)
            if self.subjective_chapter_var.get() not in values:
                self.subjective_chapter_var.set(tr(ALL_CHAPTERS))
        except Exception:
            pass

    def _collect_subjective_deck(self, scope: str, *, now=None) -> tuple[list[dict], list[dict]]:
        """Return ``(base_items, scoped_items)`` for the current filters/search."""

        moment = now or _dt.datetime.now()
        cram = bool(self.settings.subjective_cram)
        bank_name = self.subjective_bank_var.get().strip()
        bank_filter = None if bank_name in ("", tr('全部题库')) else bank_name
        type_filter = _subjective_type_value(self.subjective_type_var.get())
        try:
            progress = self.subjective_deck.all_progress()
        except Exception:
            progress = {}
        base = build_deck(
            self._all_reference_questions(),
            progress,
            bank_filter=bank_filter,
            type_filter=type_filter,
            scope=SCOPE_ALL,
            now=moment,
            cram=cram,
        )
        chapter = self.subjective_chapter_var.get().strip()
        if chapter and chapter != tr(ALL_CHAPTERS):
            base = [
                item for item in base if str(item.get("chapter") or "").strip() == chapter
            ]
        needle = self.subjective_search_var.get().strip().lower()
        if needle:
            base = [
                item
                for item in base
                if needle
                in " ".join(
                    [
                        str(item.get("stem") or ""),
                        str(item.get("chapter") or ""),
                        str(item.get("category") or ""),
                        str(item.get("reference_answer") or ""),
                        str(item.get("bank_name") or ""),
                    ]
                ).lower()
            ]
        return base, filter_deck(base, scope, now=moment, cram=cram)

    def _update_subjective_tabs(self, stats: dict[str, int] | None = None) -> None:
        if not hasattr(self, "subjective_tab_buttons"):
            return
        labels = dict(SUBJECTIVE_TABS)
        cram = bool(self.settings.subjective_cram)
        if stats:
            counts = {
                SCOPE_ALL: stats.get("total", 0),
                SCOPE_NEEDS_WORK: stats.get("needs_work", 0),
                SCOPE_DUE: stats.get("total", 0) if cram else stats.get("due", 0),
                SCOPE_NEW: stats.get("new", 0),
            }
        else:
            counts = {}
        for scope, button in self.subjective_tab_buttons.items():
            text = tr(labels[scope])
            if stats and scope == SCOPE_DUE and cram:
                text = tr('今日到期（冲刺=全部）')
            if stats:
                text = f"{text} {counts.get(scope, 0)}"
            active = scope == self._subjective_scope
            button.configure(
                text=text,
                bg=T.PRIMARY_SOFT if active else T.SURFACE,
                fg=T.PRIMARY_DARK if active else T.MUTED,
                activebackground=T.PRIMARY_SOFT if active else T.HOVER_BG,
                activeforeground=T.PRIMARY_DARK if active else T.TEXT,
                font=T.font(self, 10, "bold") if active else T.font(self, 10),
            )

    # ------------------------------------------------------------------
    # Refresh / filtering
    # ------------------------------------------------------------------

    def _refresh_subjective_page(self) -> None:
        self._reload_library()
        bank_names = [tr('全部题库')]
        for bank in self.banks:
            if bank.name not in bank_names:
                bank_names.append(bank.name)
        self.subjective_bank_combo.configure(values=bank_names)
        if self.subjective_bank_var.get() not in bank_names:
            self.subjective_bank_var.set(tr('全部题库'))
        type_labels = _subjective_type_labels()
        self.subjective_type_combo.configure(values=type_labels)
        if self.subjective_type_var.get() not in type_labels:
            self.subjective_type_var.set(tr('全部对照题'))
        self._refresh_subjective_chapters()
        self._refresh_subjective_deck()

    def _refresh_subjective_deck(self) -> None:
        if not hasattr(self, "subjective_tree"):
            return
        selected = self.subjective_tree.selection()
        selected_key = selected[0] if selected else ""
        if self._subjective_scope not in dict(SUBJECTIVE_TABS):
            self._subjective_scope = SCOPE_ALL
        now = _dt.datetime.now()
        base, items = self._collect_subjective_deck(self._subjective_scope, now=now)
        # Tab counts always show real overdue cards; in cram mode the "今日
        # 到期" tab intentionally lists all cards (due dates are ignored).
        stats = deck_stats(base, now=now, cram=False)
        self._subjective_items = items
        self._subjective_by_key = {str(item["qkey"]): item for item in items}
        tree = self.subjective_tree
        tree.delete(*tree.get_children())
        cram = bool(self.settings.subjective_cram)
        for item in items:
            qkey = str(item["qkey"])
            progress = item.get("_progress") or {}
            status = str(item.get("_status") or "")
            if status == "needs_work":
                tag = "warn"
            elif status == "due":
                tag = "warn"
            elif status == "new":
                tag = "muted"
            else:
                tag = "ok"
            due_text = "—" if not progress.get("review_count") and not progress.get("needs_work") else due_display(progress, cram=cram)
            tree.insert(
                "",
                "end",
                iid=qkey,
                values=(
                    item.get("_status_label", ""),
                    type_display_label(item),
                    _short(item.get("stem"), 52),
                    due_text,
                ),
                tags=(tag,),
            )
        self._update_subjective_tabs(stats)
        if cram:
            stats_text = (
                tr('共 {0} 张 · 待巩固 {1} · 新卡 {2} · 冲刺模式（忽略到期日）', stats['total'], stats['needs_work'], stats['new'])
            )
        else:
            stats_text = (
                tr('共 {0} 张 · 待巩固 {1} · 今日到期 {2} · 新卡 {3} · 间隔 {4} 天', stats['total'], stats['needs_work'], stats['due'], stats['new'], format_intervals(self.settings.subjective_intervals))
            )
        self.subjective_stats_label.configure(text=stats_text)
        if selected_key and selected_key in tree.get_children():
            tree.selection_set(selected_key)
            tree.focus(selected_key)
            tree.see(selected_key)
            self._show_subjective_detail(self._subjective_by_key.get(selected_key))
        else:
            self._show_subjective_detail(None)

    def _on_subjective_filter_changed(self, *_args) -> None:
        if getattr(self, "_loading", False) or not hasattr(self, "subjective_tree"):
            return
        self._refresh_subjective_chapters()
        self._refresh_subjective_deck()

    def _set_subjective_scope(self, scope: str) -> None:
        if scope not in dict(SUBJECTIVE_TABS):
            return
        self._subjective_scope = scope
        self._refresh_subjective_deck()

    def _on_subjective_select(self, _event=None) -> None:
        selection = self.subjective_tree.selection()
        if not selection:
            return
        item = self._subjective_by_key.get(selection[0])
        if item is not None:
            self._show_subjective_detail(item)

    # ------------------------------------------------------------------
    # Starting study windows
    # ------------------------------------------------------------------

    def _on_start_subjective_mode(self, mode: str) -> None:
        scope = SCOPE_NEEDS_WORK if mode == "review" else self._subjective_scope
        _base, items = self._collect_subjective_deck(scope)
        if not items:
            if mode == "review":
                dialogs.show_info(
                    tr('待巩固里还没有卡片'),
                    tr('先在 B 回忆自评中把“不会”或“模糊”的卡片标出来，它们会进入待巩固。'),
                    parent=self,
                )
            else:
                dialogs.show_info(tr('提示'), tr('当前筛选条件下没有可学习的卡片。'), parent=self)
            return
        self._open_subjective_window(mode, items)

    def _on_subjective_open_selected(self, _event=None) -> None:
        selection = self.subjective_tree.selection()
        if not selection:
            return
        keys = [str(item["qkey"]) for item in self._subjective_items]
        if selection[0] not in keys:
            return
        self._open_subjective_window(
            "recall", self._subjective_items, start_index=keys.index(selection[0])
        )

    def _open_subjective_window(
        self, mode: str, items: list[dict], *, start_index: int = 0
    ) -> None:
        if not items:
            return
        existing = getattr(self, "_subjective_window", None)
        if existing is not None:
            try:
                if existing.winfo_exists():
                    dialogs.show_info(
                        tr('提示'), tr('已有一个主观题窗口正在运行，请先完成或关闭它。'), parent=self
                    )
                    existing.lift()
                    return
            except Exception:
                pass
        try:
            self.focus_set()
        except Exception:
            pass
        self._subjective_window = SubjectiveCardWindow(
            self,
            questions=items,
            mode=mode,
            deck=self.subjective_deck,
            intervals=self.settings.subjective_intervals,
            cram=bool(self.settings.subjective_cram),
            on_change=self._on_subjective_cards_changed,
            start_index=start_index,
        )

    def _on_subjective_cards_changed(self) -> None:
        if getattr(self, "current_page", "") == "subjective" and hasattr(self, "subjective_tree"):
            try:
                if self.winfo_exists():
                    self._refresh_subjective_deck()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Editing a saved library bank (e.g. filling no-answer cards later)
    # ------------------------------------------------------------------

    def _subjective_edit_target(self) -> Path | None:
        selection = self.subjective_tree.selection()
        if selection:
            item = self._subjective_by_key.get(selection[0])
            if item is not None and item.get("bank_file"):
                candidate = self.library.banks_dir / str(item["bank_file"])
                if candidate.exists():
                    return candidate
        bank_name = self.subjective_bank_var.get().strip()
        if bank_name not in ("", tr('全部题库')):
            for bank in self.banks:
                if bank.name == bank_name:
                    return bank.path
        if len(self.banks) == 1:
            return self.banks[0].path
        return None

    def _on_edit_subjective_bank(self) -> None:
        target = self._subjective_edit_target()
        if target is None:
            dialogs.show_info(
                tr('请选择题库'),
                tr('请先在左上角“题库”下拉框选择一个题库，或在列表中选中一张卡片，再点击“编辑题库…”。'),
                parent=self,
            )
            return
        if not self._confirm_discard():
            return
        try:
            session = session_from_bank_file(target)
        except Exception as exc:
            dialogs.show_error(tr('无法编辑题库'), tr('无法读取题库文件：\n{0}', exc), parent=self)
            return
        self.session = session
        self.current_index = -1
        self._loading = True
        try:
            self.name_var.set(session.name)
        finally:
            self._loading = False
        self._populate_question_tree()
        self._reset_filters()
        self._populate_question_tree()
        self._refresh_all()
        self._show_editor()
        self.show_page("review")
        first_reference = next(
            (i for i, q in enumerate(session.questions) if q.type in REFERENCE_TYPES),
            0,
        )
        self._select_question(first_reference, reset_filters=True)
        self._set_status(
            tr('正在编辑本地题库 {0} · 修改后点击右上角“保存为 JSON…”覆盖原文件即可生效', target.name)
        )

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------

    def _on_export_menu_click(self) -> None:
        menu = getattr(self, "_subjective_export_menu", None)
        button = getattr(self, "subjective_export_btn", None)
        if menu is None or button is None:
            return
        try:
            x = button.winfo_rootx()
            y = button.winfo_rooty() + button.winfo_height() + 2
            menu.tk_popup(x, y)
        finally:
            try:
                menu.grab_release()
            except Exception:
                pass

    def _on_export_subjective(self, fmt: str) -> None:
        if fmt not in EXPORT_FORMATS:
            return
        items = list(getattr(self, "_subjective_items", []))
        if not items:
            dialogs.show_info(tr('提示'), tr('当前列表没有可导出的卡片。'), parent=self)
            return
        label, extension, pattern = EXPORT_FORMATS[fmt]
        label = tr(label)
        bank_name = self.subjective_bank_var.get().strip()
        title = tr('主观题卡片') if bank_name in ("", tr('全部题库')) else tr('{0} · 主观题卡片', bank_name)
        default_name = safe_filename(title) + extension
        path = dialogs.ask_save_file(
            self,
            tr('导出主观题卡片（{0}）', label),
            initialdir=str(Path.home() / "Desktop"),
            initialfile=default_name,
            defaultextension=extension,
            filetypes=[(tr(pattern), f"*{extension}"), (tr('所有文件'), "*.*")],
        )
        if not path:
            return
        target = Path(path)
        if not target.suffix:
            target = target.with_suffix(extension)
        try:
            saved = write_export(items, target, fmt=fmt, title=title)
        except OSError as exc:
            dialogs.show_error(tr('导出失败'), tr('无法写入文件：\n{0}', exc), parent=self)
            return
        extra = tr('\n\nHTML 文件可直接在浏览器中打印或另存为 PDF。') if fmt == "html" else ""
        dialogs.show_info(
            tr('导出成功'),
            tr('已导出 {0} 张卡片（{1}）：\n{2}{3}', len(items), label, saved, extra),
            parent=self,
        )
