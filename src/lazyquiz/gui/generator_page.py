"""Question generator page mixin (高数 deterministic templates)."""

from __future__ import annotations

import json
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from ..generator import generate_questions, questions_to_bank_dict, topic_for_label
from ..i18n import tr
from ..logging_setup import get_logger
from . import dialogs
from . import theme as T
from .theme import (
    RoundedCombobox,
    RoundedSpinbox,
    make_button,
    px,
)

logger = get_logger(__name__)


def _preview_line(text: str, limit: int = 66) -> str:
    flat = " ".join(str(text).split())
    if len(flat) <= limit:
        return flat
    return flat[: limit - 1] + "…"


class GeneratorPageMixin:
    """Page mixin for LazyApp: generate fresh calculus practice sets."""

    def _build_generator_page(self) -> tk.Frame:
        page = tk.Frame(self.page_container, bg=T.BG)
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(1, weight=1)
        self._generated_questions: list[dict] = []

        control_card = self._card(page)
        control_card.grid(
            row=0, column=0, sticky="ew", padx=px(self, 18), pady=(px(self, 14), px(self, 10))
        )
        inner = tk.Frame(control_card, bg=T.SURFACE)
        inner.pack(fill="x", padx=px(self, 16), pady=px(self, 14))
        tk.Label(
            inner,
            text=tr('高等数学 · 模板出题'),
            bg=T.SURFACE,
            fg=T.TEXT,
            font=self._font(11, "bold"),
        ).pack(anchor="w")
        tk.Label(
            inner,
            text=tr('选择题点和题量，生成一组全新练习题。所有题目由本地确定性模板计算生成，答案可验证，不调用 AI；提交后自动判分，做错的题会进入错题本。'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(9),
            justify="left",
            wraplength=px(self, 780),
            anchor="w",
        ).pack(anchor="w", pady=(px(self, 4), px(self, 10)))

        controls = tk.Frame(inner, bg=T.SURFACE)
        controls.pack(fill="x")
        tk.Label(controls, text=tr('知识点'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9)).pack(
            side="left"
        )
        self.generator_topic_var = tk.StringVar(value=tr('全部知识点'))
        self.generator_topic_combo = RoundedCombobox(
            controls,
            textvariable=self.generator_topic_var,
            values=[tr('全部知识点'), tr('极限'), tr('导数与微分'), tr('定积分')],
            state="readonly",
            width=14,
            font=self._font(9),
        )
        self.generator_topic_combo.pack(side="left", padx=(px(self, 6), px(self, 14)))
        tk.Label(controls, text=tr('题量'), bg=T.SURFACE, fg=T.MUTED, font=self._font(9)).pack(
            side="left"
        )
        self.generator_count_var = tk.StringVar(value="5")
        self.generator_count_spin = RoundedSpinbox(
            controls,
            from_=1,
            to=30,
            textvariable=self.generator_count_var,
            width=6,
            font=self._font(9),
        )
        self.generator_count_spin.pack(side="left", padx=(px(self, 6), px(self, 14)))

        self.generator_start_btn = make_button(
            controls,
            tr('开始练习'),
            self._on_start_generated_practice,
            kind="primary",
            size=9,
            state="disabled",
        )
        self.generator_start_btn.pack(side="right")
        self.generator_save_btn = make_button(
            controls,
            tr('保存为题库…'),
            self._on_save_generated_bank,
            kind="secondary",
            size=9,
            state="disabled",
        )
        self.generator_save_btn.pack(side="right", padx=(0, px(self, 8)))
        make_button(
            controls,
            tr('生成预览'),
            self._on_generate_questions,
            kind="secondary",
            size=9,
        ).pack(side="right", padx=(0, px(self, 8)))

        self.generator_summary_label = tk.Label(
            inner,
            text="",
            bg=T.SURFACE,
            fg=T.PRIMARY_DARK,
            font=self._font(9, "bold"),
            anchor="w",
        )
        self.generator_summary_label.pack(anchor="w", pady=(px(self, 10), 0))
        tk.Label(
            inner,
            text=tr('当前包含：极限（有理式极限）、导数与微分（多项式求导 / 切线斜率）、定积分（多项式定积分）。每次点击“生成预览”都会随机换一组参数。'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(8),
            justify="left",
            wraplength=px(self, 780),
            anchor="w",
        ).pack(anchor="w", pady=(px(self, 3), 0))

        preview_card = self._card(page)
        preview_card.grid(
            row=1, column=0, sticky="nsew", padx=px(self, 18), pady=(0, px(self, 14))
        )
        preview_card.grid_rowconfigure(1, weight=1)
        preview_card.grid_columnconfigure(0, weight=1)
        tk.Label(
            preview_card,
            text=tr('题目预览'),
            bg=T.SURFACE,
            fg=T.TEXT,
            font=self._font(11, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=px(self, 14), pady=(px(self, 10), px(self, 4)))

        tree_frame = tk.Frame(preview_card, bg=T.SURFACE)
        tree_frame.grid(row=1, column=0, sticky="nsew", padx=px(self, 10), pady=(0, px(self, 10)))
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)
        self.generator_tree = ttk.Treeview(
            tree_frame, columns=("no", "topic", "stem"), show="headings", selectmode="browse"
        )
        self.generator_tree.heading("no", text=tr('序号'), anchor="center")
        self.generator_tree.heading("topic", text=tr('知识点'), anchor="center")
        self.generator_tree.heading("stem", text=tr('题干'), anchor="w")
        self.generator_tree.column(
            "no", width=px(self, 60), minwidth=px(self, 50), anchor="center", stretch=False
        )
        self.generator_tree.column(
            "topic", width=px(self, 140), minwidth=px(self, 90), anchor="center", stretch=False
        )
        self.generator_tree.column(
            "stem", width=px(self, 540), minwidth=px(self, 220), anchor="w"
        )
        scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.generator_tree.yview)
        self.generator_tree.configure(yscrollcommand=scroll.set)
        self.generator_tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.generator_empty_label = tk.Label(
            tree_frame,
            text=tr('还没有生成题目，点击“生成预览”开始。'),
            bg=T.SURFACE,
            fg=T.MUTED,
            font=self._font(10),
        )
        return page

    def _generator_topic_key(self) -> str | None:
        mapping = {
            tr('全部知识点'): None,
            tr('极限'): "limits",
            tr('导数与微分'): "derivative",
            tr('定积分'): "integral",
        }
        value = self.generator_topic_var.get().strip()
        if value in mapping:
            return mapping[value]
        return topic_for_label(value)

    def _populate_generator_preview(self) -> None:
        tree = self.generator_tree
        tree.delete(*tree.get_children())
        questions = getattr(self, "_generated_questions", [])
        for index, question in enumerate(questions, start=1):
            tree.insert(
                "",
                "end",
                iid=str(index - 1),
                values=(
                    index,
                    str(question.get("chapter") or ""),
                    _preview_line(str(question.get("stem") or "")),
                ),
            )
        if questions:
            self.generator_empty_label.place_forget()
            self.generator_summary_label.configure(
                text=tr('已生成 {0} 道题 · 均为单选题，自动判分', len(questions))
            )
            self.generator_start_btn.configure(state="normal")
            self.generator_save_btn.configure(state="normal")
        else:
            self.generator_empty_label.place(relx=0.5, rely=0.5, anchor="center")
            self.generator_summary_label.configure(text="")
            self.generator_start_btn.configure(state="disabled")
            self.generator_save_btn.configure(state="disabled")

    def _refresh_generator_page(self) -> None:
        if not getattr(self, "_generated_questions", None):
            self._generate_generator_preview(show_status=False)
        else:
            self._populate_generator_preview()

    def _on_generate_questions(self) -> None:
        self._generate_generator_preview(show_status=True)

    def _generate_generator_preview(self, *, show_status: bool = True) -> None:
        try:
            count = int(str(self.generator_count_var.get()).strip())
        except (TypeError, ValueError):
            count = 0
        if not 1 <= count <= 30:
            dialogs.show_warning(tr('提示'), tr('题量请输入 1–30 的整数。'), parent=self)
            return
        topic_key = self._generator_topic_key()
        try:
            questions = generate_questions(count, topic=topic_key)
        except Exception as exc:
            logger.warning("生成高数题目失败：%s", exc)
            dialogs.show_error(tr('生成失败'), tr('无法生成题目：{0}', exc), parent=self)
            return
        self._generated_questions = questions
        self._populate_generator_preview()
        if show_status:
            self._set_status(
                tr('已生成 {0} 道高数练习题，点击“开始练习”进入答题', len(questions))
            )

    def _on_start_generated_practice(self) -> None:
        if not getattr(self, "_generated_questions", None):
            self._generate_generator_preview(show_status=False)
        questions = list(getattr(self, "_generated_questions", []) or [])
        if not questions:
            return
        self._start_study(
            questions,
            "quick",
            tr('高数出题练习'),
            record_mode="quick",
        )

    def _on_save_generated_bank(self) -> None:
        questions = list(getattr(self, "_generated_questions", []) or [])
        if not questions:
            dialogs.show_info(
                tr('提示'), tr('请先生成题目预览，再保存为题库。'), parent=self
            )
            return
        dialog = dialogs.InputDialog(
            self,
            tr('保存为题库'),
            tr('输入新题库名称：'),
            value=tr('高数出题练习'),
            hint=tr('保存后会加入本地题库列表，可正常用于练习、组卷与查看题目。'),
        )
        if dialog.result is None:
            return
        name = dialog.result.strip() or tr('高数出题练习')
        data = questions_to_bank_dict(questions, name)
        try:
            with tempfile.TemporaryDirectory(prefix="lazyquiz-gen-") as tmp:
                source = Path(tmp) / "generated.json"
                source.write_text(
                    json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                imported = self.library.import_json(source, name=name)
        except Exception as exc:
            logger.warning("保存生成题库失败：%s", exc)
            dialogs.show_error(tr('保存失败'), tr('无法保存题库：\n{0}', exc), parent=self)
            return
        self.home_selected_bank_file = imported.name
        self._reload_library()
        dialogs.show_info(
            tr('已保存'),
            tr('已加入本地题库：{0}', imported.name),
            parent=self,
        )
