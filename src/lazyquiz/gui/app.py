"""LazyQuiz desktop application shell (Tkinter).

Owns the main window, DPI handling, ttk styling and application entry point.
Review-workbench and study-page methods are provided by mixins in this package.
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
from ..cards import SubjectiveDeck
from ..credentials import CredentialStore
from ..history import HistoryStore
from ..i18n import tr
from ..library import BankLibrary
from ..logging_setup import get_logger, setup_logging
from ..pipeline import extract_file
from ..review import ReviewSession
from ..settings import AppSettings
from ..storage import example_path, resolve_data_dir
from . import dialogs
from . import theme as T
from .reference_editor import ReferenceEditorMixin
from .review_constants import (  # noqa: F401  (re-exported for tests/back-compat)
    RADIO_TYPE_LABELS,
    TYPE_FILTERS,
    TYPE_KEYS,
    _type_filter_labels,
    _type_filter_value,
)
from .review_editor import ReviewEditorMixin
from .review_page import ReviewPageMixin
from .study_pages import StudyPagesMixin
from .theme import apply_icon, make_button, make_card

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------


class LazyApp(
    ReviewPageMixin,
    ReviewEditorMixin,
    ReferenceEditorMixin,
    StudyPagesMixin,
    tk.Tk,
):
    """Unified window: study pages (home/exam/banks/wrong/history/settings) +
    the embedded document review workbench (``导入审校``)."""

    def __init__(
        self,
        initial_path: str | Path | None = None,
        smoke_test: bool = False,
        data_dir: str | Path | None = None,
        initial_page: str | None = None,
        credential_store: CredentialStore | None = None,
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
        setup_logging(self.data_dir)
        self.library = BankLibrary(self.data_dir / "banks")
        self.history = HistoryStore(self.data_dir / "history.db")
        self.subjective_deck = SubjectiveDeck(self.data_dir / "history.db")
        self.credential_store = (
            credential_store if credential_store is not None else CredentialStore()
        )
        self.settings = AppSettings.load(
            self.data_dir / "settings.json",
            credential_store=self.credential_store,
        )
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
        except Exception as exc:
            logger.debug("切换 ttk clam 主题失败，继续使用默认主题：%s", exc)
        self._setup_basic_styles(style)
        self._setup_flat_input_styles(style)
        self._setup_tree_styles(style)
        self._setup_scroll_progress_styles(style)

    def _setup_basic_styles(self, style: ttk.Style) -> None:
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

    def _setup_flat_input_styles(self, style: ttk.Style) -> None:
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
            except Exception as exc:
                logger.debug("设置 Combobox 列表颜色失败：%s", exc)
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

    def _setup_tree_styles(self, style: ttk.Style) -> None:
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
        except Exception as exc:
            logger.debug("移除 Treeview 外框失败：%s", exc)

    def _setup_scroll_progress_styles(self, style: ttk.Style) -> None:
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
            "generator": self._build_generator_page,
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


    # -- shortcuts ---------------------------------------------------------


    # -- toolbar / state helpers ------------------------------------------


    # -- coarse UI refresh -------------------------------------------------


    # -- filters -----------------------------------------------------------


    # -- loading a document ------------------------------------------------


    # -- selecting / loading a question ------------------------------------


    # -- editing handlers --------------------------------------------------


    # -- saving ------------------------------------------------------------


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
        except Exception as exc:
            logger.warning("关闭本地 llama-server 失败：%s", exc)
        try:
            self.history.close()
        except Exception as exc:
            logger.warning("关闭历史数据库失败：%s", exc)
        try:
            self.subjective_deck.close()
        except Exception as exc:
            logger.warning("关闭主观题卡片数据库失败：%s", exc)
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
            logger.warning("诊断：示例题库解析失败：%s", exc)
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
            logger.warning("诊断：OCR 实测失败：%s", exc)
            info["ocr_test_error"] = f"{type(exc).__name__}: {exc}"
    Path(out_path).write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="lazyquiz-gui",
        description=tr('LazyQuiz 离线题库与刷题助手：文档审校导入、刷题、错题本、模拟考试。'),
    )
    parser.add_argument("input", nargs="?", help=tr('启动时自动打开的文档（.docx / .doc / .pdf）'))
    parser.add_argument("--page", choices=["home", "subjective", "exam", "generator", "banks", "wrong", "history", "review", "settings"], default=None, help=argparse.SUPPRESS)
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
        logger.error("GUI 主循环发生未处理异常：\n%s", details)
        try:
            (app.data_dir / "crash.log").write_text(details, encoding="utf-8")
        except Exception as write_exc:
            logger.warning("写入 crash.log 失败：%s", write_exc)
        try:
            dialogs.show_error(
                tr('程序出错'),
                tr('程序遇到错误，详情已写入数据目录的 crash.log：\n\n') + details[-900:],
                parent=app,
            )
        except Exception as dialog_exc:
            logger.warning("显示崩溃提示对话框失败：%s", dialog_exc)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
