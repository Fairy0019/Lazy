"""Study pages mixed into the main LazyApp window: home, exam, banks, wrong book,
history and settings.  Review-page / editor methods are split into
``review_page.py``, ``review_save.py``, ``review_editor.py`` and
``reference_editor.py``.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from .. import __version__
from ..history import now_iso
from ..i18n import tr
from ..library import LoadedBank
from ..logging_setup import get_logger
from ..study import (
    MODE_LABELS,
)
from . import dialogs
from . import theme as T
from .banks_page import BanksPageMixin
from .exam_page import ExamPageMixin
from .generator_page import GeneratorPageMixin
from .history_page import HistoryPageMixin
from .home_page import HomePageMixin
from .page_constants import (  # noqa: F401  (re-exported for tests/back-compat)
    NAV_ITEMS,
    PAGE_META,
    SIDEBAR_WIDTH_LABELS,
    STUDY_MODE_CARDS,
)
from .settings_page import SettingsPageMixin
from .study_window import (
    ResultWindow,
    StudyWindow,
)
from .subjective_pages import SubjectivePagesMixin
from .theme import (
    RoundedButton,
    px,
)
from .wrong_page import WrongPageMixin

logger = get_logger(__name__)


class StudyPagesMixin(
    HomePageMixin,
    ExamPageMixin,
    GeneratorPageMixin,
    BanksPageMixin,
    WrongPageMixin,
    HistoryPageMixin,
    SettingsPageMixin,
    SubjectivePagesMixin,
):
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
            "generator": self._refresh_generator_page,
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
            self.settings.save(
                self.data_dir / "settings.json",
                credential_store=getattr(self, "credential_store", None),
            )
        except Exception as exc:
            logger.warning("保存设置失败：%s", exc)

    # ------------------------------------------------------------------
    # Home page
    # ------------------------------------------------------------------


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


    # ------------------------------------------------------------------
    # Bank management page
    # ------------------------------------------------------------------


    # ------------------------------------------------------------------
    # Wrong book page
    # ------------------------------------------------------------------


    # ------------------------------------------------------------------
    # History page
    # ------------------------------------------------------------------


    # ------------------------------------------------------------------
    # Settings page
    # ------------------------------------------------------------------


    # -- theme switching ---------------------------------------------------


    # ------------------------------------------------------------------
    # AI-assisted extraction (v0.4)
    # ------------------------------------------------------------------


