"""Editor mixin: objective question editor and editing handlers."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..i18n import tr
from ..schema import (
    REFERENCE_TYPES,
    TYPE_LABELS,
    Option,
)
from . import theme as T
from .review_constants import (
    RADIO_TYPE_LABELS,
    TYPE_KEYS,
)
from .theme import RoundedEntry


class ReviewEditorMixin:
    """Review editor mixin for LazyApp."""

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
        self._build_editor_header(frame)
        self._build_editor_meta(frame)
        self._build_editor_material(frame)
        self._build_editor_stem(frame)
        self._build_editor_options(frame)
        self._build_editor_analysis(frame)
        self._build_editor_bottom(frame)

    def _build_editor_header(self, frame: tk.Frame) -> None:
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

    def _build_editor_meta(self, frame: tk.Frame) -> None:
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

    def _build_editor_material(self, frame: tk.Frame) -> None:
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

    def _build_editor_stem(self, frame: tk.Frame) -> None:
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

    def _build_editor_options(self, frame: tk.Frame) -> None:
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

    def _build_editor_analysis(self, frame: tk.Frame) -> None:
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

    def _build_editor_bottom(self, frame: tk.Frame) -> None:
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
            self._build_judge_editor(question)
            return
        self._build_choice_editor(question)

    def _build_judge_editor(self, question) -> None:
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

    def _build_choice_editor(self, question) -> None:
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

    def _mark_edited(self, *, immediate: bool = False) -> None:
        if self.session is None:
            return
        self.session.dirty = True
        if immediate:
            self._cancel_refresh_job()
            self._refresh_after_edit()
        else:
            self._schedule_refresh()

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
