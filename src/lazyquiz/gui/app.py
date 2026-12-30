"""LazyQuiz 题库审校工作台 — a Tkinter review workbench for extracted question banks.

Design goals for non-CS students:

* one window, three steps: open a document -> fix highlighted issues -> save JSON;
* all edits happen in memory immediately; saving is an explicit, safe action;
* big documents are processed in a background thread, the UI never freezes;
* no third-party GUI dependencies (standard library ``tkinter`` only).
"""

from __future__ import annotations

import argparse
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from .. import __version__, i18n
from ..auto_grade import build_cloze_blanks
from ..cards import SubjectiveDeck
from ..history import HistoryStore
from ..i18n import subject_choices, subject_display, subject_from_display, tr
from ..library import BankLibrary
from ..pipeline import ExtractionResult, extract_file
from ..review import ReviewSession, SaveValidationError
from ..schema import (
    OBJECTIVE_TYPES,
    REFERENCE_TYPES,
    TYPE_LABELS,
    TYPES,
    Option,
)
from ..settings import AppSettings
from ..storage import example_path, resolve_data_dir, safe_filename
from . import dialogs
from . import theme as T
from .study_pages import StudyPagesMixin
from .study_window import ScrollArea
from .theme import RoundedCombobox, RoundedEntry, apply_icon, make_button, make_card

TYPE_FILTERS = {
    "全部题型": None,
    "单选": "single",
    "多选": "multiple",
    "判断": "judge",
    "主观题": "subjective",
    "翻译": "translation",
    "填空": "cloze",
    "对照题": "reference",
}
TYPE_KEYS = TYPES
RADIO_TYPE_LABELS = {
    "single": "单选",
    "multiple": "多选",
    "judge": "判断",
    "subjective": "主观",
    "translation": "翻译",
    "cloze": "填空",
    "reference": "对照",
    "numeric": "数值",
}


def _type_filter_labels() -> list[str]:
    return [tr(key) for key in TYPE_FILTERS]


def _type_filter_value(label: object) -> str | None:
    """Resolve a (possibly localized) type filter label to its stored code."""

    text = str(label or "")
    for key, value in TYPE_FILTERS.items():
        if text in (key, tr(key)):
            return value
    return None


def _enable_dpi_awareness() -> None:
    T.enable_dpi_awareness()


def _short(text: str, limit: int = 46) -> str:
    flat = " ".join(str(text).split())
    if len(flat) <= limit:
        return flat
    return flat[: limit - 1] + "…"


def _example_path() -> Path | None:
    return example_path()


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------


class LazyApp(StudyPagesMixin, tk.Tk):
    """Unified window: study pages (home/exam/banks/wrong/history/settings) +
    the embedded document review workbench (``导入审校``)."""

    def __init__(
        self,
        initial_path: str | Path | None = None,
        smoke_test: bool = False,
        data_dir: str | Path | None = None,
        initial_page: str | None = None,
    ) -> None:
        T.enable_dpi_awareness()
        super().__init__()
        try:
            self.update_idletasks()
        except Exception:
            pass
        self.scale = T.monitor_scale(self)
        T.set_ui_scale(self.scale)
        try:
            self.tk.call("tk", "scaling", self.scale * 96.0 / 72.0)
        except Exception:
            pass
        # Local data services ------------------------------------------
        self.data_dir = resolve_data_dir(data_dir)
        self.library = BankLibrary(self.data_dir / "banks")
        self.history = HistoryStore(self.data_dir / "history.db")
        self.subjective_deck = SubjectiveDeck(self.data_dir / "history.db")
        self.settings = AppSettings.load(self.data_dir / "settings.json")
        i18n.set_language(self.settings.language)
        T.apply_theme(self.settings.theme_mode)
        T.set_font_family(self.settings.font_family)
        T.set_font_scale(self.settings.font_scale)
        T.ensure_bundled_fonts()
        self.family = self._pick_font_family()
        self.font_scale = T.get_font_scale()
        self.banks: list = []
        self.invalid_banks: list = []
        self.home_selected_bank_file: str | None = None
        self._exam_preselect_file: str | None = None
        self._exam_preselect_chapter: str | None = None
        self._study_window = None
        self._subjective_window = None
        self._result_window = None
        self._llama_process = None
        self._scan_cancel_event: threading.Event | None = None
        self._reload_library()

        # Review session state ---------------------------------------------
        self.session: ReviewSession | None = None
        self.current_index: int = -1
        self._loading = False
        self._loading_filters = False
        self._suppress_select = False
        self._answer_vars: dict[str, tk.BooleanVar] = {}
        self._issue_entries: list = []
        self._refresh_job: str | None = None

        # Background scanning state ---------------------------------------
        self._scanning = False
        self._scan_token = 0
        self._scan_queue: queue.Queue | None = None
        self._smoke_test = smoke_test
        self.pages: dict[str, tk.Frame] = {}
        self.current_page = "home"
        self._dpi_job: str | None = None
        self._dpi_guard = False

        # Window -----------------------------------------------------------
        self.title(tr("LazyQuiz · 离线题库与刷题助手"))
        self.configure(bg=T.BG)
        apply_icon(self)
        screen_w, screen_h = self.winfo_screenwidth(), self.winfo_screenheight()
        width = min(self._px(1280), max(self._px(960), screen_w - self._px(60)))
        height = min(self._px(820), max(self._px(580), screen_h - self._px(95)))
        width = min(width, screen_w)
        height = min(height, max(self._px(480), screen_h - self._px(48)))
        self.geometry(f"{width}x{height}")
        self.minsize(min(self._px(1040), width), min(self._px(660), height))
        try:
            self.update_idletasks()
            x = max(0, (self.winfo_screenwidth() - width) // 2)
            y = max(0, (self.winfo_screenheight() - height) // 3)
            self.geometry(f"{width}x{height}+{x}+{y}")
        except Exception:
            pass

        self._setup_style()
        self._build_ui()
        self._bind_shortcuts()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._show_empty_state()
        self._update_toolbar_state()

        target_page = initial_page if initial_page in self.pages else None
        if initial_path:
            target_page = "review"
        self.show_page(target_page or "home")

        if initial_path:
            target = Path(initial_path)
            self.after(150, lambda: self.open_path(target))
        if smoke_test:
            self.after(400, self._smoke_tick)
        self._schedule_dpi_watch()

    # -- small helpers -----------------------------------------------------

    def _px(self, value: float) -> int:
        return int(round(value * self.scale))

    def _pick_font_family(self) -> str:
        return T.pick_font_family(self)

    def _font(self, size: int = 10, *styles: str) -> tuple:
        return T.font(self, size, *styles)

    # -- monitor DPI changes ------------------------------------------------

    def _schedule_dpi_watch(self) -> None:
        if self._dpi_job is not None:
            try:
                self.after_cancel(self._dpi_job)
            except Exception:
                pass
        try:
            self._dpi_job = self.after(700, self._poll_monitor_dpi)
        except Exception:
            self._dpi_job = None

    def _poll_monitor_dpi(self) -> None:
        self._dpi_job = None
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        dpi = T.dpi_for_window(self)
        if dpi and not self._dpi_guard:
            target = max(1.0, dpi / 96.0)
            current = T.ui_scale(self)
            if abs(target - current) > 0.01:
                self._apply_monitor_dpi(dpi)
        self._schedule_dpi_watch()

    def destroy(self) -> None:
        job = getattr(self, "_dpi_job", None)
        self._dpi_job = None
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:
                pass
        super().destroy()
        T.set_ui_scale(None)

    def _apply_monitor_dpi(self, dpi: int) -> None:
        """Rescale layout and rebuild the UI after moving to another monitor."""

        if self._scanning:
            return
        for attr in ("_study_window", "_subjective_window"):
            window = getattr(self, attr, None)
            try:
                if window is not None and window.winfo_exists():
                    return
            except Exception:
                pass
        old_scale = T.ui_scale(self)
        new_scale = max(1.0, float(dpi) / 96.0)
        if abs(new_scale - old_scale) <= 0.01:
            return
        self._dpi_guard = True
        try:
            width = max(1, self.winfo_width())
            height = max(1, self.winfo_height())
            x = self.winfo_rootx()
            y = self.winfo_rooty()
            ratio = new_scale / old_scale
            T.set_ui_scale(new_scale)
            self.scale = new_scale
            try:
                self.tk.call("tk", "scaling", dpi / 72.0)
            except Exception:
                pass
            new_width = max(self._px(640), int(round(width * ratio)))
            new_height = max(self._px(480), int(round(height * ratio)))
            self._rebuild_ui_for_theme()
            try:
                self.geometry(f"{new_width}x{new_height}+{x}+{y}")
                self.minsize(min(self._px(1040), new_width), min(self._px(660), new_height))
            except Exception:
                pass
        finally:
            self._dpi_guard = False

    # -- style -------------------------------------------------------------

    def _setup_style(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TFrame", background=T.BG)
        style.configure("Card.TFrame", background=T.SURFACE)
        style.configure(
            "TEntry",
            fieldbackground=T.SURFACE,
            foreground=T.TEXT,
            bordercolor=T.BORDER,
            lightcolor=T.BORDER,
            darkcolor=T.BORDER,
            padding=(self._px(6), self._px(4)),
        )
        style.map("TEntry", bordercolor=[("focus", T.PRIMARY)], lightcolor=[("focus", T.PRIMARY)])
        style.configure(
            "TSpinbox",
            fieldbackground=T.SURFACE,
            foreground=T.TEXT,
            background=T.SURFACE,
            arrowcolor=T.MUTED,
            bordercolor=T.BORDER,
            lightcolor=T.BORDER,
            darkcolor=T.BORDER,
            padding=(self._px(5), self._px(3)),
        )
        style.map(
            "TSpinbox",
            fieldbackground=[("readonly", T.SURFACE)],
            foreground=[("readonly", T.TEXT)],
            bordercolor=[("focus", T.PRIMARY)],
            lightcolor=[("focus", T.PRIMARY)],
            arrowcolor=[("disabled", T.DISABLED)],
        )
        # Flat embedded controls used inside RoundedSpinbox / RoundedCombobox:
        # the rounded input draws its own border/background, so the inner ttk
        # widget must not paint a square field border of its own.
        style.configure(
            "Flat.TSpinbox",
            fieldbackground=T.INPUT_BG,
            foreground=T.TEXT,
            background=T.INPUT_BG,
            arrowcolor=T.MUTED,
            bordercolor=T.INPUT_BG,
            lightcolor=T.INPUT_BG,
            darkcolor=T.INPUT_BG,
            borderwidth=0,
            relief="flat",
            padding=(0, 0),
        )
        style.map(
            "Flat.TSpinbox",
            fieldbackground=[("readonly", T.INPUT_BG), ("disabled", T.INPUT_BG)],
            foreground=[("disabled", T.DISABLED)],
            arrowcolor=[("disabled", T.DISABLED)],
            bordercolor=[("focus", T.INPUT_BG)],
            lightcolor=[("focus", T.INPUT_BG)],
            darkcolor=[("focus", T.INPUT_BG)],
        )
        style.configure(
            "Flat.TCombobox",
            fieldbackground=T.INPUT_BG,
            background=T.INPUT_BG,
            foreground=T.TEXT,
            arrowcolor=T.MUTED,
            bordercolor=T.INPUT_BG,
            lightcolor=T.INPUT_BG,
            darkcolor=T.INPUT_BG,
            borderwidth=0,
            relief="flat",
            padding=(0, 0),
        )
        style.map(
            "Flat.TCombobox",
            fieldbackground=[("readonly", T.INPUT_BG), ("disabled", T.INPUT_BG)],
            foreground=[("readonly", T.TEXT), ("disabled", T.DISABLED)],
            arrowcolor=[("disabled", T.DISABLED)],
            bordercolor=[("focus", T.INPUT_BG)],
            lightcolor=[("focus", T.INPUT_BG)],
            darkcolor=[("focus", T.INPUT_BG)],
        )
        # ttk.Combobox opens a plain Tk listbox; keep its colours in sync too.
        for pattern, value in (
            ("*TCombobox*Listbox.background", T.SURFACE),
            ("*TCombobox*Listbox.foreground", T.TEXT),
            ("*TCombobox*Listbox.selectBackground", T.PRIMARY_SOFT),
            ("*TCombobox*Listbox.selectForeground", T.PRIMARY_DARK),
        ):
            try:
                self.option_add(pattern, value)
            except Exception:
                pass
        style.configure(
            "TCombobox",
            fieldbackground=T.SURFACE,
            background=T.SURFACE,
            foreground=T.TEXT,
            arrowcolor=T.MUTED,
            bordercolor=T.BORDER,
            lightcolor=T.BORDER,
            darkcolor=T.BORDER,
            padding=(self._px(5), self._px(3)),
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", T.SURFACE)],
            foreground=[("readonly", T.TEXT)],
            bordercolor=[("focus", T.PRIMARY)],
        )
        style.configure(
            "Treeview",
            rowheight=int(round(self._px(32) * T.get_font_scale())),
            font=self._font(9),
            background=T.SURFACE,
            fieldbackground=T.SURFACE,
            foreground=T.TEXT,
            borderwidth=0,
        )
        style.configure(
            "Treeview.Heading",
            font=self._font(9, "bold"),
            background=T.HEADER_BG,
            foreground=T.MUTED,
            relief="flat",
            padding=(self._px(6), self._px(5)),
        )
        style.map(
            "Treeview",
            background=[("selected", T.SELECT_BG)],
            foreground=[("selected", T.TEXT)],
        )
        style.map("Treeview.Heading", background=[("active", T.HEADER_BG)])
        # The clam theme wraps Treeview in a 1px light field border; drop it
        # so dark mode tables do not show a bright outline inside cards.
        try:
            style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        except Exception:
            pass
        style.configure(
            "Vertical.TScrollbar",
            background=T.SCROLL_BG,
            troughcolor=T.TROUGH_BG,
            bordercolor=T.TROUGH_BG,
            arrowcolor=T.MUTED,
            lightcolor=T.SCROLL_BG,
            darkcolor=T.SCROLL_BG,
            gripcount=0,
        )
        style.configure(
            "Accent.Horizontal.TProgressbar",
            troughcolor=T.PRIMARY_SOFT,
            background=T.PRIMARY,
            bordercolor=T.PRIMARY_SOFT,
            lightcolor=T.PRIMARY,
            darkcolor=T.PRIMARY,
            thickness=self._px(8),
        )

    def _button(
        self,
        parent,
        text: str,
        command,
        *,
        kind: str = "secondary",
        size: int = 10,
        **kwargs,
    ):
        return make_button(parent, text, command, kind=kind, size=size, **kwargs)

    def _card(self, parent):
        return make_card(parent)

    # -- UI construction ---------------------------------------------------

    def _build_ui(self) -> None:
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=0)
        self.grid_columnconfigure(2, weight=1)

        self._build_sidebar(self)
        tk.Frame(self, bg=T.BORDER, width=1).grid(row=0, column=1, sticky="ns")

        content = tk.Frame(self, bg=T.BG)
        content.grid(row=0, column=2, sticky="nsew")
        self.content = content
        content.grid_rowconfigure(2, weight=1)
        content.grid_columnconfigure(0, weight=1)

        header = tk.Frame(content, bg=T.SURFACE)
        header.grid(row=0, column=0, sticky="ew")
        inner = tk.Frame(header, bg=T.SURFACE)
        inner.pack(fill="x", padx=self._px(20), pady=self._px(10))
        title_box = tk.Frame(inner, bg=T.SURFACE)
        title_box.pack(side="left")
        self.page_title_label = tk.Label(
            title_box, text=tr('开始练习'), bg=T.SURFACE, fg=T.TEXT, font=self._font(15, "bold")
        )
        self.page_title_label.pack(anchor="w")
        self.page_subtitle_label = tk.Label(
            title_box, text="", bg=T.SURFACE, fg=T.MUTED, font=self._font(9)
        )
        self.page_subtitle_label.pack(anchor="w")

        self.header_actions = tk.Frame(inner, bg=T.SURFACE)
        self.ai_button = self._button(
            self.header_actions, tr("AI 识别文档…"), self._on_ai_import, kind="ghost"
        )
        self.ai_button.pack(side="right")
        self.save_button = self._button(
            self.header_actions, tr("保存为 JSON…"), self._on_save, kind="primary", state="disabled"
        )
        self.save_button.pack(side="right", padx=(0, self._px(8)))
        self.open_button = self._button(
            self.header_actions, tr("打开文档…"), self._open_dialog, kind="secondary"
        )
        self.open_button.pack(side="right", padx=(0, self._px(8)))
        self.close_doc_button = self._button(
            self.header_actions,
            tr("关闭文档"),
            self._on_close_document,
            kind="ghost",
            state="disabled",
        )
        self.close_doc_button.pack(side="right", padx=(0, self._px(4)))
        self.header_actions.pack(side="right")
        tk.Frame(content, bg=T.BORDER, height=1).grid(row=0, column=0, sticky="sew")

        self._build_progress_strip(content)
        self._build_statusbar(content)

        self.page_container = tk.Frame(content, bg=T.BG)
        self.page_container.grid(row=2, column=0, sticky="nsew")
        self.page_container.grid_rowconfigure(0, weight=1)
        self.page_container.grid_columnconfigure(0, weight=1)

        builders = {
            "home": self._build_home_page,
            "subjective": self._build_subjective_page,
            "exam": self._build_exam_page,
            "banks": self._build_banks_page,
            "wrong": self._build_wrong_page,
            "history": self._build_history_page,
            "settings": self._build_settings_page,
        }
        for name, builder in builders.items():
            page = builder()
            page.grid(row=0, column=0, sticky="nsew")
            self.pages[name] = page

        self.review_page = tk.Frame(self.page_container, bg=T.BG)
        self.review_page.grid(row=0, column=0, sticky="nsew")
        self.review_page.grid_rowconfigure(0, weight=1)
        self.review_page.grid_columnconfigure(0, weight=1)
        self._build_main(self.review_page)
        self.pages["review"] = self.review_page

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
        card.grid_rowconfigure(2, weight=1)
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

        tree_frame = tk.Frame(card, bg=T.SURFACE)
        tree_frame.grid(row=2, column=0, sticky="nsew", padx=self._px(10), pady=(0, self._px(10)))
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)
        self.question_tree = ttk.Treeview(
            tree_frame, columns=("no", "type", "stem"), show="headings", selectmode="browse"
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

    def _build_editor(self, parent) -> None:
        self.editor_card = self._card(parent)
        self.editor_card.grid(row=0, column=0, sticky="nsew")
        self.editor_card.grid_rowconfigure(0, weight=1)
        self.editor_card.grid_columnconfigure(0, weight=1)

        frame = tk.Frame(self.editor_card, bg=T.SURFACE)
        frame.grid(row=0, column=0, sticky="nsew", padx=self._px(18), pady=self._px(14))
        frame.grid_columnconfigure(8, weight=1)
        frame.grid_rowconfigure(6, weight=0)
        frame.grid_rowconfigure(8, weight=1)
        self.editor_frame = frame

        # Row 0: position + status + navigation -------------------------
        self.position_label = tk.Label(
            frame, text=tr('第 – / – 题'), bg=T.SURFACE, fg=T.TEXT, font=self._font(13, "bold")
        )
        self.position_label.grid(row=0, column=0, columnspan=3, sticky="w")
        self.qstatus_badge = tk.Label(
            frame, text="", bg=T.SUCCESS_SOFT, fg=T.SUCCESS, font=self._font(9, "bold"), padx=self._px(8), pady=self._px(3)
        )
        self.qstatus_badge.grid(row=0, column=3, sticky="w", padx=(self._px(10), 0))
        self.next_btn = self._button(frame, tr('下一题 →'), lambda: self._go_relative(1), kind="secondary", size=9)
        self.next_btn.grid(row=0, column=9, sticky="e")
        self.prev_btn = self._button(frame, tr('← 上一题'), lambda: self._go_relative(-1), kind="secondary", size=9)
        self.prev_btn.grid(row=0, column=8, sticky="e", padx=(0, self._px(6)))

        # Row 1: current-question issues hint ---------------------------
        self.qissue_label = tk.Label(
            frame,
            text="",
            bg=T.SURFACE,
            fg=T.WARNING,
            font=self._font(9),
            justify="left",
            anchor="w",
            wraplength=self._px(760),
        )
        self.qissue_label.grid(row=1, column=0, columnspan=10, sticky="ew", pady=(self._px(6), 0))

        # Row 2: type + chapter ----------------------------------------
        meta = tk.Frame(frame, bg=T.SURFACE)
        meta.grid(row=2, column=0, columnspan=10, sticky="ew", pady=(self._px(10), self._px(4)))
        tk.Label(meta, text=tr('题型'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9)).pack(side="left")
        self.qtype_var = tk.StringVar(value="single")
        self.type_radios: dict[str, tk.Radiobutton] = {}
        for key in TYPE_KEYS:
            radio = tk.Radiobutton(
                meta,
                text=tr(RADIO_TYPE_LABELS.get(key, TYPE_LABELS.get(key, key))),
                value=key,
                variable=self.qtype_var,
                command=self._on_type_changed,
                bg=T.SURFACE,
                activebackground=T.SURFACE,
                fg=T.TEXT,
                selectcolor=T.SURFACE,
                highlightthickness=0,
                bd=0,
                font=self._font(9),
                cursor="hand2",
            )
            radio.pack(side="left", padx=(self._px(3), 0))
            self.type_radios[key] = radio
        tk.Label(meta, text=tr('章节'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9)).pack(
            side="left", padx=(self._px(10), self._px(4))
        )
        self.chapter_var = tk.StringVar(value="")
        self.chapter_var.trace_add("write", self._on_chapter_changed)
        self.chapter_entry = RoundedEntry(meta, textvariable=self.chapter_var, font=self._font(10))
        self.chapter_entry.pack(side="left", fill="x", expand=True)

        # Row 3-4: shared material (objective questions only) ------------
        self.material_label = tk.Label(
            frame,
            text=tr('材料（可选，同组题共用 / 阅读段落）'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(9),
            anchor="w",
        )
        self.material_label.grid(
            row=3, column=0, columnspan=10, sticky="w", pady=(self._px(6), self._px(3))
        )
        material_box = tk.Frame(frame, bg=T.SURFACE)
        material_box.grid(row=4, column=0, columnspan=10, sticky="ew")
        material_box.grid_columnconfigure(0, weight=1)
        self.material_box = material_box
        self.material_text = tk.Text(
            material_box,
            height=2,
            wrap="char",
            font=self._font(10),
            bg=T.SURFACE,
            fg=T.TEXT,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=T.BORDER,
            highlightcolor=T.PRIMARY,
            padx=self._px(8),
            pady=self._px(5),
            undo=True,
        )
        self.material_text.grid(row=0, column=0, sticky="ew")
        material_scroll = ttk.Scrollbar(
            material_box, orient="vertical", command=self.material_text.yview
        )
        self.material_text.configure(yscrollcommand=material_scroll.set)
        material_scroll.grid(row=0, column=1, sticky="ns")
        self.material_text.bind("<<Modified>>", self._on_material_modified)

        # Row 5-6: stem -------------------------------------------------
        tk.Label(frame, text=tr('题干'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9), anchor="w").grid(
            row=5, column=0, columnspan=10, sticky="w", pady=(self._px(8), self._px(3))
        )
        stem_box = tk.Frame(frame, bg=T.SURFACE)
        stem_box.grid(row=6, column=0, columnspan=10, sticky="nsew")
        stem_box.grid_rowconfigure(0, weight=1)
        stem_box.grid_columnconfigure(0, weight=1)
        self.stem_text = tk.Text(
            stem_box,
            height=4,
            wrap="char",
            font=self._font(11),
            bg=T.SURFACE,
            fg=T.TEXT,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=T.BORDER,
            highlightcolor=T.PRIMARY,
            padx=self._px(8),
            pady=self._px(6),
            undo=True,
        )
        self.stem_text.grid(row=0, column=0, sticky="nsew")
        stem_scroll = ttk.Scrollbar(stem_box, orient="vertical", command=self.stem_text.yview)
        self.stem_text.configure(yscrollcommand=stem_scroll.set)
        stem_scroll.grid(row=0, column=1, sticky="ns")
        self.stem_text.bind("<<Modified>>", self._on_stem_modified)

        # Row 7-8: options ----------------------------------------------
        opt_head = tk.Frame(frame, bg=T.SURFACE)
        opt_head.grid(row=7, column=0, columnspan=10, sticky="ew", pady=(self._px(10), self._px(4)))
        self.options_title_label = tk.Label(
            opt_head, text=tr('选项与答案'), bg=T.SURFACE, fg=T.TEXT, font=self._font(10, "bold")
        )
        self.options_title_label.pack(side="left")
        self.options_hint = tk.Label(
            opt_head, text="", bg=T.SURFACE, fg=T.MUTED, font=self._font(9)
        )
        self.options_hint.pack(side="left", padx=(self._px(10), 0))
        self.add_option_btn = self._button(
            opt_head, tr('+ 添加选项'), self._on_add_option, kind="ghost", size=9
        )
        self.add_option_btn.pack(side="right")

        options_box = tk.Frame(frame, bg=T.SURFACE)
        options_box.grid(row=8, column=0, columnspan=10, sticky="nsew")
        options_box.grid_rowconfigure(0, weight=1)
        options_box.grid_columnconfigure(0, weight=1)
        self.options_frame = options_box

        # Row 9-10: analysis --------------------------------------------
        tk.Label(frame, text=tr('解析（可选）'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9), anchor="w").grid(
            row=9, column=0, columnspan=10, sticky="sw", pady=(self._px(12), self._px(3))
        )
        analysis_box = tk.Frame(frame, bg=T.SURFACE)
        analysis_box.grid(row=10, column=0, columnspan=10, sticky="ew")
        analysis_box.grid_columnconfigure(0, weight=1)
        self.analysis_text = tk.Text(
            analysis_box,
            height=3,
            wrap="char",
            font=self._font(10),
            bg=T.SURFACE,
            fg=T.TEXT,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=T.BORDER,
            highlightcolor=T.PRIMARY,
            padx=self._px(8),
            pady=self._px(6),
            undo=True,
        )
        self.analysis_text.grid(row=0, column=0, sticky="ew")
        self.analysis_text.bind("<<Modified>>", self._on_analysis_modified)

        # Row 11: bottom actions -----------------------------------------
        bottom = tk.Frame(frame, bg=T.SURFACE)
        bottom.grid(row=11, column=0, columnspan=10, sticky="ew", pady=(self._px(10), 0))
        tk.Label(
            bottom,
            text=tr('修改会立即写入当前草稿；完成后点击右上角“保存为 JSON…”。'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(9),
        ).pack(side="left")
        self.ack_button = self._button(
            bottom, tr('已核对，忽略此项提示'), self._on_acknowledge, kind="ghost", size=9
        )

    # -- shortcuts ---------------------------------------------------------

    def _bind_shortcuts(self) -> None:
        self.bind_all("<Control-o>", lambda _e: self._open_dialog())
        self.bind_all("<Control-s>", lambda _e: self._on_save())
        self.bind_all("<Alt-Left>", lambda _e: self._go_relative(-1))
        self.bind_all("<Alt-Right>", lambda _e: self._go_relative(1))

    # -- toolbar / state helpers ------------------------------------------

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

    # -- coarse UI refresh -------------------------------------------------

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

    # -- filters -----------------------------------------------------------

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

    # -- loading a document ------------------------------------------------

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

    # -- selecting / loading a question ------------------------------------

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
        try:
            index = int(selection[0])
        except ValueError:
            return
        if index != self.current_index:
            self._load_question(index)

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

    def _load_question(self, index: int) -> None:
        session = self.session
        if session is None or not 0 <= index < len(session.questions):
            return
        self._cancel_refresh_job()
        self.current_index = index
        question = session.questions[index]
        self._loading = True
        try:
            self.qtype_var.set(question.type)
            self.chapter_var.set(question.chapter)
            self._set_text(self.material_text, question.material)
            if question.type in REFERENCE_TYPES:
                self.material_label.grid_remove()
                self.material_box.grid_remove()
            else:
                self.material_label.grid()
                self.material_box.grid()
            self._set_text(self.stem_text, question.stem)
            self._set_text(self.analysis_text, question.analysis)
            self._build_options_editor(question)
        finally:
            self._loading = False
            self.material_text.edit_modified(False)
            self.stem_text.edit_modified(False)
            self.analysis_text.edit_modified(False)
        self._update_editor_header()

    def _set_text(self, widget: tk.Text, value: str) -> None:
        widget.delete("1.0", "end")
        widget.insert("1.0", value)
        widget.edit_modified(False)

    def _build_options_editor(self, question) -> None:
        for child in self.options_frame.winfo_children():
            child.destroy()
        self._answer_vars = {}
        self._point_text_widgets: list[tk.Text] = []
        self._keyword_vars: list[tk.StringVar] = []
        self.options_frame.grid_columnconfigure(0, weight=1)

        if question.type in REFERENCE_TYPES:
            self._build_reference_editor(question)
            return

        self.options_title_label.configure(text=tr('选项与答案'))
        if question.type == "judge":
            self.add_option_btn.pack_forget()
            self.options_hint.configure(text=tr('判断题：选择“对”或“错”'))
            self.judge_var = tk.StringVar(
                value=question.answer[0]
                if len(question.answer) == 1 and question.answer[0] in ("A", "B")
                else ""
            )
            row = tk.Frame(self.options_frame, bg=T.SURFACE)
            row.pack(anchor="w", fill="x")
            for key, label in (("A", tr('A. 对')), ("B", tr('B. 错'))):
                tk.Radiobutton(
                    row,
                    text=label,
                    value=key,
                    variable=self.judge_var,
                    command=self._on_judge_answer_changed,
                    bg=T.SURFACE,
                    activebackground=T.SURFACE,
                    fg=T.TEXT,
                    selectcolor=T.SURFACE,
                    highlightthickness=0,
                    bd=0,
                    font=self._font(11),
                    cursor="hand2",
                ).pack(side="left", padx=(0, self._px(24)), pady=self._px(4))
            tk.Label(
                row,
                text=tr('判断题的选项固定为“对 / 错”，无需手动编辑选项文字。'),
                bg=T.SURFACE,
                fg=T.MUTED,
                font=self._font(9),
            ).pack(side="left", padx=(self._px(8), 0))
            return

        if not self.add_option_btn.winfo_manager():
            self.add_option_btn.pack(side="right")
        self.add_option_btn.configure(state="normal" if len(question.options) < 8 else "disabled")
        if question.type == "single":
            self.options_hint.configure(text=tr('单选题：勾选 1 个正确选项'))
        else:
            self.options_hint.configure(text=tr('多选题：勾选全部正确选项'))

        for index, option in enumerate(question.options):
            row = tk.Frame(self.options_frame, bg=T.SURFACE)
            row.pack(fill="x", pady=self._px(3))
            key_label = tk.Label(
                row,
                text=option.key,
                width=2,
                bg=T.PRIMARY_SOFT,
                fg=T.PRIMARY_DARK,
                font=self._font(10, "bold"),
                padx=self._px(6),
                pady=self._px(3),
            )
            key_label.pack(side="left")
            answer_var = tk.BooleanVar(value=option.key in question.answer)
            self._answer_vars[option.key] = answer_var
            check = tk.Checkbutton(
                row,
                text=tr('正确'),
                variable=answer_var,
                command=lambda key=option.key: self._toggle_answer(key),
                bg=T.SURFACE,
                activebackground=T.SURFACE,
                fg=T.TEXT,
                selectcolor=T.SURFACE,
                highlightthickness=0,
                bd=0,
                font=self._font(9),
                cursor="hand2",
            )
            check.pack(side="left", padx=(self._px(8), self._px(4)))
            text_var = tk.StringVar(value=option.text)
            text_var.trace_add(
                "write",
                lambda *_args, idx=index, var=text_var: self._on_option_text_changed(idx, var.get()),
            )
            entry = RoundedEntry(row, textvariable=text_var, font=self._font(10))
            entry.pack(side="left", fill="x", expand=True)
            delete_btn = self._button(
                row,
                tr('删除'),
                lambda idx=index: self._on_delete_option(idx),
                kind="ghost",
                size=8,
            )
            delete_btn.pack(side="right", padx=(self._px(6), 0))
            if len(question.options) <= 2:
                delete_btn.configure(state="disabled")

    def _build_reference_editor(self, question) -> None:
        """Editor for subjective / translation / cloze / reference cards."""

        self.add_option_btn.pack_forget()
        self.options_title_label.configure(text=tr('参考答案与要点'))
        self.options_hint.configure(text=tr('参考答案可留空（无答案卡片）'))

        editor = ScrollArea(self.options_frame, bg=T.SURFACE)
        editor.pack(fill="both", expand=True)
        inner = editor.inner
        inner.grid_columnconfigure(0, weight=1)
        self._reference_scroll = editor

        # Category label -------------------------------------------------
        category_row = tk.Frame(inner, bg=T.SURFACE)
        category_row.grid(row=0, column=0, sticky="ew", pady=(0, self._px(6)))
        tk.Label(
            category_row, text=tr('分类标签'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9), width=9, anchor="w"
        ).pack(side="left")
        self.category_var = tk.StringVar(value=question.category)
        self.category_var.trace_add("write", self._on_reference_category_changed)
        RoundedEntry(category_row, textvariable=self.category_var, font=self._font(10)).pack(
            side="left", fill="x", expand=True
        )
        tk.Label(
            category_row,
            text=tr('如：简答题 / 论述题 / 名词解释'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(8),
        ).pack(side="left", padx=(self._px(8), 0))

        # Reference answer ----------------------------------------------
        answer_head = tk.Frame(inner, bg=T.SURFACE)
        answer_head.grid(row=1, column=0, sticky="ew", pady=(self._px(4), self._px(3)))
        tk.Label(
            answer_head, text=tr('参考答案'), bg=T.SURFACE, fg=T.TEXT, font=self._font(10, "bold")
        ).pack(side="left")
        self.reference_hint_label = tk.Label(
            answer_head, text="", bg=T.SURFACE, fg=T.MUTED, font=self._font(8), anchor="w", justify="left"
        )
        self.reference_hint_label.pack(side="left", padx=(self._px(8), 0))
        answer_box = tk.Frame(inner, bg=T.SURFACE)
        answer_box.grid(row=2, column=0, sticky="ew")
        answer_box.grid_columnconfigure(0, weight=1)
        self.reference_text = tk.Text(
            answer_box,
            height=4,
            wrap="char",
            font=self._font(10),
            bg=T.SURFACE,
            fg=T.TEXT,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=T.BORDER,
            highlightcolor=T.PRIMARY,
            padx=self._px(8),
            pady=self._px(6),
            undo=True,
        )
        self.reference_text.grid(row=0, column=0, sticky="ew")
        reference_scroll = ttk.Scrollbar(answer_box, orient="vertical", command=self.reference_text.yview)
        self.reference_text.configure(yscrollcommand=reference_scroll.set)
        reference_scroll.grid(row=0, column=1, sticky="ns")
        self.reference_text.bind("<<Modified>>", self._on_reference_answer_modified)

        # Auto-grading fields for cloze / numeric cards ------------------
        self._cloze_vars: list[tk.StringVar] = []
        self._numeric_vars: dict[str, tk.StringVar] = {}
        if question.type == "cloze":
            auto_frame = tk.Frame(inner, bg=T.SURFACE)
            auto_frame.grid(row=3, column=0, sticky="ew", pady=(self._px(10), 0))
            auto_frame.grid_columnconfigure(0, weight=1)
            auto_head = tk.Frame(auto_frame, bg=T.SURFACE)
            auto_head.grid(row=0, column=0, sticky="ew", pady=(0, self._px(4)))
            tk.Label(
                auto_head,
                text=tr('逐空答案（自动批改）'),
                bg=T.SURFACE,
                fg=T.TEXT,
                font=self._font(10, "bold"),
            ).pack(side="left")
            tk.Label(
                auto_head,
                text=tr('每空多个等价答案用“|”分隔'),
                bg=T.SURFACE,
                fg=T.MUTED,
                font=self._font(8),
            ).pack(side="left", padx=(self._px(8), 0))
            self._button(
                auto_head,
                tr('按题干/参考答案拆分'),
                self._on_rebuild_cloze_blanks,
                kind="secondary",
                size=8,
            ).pack(side="right")
            self._button(
                auto_head, tr('+ 添加空'), self._on_add_cloze_blank, kind="ghost", size=8
            ).pack(side="right", padx=(0, self._px(4)))
            if not question.blanks:
                tk.Label(
                    auto_frame,
                    text=tr('尚未配置逐空答案（将按对照卡片自评）。填写参考答案（多个空用“；”或换行分隔）后点击“按题干/参考答案拆分”。'),
                    bg=T.SURFACE,
                    fg=T.MUTED,
                    font=self._font(8),
                    anchor="w",
                    justify="left",
                    wraplength=self._px(560),
                ).grid(row=1, column=0, sticky="w", pady=self._px(2))
            for blank_index, blank in enumerate(question.blanks):
                row = tk.Frame(auto_frame, bg=T.SURFACE)
                row.grid(row=blank_index + 1, column=0, sticky="ew", pady=self._px(3))
                row.grid_columnconfigure(1, weight=1)
                tk.Label(
                    row,
                    text=tr('第 {0} 空', blank_index + 1),
                    bg=T.SURFACE,
                    fg=T.MUTED,
                    font=self._font(9),
                    width=7,
                    anchor="w",
                ).grid(row=0, column=0, sticky="w")
                var = tk.StringVar(
                    value="|".join(str(a) for a in blank.get("answers") or [])
                )
                var.trace_add(
                    "write",
                    lambda *_args, idx=blank_index, v=var: self._on_cloze_blank_changed(idx, v),
                )
                self._cloze_vars.append(var)
                RoundedEntry(row, textvariable=var, font=self._font(9)).grid(
                    row=0, column=1, sticky="ew"
                )
                self._button(
                    row,
                    tr('删除'),
                    lambda idx=blank_index: self._on_delete_cloze_blank(idx),
                    kind="ghost",
                    size=8,
                ).grid(row=0, column=2, sticky="w", padx=(self._px(6), 0))
        elif question.type == "numeric":
            auto_frame = tk.Frame(inner, bg=T.SURFACE)
            auto_frame.grid(row=3, column=0, sticky="ew", pady=(self._px(10), 0))
            auto_frame.grid_columnconfigure(1, weight=1)
            tk.Label(
                auto_frame,
                text=tr('数值答案（自动批改）'),
                bg=T.SURFACE,
                fg=T.TEXT,
                font=self._font(10, "bold"),
                anchor="w",
            ).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, self._px(4)))
            self.numeric_answer_var = tk.StringVar(value=question.numeric_answer)
            self.numeric_tolerance_var = tk.StringVar(
                value=format(float(question.numeric_tolerance or 0), "g")
            )
            self.numeric_unit_var = tk.StringVar(value=question.numeric_unit)
            self._numeric_vars = {
                "answer": self.numeric_answer_var,
                "tolerance": self.numeric_tolerance_var,
                "unit": self.numeric_unit_var,
            }
            fields = (
                (tr('标准答案'), self.numeric_answer_var, 1, 12),
                (tr('允许误差'), self.numeric_tolerance_var, 2, 8),
                (tr('单位'), self.numeric_unit_var, 3, 7),
            )
            for label_text, var, column, width in fields:
                cell = tk.Frame(auto_frame, bg=T.SURFACE)
                cell.grid(row=1, column=column, sticky="ew", padx=(0, self._px(8)))
                tk.Label(
                    cell, text=label_text, bg=T.SURFACE, fg=T.MUTED, font=self._font(8)
                ).pack(anchor="w")
                var.trace_add("write", self._on_numeric_field_changed)
                RoundedEntry(cell, textvariable=var, width=width, font=self._font(9)).pack(
                    fill="x", pady=(self._px(2), 0)
                )
            tk.Label(
                auto_frame,
                text=tr('留空标准答案则按对照卡片自评；判分按绝对误差比较，支持小数、逗号千分位与 a/b 分数。'),
                bg=T.SURFACE,
                fg=T.MUTED,
                font=self._font(8),
                anchor="w",
                justify="left",
                wraplength=self._px(560),
            ).grid(row=2, column=0, columnspan=4, sticky="w", pady=(self._px(4), 0))
        # Auto-grading fields occupy rows 3-4 when present.
        points_row = 5 if question.type in ("cloze", "numeric") else 3

        # Points ---------------------------------------------------------
        points_head = tk.Frame(inner, bg=T.SURFACE)
        points_head.grid(row=points_row, column=0, sticky="ew", pady=(self._px(10), self._px(4)))
        tk.Label(
            points_head, text=tr('答案要点（可编辑）'), bg=T.SURFACE, fg=T.TEXT, font=self._font(10, "bold")
        ).pack(side="left")
        tk.Label(
            points_head,
            text=tr('关键词用“；”分隔；同一关键词的同义写法用“|”分隔'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(8),
        ).pack(side="left", padx=(self._px(8), 0))
        self._button(
            points_head,
            tr('重新提取要点/关键词'),
            self._on_rebuild_reference_points,
            kind="secondary",
            size=8,
        ).pack(side="right")
        self._button(
            points_head, tr('+ 添加要点'), self._on_add_reference_point, kind="ghost", size=8
        ).pack(side="right", padx=(0, self._px(4)))

        points_frame = tk.Frame(inner, bg=T.SURFACE)
        points_frame.grid(row=points_row + 1, column=0, sticky="ew")
        points_frame.grid_columnconfigure(0, weight=1)
        self._reference_points_frame = points_frame
        if not question.answer_points:
            tk.Label(
                points_frame,
                text=tr('还没有要点。填写参考答案后点击“重新提取要点/关键词”，或手动添加要点。'),
                bg=T.SURFACE,
                fg=T.MUTED,
                font=self._font(9),
                anchor="w",
            ).grid(row=0, column=0, sticky="w", pady=self._px(4))
        for point_index, point in enumerate(question.answer_points):
            block = tk.Frame(
                points_frame,
                bg=T.SURFACE,
                highlightbackground=T.BORDER,
                highlightthickness=1,
            )
            block.grid(row=point_index, column=0, sticky="ew", pady=(0, self._px(6)))
            block.grid_columnconfigure(0, weight=1)
            point_head = tk.Frame(block, bg=T.SURFACE)
            point_head.grid(row=0, column=0, sticky="ew", padx=self._px(8), pady=(self._px(5), self._px(2)))
            tk.Label(
                point_head,
                text=tr('要点 {0}', point_index + 1),
                bg=T.PRIMARY_SOFT,
                fg=T.PRIMARY_DARK,
                font=self._font(8, "bold"),
                padx=self._px(6),
                pady=self._px(1),
            ).pack(side="left")
            self._button(
                point_head,
                tr('删除要点'),
                lambda idx=point_index: self._on_delete_reference_point(idx),
                kind="ghost",
                size=8,
            ).pack(side="right")
            point_text = tk.Text(
                block,
                height=2,
                wrap="char",
                font=self._font(9),
                bg=T.SURFACE,
                fg=T.TEXT,
                relief="flat",
                bd=0,
                highlightthickness=1,
                highlightbackground=T.BORDER,
                highlightcolor=T.PRIMARY,
                padx=self._px(6),
                pady=self._px(4),
                undo=True,
            )
            point_text.grid(row=1, column=0, sticky="ew", padx=self._px(8))
            point_text.insert("1.0", str(point.get("text") or ""))
            point_text.edit_modified(False)
            point_text.bind(
                "<<Modified>>",
                lambda _event, idx=point_index, widget=point_text: self._on_reference_point_modified(idx, widget),
            )
            self._point_text_widgets.append(point_text)
            keyword_row = tk.Frame(block, bg=T.SURFACE)
            keyword_row.grid(row=2, column=0, sticky="ew", padx=self._px(8), pady=(self._px(3), self._px(6)))
            keyword_row.grid_columnconfigure(1, weight=1)
            tk.Label(
                keyword_row, text=tr('关键词'), bg=T.SURFACE, fg=T.MUTED, font=self._font(8)
            ).grid(row=0, column=0, sticky="w", padx=(0, self._px(6)))
            keyword_var = tk.StringVar(value="；".join(point.get("keywords") or []))
            keyword_var.trace_add(
                "write",
                lambda *_args, idx=point_index, var=keyword_var: self._on_reference_keywords_changed(idx, var),
            )
            self._keyword_vars.append(keyword_var)
            RoundedEntry(keyword_row, textvariable=keyword_var, font=self._font(9)).grid(
                row=0, column=1, sticky="ew"
            )

        self._update_reference_hint(question.reference_answer)
        # Fill the text after all traces are attached so nothing fires early.
        self.reference_text.insert("1.0", question.reference_answer)
        self.reference_text.edit_modified(False)
        try:
            editor.bind_wheel()
        except Exception:
            pass

    def _update_reference_hint(self, text: str) -> None:
        if not hasattr(self, "reference_hint_label"):
            return
        if str(text or "").strip():
            self.reference_hint_label.configure(
                text=tr('完整展示、不自动判分；要点仅作回忆提示'),
                fg=T.MUTED,
            )
        else:
            self.reference_hint_label.configure(
                text=tr('当前为空：这是一张无答案卡片，不会阻止保存，可稍后补充'),
                fg=T.WARNING,
            )

    def _on_reference_category_changed(self, *_args) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            return
        question = self.session.questions[self.current_index]
        if question.type not in REFERENCE_TYPES:
            return
        value = self.category_var.get().strip()
        if question.category != value:
            question.category = value
            self._mark_edited()

    def _on_reference_answer_modified(self, _event=None) -> None:
        widget = getattr(self, "reference_text", None)
        if widget is None:
            return
        if self._loading or self.session is None or self.current_index < 0:
            try:
                widget.edit_modified(False)
            except Exception:
                pass
            return
        widget.edit_modified(False)
        question = self.session.questions[self.current_index]
        if question.type not in REFERENCE_TYPES:
            return
        value = widget.get("1.0", "end-1c")
        value = value.replace("\r\n", "\n").rstrip()
        if value != question.reference_answer:
            question.reference_answer = value
            self._update_reference_hint(value)
            self._mark_edited()

    def _on_reference_point_modified(self, index: int, widget: tk.Text) -> None:
        if widget.edit_modified() is False:
            return
        widget.edit_modified(False)
        if self._loading or self.session is None or self.current_index < 0:
            return
        question = self.session.questions[self.current_index]
        if question.type not in REFERENCE_TYPES or not 0 <= index < len(question.answer_points):
            return
        value = widget.get("1.0", "end-1c").strip()
        if question.answer_points[index].get("text") != value:
            question.answer_points[index]["text"] = value
            self._mark_edited()

    def _on_reference_keywords_changed(self, index: int, var: tk.StringVar) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            return
        question = self.session.questions[self.current_index]
        if question.type not in REFERENCE_TYPES or not 0 <= index < len(question.answer_points):
            return
        keywords: list[str] = []
        for raw in str(var.get() or "").replace(";", "；").split("；"):
            parts = [part.strip() for part in raw.split("|") if part.strip()]
            term = "|".join(parts)
            if term:
                keywords.append(term)
        if question.answer_points[index].get("keywords") != keywords:
            question.answer_points[index]["keywords"] = keywords
            self._mark_edited()

    def _on_cloze_blank_changed(self, index: int, var: tk.StringVar) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            return
        question = self.session.questions[self.current_index]
        if question.type != "cloze" or not 0 <= index < len(question.blanks):
            return
        answers = [part.strip() for part in str(var.get() or "").split("|") if part.strip()]
        if question.blanks[index].get("answers") != answers:
            question.blanks[index]["answers"] = answers
            self._mark_edited()

    def _on_add_cloze_blank(self) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            return
        question = self.session.questions[self.current_index]
        if question.type != "cloze":
            return
        question.blanks.append({"answers": [], "case_sensitive": False})
        self.session.dirty = True
        self._load_question(self.current_index)
        self._mark_edited(immediate=True)

    def _on_delete_cloze_blank(self, index: int) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            return
        question = self.session.questions[self.current_index]
        if question.type != "cloze" or not 0 <= index < len(question.blanks):
            return
        question.blanks.pop(index)
        self.session.dirty = True
        self._load_question(self.current_index)
        self._mark_edited(immediate=True)

    def _on_rebuild_cloze_blanks(self) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            return
        question = self.session.questions[self.current_index]
        if question.type != "cloze":
            return
        if hasattr(self, "reference_text"):
            question.reference_answer = (
                self.reference_text.get("1.0", "end-1c").replace("\r\n", "\n").rstrip()
            )
        blanks = build_cloze_blanks(question.stem, question.reference_answer)
        if not blanks:
            dialogs.show_info(
                tr('无法自动拆分'),
                tr('无法根据题干中的空数（____ / （ ） / 【 】）与参考答案自动拆分。\n请确认题干含空标记，且参考答案的换行或“；”分隔项数与空数一致，或手动添加空。'),
                parent=self,
            )
            return
        question.blanks = blanks
        self.session.dirty = True
        self._load_question(self.current_index)
        self._mark_edited(immediate=True)

    def _on_numeric_field_changed(self, *_args) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            return
        question = self.session.questions[self.current_index]
        if question.type != "numeric":
            return
        if not self._numeric_vars:
            return
        answer = self.numeric_vars_get("answer").strip()
        unit = self.numeric_vars_get("unit").strip()
        try:
            tolerance = max(0.0, float(self.numeric_vars_get("tolerance").strip() or 0))
        except ValueError:
            tolerance = 0.0
        if (
            question.numeric_answer != answer
            or abs(float(question.numeric_tolerance or 0) - tolerance) > 1e-12
            or question.numeric_unit != unit
        ):
            question.numeric_answer = answer
            question.numeric_tolerance = tolerance
            question.numeric_unit = unit
            self._mark_edited()

    def numeric_vars_get(self, key: str) -> str:
        var = self._numeric_vars.get(key)
        return str(var.get()) if var is not None else ""

    def _on_rebuild_reference_points(self) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            return
        question = self.session.questions[self.current_index]
        if question.type not in REFERENCE_TYPES:
            return
        # Sync the latest reference text from the widget before rebuilding.
        if hasattr(self, "reference_text"):
            question.reference_answer = self.reference_text.get("1.0", "end-1c").replace("\r\n", "\n").rstrip()
        if not question.reference_answer.strip():
            dialogs.show_info(tr('提示'), tr('参考答案为空，没有可提取的要点。'), parent=self)
            return
        if question.answer_points:
            if not dialogs.ask_yes_no(
                tr('重新提取要点？'),
                tr('将根据当前参考答案重新拆分要点并提取关键词，覆盖现有要点和关键词。\n\n继续吗？'),
                parent=self,
            ):
                return
        self.session.rebuild_reference_points(self.current_index)
        self._load_question(self.current_index)
        self._mark_edited(immediate=True)

    def _on_add_reference_point(self) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            return
        question = self.session.questions[self.current_index]
        if question.type not in REFERENCE_TYPES:
            return
        question.answer_points.append({"text": "", "keywords": []})
        self.session.dirty = True
        self._load_question(self.current_index)
        self._mark_edited(immediate=True)

    def _on_delete_reference_point(self, index: int) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            return
        question = self.session.questions[self.current_index]
        if question.type not in REFERENCE_TYPES or not 0 <= index < len(question.answer_points):
            return
        question.answer_points.pop(index)
        self.session.dirty = True
        self._load_question(self.current_index)
        self._mark_edited(immediate=True)

    def _update_editor_header(self) -> None:
        session = self.session
        if session is None or self.current_index < 0:
            return
        total = len(session.questions)
        index = self.current_index
        self.position_label.configure(text=tr('第 {0} / {1} 题', index + 1, total))
        issues = session.issues_for(index)
        if issues:
            self.qstatus_badge.configure(
                text=tr('⚠ {0} 条提示', len(issues)), bg=T.WARNING_SOFT, fg=T.WARNING
            )
            shown = [f"· {issue.message}" for issue in issues[:3]]
            if len(issues) > 3:
                shown.append(tr('…… 另有 {0} 条', len(issues) - 3))
            self.qissue_label.configure(text="\n".join(shown))
            self.qissue_label.grid()
        else:
            self.qstatus_badge.configure(text=tr('✓ 本题无误'), bg=T.SUCCESS_SOFT, fg=T.SUCCESS)
            self.qissue_label.configure(text="")
            self.qissue_label.grid_remove()
        self.prev_btn.configure(state="normal" if index > 0 else "disabled")
        self.next_btn.configure(state="normal" if index < total - 1 else "disabled")
        show_ack = session.has_advisory(index) and not session.has_content_issues(index)
        if show_ack:
            self.ack_button.configure(
                text=tr('已核对，忽略此项提示') if not session.is_acknowledged(index) else tr('已核对'),
                state="normal" if not session.is_acknowledged(index) else "disabled",
            )
            self.ack_button.pack(side="right")
        else:
            self.ack_button.pack_forget()

    # -- editing handlers --------------------------------------------------

    def _mark_edited(self, *, immediate: bool = False) -> None:
        if self.session is None:
            return
        self.session.dirty = True
        if immediate:
            self._cancel_refresh_job()
            self._refresh_after_edit()
        else:
            self._schedule_refresh()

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

    def _on_chapter_changed(self, *_args) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            return
        self.session.questions[self.current_index].chapter = self.chapter_var.get().strip()
        self._mark_edited()

    def _on_material_modified(self, _event=None) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            try:
                self.material_text.edit_modified(False)
            except Exception:
                pass
            return
        self.material_text.edit_modified(False)
        value = self.material_text.get("1.0", "end-1c").strip()
        question = self.session.questions[self.current_index]
        if question.material != value:
            question.material = value
            self._mark_edited()

    def _on_stem_modified(self, _event=None) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            try:
                self.stem_text.edit_modified(False)
            except Exception:
                pass
            return
        self.stem_text.edit_modified(False)
        value = self.stem_text.get("1.0", "end-1c").strip()
        if value != self.session.questions[self.current_index].stem:
            self.session.questions[self.current_index].stem = value
            self._mark_edited()

    def _on_analysis_modified(self, _event=None) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            try:
                self.analysis_text.edit_modified(False)
            except Exception:
                pass
            return
        self.analysis_text.edit_modified(False)
        value = self.analysis_text.get("1.0", "end-1c").strip()
        if value != self.session.questions[self.current_index].analysis:
            self.session.questions[self.current_index].analysis = value
            self._mark_edited()

    def _on_type_changed(self) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            return
        new_type = self.qtype_var.get()
        self.session.change_type(self.current_index, new_type)
        self._load_question(self.current_index)
        self._mark_edited(immediate=True)

    def _toggle_answer(self, key: str) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            return
        question = self.session.questions[self.current_index]
        if question.type == "judge":
            return
        if question.type == "single":
            if self._answer_vars[key].get():
                for other_key, var in self._answer_vars.items():
                    var.set(other_key == key)
                question.answer = [key]
            else:
                question.answer = []
        else:
            question.answer = sorted(k for k, var in self._answer_vars.items() if var.get())
        self._mark_edited(immediate=True)

    def _on_judge_answer_changed(self) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            return
        question = self.session.questions[self.current_index]
        if question.type != "judge":
            return
        value = self.judge_var.get()
        question.answer = [value] if value in ("A", "B") else []
        self._mark_edited(immediate=True)

    def _on_option_text_changed(self, index: int, value: str) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            return
        question = self.session.questions[self.current_index]
        if 0 <= index < len(question.options):
            if question.options[index].text == value:
                return
            question.options[index].text = value
            self._mark_edited()

    def _on_add_option(self) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            return
        question = self.session.questions[self.current_index]
        if question.type == "judge" or len(question.options) >= 8:
            return
        used = {option.key for option in question.options}
        next_key = next((key for key in "ABCDEFGH" if key not in used), None)
        if next_key is None:
            return
        question.options.append(Option(next_key, ""))
        self.session.dirty = True
        self._load_question(self.current_index)
        self._mark_edited(immediate=True)

    def _on_delete_option(self, index: int) -> None:
        if self._loading or self.session is None or self.current_index < 0:
            return
        question = self.session.questions[self.current_index]
        if question.type == "judge" or len(question.options) <= 2:
            return
        if not 0 <= index < len(question.options):
            return
        removed_key = question.options[index].key
        question.options.pop(index)
        # Re-letter remaining options so the UI always shows A, B, C, ...
        mapping: dict[str, str] = {}
        for new_index, option in enumerate(question.options):
            new_key = "ABCDEFGH"[new_index]
            mapping[option.key] = new_key
            option.key = new_key
        old_answer = list(question.answer)
        new_answer: list[str] = []
        for key in old_answer:
            if key == removed_key:
                continue
            mapped = mapping.get(key)
            if mapped and mapped not in new_answer:
                new_answer.append(mapped)
        question.answer = sorted(new_answer)
        self.session.dirty = True
        self._load_question(self.current_index)
        self._mark_edited(immediate=True)

    def _on_acknowledge(self) -> None:
        if self.session is None or self.current_index < 0:
            return
        if self.session.has_content_issues(self.current_index):
            return
        self.session.acknowledge(self.current_index)
        self._refresh_after_edit()

    # -- saving ------------------------------------------------------------

    def _on_save(self) -> None:
        if self.session is None or self._scanning:
            return
        if getattr(self, "current_page", "review") != "review":
            return
        self._cancel_refresh_job()
        try:
            self._refresh_after_edit()
        except Exception:
            pass
        errors = self.session.blocking_errors()
        if errors:
            lines = [f"· {issue.message}" for issue in errors[:8]]
            if len(errors) > 8:
                lines.append(tr('…… 另有 {0} 条', len(errors) - 8))
            dialogs.show_error(
                tr('还不能保存'),
                tr('下面这些结构问题需要先修正：\n\n') + "\n".join(lines),
                parent=self,
            )
            first_no = next((issue.question_no for issue in errors if issue.question_no), None)
            if first_no:
                self._select_question(first_no - 1, reset_filters=True)
            return

        session = self.session
        issues = session.issues()
        complete = not issues
        if issues:
            missing = sum(
                1
                for question in session.questions
                if question.type in OBJECTIVE_TYPES and not question.answer
            )
            detail = tr('还有 {0} 条待处理提示', len(issues))
            if missing:
                detail += tr('，其中 {0} 道客观题还没有答案', missing)
            if not dialogs.ask_yes_no(
                tr('保存为草稿？'),
                tr('{0}。\n\n现在保存的是草稿（不会加入题库列表），之后还可以继续修改；也可以先返回把提示处理完。\n\n仍要保存吗？', detail),
                parent=self
            ):
                return

        if complete:
            stem = safe_filename(session.name or Path(session.source_name).stem or tr("未命名题库"))
            default_path = self.library.banks_dir / f"{stem}.json"
        else:
            default_path = session.default_output_path()
        target = dialogs.ask_save_file(
            self,
            tr("保存题库 JSON"),
            initialdir=str(default_path.parent),
            initialfile=default_path.name,
            defaultextension=".json",
            filetypes=[(tr("JSON 文件"), "*.json"), (tr("所有文件"), "*.*")],
        )
        if not target:
            return
        target_path = Path(target)
        banks_dir = self.library.banks_dir.resolve()
        try:
            parent_is_banks = target_path.resolve().parent == banks_dir
        except OSError:
            parent_is_banks = target_path.parent == self.library.banks_dir
        if parent_is_banks and not complete:
            dialogs.show_error(
                tr('还不能加入题库'),
                tr('当前还有待处理提示，不能直接保存到题库文件夹。\n请先处理完全部提示，或选择其他位置保存为草稿。'),
                parent=self,
            )
            return
        try:
            saved = session.save(target_path)
        except SaveValidationError as exc:
            dialogs.show_error(tr('保存失败'), str(exc), parent=self)
            return
        except OSError as exc:
            dialogs.show_error(tr('保存失败'), tr('无法写入文件：\n{0}', exc), parent=self)
            return
        self._refresh_all()
        note = ""
        if complete:
            try:
                if saved.resolve().parent == banks_dir:
                    note = tr('\n\n已加入本地题库列表，可以直接开始练习。')
                    self.home_selected_bank_file = saved.resolve().name
                else:
                    imported = self.library.import_json(saved)
                    note = tr('\n\n已复制到本地题库列表：{0}', imported.name)
                    self.home_selected_bank_file = imported.name
            except Exception as exc:
                note = tr('\n\n（未能加入题库列表：{0}）', exc)
            self._reload_library()
        else:
            note = tr('\n\n当前仍是草稿，尚未加入题库；处理完全部提示并再次保存后即可加入。')
        self._set_status(tr('已保存：{0}', saved))
        counts = session.stats()
        breakdown = tr('共 {0} 题', counts['total'])
        if counts.get("reference_total"):
            breakdown += (
                tr('（客观题 {0} 道 / 对照卡片 {1} 张', counts['objective_total'], counts['reference_total'])
                + (tr('，其中无答案卡片 {0} 张', counts['no_answer_cards']) if counts.get("no_answer_cards") else "")
                + tr("）")
            )
        dialogs.show_info(
            tr('保存成功'),
            tr('已保存到：\n{0}\n\n{1}。{2}', saved, breakdown, note),
            parent=self,
        )
        # After saving, close the loaded document and go back to the import
        # selection screen (the user explicitly asked not to stay stuck in the
        # loaded review view after saving).
        if self.session is session:
            self._close_review_session()
            self._set_status(
                tr("已保存并返回选择界面：{path}", path=str(saved))
            )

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

    # -- closing -----------------------------------------------------------

    def _on_close(self) -> None:
        if self._scanning:
            self._scanning = False
            self._scan_token += 1
            if self._scan_cancel_event is not None:
                self._scan_cancel_event.set()
        study = getattr(self, "_study_window", None)
        if study is not None and study.winfo_exists():
            if not dialogs.ask_yes_no(
                tr('正在练习'), tr('还有正在进行的练习 / 考试窗口，确定退出吗？'), parent=self
            ):
                return
        subjective = getattr(self, "_subjective_window", None)
        try:
            subjective_open = subjective is not None and subjective.winfo_exists()
        except Exception:
            subjective_open = False
        if subjective_open:
            if not dialogs.ask_yes_no(
                tr('正在学习主观题'), tr('还有正在进行的主观题窗口，确定退出吗？'), parent=self
            ):
                return
        if self.session is not None and self.session.dirty:
            if not dialogs.ask_yes_no(
                tr('尚未保存'),
                tr('还有尚未保存为 JSON 的修改，确定退出吗？'),
                parent=self
            ):
                return
        try:
            if self._llama_process is not None and self._llama_process.poll() is None:
                self._llama_process.terminate()
        except Exception:
            pass
        try:
            self.history.close()
        except Exception:
            pass
        try:
            self.subjective_deck.close()
        except Exception:
            pass
        self.destroy()


# Backwards-compatible alias (v0.2 name).
ReviewApp = LazyApp


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def _write_diagnostics(out_path: str, data_dir: str | Path | None = None) -> int:
    """Write a small JSON report about the runtime (used to verify packages)."""

    import io
    import json

    from .. import llama_runtime
    from ..documents.ocr import ocr_available, recognize_image
    from ..storage import ai_pack_dir, resolve_data_dir

    example = example_path()
    pack = ai_pack_dir()
    info: dict = {
        "version": __version__,
        "frozen": bool(getattr(sys, "frozen", False)),
        "data_dir": str(resolve_data_dir(data_dir)),
        "example_path": str(example) if example else None,
        "ai_pack_dir": str(pack) if pack else None,
        "ocr_available": ocr_available(),
        "bundled_llama_server": str(llama_runtime.find_bundled_server()) if llama_runtime.find_bundled_server() else None,
        "bundled_model": str(llama_runtime.find_bundled_model()) if llama_runtime.find_bundled_model() else None,
        "bundled_fonts": {
            kind: str(path) if (path := T.bundled_font_path(kind)) else None
            for kind in ("pixel", "opencode")
        },
    }
    if example is not None:
        try:
            result = extract_file(example)
            info["example_extract"] = {
                "total": result.stats.get("total"),
                "objective_total": result.stats.get("objective_total"),
                "reference_total": result.stats.get("reference_total"),
                "no_answer_cards": result.stats.get("no_answer_cards"),
                "issues": len(result.issues),
            }
        except Exception as exc:
            info["example_extract_error"] = f"{type(exc).__name__}: {exc}"
    if info["ocr_available"]:
        try:
            from PIL import Image, ImageDraw, ImageFont

            image = Image.new("RGB", (560, 120), "white")
            draw = ImageDraw.Draw(image)
            font = None
            for name in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\simsun.ttc"):
                try:
                    font = ImageFont.truetype(name, 38)
                    break
                except Exception:
                    continue
            draw.text((24, 34), tr('测试 OCR 123'), fill="black", font=font)
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
            info["ocr_test_lines"] = recognize_image(buffer.getvalue())
        except Exception as exc:
            info["ocr_test_error"] = f"{type(exc).__name__}: {exc}"
    Path(out_path).write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="lazyquiz-gui",
        description=tr('LazyQuiz 离线题库与刷题助手：文档审校导入、刷题、错题本、模拟考试。'),
    )
    parser.add_argument("input", nargs="?", help=tr('启动时自动打开的文档（.docx / .doc / .pdf）'))
    parser.add_argument("--page", choices=["home", "subjective", "exam", "banks", "wrong", "history", "review", "settings"], default=None, help=argparse.SUPPRESS)
    parser.add_argument("--data-dir", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--diagnose-out", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--version", action="version", version=f"lazyquiz {__version__}")
    parser.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.diagnose_out:
        return _write_diagnostics(args.diagnose_out, args.data_dir)

    try:
        app = LazyApp(
            initial_path=args.input,
            smoke_test=args.smoke_test,
            data_dir=args.data_dir,
            initial_page=args.page,
        )
    except tk.TclError as exc:
        print(tr('无法启动图形界面：{0}', exc), file=sys.stderr)
        return 1
    try:
        app.mainloop()
    except Exception:
        import traceback

        details = traceback.format_exc()
        try:
            (app.data_dir / "crash.log").write_text(details, encoding="utf-8")
        except Exception:
            pass
        try:
            dialogs.show_error(
                tr('程序出错'),
                tr('程序遇到错误，详情已写入数据目录的 crash.log：\n\n') + details[-900:],
                parent=app,
            )
        except Exception:
            pass
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
