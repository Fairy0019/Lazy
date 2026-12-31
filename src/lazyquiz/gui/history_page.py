"""History page mixin: overview stat cards, attempt list and details."""

from __future__ import annotations

import json
import tkinter as tk
from tkinter import ttk

from ..i18n import tr
from ..study import (
    MODE_LABELS,
    format_duration,
)
from . import dialogs
from . import theme as T
from .study_window import (
    ChapterStatsWindow,
    ResultWindow,
)
from .theme import (
    make_button,
    px,
)


class HistoryPageMixin:
    """Page mixin for LazyApp."""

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
