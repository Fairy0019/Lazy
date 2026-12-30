"""Study pages mixed into the main LazyApp window: home, exam, banks, wrong book,
history and settings.  Review-page methods stay in ``gui.app``.
"""

from __future__ import annotations

import json
import queue
import threading
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import ttk

from .. import __version__, i18n
from ..ai import AIConfig, AIError, config_from_settings, endpoint_url, extract_file_with_ai
from ..ai import test_connection as ai_test_connection
from ..cards import format_intervals, normalize_intervals
from ..history import now_iso
from ..i18n import subject_choices, subject_display, tr
from ..library import BankImportError, LoadedBank, flatten_questions
from ..schema import OBJECTIVE_TYPES
from ..settings import AppSettings
from ..storage import open_folder
from ..study import (
    ALL_CHAPTERS,
    MODE_LABELS,
    chapters_for,
    display_answer,
    filter_by_chapter,
    format_duration,
    format_question_text,
    pick_questions,
    sample_exam,
    stored_item_to_question,
)
from . import dialogs
from . import theme as T
from .study_window import (
    BankPreviewWindow,
    ChapterStatsWindow,
    ResultWindow,
    ScrollArea,
    StudyWindow,
)
from .subjective_pages import SubjectivePagesMixin
from .theme import (
    RoundedButton,
    RoundedCombobox,
    RoundedEntry,
    RoundedSpinbox,
    bind_click,
    make_badge,
    make_button,
    px,
)

NAV_ITEMS = [
    ("home", "开始练习"),
    ("subjective", "主观题"),
    ("exam", "组卷考试"),
    ("banks", "题库管理"),
    ("wrong", "错题本"),
    ("history", "历史记录"),
    ("review", "导入审校"),
    ("settings", "设置"),
]

PAGE_META = {
    "home": ("开始练习", "客观题（单选 / 多选 / 判断）：选择题库和练习模式，开始今天的复习"),
    "subjective": (
        "主观题与对照题",
        "简答 / 论述 / 材料分析 / 名词解释 / 翻译 / 填空等参考答案卡片：浏览、回忆自评与待巩固",
    ),
    "exam": ("组卷考试", "多选题库与客观题型，设置题量和时长，交卷后统一判分"),
    "banks": ("题库管理", "导入 JSON 题库、查看或删除已有题库"),
    "wrong": ("错题本", "客观题最近一次作答错误的题目；重做正确后自动移出"),
    "history": ("历史记录", "双击任意记录查看每次答题的详情"),
    "review": ("导入与审校", "把 Word / PDF 题库文档变成可练习的 JSON"),
    "settings": ("设置", "本地 AI、在线 API（可选）、主观题复习间隔与数据目录"),
}

STUDY_MODE_CARDS = [
    ("quick", "快速练习", "选择即判，自动进入下一题", "快"),
    ("sequential", "顺序练习", "按题库顺序，逐题练习", "序"),
    ("random", "随机练习", "随机抽题，避免记位置", "随"),
    ("exam", "模拟考试", "自定题量与时长，交卷后统一评分", "考"),
    ("wrong", "错题练习", "重做做错的题，做对后自动移出", "错"),
    ("recite", "背题模式", "直接看题干与答案，快速过知识点", "背"),
]

# Simplified-Chinese source labels used to compute the fixed sidebar width.
# The width is calculated from these labels once and then kept identical for
# every interface language, so switching 简体 / 繁體 / English never makes the
# sidebar jump wider or narrower.
SIDEBAR_WIDTH_LABELS: tuple[str, ...] = (
    "离线题库 · 刷题助手",
    "切换到浅色模式",
    "切换到深色模式",
    "数据只保存在本机",
)


class StudyPagesMixin(SubjectivePagesMixin):
    """Mixin for :class:`lazyquiz.gui.app.LazyApp` implementing study features."""

    # ------------------------------------------------------------------
    # Sidebar & navigation
    # ------------------------------------------------------------------

    def _sidebar_width(self) -> int:
        """Fixed sidebar width matching the Simplified-Chinese layout."""

        from tkinter import font as tkfont

        def measure(font_spec, text: str) -> int:
            try:
                return tkfont.Font(root=self, font=font_spec).measure(text)
            except Exception:
                return 0

        pad_brand = px(self, 18)
        width = measure(self._font(18, "bold"), "LazyQuiz") + 2 * pad_brand
        width = max(
            width,
            measure(self._font(9), SIDEBAR_WIDTH_LABELS[0]) + 2 * pad_brand,
        )
        nav_pad = px(self, 10) + px(self, 12) + 2
        for _key, label in NAV_ITEMS:
            width = max(width, measure(self._font(10), label) + nav_pad + px(self, 10))
        toggle_pad = px(self, 8) + px(self, 10) + 2
        for label in SIDEBAR_WIDTH_LABELS[1:3]:
            width = max(width, measure(self._font(9), label) + toggle_pad + px(self, 8))
        footer_pad = 2 * pad_brand
        width = max(
            width,
            measure(self._font(8), f"v{__version__} · 完全离线") + footer_pad,
            measure(self._font(8), SIDEBAR_WIDTH_LABELS[3]) + footer_pad,
        )
        return max(px(self, 96), width + px(self, 8))

    def _build_sidebar(self, parent: tk.Frame) -> None:
        sidebar_width = self._sidebar_width()
        side = tk.Frame(parent, bg=T.SURFACE, width=sidebar_width)
        side.grid(row=0, column=0, sticky="ns")
        side.pack_propagate(False)
        self.sidebar = side
        self.sidebar_width = sidebar_width
        brand = tk.Frame(side, bg=T.SURFACE)
        brand.pack(fill="x", padx=px(self, 18), pady=(px(self, 18), px(self, 8)))
        tk.Label(brand, text="LazyQuiz", bg=T.SURFACE, fg=T.PRIMARY, font=self._font(18, "bold")).pack(anchor="w")
        tk.Label(
            brand,
            text=tr('离线题库 · 刷题助手'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(9),
            justify="left",
            wraplength=max(px(self, 60), sidebar_width - 2 * px(self, 18) - px(self, 4)),
        ).pack(anchor="w", pady=(px(self, 2), 0))

        nav = tk.Frame(side, bg=T.SURFACE)
        nav.pack(fill="x", padx=px(self, 10), pady=(px(self, 8), 0))
        self.nav_buttons: dict[str, RoundedButton] = {}
        for key, label in NAV_ITEMS:
            button = RoundedButton(
                nav,
                text=tr(label),
                anchor="w",
                bg=T.SURFACE,
                fg=T.TEXT,
                activebackground=T.HOVER_BG,
                activeforeground=T.PRIMARY_DARK,
                font=self._font(10),
                padx=px(self, 12),
                pady=px(self, 9),
                radius=8,
                cursor="hand2",
                command=lambda page_key=key: self.show_page(page_key),
            )
            button.pack(fill="x", pady=px(self, 2))
            self.nav_buttons[key] = button

        footer = tk.Label(
            side,
            text=tr('v{0} · 完全离线\n数据只保存在本机', __version__),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(8),
            justify="left",
            anchor="w",
            wraplength=max(px(self, 60), sidebar_width - 2 * px(self, 18) - px(self, 4)),
        )
        footer.pack(side="bottom", fill="x", padx=px(self, 18), pady=px(self, 14))

        self.theme_toggle_btn = RoundedButton(
            side,
            text=tr('切换到浅色模式') if T.is_dark() else tr('切换到深色模式'),
            anchor="w",
            bg=T.SURFACE,
            fg=T.PRIMARY_DARK,
            activebackground=T.PRIMARY_SOFT,
            activeforeground=T.PRIMARY_DARK,
            font=self._font(9),
            padx=px(self, 10),
            pady=px(self, 6),
            radius=8,
            cursor="hand2",
            command=self._on_toggle_theme,
        )
        self.theme_toggle_btn.pack(side="bottom", fill="x", padx=px(self, 8), pady=(0, px(self, 4)))

    def show_page(self, name: str) -> None:
        if name not in self.pages:
            name = "home"
        self.current_page = name
        for frame in self.pages.values():
            frame.grid_remove()
        self.pages[name].grid()
        for key, button in self.nav_buttons.items():
            active = key == name
            button.configure(
                bg=T.PRIMARY_SOFT if active else T.SURFACE,
                fg=T.PRIMARY_DARK if active else T.TEXT,
                font=self._font(10, "bold") if active else self._font(10),
                activebackground=T.PRIMARY_SOFT if active else T.HOVER_BG,
            )
        title, subtitle = PAGE_META[name]
        self.page_title_label.configure(text=tr(title))
        self.page_subtitle_label.configure(text=tr(subtitle))
        if name == "review":
            self.header_actions.pack(side="right")
            self._update_toolbar_state()
            self.status_right.configure(text=tr('修改实时生效 · 导出前请处理全部提示'))
            self._set_status(self._default_status())
            return
        self.header_actions.pack_forget()
        self.status_right.configure(text=tr('全部数据保存在本机 · 离线可用'))
        refreshers: dict[str, Callable[[], None]] = {
            "home": self._refresh_home_page,
            "subjective": self._refresh_subjective_page,
            "exam": self._refresh_exam_page,
            "banks": self._refresh_banks_page,
            "wrong": self._refresh_wrong_page,
            "history": self._refresh_history_page,
            "settings": self._refresh_settings_page,
        }
        refresher = refreshers.get(name)
        if refresher is not None:
            refresher()
        self._set_status(tr('就绪 · {0}', tr(title)))

    # ------------------------------------------------------------------
    # Shared helpers
    # ------------------------------------------------------------------

    def _reload_library(self) -> None:
        self.banks, self.invalid_banks = self.library.scan()
        names = {bank.path.name for bank in self.banks}
        if self.home_selected_bank_file not in names:
            self.home_selected_bank_file = self.banks[0].path.name if self.banks else None

    def _bank_by_file(self, file_name: str | None) -> LoadedBank | None:
        if not file_name:
            return None
        for bank in self.banks:
            if bank.path.name == file_name:
                return bank
        return None

    def _persist_settings(self) -> None:
        try:
            self.settings.save(self.data_dir / "settings.json")
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Home page
    # ------------------------------------------------------------------

    def _build_home_page(self) -> tk.Frame:
        page = tk.Frame(self.page_container, bg=T.BG)
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(2, weight=1)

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
        return page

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
            except Exception:
                pass

        hover_widgets = [
            cell,
            inner,
            badge,
            arrow,
            text,
            title_label,
            *text.winfo_children(),
        ]
        for widget in hover_widgets:
            widget.bind("<Enter>", on_enter, add="+")
            widget.bind("<Leave>", on_leave, add="+")
        bind_click(cell, lambda: self._home_start_mode(key))
        return cell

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

    # ------------------------------------------------------------------
    # Study session launcher & finish handler
    # ------------------------------------------------------------------

    def _start_study(
        self,
        questions: list[dict],
        mode: str,
        title: str,
        *,
        minutes: int = 0,
        record_mode: str | None = None,
    ) -> None:
        if not questions:
            dialogs.show_info(tr('提示'), tr('没有可用于本次练习的题目。'), parent=self)
            return
        existing = getattr(self, "_study_window", None)
        if existing is not None and existing.winfo_exists():
            dialogs.show_info(tr('提示'), tr('已有一个练习窗口正在运行，请先完成或关闭它。'), parent=self)
            try:
                existing.lift()
            except Exception:
                pass
            return
        # Clear any caret/focus in the main window before opening the popup so
        # closing the practice window never makes a text cursor jump back into
        # a previously focused input.
        try:
            self.focus_set()
        except Exception:
            pass
        self._study_window = StudyWindow(
            self,
            questions=questions,
            mode=mode,
            title=title,
            minutes=minutes,
            record_mode=record_mode or mode,
            on_finish=self._on_study_finished,
        )

    def _on_study_finished(self, items: list[dict], meta: dict) -> None:
        try:
            self.focus_set()
        except Exception:
            pass
        mode = meta.get("mode", "quick")
        record_mode = meta.get("record_mode", mode)
        if not items:
            if mode != "recite":
                dialogs.show_info(tr('提示'), tr('本次没有已提交的作答，未保存记录。'), parent=self)
            return
        try:
            self.history.record_attempt(
                record_mode,
                list(meta.get("bank_names") or []),
                items,
                str(meta.get("started_iso") or now_iso()),
                now_iso(),
                int(meta.get("elapsed") or 0),
            )
        except Exception as exc:
            dialogs.show_error(tr('保存记录失败'), tr('无法写入历史记录：{0}', exc), parent=self)
        if self.current_page == "wrong":
            self._refresh_wrong_page()
        if self.current_page == "history":
            self._refresh_history_page()
        title = tr('模拟考试结果') if mode == "exam" else tr('{0}结果', tr(MODE_LABELS.get(record_mode, record_mode)))
        self._result_window = ResultWindow(
            self,
            items,
            title=title,
            elapsed=int(meta.get("elapsed") or 0),
            mode=record_mode,
        )

    # ------------------------------------------------------------------
    # Exam page
    # ------------------------------------------------------------------

    def _build_exam_page(self) -> tk.Frame:
        page = tk.Frame(self.page_container, bg=T.BG)
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(0, weight=1)
        body = tk.Frame(page, bg=T.BG)
        body.grid(row=0, column=0, sticky="nsew", padx=px(self, 18), pady=px(self, 14))
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(0, weight=1)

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
        return page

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

    # ------------------------------------------------------------------
    # Bank management page
    # ------------------------------------------------------------------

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

    # ------------------------------------------------------------------
    # Wrong book page
    # ------------------------------------------------------------------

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

    def _on_wrong_filter_changed(self, _event=None) -> None:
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

    # ------------------------------------------------------------------
    # History page
    # ------------------------------------------------------------------

    def _build_history_page(self) -> tk.Frame:
        page = tk.Frame(self.page_container, bg=T.BG)
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(2, weight=1)
        self._attempts: list[dict] = []

        toolbar = tk.Frame(page, bg=T.BG)
        toolbar.grid(row=0, column=0, sticky="ew", padx=px(self, 18), pady=(px(self, 14), px(self, 6)))
        self.history_summary_label = tk.Label(toolbar, text="", bg=T.BG, fg=T.MUTED, font=self._font(9))
        self.history_summary_label.pack(side="left")
        make_button(toolbar, tr('刷新'), self._refresh_history_page, kind="secondary", size=9).pack(side="right")
        make_button(
            toolbar, tr('章节统计'), self._on_show_chapter_stats, kind="secondary", size=9
        ).pack(side="right", padx=(0, px(self, 8)))

        # Learning overview cards -----------------------------------------
        stats_frame = tk.Frame(page, bg=T.BG)
        stats_frame.grid(
            row=1, column=0, sticky="ew", padx=px(self, 12), pady=(px(self, 2), px(self, 8))
        )
        self.history_stat_labels: dict[str, tk.Label] = {}
        for column, (key, title) in enumerate(
            (
                ("attempts", tr('练习次数')),
                ("answered", tr('累计作答')),
                ("accuracy", tr('累计正确率')),
                ("wrong", tr('当前错题')),
                ("needs_work", tr('待巩固卡片')),
            )
        ):
            stats_frame.grid_columnconfigure(column, weight=1, uniform="hist_stat")
            stat_card = self._card(stats_frame)
            stat_card.grid(row=0, column=column, sticky="ew", padx=px(self, 6))
            inner = tk.Frame(stat_card, bg=T.SURFACE)
            inner.pack(fill="x", padx=px(self, 12), pady=px(self, 9))
            value = tk.Label(
                inner, text="–", bg=T.SURFACE, fg=T.TEXT, font=self._font(15, "bold")
            )
            value.pack(anchor="w")
            tk.Label(
                inner, text=title, bg=T.SURFACE, fg=T.MUTED, font=self._font(9)
            ).pack(anchor="w", pady=(px(self, 1), 0))
            self.history_stat_labels[key] = value

        card = self._card(page)
        card.grid(row=2, column=0, sticky="nsew", padx=px(self, 18), pady=(0, px(self, 14)))
        card.grid_rowconfigure(0, weight=1)
        card.grid_columnconfigure(0, weight=1)
        tree_frame = tk.Frame(card, bg=T.SURFACE)
        tree_frame.grid(row=0, column=0, sticky="nsew", padx=px(self, 10), pady=px(self, 10))
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)
        columns = ("time", "mode", "banks", "total", "correct", "score", "duration")
        self.history_tree = ttk.Treeview(tree_frame, columns=columns, show="headings", selectmode="browse")
        for column, heading, width, anchor in (
            ("time", tr('时间'), 150, "center"),
            ("mode", tr('模式'), 96, "center"),
            ("banks", tr('题库'), 280, "w"),
            ("total", tr('题量'), 58, "center"),
            ("correct", tr('答对'), 58, "center"),
            ("score", tr('得分'), 70, "center"),
            ("duration", tr('用时'), 70, "center"),
        ):
            self.history_tree.heading(column, text=heading, anchor=anchor)
            self.history_tree.column(column, width=px(self, width), anchor=anchor, stretch=(column == "banks"))
        history_scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.history_tree.yview)
        self.history_tree.configure(yscrollcommand=history_scroll.set)
        self.history_tree.grid(row=0, column=0, sticky="nsew")
        history_scroll.grid(row=0, column=1, sticky="ns")
        self.history_tree.bind("<Double-1>", self._on_history_open)
        return page

    def _refresh_history_stats(self) -> None:
        overview = {"attempts": 0, "answered": 0, "accuracy": 0, "wrong": 0}
        try:
            overview = self.history.overview()
        except Exception:
            pass
        needs_work = 0
        try:
            needs_work = self.subjective_deck.count_needs_work()
        except Exception:
            pass
        values = {
            "attempts": str(overview.get("attempts", 0)),
            "answered": str(overview.get("answered", 0)),
            "accuracy": f"{int(overview.get('accuracy', 0))}%",
            "wrong": str(overview.get("wrong", 0)),
            "needs_work": str(needs_work),
        }
        for key, label in getattr(self, "history_stat_labels", {}).items():
            try:
                label.configure(text=values.get(key, "–"))
            except Exception:
                pass

    def _refresh_history_page(self) -> None:
        self._reload_library()
        tree = self.history_tree
        tree.delete(*tree.get_children())
        try:
            self._attempts = self.history.list_attempts(limit=500)
        except Exception as exc:
            self._attempts = []
            self.history_summary_label.configure(text=tr('读取历史失败：{0}', exc))
            self._refresh_history_stats()
            return
        for attempt in self._attempts:
            try:
                banks = tr("、").join(json.loads(attempt.get("bank_names") or "[]"))
            except Exception:
                banks = str(attempt.get("bank_names") or "")
            total = int(attempt.get("total") or 0)
            correct = int(attempt.get("correct") or 0)
            score = round(correct / total * 100) if total else 0
            stamp = str(attempt.get("finished_at") or "").replace("T", " ")
            mode_label = tr(MODE_LABELS.get(attempt.get("mode", ""), attempt.get("mode", "")))
            tree.insert(
                "",
                "end",
                iid=str(attempt["id"]),
                values=(
                    stamp[:16],
                    mode_label,
                    banks or "—",
                    total,
                    correct,
                    tr('{0} 分', score),
                    format_duration(attempt.get("duration_sec", 0)),
                ),
            )
        self.history_summary_label.configure(text=tr('共 {0} 条记录（双击查看详情）', len(self._attempts)))
        self._refresh_history_stats()

    def _on_show_chapter_stats(self) -> None:
        try:
            rows = self.history.chapter_stats()
        except Exception as exc:
            dialogs.show_error(tr('读取失败'), tr('无法读取章节统计：{0}', exc), parent=self)
            return
        if not rows:
            dialogs.show_info(tr('提示'), tr('还没有作答记录，先去练习吧。'), parent=self)
            return
        existing = getattr(self, "_chapter_stats_window", None)
        try:
            if existing is not None and existing.winfo_exists():
                existing.lift()
                return
        except Exception:
            pass
        self._chapter_stats_window = ChapterStatsWindow(self, rows)

    def _on_history_open(self, _event=None) -> None:
        selection = self.history_tree.selection()
        if not selection:
            return
        try:
            attempt_id = int(selection[0])
            items = self.history.get_items(attempt_id)
        except Exception as exc:
            dialogs.show_error(tr('读取失败'), str(exc), parent=self)
            return
        if not items:
            dialogs.show_info(tr('提示'), tr('这条记录里没有题目。'), parent=self)
            return
        attempt = next((a for a in self._attempts if int(a["id"]) == attempt_id), {})
        stamp = str(attempt.get("finished_at") or "").replace("T", " ")[:16]
        ResultWindow(
            self,
            items,
            title=tr('历史记录 · {0}', stamp) if stamp else tr('历史记录'),
            elapsed=int(attempt.get("duration_sec") or 0),
            mode=str(attempt.get("mode") or "quick"),
        )

    # ------------------------------------------------------------------
    # Settings page
    # ------------------------------------------------------------------

    def _build_settings_page(self) -> tk.Frame:
        page = tk.Frame(self.page_container, bg=T.BG)
        page.grid_rowconfigure(0, weight=1)
        page.grid_columnconfigure(0, weight=1)
        scroll = ScrollArea(page, bg=T.BG)
        scroll.grid(row=0, column=0, sticky="nsew")
        inner = scroll.inner
        inner.grid_columnconfigure(0, weight=1)

        # --- Appearance card -------------------------------------------
        appearance_card = self._card(inner)
        appearance_card.grid(row=0, column=0, sticky="ew", padx=px(self, 18), pady=(px(self, 14), px(self, 10)))
        appearance_pad = tk.Frame(appearance_card, bg=T.SURFACE)
        appearance_pad.pack(fill="x", padx=px(self, 16), pady=px(self, 14))
        tk.Label(appearance_pad, text=tr('外观'), bg=T.SURFACE, fg=T.TEXT, font=self._font(11, "bold")).pack(anchor="w")
        tk.Label(
            appearance_pad,
            text=tr('浅色模式采用柔和的纸张色调（非纯白），深色模式低亮度分层；切换立即生效并保存到本机设置。'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(9),
            anchor="w",
        ).pack(anchor="w", pady=(px(self, 4), px(self, 6)))
        theme_row = tk.Frame(appearance_pad, bg=T.SURFACE)
        theme_row.pack(anchor="w")
        self.theme_var = tk.StringVar(value=self.settings.theme_mode)
        for value, label in (("light", tr('浅色模式')), ("dark", tr('深色模式'))):
            tk.Radiobutton(
                theme_row,
                text=label,
                value=value,
                variable=self.theme_var,
                command=self._on_theme_selected,
                bg=T.SURFACE,
                activebackground=T.SURFACE,
                fg=T.TEXT,
                selectcolor=T.SURFACE,
                highlightthickness=0,
                bd=0,
                font=self._font(10),
                cursor="hand2",
            ).pack(side="left", padx=(0, px(self, 22)))

        font_row = tk.Frame(appearance_pad, bg=T.SURFACE)
        font_row.pack(anchor="w", pady=(px(self, 10), 0))
        tk.Label(
            font_row, text=tr('界面字号'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9)
        ).pack(side="left", padx=(0, px(self, 8)))
        self.font_scale_var = tk.StringVar(value=f"{self.settings.font_scale:.1f}")
        for value, label in (("0.9", tr('小')), ("1.0", tr('标准')), ("1.1", tr('大')), ("1.2", tr('特大'))):
            tk.Radiobutton(
                font_row,
                text=label,
                value=value,
                variable=self.font_scale_var,
                command=self._on_font_scale_selected,
                bg=T.SURFACE,
                activebackground=T.SURFACE,
                fg=T.TEXT,
                selectcolor=T.SURFACE,
                highlightthickness=0,
                bd=0,
                font=self._font(10),
                cursor="hand2",
            ).pack(side="left", padx=(0, px(self, 16)))
        tk.Label(
            font_row,
            text=tr('立即生效（不影响题库与进度）'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(8),
        ).pack(side="left", padx=(px(self, 4), 0))

        family_row = tk.Frame(appearance_pad, bg=T.SURFACE)
        family_row.pack(anchor="w", pady=(px(self, 10), 0))
        tk.Label(
            family_row, text=tr("界面字体"), bg=T.SURFACE, fg=T.MUTED, font=self._font(9)
        ).pack(side="left", padx=(0, px(self, 8)))
        self.font_family_var = tk.StringVar(value=self.settings.font_family)
        for value in T.FONT_FAMILIES:
            tk.Radiobutton(
                family_row,
                text=tr(T.FONT_FAMILY_LABELS[value]),
                value=value,
                variable=self.font_family_var,
                command=self._on_font_family_selected,
                bg=T.SURFACE,
                activebackground=T.SURFACE,
                fg=T.TEXT,
                selectcolor=T.SURFACE,
                highlightthickness=0,
                bd=0,
                font=self._font(10),
                cursor="hand2",
            ).pack(side="left", padx=(0, px(self, 16)))
        tk.Label(
            family_row,
            text=tr("自带像素字体与 Inter，离线可用"),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(8),
        ).pack(side="left", padx=(px(self, 4), 0))

        language_row = tk.Frame(appearance_pad, bg=T.SURFACE)
        language_row.pack(anchor="w", pady=(px(self, 10), 0))
        tk.Label(
            language_row, text=tr("界面语言"), bg=T.SURFACE, fg=T.MUTED, font=self._font(9)
        ).pack(side="left", padx=(0, px(self, 8)))
        self.language_var = tk.StringVar(value=self.settings.language)
        for value in i18n.LANGUAGES:
            tk.Radiobutton(
                language_row,
                text=i18n.LANGUAGE_LABELS[value],
                value=value,
                variable=self.language_var,
                command=self._on_language_selected,
                bg=T.SURFACE,
                activebackground=T.SURFACE,
                fg=T.TEXT,
                selectcolor=T.SURFACE,
                highlightthickness=0,
                bd=0,
                font=self._font(10),
                cursor="hand2",
            ).pack(side="left", padx=(0, px(self, 16)))
        tk.Label(
            language_row,
            text=tr("题库名称默认使用导入文件名，可随时手动修改"),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(8),
        ).pack(side="left", padx=(px(self, 4), 0))

        # --- AI card ---------------------------------------------------
        ai_card = self._card(inner)
        ai_card.grid(row=1, column=0, sticky="ew", padx=px(self, 18), pady=(0, px(self, 10)))
        pad = tk.Frame(ai_card, bg=T.SURFACE)
        pad.pack(fill="x", padx=px(self, 16), pady=px(self, 14))
        tk.Label(pad, text=tr('AI 识别（可选增强）'), bg=T.SURFACE, fg=T.TEXT, font=self._font(11, "bold")).pack(anchor="w")
        tk.Label(
            pad,
            text=tr('规则解析是主路径；AI 识别只在“导入审校”页点击“AI 识别文档…”时使用。\n默认调用本地模型服务（完全离线）；也可以改用在线 API —— 在线模式会把文档文字发送给你填写的服务商，并按你的账号计费。'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(9),
            justify="left",
            wraplength=px(self, 760),
            anchor="w",
        ).pack(anchor="w", pady=(px(self, 4), px(self, 8)))

        self.ai_backend_var = tk.StringVar(value="local")
        backend_row = tk.Frame(pad, bg=T.SURFACE)
        backend_row.pack(anchor="w", pady=(0, px(self, 8)))
        tk.Label(backend_row, text=tr('默认使用'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9)).pack(side="left")
        for value, label in (("local", tr('本地 AI（离线）')), ("online", tr('在线 API（可选）'))):
            tk.Radiobutton(
                backend_row,
                text=label,
                value=value,
                variable=self.ai_backend_var,
                bg=T.SURFACE,
                activebackground=T.SURFACE,
                fg=T.TEXT,
                selectcolor=T.SURFACE,
                highlightthickness=0,
                bd=0,
                font=self._font(10),
                cursor="hand2",
            ).pack(side="left", padx=(px(self, 10), 0))

        def form_entry(parent, row, label, var, *, show=None, browse=None):
            tk.Label(parent, text=label, bg=T.SURFACE, fg=T.MUTED, font=self._font(9), anchor="w", width=14).grid(
                row=row, column=0, sticky="w", pady=px(self, 4)
            )
            entry = RoundedEntry(parent, textvariable=var, font=self._font(10), show=show or "")
            entry.grid(row=row, column=1, sticky="ew", pady=px(self, 4))
            if browse is not None:
                make_button(parent, tr('浏览…'), browse, kind="secondary", size=8).grid(
                    row=row, column=2, sticky="w", padx=(px(self, 6), 0), pady=px(self, 4)
                )
            return entry

        tk.Label(pad, text=tr('本地 AI（llama.cpp / Ollama 的 OpenAI 兼容接口）'), bg=T.SURFACE, fg=T.PRIMARY_DARK, font=self._font(10, "bold")).pack(
            anchor="w", pady=(px(self, 4), px(self, 4))
        )
        local_grid = tk.Frame(pad, bg=T.SURFACE)
        local_grid.pack(fill="x")
        local_grid.grid_columnconfigure(1, weight=1)
        self.local_url_var = tk.StringVar()
        self.local_model_var = tk.StringVar()
        self.local_server_var = tk.StringVar()
        self.local_model_path_var = tk.StringVar()
        form_entry(local_grid, 0, tr('接口地址'), self.local_url_var)
        form_entry(local_grid, 1, tr('模型名称'), self.local_model_var)
        form_entry(
            local_grid,
            2,
            "llama-server",
            self.local_server_var,
            browse=lambda: self._browse_into(
                self.local_server_var, tr('选择 llama-server 可执行文件'), [(tr('可执行文件'), "*.exe"), (tr('所有文件'), "*.*")]
            ),
        )
        form_entry(
            local_grid,
            3,
            tr('GGUF 模型'),
            self.local_model_path_var,
            browse=lambda: self._browse_into(
                self.local_model_path_var, tr('选择 GGUF 模型文件'), [(tr('GGUF 模型'), "*.gguf"), (tr('所有文件'), "*.*")]
            ),
        )
        tk.Label(
            pad,
            text=tr('提示：接口地址可指向已启动的 Ollama（如 http://127.0.0.1:11434/v1，模型名 qwen3:8b）或 llama-server；\n如果两项路径留空，程序会自动查找应用旁的 ai-pack 文件夹（llama-server + models/*.gguf）。'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(8),
            justify="left",
            wraplength=px(self, 760),
            anchor="w",
        ).pack(anchor="w", pady=(px(self, 4), px(self, 4)))
        test_local_row = tk.Frame(pad, bg=T.SURFACE)
        test_local_row.pack(fill="x", pady=(0, px(self, 6)))
        self.test_local_btn = make_button(
            test_local_row, tr('测试本地连接'), lambda: self._test_ai_backend("local"), kind="secondary", size=9
        )
        self.test_local_btn.pack(side="left")

        tk.Label(pad, text=tr('在线 API（可选，仅在你主动使用 AI 识别时发送文字）'), bg=T.SURFACE, fg=T.PRIMARY_DARK, font=self._font(10, "bold")).pack(
            anchor="w", pady=(px(self, 10), px(self, 4))
        )
        online_grid = tk.Frame(pad, bg=T.SURFACE)
        online_grid.pack(fill="x")
        online_grid.grid_columnconfigure(1, weight=1)
        self.online_url_var = tk.StringVar()
        self.online_model_var = tk.StringVar()
        self.online_key_var = tk.StringVar()
        form_entry(online_grid, 0, tr('接口地址'), self.online_url_var)
        form_entry(online_grid, 1, tr('模型名称'), self.online_model_var)
        self.online_key_entry = form_entry(online_grid, 2, "API Key", self.online_key_var, show="*")
        key_row = tk.Frame(pad, bg=T.SURFACE)
        key_row.pack(fill="x")
        self.show_key_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            key_row,
            text=tr('显示 API Key'),
            variable=self.show_key_var,
            command=self._toggle_online_key,
            bg=T.SURFACE,
            activebackground=T.SURFACE,
            fg=T.TEXT,
            selectcolor=T.SURFACE,
            highlightthickness=0,
            bd=0,
            font=self._font(9),
            cursor="hand2",
        ).pack(side="left")
        tk.Label(
            key_row,
            text=tr('API Key 只保存在本机数据目录的 settings.json 中，请勿把该文件发给别人。'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(8),
        ).pack(side="left", padx=(px(self, 10), 0))
        test_online_row = tk.Frame(pad, bg=T.SURFACE)
        test_online_row.pack(fill="x", pady=(px(self, 2), 0))
        self.test_online_btn = make_button(
            test_online_row, tr('测试在线连接'), lambda: self._test_ai_backend("online"), kind="secondary", size=9
        )
        self.test_online_btn.pack(side="left")

        # --- Subjective review card ------------------------------------
        subj_card = self._card(inner)
        subj_card.grid(row=2, column=0, sticky="ew", padx=px(self, 18), pady=(0, px(self, 10)))
        subj_pad = tk.Frame(subj_card, bg=T.SURFACE)
        subj_pad.pack(fill="x", padx=px(self, 16), pady=px(self, 14))
        tk.Label(
            subj_pad, text=tr('主观题复习间隔'), bg=T.SURFACE, fg=T.TEXT, font=self._font(11, "bold")
        ).pack(anchor="w")
        tk.Label(
            subj_pad,
            text=tr('在主观题页面用 B 回忆自评标记“掌握”后，会按下面的天数间隔安排下次复习；标记“不会 / 模糊”的卡片进入待巩固，不设日期。'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(9),
            justify="left",
            wraplength=px(self, 760),
            anchor="w",
        ).pack(anchor="w", pady=(px(self, 4), px(self, 8)))
        intervals_row = tk.Frame(subj_pad, bg=T.SURFACE)
        intervals_row.pack(anchor="w", pady=(0, px(self, 6)))
        tk.Label(
            intervals_row, text=tr('复习间隔（天）'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9)
        ).pack(side="left")
        self.subjective_intervals_var = tk.StringVar(
            value=format_intervals(self.settings.subjective_intervals)
        )
        self.subjective_intervals_entry = RoundedEntry(
            intervals_row, textvariable=self.subjective_intervals_var, width=26, font=self._font(10)
        )
        self.subjective_intervals_entry.pack(side="left", padx=(px(self, 8), px(self, 8)))
        tk.Label(
            intervals_row,
            text=tr('用逗号分隔，默认 1, 3, 7, 15, 30；最大 365 天'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(8),
        ).pack(side="left")
        self.subjective_cram_var = tk.BooleanVar(value=bool(self.settings.subjective_cram))
        tk.Checkbutton(
            subj_pad,
            text=tr('冲刺模式：忽略到期日（所有卡片随时可练；“今日到期”也会显示全部卡片）'),
            variable=self.subjective_cram_var,
            bg=T.SURFACE,
            activebackground=T.SURFACE,
            fg=T.TEXT,
            selectcolor=T.SURFACE,
            highlightthickness=0,
            bd=0,
            font=self._font(9),
            cursor="hand2",
        ).pack(anchor="w")

        # --- Data card -------------------------------------------------
        data_card = self._card(inner)
        data_card.grid(row=3, column=0, sticky="ew", padx=px(self, 18), pady=(0, px(self, 10)))
        data_pad = tk.Frame(data_card, bg=T.SURFACE)
        data_pad.pack(fill="x", padx=px(self, 16), pady=px(self, 14))
        tk.Label(data_pad, text=tr('数据与隐私'), bg=T.SURFACE, fg=T.TEXT, font=self._font(11, "bold")).pack(anchor="w")
        tk.Label(
            data_pad,
            text=tr('核心提取、题库与刷题记录全部保存在本机，不联网、无遥测。'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(9),
            anchor="w",
        ).pack(anchor="w", pady=(px(self, 4), px(self, 6)))
        self.data_dir_label = tk.Label(
            data_pad, text="", bg=T.SURFACE, fg=T.TEXT, font=self._font(9), anchor="w", justify="left"
        )
        self.data_dir_label.pack(anchor="w", pady=(0, px(self, 8)))
        data_buttons = tk.Frame(data_pad, bg=T.SURFACE)
        data_buttons.pack(anchor="w")
        make_button(
            data_buttons,
            tr('打开数据文件夹'),
            lambda: self._open_folder_safe(self.data_dir),
            kind="secondary",
            size=9,
        ).pack(side="left")
        make_button(
            data_buttons,
            tr('打开题库文件夹'),
            lambda: self._open_folder_safe(self.library.banks_dir),
            kind="ghost",
            size=9,
        ).pack(side="left", padx=(px(self, 8), 0))

        save_row = tk.Frame(inner, bg=T.BG)
        save_row.grid(row=4, column=0, sticky="ew", padx=px(self, 18), pady=(0, px(self, 16)))
        make_button(save_row, tr('保存设置'), self._on_save_settings, kind="primary").pack(side="left")
        tk.Label(
            save_row,
            text=tr('修改 AI 设置后请点击“保存设置”；AI 识别的结果仍会进入审校界面供你逐题核对。'),
            bg=T.BG,
            fg=T.MUTED,
            font=self._font(9),
        ).pack(side="left", padx=(px(self, 12), 0))
        self._settings_scroll = scroll
        # Mouse wheel scrolling must be bound after all child widgets exist.
        scroll.bind_wheel()
        return page

    def _refresh_settings_page(self) -> None:
        settings = self.settings
        self.theme_var.set(settings.theme_mode)
        self.font_family_var.set(settings.font_family)
        self.language_var.set(settings.language)
        self.font_scale_var.set(f"{settings.font_scale:.1f}")
        self.ai_backend_var.set(settings.ai_backend)
        self.local_url_var.set(settings.local_base_url)
        self.local_model_var.set(settings.local_model)
        self.local_server_var.set(settings.local_server_path)
        self.local_model_path_var.set(settings.local_model_path)
        self.online_url_var.set(settings.online_base_url)
        self.online_model_var.set(settings.online_model)
        self.online_key_var.set(settings.online_api_key)
        self.subjective_intervals_var.set(format_intervals(settings.subjective_intervals))
        self.subjective_cram_var.set(bool(settings.subjective_cram))
        self.data_dir_label.configure(text=str(self.data_dir))

    # -- theme switching ---------------------------------------------------

    def _on_theme_selected(self) -> None:
        if self._loading:
            return
        self.apply_theme_mode(self.theme_var.get())

    def _on_toggle_theme(self) -> None:
        if self._loading:
            return
        self.apply_theme_mode("light" if T.is_dark() else "dark")

    def _on_font_scale_selected(self) -> None:
        if self._loading:
            return
        try:
            scale = float(self.font_scale_var.get())
        except (TypeError, ValueError):
            scale = 1.0
        self.apply_font_scale(scale)

    def _on_font_family_selected(self) -> None:
        if self._loading:
            return
        self.apply_font_family(self.font_family_var.get())

    def _on_language_selected(self) -> None:
        if self._loading:
            return
        self.apply_language(self.language_var.get())

    def _rebuild_blocked(self, reason: str) -> bool:
        """Return True (and tell the user) when UI cannot be rebuilt now."""

        if self._scanning:
            dialogs.show_info(tr('提示'), tr("正在处理文档，请稍候再调整界面。"), parent=self)
            self._refresh_theme_controls()
            return True
        study = getattr(self, "_study_window", None)
        subjective = getattr(self, "_subjective_window", None)
        try:
            study_open = study is not None and study.winfo_exists()
        except Exception:
            study_open = False
        try:
            subjective_open = subjective is not None and subjective.winfo_exists()
        except Exception:
            subjective_open = False
        if study_open or subjective_open:
            dialogs.show_info(
                tr('提示'),
                tr("请先结束当前练习 / 考试 / 主观题窗口，再调整界面。"),
                parent=self,
            )
            self._refresh_theme_controls()
            return True
        return False

    def apply_font_family(self, value: object) -> bool:
        """Apply the global UI font choice immediately (rebuilds the UI)."""

        family = T.set_font_family(value)
        if self._rebuild_blocked("font"):
            T.set_font_family(self.settings.font_family)
            return False
        if family == self.settings.font_family and family == T.get_font_family():
            return True
        self.settings.font_family = family
        self._persist_settings()
        T.ensure_bundled_fonts()
        T.set_font_family(family)
        self._rebuild_ui_for_theme()
        T.apply_titlebar_theme(self)
        return True

    def apply_language(self, value: object) -> bool:
        """Switch UI language (简体中文 / English / 繁體中文) and rebuild UI."""

        language = i18n.normalize_language(value)
        if self._rebuild_blocked("language"):
            i18n.set_language(self.settings.language)
            return False
        if language == self.settings.language and language == i18n.get_language():
            return True
        self.settings.language = language
        self._persist_settings()
        i18n.set_language(language)
        self._rebuild_ui_for_theme()
        T.apply_titlebar_theme(self)
        return True

    def apply_font_scale(self, scale: object) -> bool:
        """Apply a UI font scale immediately (rebuilds the interface in place)."""

        scale = T.set_font_scale(scale)
        if self._scanning:
            dialogs.show_info(tr('提示'), tr('正在处理文档，请稍候再调整字号。'), parent=self)
            self._refresh_theme_controls()
            return False
        study = getattr(self, "_study_window", None)
        subjective = getattr(self, "_subjective_window", None)
        try:
            study_open = study is not None and study.winfo_exists()
        except Exception:
            study_open = False
        try:
            subjective_open = subjective is not None and subjective.winfo_exists()
        except Exception:
            subjective_open = False
        if study_open or subjective_open:
            dialogs.show_info(tr('提示'), tr('请先结束当前练习 / 考试 / 主观题窗口，再调整字号。'), parent=self)
            T.set_font_scale(self.settings.font_scale)
            self._refresh_theme_controls()
            return False
        if abs(scale - self.settings.font_scale) < 1e-6 and abs(scale - T.get_font_scale()) < 1e-6:
            return True
        self.settings.font_scale = scale
        self.font_scale = scale
        self._persist_settings()
        T.set_font_scale(scale)
        self._rebuild_ui_for_theme()
        T.apply_titlebar_theme(self)
        return True

    def apply_theme_mode(self, mode: str) -> bool:
        """Switch light/dark theme, persist it and rebuild the UI in place."""

        mode = "dark" if str(mode).strip().lower() == "dark" else "light"
        if self._scanning:
            dialogs.show_info(tr('提示'), tr('正在处理文档，请稍候再切换主题。'), parent=self)
            self._refresh_theme_controls()
            return False
        study = getattr(self, "_study_window", None)
        subjective = getattr(self, "_subjective_window", None)
        try:
            study_open = study is not None and study.winfo_exists()
        except Exception:
            study_open = False
        try:
            subjective_open = subjective is not None and subjective.winfo_exists()
        except Exception:
            subjective_open = False
        if study_open or subjective_open:
            dialogs.show_info(tr('提示'), tr('请先结束当前练习 / 考试 / 主观题窗口，再切换主题。'), parent=self)
            self._refresh_theme_controls()
            return False
        if mode == T.current_theme() and self.settings.theme_mode == mode:
            return True
        self.settings.theme_mode = mode
        self._persist_settings()
        T.apply_theme(mode)
        self._rebuild_ui_for_theme()
        T.apply_titlebar_theme(self)
        for child in self.winfo_children():
            if isinstance(child, tk.Toplevel):
                T.apply_titlebar_theme(child)
        return True

    def _refresh_theme_controls(self) -> None:
        """Reset appearance radio vars to the persisted values after a refusal."""

        try:
            self.theme_var.set(self.settings.theme_mode)
        except Exception:
            pass
        try:
            self.font_scale_var.set(f"{self.settings.font_scale:.1f}")
        except Exception:
            pass
        try:
            self.font_family_var.set(self.settings.font_family)
        except Exception:
            pass
        try:
            self.language_var.set(self.settings.language)
        except Exception:
            pass

    def _rebuild_ui_for_theme(self) -> None:
        current_page = getattr(self, "current_page", "home")
        review_index = self.current_index
        session = self.session
        self._cancel_refresh_job()
        for child in list(self.winfo_children()):
            try:
                child.destroy()
            except Exception:
                pass
        self.configure(bg=T.BG)
        self.pages = {}
        self._answer_vars = {}
        self._issue_entries = []
        self._refresh_job = None
        self._suppress_select = False
        self._loading = False
        self._loading_filters = False
        self._study_window = None
        self._subjective_window = None
        self._result_window = None
        self._chapter_stats_window = None
        i18n.set_language(self.settings.language)
        T.set_font_family(self.settings.font_family)
        self.font_scale = T.set_font_scale(self.settings.font_scale)
        T.ensure_bundled_fonts()
        self.family = T.pick_font_family(self)
        self.title(tr("LazyQuiz · 离线题库与刷题助手"))

        self._setup_style()
        self._build_ui()
        self._show_empty_state()
        self._update_toolbar_state()

        # Restore the review workbench state (same ReviewSession object).
        if session is not None:
            self._loading = True
            try:
                self.name_var.set(session.name)
                self.subject_var.set(subject_display(session.bank.subject))
                self.subject_combo.configure(values=subject_choices(session.bank.subject))
            finally:
                self._loading = False
            self._populate_question_tree()
            if session.issues():
                self._reset_filters()
                self._populate_question_tree()
            self._refresh_all()
            self._show_editor()
            if 0 <= review_index < len(session.questions):
                self._select_question(review_index)

        self.show_page(current_page)

    def _browse_into(self, var: tk.StringVar, title: str, filetypes: list[tuple[str, str]]) -> None:
        path = dialogs.ask_open_file(self, title, filetypes=filetypes)
        if path:
            var.set(path)

    def _toggle_online_key(self) -> None:
        self.online_key_entry.configure(show="" if self.show_key_var.get() else "*")

    def _open_folder_safe(self, folder: Path) -> None:
        try:
            open_folder(folder)
        except Exception as exc:
            dialogs.show_error(tr('无法打开文件夹'), str(exc), parent=self)

    def _collect_settings_from_ui(self) -> AppSettings:
        settings = AppSettings.from_dict(self.settings.to_dict())
        backend = self.ai_backend_var.get()
        settings.ai_backend = backend if backend in ("local", "online") else "local"
        settings.local_base_url = self.local_url_var.get().strip()
        settings.local_model = self.local_model_var.get().strip()
        settings.local_server_path = self.local_server_var.get().strip()
        settings.local_model_path = self.local_model_path_var.get().strip()
        settings.online_base_url = self.online_url_var.get().strip()
        settings.online_model = self.online_model_var.get().strip()
        settings.online_api_key = self.online_key_var.get().strip()
        settings.subjective_intervals = normalize_intervals(
            self.subjective_intervals_var.get()
        )
        settings.subjective_cram = bool(self.subjective_cram_var.get())
        try:
            value = round(float(self.font_scale_var.get()), 2)
            if any(abs(value - allowed) < 1e-6 for allowed in T.FONT_SCALES):
                settings.font_scale = value
        except (TypeError, ValueError):
            pass
        try:
            family = self.font_family_var.get()
            if family in T.FONT_FAMILIES:
                settings.font_family = family
        except Exception:
            pass
        try:
            settings.language = i18n.normalize_language(self.language_var.get())
        except Exception:
            pass
        return settings

    def _on_save_settings(self) -> None:
        settings = self._collect_settings_from_ui()
        active = settings.active_ai()
        if not active["base_url"] or not active["model"]:
            dialogs.show_warning(tr('提示'), tr('当前默认使用的 AI 后端需要填写接口地址和模型名称。'), parent=self)
            return
        if settings.ai_backend == "online" and not active["api_key"]:
            dialogs.show_warning(tr('提示'), tr('已选择在线 API，请先填写 API Key。'), parent=self)
            return
        try:
            settings.save(self.data_dir / "settings.json")
        except Exception as exc:
            dialogs.show_error(tr('保存失败'), tr('无法写入设置文件：{0}', exc), parent=self)
            return
        self.settings = settings
        dialogs.show_info(tr('已保存'), tr('设置已保存到本机。'), parent=self)

    def _test_ai_backend(self, backend: str) -> None:
        settings = self._collect_settings_from_ui()
        if backend == "online":
            config = AIConfig(
                base_url=settings.online_base_url,
                model=settings.online_model,
                api_key=settings.online_api_key,
                backend="online",
                timeout=45,
                max_retries=0,
            )
            button = self.test_online_btn
        else:
            config = AIConfig(
                base_url=settings.local_base_url,
                model=settings.local_model,
                api_key=settings.local_api_key,
                backend="local",
                timeout=45,
                max_retries=0,
            )
            button = self.test_local_btn
        try:
            endpoint_url(config.base_url)
            if not config.model.strip():
                raise AIError(tr('未填写模型名称。'))
            if backend == "online" and not config.api_key.strip():
                raise AIError(tr('未填写 API Key。'))
        except AIError as exc:
            dialogs.show_warning(tr('提示'), str(exc), parent=self)
            return
        button.configure(state="disabled", text=tr('测试中…'))
        result_queue: queue.Queue = queue.Queue()

        def worker() -> None:
            try:
                reply = ai_test_connection(config)
                result_queue.put(("ok", reply))
            except Exception as exc:
                result_queue.put(("error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

        def poll() -> None:
            try:
                kind, payload = result_queue.get_nowait()
            except queue.Empty:
                self.after(100, poll)
                return
            if not button.winfo_exists():
                return
            button.configure(state="normal", text=tr('测试本地连接') if backend == "local" else tr('测试在线连接'))
            if kind == "ok":
                dialogs.show_info(
                    tr('连接成功'),
                    tr('接口可以正常调用。\n\n模型返回：') + " ".join(str(payload).split())[:80],
                    parent=self,
                )
            else:
                dialogs.show_error(tr('连接失败'), str(payload), parent=self)

        self.after(100, poll)

    # ------------------------------------------------------------------
    # AI-assisted extraction (v0.4)
    # ------------------------------------------------------------------

    def _on_ai_import(self) -> None:
        if self._scanning:
            return
        settings = self._collect_settings_from_ui()
        active = settings.active_ai()
        try:
            endpoint_url(active["base_url"])
            if not active["model"]:
                raise AIError(tr('未填写模型名称，请先到“设置”页配置。'))
            if active["backend"] == "online" and not active["api_key"]:
                raise AIError(tr('在线 API 尚未填写 API Key，请到“设置”页配置。'))
        except AIError as exc:
            if dialogs.ask_yes_no(tr('AI 尚未配置'), tr('{0}\n\n现在去设置页配置吗？', exc), parent=self):
                self.show_page("settings")
            return
        if active["backend"] == "online":
            if not dialogs.ask_yes_no(
                tr('使用在线 API 识别？'),
                tr('将把所选文档的文字发送到：\n{0}\n模型：{1}\n\n这会消耗你账号的 API 额度。是否继续？', active['base_url'], active['model']),
                parent=self
            ):
                return
        if not self._confirm_discard():
            return
        initial = (
            str(Path(self.session.source_path).parent)
            if self.session is not None and self.session.source_path
            else str(Path.home() / "Desktop")
        )
        path = dialogs.ask_open_file(
            self,
            tr("选择要 AI 识别的题库文档（.docx / .doc / .pdf）"),
            initialdir=initial,
            filetypes=[
                (tr("支持的文档"), "*.docx *.doc *.pdf"),
                (tr("Word 文档"), "*.docx *.doc"),
                (tr("PDF 文档"), "*.pdf"),
                (tr("所有文件"), "*.*"),
            ],
        )
        if not path:
            return
        try:
            settings.save(self.data_dir / "settings.json")
            self.settings = settings
        except Exception:
            pass
        self._start_ai_extract(Path(path), settings)

    def _start_ai_extract(self, path: Path, settings: AppSettings) -> None:
        if self._scanning:
            return
        if self.current_page != "review":
            self.show_page("review")
        self._scanning = True
        self._scan_token += 1
        token = self._scan_token
        scan_queue: queue.Queue = queue.Queue()
        self._scan_queue = scan_queue
        cancel_event = threading.Event()
        self._scan_cancel_event = cancel_event
        self.progress_label.configure(text=tr('正在启动 AI 并识别：{0} …', path.name))
        self.progress_frame.grid(row=1, column=0, sticky="ew")
        self.progress_bar.start(12)
        self._update_toolbar_state()
        self._set_status(tr('正在用 AI 识别 {0} …', path.name))
        self.update_idletasks()

        def worker() -> None:
            try:
                config = config_from_settings(settings)
                if settings.ai_backend == "local":
                    from .. import llama_runtime

                    process = llama_runtime.ensure_local_server(settings)
                    if process is not None:
                        self._llama_process = process
                result = extract_file_with_ai(
                    path,
                    config,
                    progress=lambda message: scan_queue.put(("progress", token, message)),
                    cancel_event=cancel_event,
                )
                scan_queue.put(("done", token, result))
            except Exception as exc:
                scan_queue.put(("error", token, str(exc)))

        threading.Thread(target=worker, daemon=True, name="lazyquiz-ai").start()
        self.after(80, lambda: self._poll_scan(token))
