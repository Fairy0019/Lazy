"""Reference-card editor mixin: subjective / cloze / numeric fields."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..auto_grade import build_cloze_blanks
from ..i18n import tr
from ..logging_setup import get_logger
from ..schema import (
    REFERENCE_TYPES,
)
from . import dialogs
from . import theme as T
from .study_window import ScrollArea
from .theme import RoundedEntry

logger = get_logger(__name__)





class ReferenceEditorMixin:
    """Review editor mixin for LazyApp."""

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
        self._build_reference_category_row(inner, question)
        self._build_reference_answer_box(inner)
        self._build_reference_auto_fields(inner, question)
        points_row = 5 if question.type in ("cloze", "numeric") else 3
        self._build_reference_points(inner, question, points_row)
        self._update_reference_hint(question.reference_answer)
        # Fill the text after all traces are attached so nothing fires early.
        self.reference_text.insert("1.0", question.reference_answer)
        self.reference_text.edit_modified(False)
        try:
            editor.bind_wheel()
        except Exception as exc:
            logger.debug("绑定参考答案滚动事件失败：%s", exc)

    def _build_reference_category_row(self, inner: tk.Frame, question) -> None:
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


    def _build_reference_answer_box(self, inner: tk.Frame) -> None:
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


    def _build_reference_auto_fields(self, inner: tk.Frame, question) -> None:
        self._cloze_vars: list[tk.StringVar] = []
        self._numeric_vars: dict[str, tk.StringVar] = {}
        if question.type == "cloze":
            self._build_cloze_fields(inner, question)
        elif question.type == "numeric":
            self._build_numeric_fields(inner, question)


    def _build_cloze_fields(self, inner: tk.Frame, question) -> None:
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

    def _build_numeric_fields(self, inner: tk.Frame, question) -> None:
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

    def _build_reference_points(self, inner: tk.Frame, question, points_row: int) -> None:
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
            self._build_reference_point_block(points_frame, point_index, point)

    def _build_reference_point_block(self, points_frame: tk.Frame, point_index: int, point) -> None:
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
