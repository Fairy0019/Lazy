"""Settings page mixin: appearance, language/font, AI, intervals and data."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
import zipfile
from pathlib import Path

from .. import __version__, i18n
from ..ai import AIConfig, AIError, config_from_settings, endpoint_url, extract_file_with_ai
from ..ai import test_connection as ai_test_connection
from ..backup import (
    BackupError,
    create_safety_backup,
    export_backup,
    inspect_backup,
    restore_backup,
    suggested_backup_name,
)
from ..cards import SubjectiveDeck, format_intervals, normalize_intervals
from ..history import HistoryStore
from ..i18n import subject_choices, subject_display, tr
from ..library import BankLibrary
from ..logging_setup import get_logger
from ..settings import AppSettings
from ..storage import open_folder
from ..support import export_diagnostics, suggested_diagnostics_name
from . import dialogs
from . import theme as T
from .study_window import (
    ScrollArea,
)
from .theme import (
    RoundedEntry,
    make_button,
    px,
)

logger = get_logger(__name__)


class SettingsPageMixin:
    """Page mixin for LazyApp."""

    def _build_settings_page(self) -> tk.Frame:
        page = tk.Frame(self.page_container, bg=T.BG)
        page.grid_rowconfigure(0, weight=1)
        page.grid_columnconfigure(0, weight=1)
        scroll = ScrollArea(page, bg=T.BG)
        scroll.grid(row=0, column=0, sticky="nsew")
        inner = scroll.inner
        inner.grid_columnconfigure(0, weight=1)

        self._build_appearance_card(inner)
        self._build_ai_card(inner)
        self._build_subjective_card(inner)
        self._build_data_card(inner)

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


    def _build_appearance_card(self, inner: tk.Frame) -> None:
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
        self._build_font_language_rows(appearance_pad)

    def _build_font_language_rows(self, appearance_pad: tk.Frame) -> None:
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

    def _build_ai_card(self, inner: tk.Frame) -> None:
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
        self._build_local_ai_fields(pad)
        self._build_online_ai_fields(pad)

    def _build_local_ai_fields(self, pad: tk.Frame) -> None:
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
        self._form_entry(local_grid, 0, tr('接口地址'), self.local_url_var)
        self._form_entry(local_grid, 1, tr('模型名称'), self.local_model_var)
        self._form_entry(
            local_grid,
            2,
            "llama-server",
            self.local_server_var,
            browse=lambda: self._browse_into(
                self.local_server_var, tr('选择 llama-server 可执行文件'), [(tr('可执行文件'), "*.exe"), (tr('所有文件'), "*.*")]
            ),
        )
        self._form_entry(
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

    def _build_online_ai_fields(self, pad: tk.Frame) -> None:
        tk.Label(pad, text=tr('在线 API（可选，仅在你主动使用 AI 识别时发送文字）'), bg=T.SURFACE, fg=T.PRIMARY_DARK, font=self._font(10, "bold")).pack(
            anchor="w", pady=(px(self, 10), px(self, 4))
        )
        online_grid = tk.Frame(pad, bg=T.SURFACE)
        online_grid.pack(fill="x")
        online_grid.grid_columnconfigure(1, weight=1)
        self.online_url_var = tk.StringVar()
        self.online_model_var = tk.StringVar()
        self.online_key_var = tk.StringVar()
        self._form_entry(online_grid, 0, tr('接口地址'), self.online_url_var)
        self._form_entry(online_grid, 1, tr('模型名称'), self.online_model_var)
        self.online_key_entry = self._form_entry(online_grid, 2, "API Key", self.online_key_var, show="*")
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
        credential_store = getattr(self, "credential_store", None)
        if credential_store is not None and credential_store.uses_system_store:
            key_storage_text = tr(
                'API Key 保存在 Windows 凭据管理器（系统凭据存储）中，不写入 settings.json。'
            )
        else:
            key_storage_text = tr(
                '当前系统不支持凭据管理器，API Key 将保存在本机 settings.json 中，请勿把该文件发给别人。'
            )
        tk.Label(
            key_row,
            text=key_storage_text,
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(8),
        ).pack(side="left", padx=(px(self, 10), 0))
        make_button(
            key_row,
            tr('清除密钥'),
            self._clear_online_key,
            kind="ghost",
            size=8,
        ).pack(side="left", padx=(px(self, 8), 0))
        test_online_row = tk.Frame(pad, bg=T.SURFACE)
        test_online_row.pack(fill="x", pady=(px(self, 2), 0))
        self.test_online_btn = make_button(
            test_online_row, tr('测试在线连接'), lambda: self._test_ai_backend("online"), kind="secondary", size=9
        )
        self.test_online_btn.pack(side="left")

    def _build_subjective_card(self, inner: tk.Frame) -> None:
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

    def _build_data_card(self, inner: tk.Frame) -> None:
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
        make_button(
            data_buttons,
            tr('导出诊断信息…'),
            self._on_export_diagnostics,
            kind="ghost",
            size=9,
        ).pack(side="left", padx=(px(self, 8), 0))
        make_button(
            data_buttons,
            tr('清空学习记录…'),
            self._on_clear_learning_data,
            kind="ghost",
            size=9,
        ).pack(side="left", padx=(px(self, 8), 0))
        backup_buttons = tk.Frame(data_pad, bg=T.SURFACE)
        backup_buttons.pack(anchor="w", pady=(px(self, 8), 0))
        make_button(
            backup_buttons,
            tr('导出备份…'),
            self._on_export_backup,
            kind="secondary",
            size=9,
        ).pack(side="left")
        make_button(
            backup_buttons,
            tr('导入备份…'),
            self._on_restore_backup,
            kind="ghost",
            size=9,
        ).pack(side="left", padx=(px(self, 8), 0))
        tk.Label(
            backup_buttons,
            text=tr('备份包含题库、刷题历史与设置；不包含 API Key。'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(8),
        ).pack(side="left", padx=(px(self, 10), 0))

    def _form_entry(self, parent, row, label, var, *, show=None, browse=None):
        tk.Label(
            parent,
            text=label,
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(9),
            anchor="w",
            width=14,
        ).grid(row=row, column=0, sticky="w", pady=px(self, 4))
        entry = RoundedEntry(parent, textvariable=var, font=self._font(10), show=show or "")
        entry.grid(row=row, column=1, sticky="ew", pady=px(self, 4))
        if browse is not None:
            make_button(parent, tr('浏览…'), browse, kind="secondary", size=8).grid(
                row=row, column=2, sticky="w", padx=(px(self, 6), 0), pady=px(self, 4)
            )
        return entry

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

    def _clear_online_key(self) -> None:
        self.online_key_var.set("")
        self.show_key_var.set(False)
        self.online_key_entry.configure(show="*")

    def _open_folder_safe(self, folder: Path) -> None:
        try:
            open_folder(folder)
        except Exception as exc:
            dialogs.show_error(tr('无法打开文件夹'), str(exc), parent=self)

    def _has_learning_records(self) -> bool:
        if (self.data_dir / "history.db").exists():
            return True
        try:
            if self.history.attempt_count() > 0:
                return True
        except Exception as exc:
            logger.warning("检查刷题历史是否可清空失败：%s", exc)
            return True
        try:
            return bool(self.subjective_deck.all_progress())
        except Exception as exc:
            logger.warning("检查主观题进度是否可清空失败：%s", exc)
            return True

    def _verified_clear_safety_backup(self, safety: Path | None) -> Path:
        if safety is None:
            raise BackupError("未能生成安全备份文件。")
        path = Path(safety)
        info = inspect_backup(path)
        if not info.has_history:
            raise BackupError("安全备份中缺少刷题历史数据库。")
        with zipfile.ZipFile(path) as archive:
            if archive.testzip() is not None:
                raise BackupError("安全备份 ZIP 校验失败。")
            if "history.db" not in archive.namelist():
                raise BackupError("安全备份中缺少 history.db。")
        return path

    def _on_clear_learning_data(self) -> None:
        if self._scanning:
            dialogs.show_info(tr('提示'), tr('正在处理文档，请稍候再清空学习记录。'), parent=self)
            return
        if not self._has_learning_records():
            dialogs.show_info(
                tr('没有可清空的学习记录'),
                tr('当前没有可清空的刷题历史、错题或主观题卡片进度。'),
                parent=self,
            )
            return
        if not dialogs.ask_yes_no(
            tr('清空学习记录'),
            tr(
                '将清空全部刷题历史、错题记录与主观题卡片学习进度（题库和设置保留）。\n\n'
                '此操作不可撤销；清空前会自动创建一份安全备份。确定继续吗？'
            ),
            parent=self,
            yes_label=tr('清空'),
            no_label=tr('取消'),
        ):
            return
        try:
            safety = create_safety_backup(self.data_dir, __version__)
        except Exception as exc:
            logger.warning("清空学习记录前创建安全备份失败：%s", exc)
            dialogs.show_error(
                tr('清空已中止'),
                tr('无法创建清空前的安全备份，学习记录未被修改。\n\n{0}', exc),
                parent=self,
            )
            return
        if safety is None:
            logger.warning("清空学习记录前创建安全备份失败：未生成备份文件")
            dialogs.show_error(
                tr('清空已中止'),
                tr('未能生成安全备份文件，学习记录未被修改。'),
                parent=self,
            )
            return
        try:
            safety = self._verified_clear_safety_backup(safety)
        except Exception as exc:
            logger.warning("清空学习记录前的安全备份校验失败：%s", exc)
            dialogs.show_error(
                tr('清空已中止'),
                tr('安全备份校验失败，学习记录未被修改。\n\n{0}', exc),
                parent=self,
            )
            return
        try:
            self.history.clear()
            self.subjective_deck.clear()
        except Exception as exc:
            logger.warning("清空学习记录失败：%s", exc)
            dialogs.show_error(tr('清空失败'), tr('无法清空学习记录：\n{0}', exc), parent=self)
            return
        dialogs.show_info(
            tr('已清空'),
            tr(
                '已清空刷题历史、错题与主观题卡片进度。\n\n清空前的数据已自动备份到：\n{0}',
                str(safety),
            ),
            parent=self,
        )

    def _on_export_diagnostics(self) -> None:
        target = dialogs.ask_save_file(
            self,
            tr('导出诊断信息'),
            initialdir=str(Path.home() / 'Desktop'),
            initialfile=suggested_diagnostics_name(),
            defaultextension='.json',
            filetypes=[(tr('JSON 文件'), '*.json'), (tr('所有文件'), '*.*')],
        )
        if not target:
            return
        try:
            export_diagnostics(
                self.data_dir,
                target,
                app_version=__version__,
                extra={
                    "ui_language": self.settings.language,
                    "theme_mode": self.settings.theme_mode,
                    "font_family": self.settings.font_family,
                },
            )
        except Exception as exc:
            logger.warning("导出诊断信息失败：%s", exc)
            dialogs.show_error(tr('导出失败'), tr('无法导出诊断信息：\n{0}', exc), parent=self)
            return
        dialogs.show_info(
            tr('导出成功'),
            tr(
                '诊断信息已导出：\n{0}\n\n已自动隐藏 API Key 与 Authorization 信息；日志末尾会包含本机路径。',
                target,
            ),
            parent=self,
        )

    def _on_export_backup(self) -> None:
        if self._scanning:
            dialogs.show_info(tr('提示'), tr('正在处理文档，请稍候再导出备份。'), parent=self)
            return
        target = dialogs.ask_save_file(
            self,
            tr('导出全部数据备份'),
            initialdir=str(Path.home() / 'Desktop'),
            initialfile=suggested_backup_name(),
            defaultextension='.zip',
            filetypes=[(tr('LazyQuiz 备份'), '*.zip'), (tr('所有文件'), '*.*')],
        )
        if not target:
            return
        try:
            info = export_backup(self.data_dir, target, app_version=__version__)
        except Exception as exc:
            logger.warning("导出备份失败：%s", exc)
            dialogs.show_error(tr('导出失败'), tr('无法导出备份：\n{0}', exc), parent=self)
            return
        history_text = tr('包含') if info.has_history else tr('不包含')
        settings_text = tr('包含') if info.has_settings else tr('不包含')
        dialogs.show_info(
            tr('导出成功'),
            tr(
                '已导出备份：\n{0}\n\n包含题库：{1} 个\n刷题历史：{2}\n设置：{3}\n\nAPI Key 不会写入备份。',
                info.path,
                info.banks,
                history_text,
                settings_text,
            ),
            parent=self,
        )

    def _restore_backup_from(self, backup_path: str) -> None:
        old_history = self.history
        old_deck = self.subjective_deck
        try:
            old_history.close()
            old_deck.close()
        except Exception as exc:
            logger.warning("导入备份前关闭数据库失败：%s", exc)
        try:
            result = restore_backup(self.data_dir, backup_path, app_version=__version__)
        except Exception as exc:
            logger.warning("导入备份失败：%s", exc)
            self.history = HistoryStore(self.data_dir / "history.db")
            self.subjective_deck = SubjectiveDeck(self.data_dir / "history.db")
            self.library = BankLibrary(self.data_dir / "banks")
            dialogs.show_error(tr('导入失败'), tr('无法导入备份：\n{0}', exc), parent=self)
            return
        self.history = HistoryStore(self.data_dir / "history.db")
        self.subjective_deck = SubjectiveDeck(self.data_dir / "history.db")
        self.library = BankLibrary(self.data_dir / "banks")
        self._reload_library()
        self.settings = AppSettings.load(
            self.data_dir / "settings.json",
            credential_store=getattr(self, "credential_store", None),
        )
        self.session = None
        self.current_index = -1
        T.apply_theme(self.settings.theme_mode)
        i18n.set_language(self.settings.language)
        T.set_font_family(self.settings.font_family)
        T.set_font_scale(self.settings.font_scale)
        self._rebuild_ui_for_theme()
        safety_text = str(result.safety_backup) if result.safety_backup else tr('（无）')
        history_note = tr('与刷题历史') if result.has_history else ''
        dialogs.show_info(
            tr('导入完成'),
            tr(
                '已恢复 {0} 个题库{1}。\n\n恢复前的数据已自动备份到：\n{2}',
                result.banks,
                history_note,
                safety_text,
            ),
            parent=self,
        )

    def _on_restore_backup(self) -> None:
        if self._scanning:
            dialogs.show_info(tr('提示'), tr('正在处理文档，请稍候再导入备份。'), parent=self)
            return
        for attr in ("_study_window", "_subjective_window"):
            window = getattr(self, attr, None)
            try:
                is_open = window is not None and window.winfo_exists()
            except Exception as exc:
                logger.debug("检查窗口状态失败：%s", exc)
                is_open = False
            if is_open:
                dialogs.show_info(
                    tr('提示'),
                    tr('请先结束当前练习 / 考试 / 主观题窗口，再导入备份。'),
                    parent=self,
                )
                return
        path = dialogs.ask_open_file(
            self,
            tr('选择 LazyQuiz 备份文件'),
            filetypes=[(tr('LazyQuiz 备份'), '*.zip'), (tr('所有文件'), '*.*')],
        )
        if not path:
            return
        try:
            info = inspect_backup(path)
        except Exception as exc:
            logger.warning("读取备份失败：%s", exc)
            dialogs.show_error(tr('无法读取备份'), str(exc), parent=self)
            return
        history_text = tr('包含') if info.has_history else tr('不包含')
        settings_text = tr('包含') if info.has_settings else tr('不包含')
        if not dialogs.ask_yes_no(
            tr('导入备份'),
            tr(
                '备份时间：{0}\n应用版本：{1}\n题库：{2} 个\n刷题历史：{3}\n设置：{4}\n\n'
                '导入后将替换当前题库、历史记录与设置，并关闭当前审校文档（API Key 保留在当前系统凭据中）。是否继续？',
                info.created_at or '–',
                info.app_version or '–',
                info.banks,
                history_text,
                settings_text,
            ),
            parent=self,
            yes_label=tr('导入并替换'),
            no_label=tr('取消'),
        ):
            return
        self._restore_backup_from(str(path))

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
            settings.save(
                self.data_dir / "settings.json",
                credential_store=getattr(self, "credential_store", None),
            )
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
            settings.save(
                self.data_dir / "settings.json",
                credential_store=getattr(self, "credential_store", None),
            )
            self.settings = settings
        except Exception as exc:
            logger.warning("AI 识别前保存设置失败：%s", exc)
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
