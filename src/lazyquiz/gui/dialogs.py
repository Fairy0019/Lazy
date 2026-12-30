"""In-app dialogs that never grab keyboard focus or move the mouse cursor.

The native tkinter ``messagebox`` always gives one button the default focus
(Windows highlights it and moves the keyboard cursor there), and the native
Windows file dialog focuses its Save button.  LazyQuiz's UX rule is that no
dialog may move the user's cursor/focus on its own, so confirm / info / error
dialogs and file pickers are drawn with rounded in-app widgets
(``takefocus=0``) and no widget is ever focused programmatically.
"""

from __future__ import annotations

import fnmatch
import os
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from ..i18n import subject_choices, subject_display, subject_from_display, tr
from . import theme as T
from .theme import (
    RoundedCombobox,
    RoundedEntry,
    apply_icon,
    make_badge,
    make_button,
    make_card,
)


class _ModalDialog(tk.Toplevel):
    """Shared chrome: withdraw until laid out, grab while open, restore grab."""

    def __init__(self, parent, title: str) -> None:
        super().__init__(parent)
        self.withdraw()
        self.parent_window = parent
        self._previous_grab = None
        self.configure(bg=T.BG)
        self.title(title)
        try:
            if parent is not None:
                self.transient(parent.winfo_toplevel())
        except Exception:
            pass
        apply_icon(self)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Escape>", lambda _event: self._on_close())

    def _center(self, width: int, height: int) -> tuple[int, int]:
        screen_w, screen_h = self.winfo_screenwidth(), self.winfo_screenheight()
        x = (screen_w - width) // 2
        y = (screen_h - height) // 3
        try:
            owner = (
                self.parent_window.winfo_toplevel() if self.parent_window is not None else None
            )
            if owner is not None and owner.winfo_exists():
                px, py = owner.winfo_rootx(), owner.winfo_rooty()
                pw, ph = owner.winfo_width(), owner.winfo_height()
                x = px + max(0, (pw - width) // 2)
                y = py + max(0, (ph - height) // 3)
        except Exception:
            pass
        x = max(0, min(int(x), max(0, screen_w - width)))
        y = max(0, min(int(y), max(0, screen_h - height)))
        return x, y

    def _show_modal(self, width: int, height: int | None = None) -> None:
        self.update_idletasks()
        width = max(int(width), self.winfo_reqwidth())
        height = max(int(height or 0), self.winfo_reqheight())
        x, y = self._center(width, height)
        self.geometry(f"{width}x{height}+{x}+{y}")
        try:
            self._previous_grab = self.grab_current()
        except Exception:
            self._previous_grab = None
        self.deiconify()
        try:
            self.grab_set()
        except Exception:
            pass
        self.wait_window(self)

    def _on_close(self) -> None:
        self.destroy()

    def destroy(self) -> None:
        previous = getattr(self, "_previous_grab", None)
        try:
            self.grab_release()
        except Exception:
            pass
        super().destroy()
        if previous is not None:
            try:
                if previous.winfo_exists():
                    previous.grab_set()
            except Exception:
                pass


class MessageDialog(_ModalDialog):
    def __init__(
        self,
        parent,
        title: str,
        message: str,
        *,
        kind: str = "question",
        buttons: list[tuple[str, object, str]] | None = None,
        cancel_value: object = None,
    ) -> None:
        super().__init__(parent, title)
        self.result = cancel_value
        self._cancel_value = cancel_value
        self._buttons_spec = buttons or [(tr("确定"), True, "primary")]

        card = make_card(self)
        card.pack(fill="both", expand=True, padx=T.px(self, 18), pady=T.px(self, 18))
        inner = tk.Frame(card, bg=T.SURFACE)
        inner.pack(fill="both", expand=True, padx=T.px(self, 16), pady=T.px(self, 14))

        content = tk.Frame(inner, bg=T.SURFACE)
        content.pack(fill="x")
        styles = {
            "question": ("?", T.PRIMARY_SOFT, T.PRIMARY_DARK),
            "info": ("i", T.PRIMARY_SOFT, T.PRIMARY_DARK),
            "warning": ("!", T.WARNING_SOFT, T.WARNING),
            "error": ("!", T.DANGER_SOFT, T.DANGER),
        }
        symbol, badge_bg, badge_fg = styles.get(kind, styles["question"])
        badge = make_badge(
            content,
            symbol,
            badge_bg,
            badge_fg,
            size=34,
            radius=10,
            font=T.font(self, 14, "bold"),
        )
        badge.pack(side="left", anchor="n")
        tk.Label(
            content,
            text=message,
            bg=T.SURFACE,
            fg=T.TEXT,
            font=T.font(self, 10),
            justify="left",
            anchor="w",
            wraplength=T.px(self, 380),
        ).pack(side="left", fill="x", expand=True, padx=(T.px(self, 12), 0))

        button_row = tk.Frame(inner, bg=T.SURFACE)
        button_row.pack(fill="x", pady=(T.px(self, 16), 0))
        # No button is focused or styled as a default.  Pack right-to-left:
        # the first spec ends up rightmost, so callers list actions right-first.
        for label, value, button_kind in self._buttons_spec:
            make_button(
                button_row,
                label,
                lambda selected=value: self._choose(selected),
                kind=button_kind,
                size=9,
                takefocus=0,
            ).pack(side="right", padx=(T.px(self, 6), 0))

        width = max(T.px(self, 430), self.winfo_reqwidth())
        height = max(T.px(self, 150), self.winfo_reqheight())
        self._show_modal(width, height)

    def _choose(self, value: object) -> None:
        self.result = value
        self.destroy()


class InputDialog(_ModalDialog):
    """Single editable combobox dialog (e.g. subject picker); no auto focus."""

    def __init__(
        self,
        parent,
        title: str,
        prompt: str,
        *,
        value: str = "",
        values: list[str] | None = None,
        hint: str = "",
    ) -> None:
        super().__init__(parent, title)
        self.result: str | None = None

        card = make_card(self)
        card.pack(fill="both", expand=True, padx=T.px(self, 18), pady=T.px(self, 18))
        inner = tk.Frame(card, bg=T.SURFACE)
        inner.pack(fill="both", expand=True, padx=T.px(self, 16), pady=T.px(self, 14))
        tk.Label(
            inner,
            text=prompt,
            bg=T.SURFACE,
            fg=T.TEXT,
            font=T.font(self, 10),
            anchor="w",
            justify="left",
            wraplength=T.px(self, 380),
        ).pack(fill="x")
        self.value_var = tk.StringVar(value=value)
        self.combo = RoundedCombobox(
            inner,
            textvariable=self.value_var,
            values=list(values or []),
            state="normal",
            width=24,
            font=T.font(self, 10),
            takefocus=0,
        )
        self.combo.pack(fill="x", pady=(T.px(self, 8), T.px(self, 4)))
        if hint:
            tk.Label(
                inner,
                text=hint,
                bg=T.SURFACE,
                fg=T.MUTED,
                font=T.font(self, 8),
                anchor="w",
                justify="left",
                wraplength=T.px(self, 380),
            ).pack(fill="x")
        button_row = tk.Frame(inner, bg=T.SURFACE)
        button_row.pack(fill="x", pady=(T.px(self, 14), 0))
        make_button(
            button_row, tr("确定"), self._on_ok, kind="primary", size=9, takefocus=0
        ).pack(side="right")
        make_button(
            button_row, tr("取消"), self._on_close, kind="secondary", size=9, takefocus=0
        ).pack(side="right", padx=(0, T.px(self, 6)))

        width = max(T.px(self, 430), self.winfo_reqwidth())
        height = max(T.px(self, 160), self.winfo_reqheight())
        self._show_modal(width, height)

    def _on_ok(self) -> None:
        self.result = self.value_var.get().strip()
        self.destroy()


def _human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{int(value)} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


class FileDialog(_ModalDialog):
    """In-app open / save file picker that never focuses a button or input."""

    def __init__(
        self,
        parent,
        title: str,
        *,
        mode: str = "open",
        initialdir: str | None = None,
        initialfile: str = "",
        defaultextension: str = "",
        filetypes: list[tuple[str, str]] | None = None,
    ) -> None:
        super().__init__(parent, title)
        self.result: str | None = None
        self.mode = "save" if mode == "save" else "open"
        self.defaultextension = defaultextension or ""
        self.filetypes = list(filetypes or [(tr("所有文件"), "*.*")])
        self._entries: list[tuple[str, Path, bool]] = []

        start = self._resolve_initial_dir(initialdir)
        self.current_dir = start

        card = make_card(self)
        card.pack(fill="both", expand=True, padx=T.px(self, 14), pady=T.px(self, 14))
        inner = tk.Frame(card, bg=T.SURFACE)
        inner.pack(fill="both", expand=True, padx=T.px(self, 14), pady=T.px(self, 12))
        inner.grid_columnconfigure(1, weight=1)
        inner.grid_rowconfigure(2, weight=1)

        # Location row ----------------------------------------------------
        tk.Label(inner, text=tr("位置"), bg=T.SURFACE, fg=T.MUTED, font=T.font(self, 9)).grid(
            row=0, column=0, sticky="w", padx=(0, T.px(self, 6))
        )
        self.path_var = tk.StringVar(value=str(start))
        self.path_entry = RoundedEntry(
            inner, textvariable=self.path_var, font=T.font(self, 9), takefocus=0
        )
        self.path_entry.grid(row=0, column=1, sticky="ew")
        self.path_entry.bind("<Return>", lambda _event: self._on_go_path())
        make_button(inner, tr("上一级"), self._go_up, kind="secondary", size=8).grid(
            row=0, column=2, sticky="e", padx=(T.px(self, 6), 0)
        )
        make_button(inner, tr("转到"), self._on_go_path, kind="secondary", size=8).grid(
            row=0, column=3, sticky="e", padx=(T.px(self, 4), 0)
        )

        # Quick locations -------------------------------------------------
        quick = tk.Frame(inner, bg=T.SURFACE)
        quick.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(T.px(self, 8), T.px(self, 6)))
        for label, folder in self._quick_locations():
            if folder is None:
                continue
            make_button(
                quick,
                label,
                lambda target=folder: self._set_dir(target),
                kind="ghost",
                size=8,
            ).pack(side="left", padx=(0, T.px(self, 4)))

        # File list -------------------------------------------------------
        tree_frame = tk.Frame(inner, bg=T.SURFACE)
        tree_frame.grid(row=2, column=0, columnspan=4, sticky="nsew")
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(
            tree_frame,
            columns=("name", "type", "size"),
            show="headings",
            selectmode="browse",
            height=12,
        )
        self.tree.heading("name", text=tr("名称"), anchor="w")
        self.tree.heading("type", text=tr("类型"), anchor="w")
        self.tree.heading("size", text=tr("大小"), anchor="e")
        self.tree.column("name", width=T.px(self, 380), minwidth=T.px(self, 180), anchor="w")
        self.tree.column("type", width=T.px(self, 130), minwidth=T.px(self, 80), anchor="w", stretch=False)
        self.tree.column("size", width=T.px(self, 90), minwidth=T.px(self, 70), anchor="e", stretch=False)
        self.tree.tag_configure("dir", foreground=T.PRIMARY_DARK)
        self.tree.tag_configure("file", foreground=T.TEXT)
        scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Double-1>", self._on_double_click)

        # Filter + filename ----------------------------------------------
        filter_row = tk.Frame(inner, bg=T.SURFACE)
        filter_row.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(T.px(self, 8), 0))
        tk.Label(filter_row, text=tr("文件类型"), bg=T.SURFACE, fg=T.MUTED, font=T.font(self, 9)).pack(
            side="left", padx=(0, T.px(self, 6))
        )
        self.filter_var = tk.StringVar(value=self.filetypes[0][0])
        self.filter_combo = RoundedCombobox(
            filter_row,
            textvariable=self.filter_var,
            values=[label for label, _pattern in self.filetypes],
            state="readonly",
            width=22,
            font=T.font(self, 9),
            takefocus=0,
        )
        self.filter_combo.pack(side="left")
        self.filter_combo.bind("<<ComboboxSelected>>", lambda _event: self._reload())

        name_row = tk.Frame(inner, bg=T.SURFACE)
        name_row.grid(row=4, column=0, columnspan=4, sticky="ew", pady=(T.px(self, 8), 0))
        tk.Label(name_row, text=tr("文件名"), bg=T.SURFACE, fg=T.MUTED, font=T.font(self, 9)).pack(
            side="left", padx=(0, T.px(self, 6))
        )
        self.name_var = tk.StringVar(value=initialfile)
        self.name_entry = RoundedEntry(
            name_row, textvariable=self.name_var, font=T.font(self, 10), takefocus=0
        )
        self.name_entry.pack(side="left", fill="x", expand=True)
        self.name_entry.bind("<Return>", lambda _event: self._choose())

        # Status + buttons ------------------------------------------------
        footer = tk.Frame(inner, bg=T.SURFACE)
        footer.grid(row=5, column=0, columnspan=4, sticky="ew", pady=(T.px(self, 10), 0))
        self.status_label = tk.Label(
            footer, text="", bg=T.SURFACE, fg=T.MUTED, font=T.font(self, 8), anchor="w"
        )
        self.status_label.pack(side="left", fill="x", expand=True)
        make_button(
            footer,
            tr("保存") if self.mode == "save" else tr("打开"),
            self._choose,
            kind="primary",
            size=9,
            takefocus=0,
        ).pack(side="right")
        make_button(
            footer, tr("取消"), self._on_close, kind="secondary", size=9, takefocus=0
        ).pack(side="right", padx=(0, T.px(self, 6)))

        self._reload()
        try:
            self.minsize(T.px(self, 620), T.px(self, 420))
        except Exception:
            pass
        self._show_modal(T.px(self, 780), T.px(self, 540))

    # -- directory handling ----------------------------------------------

    def _resolve_initial_dir(self, initialdir: str | None) -> Path:
        candidates = []
        if initialdir:
            candidates.append(Path(str(initialdir)).expanduser())
        candidates.extend(
            [Path.home() / "Desktop", Path.home() / "Documents", Path.home()]
        )
        for candidate in candidates:
            try:
                if candidate.is_file():
                    candidate = candidate.parent
                if candidate.is_dir():
                    return candidate.resolve()
            except OSError:
                continue
        return Path.home().resolve()

    def _quick_locations(self) -> list[tuple[str, Path | None]]:
        home = Path.home()
        result: list[tuple[str, Path | None]] = [(tr("主目录"), home)]
        for label, name in (
            (tr("桌面"), "Desktop"),
            (tr("文档"), "Documents"),
            (tr("下载"), "Downloads"),
        ):
            folder = home / name
            try:
                if folder.is_dir():
                    result.append((label, folder))
            except OSError:
                continue
        return result

    def _filter_patterns(self) -> list[str]:
        try:
            index = [label for label, _ in self.filetypes].index(self.filter_var.get())
        except ValueError:
            index = 0
        pattern_text = self.filetypes[index][1]
        return [part.lower() for part in str(pattern_text).split() if part]

    def _matches(self, name: str) -> bool:
        patterns = self._filter_patterns()
        if not patterns:
            return True
        lowered = name.lower()
        for pattern in patterns:
            if pattern in ("*", "*.*"):
                return True
            if fnmatch.fnmatch(lowered, pattern):
                return True
        return False

    def _reload(self) -> None:
        tree = self.tree
        tree.delete(*tree.get_children())
        self._entries = []
        folders: list[tuple[str, Path]] = []
        files: list[tuple[str, Path, int]] = []
        error = ""
        try:
            with os.scandir(self.current_dir) as iterator:
                for entry in iterator:
                    try:
                        is_dir = entry.is_dir()
                    except OSError:
                        continue
                    if is_dir:
                        folders.append((entry.name, Path(entry.path)))
                    elif self._matches(entry.name):
                        try:
                            size = entry.stat().st_size
                        except OSError:
                            size = 0
                        files.append((entry.name, Path(entry.path), size))
        except OSError as exc:
            error = str(exc)
        folders.sort(key=lambda item: item[0].lower())
        files.sort(key=lambda item: item[0].lower())
        for name, path in folders:
            iid = str(len(self._entries))
            self._entries.append((name, path, True))
            tree.insert("", "end", iid=iid, values=(name, tr("文件夹"), ""), tags=("dir",))
        for name, path, size in files:
            iid = str(len(self._entries))
            self._entries.append((name, path, False))
            suffix = path.suffix.lower().lstrip(".")
            type_text = tr("{ext} 文件").format(ext=suffix.upper()) if suffix else tr("文件")
            tree.insert(
                "", "end", iid=iid, values=(name, type_text, _human_size(size)), tags=("file",)
            )
        if error:
            self.status_label.configure(text=tr("无法读取文件夹：{error}", error=error), fg=T.DANGER)
        else:
            self.status_label.configure(
                text=tr("{folders} 个文件夹 · {files} 个文件", folders=len(folders), files=len(files)),
                fg=T.MUTED,
            )

    def _set_dir(self, path: Path) -> None:
        try:
            target = path.expanduser()
            if target.is_file():
                target = target.parent
            target = target.resolve()
            if not target.is_dir():
                raise NotADirectoryError(str(target))
        except Exception:
            self.status_label.configure(
                text=tr("文件夹不存在：{path}", path=str(path)), fg=T.DANGER
            )
            return
        self.current_dir = target
        self.path_var.set(str(target))
        self._reload()

    def _go_up(self) -> None:
        parent = self.current_dir.parent
        if parent != self.current_dir:
            self._set_dir(parent)

    def _on_go_path(self) -> None:
        raw = self.path_var.get().strip().strip('"')
        if not raw:
            return
        target = Path(raw).expanduser()
        if not target.is_absolute():
            target = self.current_dir / target
        self._set_dir(target)

    def _on_select(self, _event=None) -> None:
        selection = self.tree.selection()
        if not selection:
            return
        try:
            name, _path, is_dir = self._entries[int(selection[0])]
        except (ValueError, IndexError):
            return
        if not is_dir:
            self.name_var.set(name)

    def _on_double_click(self, event) -> str | None:
        row = self.tree.identify_row(event.y)
        if not row:
            return None
        try:
            _name, path, is_dir = self._entries[int(row)]
        except (ValueError, IndexError):
            return None
        if is_dir:
            self._set_dir(path)
        else:
            if self.mode == "save":
                self.name_var.set(path.name)
            self._choose(path)
        return "break"

    def _choose(self, selected: Path | None = None) -> None:
        if self.mode == "save":
            raw = self.name_var.get().strip().strip('"')
            if not raw:
                self.status_label.configure(text=tr("请输入文件名。"), fg=T.DANGER)
                return
            target = Path(raw).expanduser()
            if not target.is_absolute():
                target = self.current_dir / target
            try:
                if target.is_dir():
                    self._set_dir(target)
                    return
            except OSError:
                pass
            if not target.suffix and self.defaultextension:
                target = target.with_name(target.name + self.defaultextension)
            try:
                exists = target.exists()
            except OSError:
                exists = False
            if exists and not ask_yes_no(
                tr("覆盖文件"),
                tr("文件已存在：\n{path}\n\n要覆盖它吗？", path=str(target)),
                parent=self,
                yes_label=tr("覆盖"),
                no_label=tr("取消"),
            ):
                return
            self.result = str(target)
            self.destroy()
            return

        target: Path | None = selected
        if target is None:
            raw = self.name_var.get().strip().strip('"')
            if raw:
                candidate = Path(raw).expanduser()
                if not candidate.is_absolute():
                    candidate = self.current_dir / candidate
                target = candidate
            elif self.tree.selection():
                try:
                    target = self._entries[int(self.tree.selection()[0])][1]
                except (ValueError, IndexError):
                    target = None
        if target is None:
            self.status_label.configure(text=tr("请选择文件。"), fg=T.DANGER)
            return
        try:
            if target.is_dir():
                self._set_dir(target)
                return
            if not target.is_file():
                raise FileNotFoundError(str(target))
        except Exception:
            self.status_label.configure(
                text=tr("文件不存在：{path}", path=str(target)), fg=T.DANGER
            )
            return
        self.result = str(target)
        self.destroy()


def _ask_file(
    parent,
    title: str,
    *,
    initialdir: str | None,
    filetypes: list[tuple[str, str]] | None,
    mode: str,
    initialfile: str = "",
    defaultextension: str = "",
) -> str | None:
    dialog = FileDialog(
        parent,
        title,
        mode=mode,
        initialdir=initialdir,
        initialfile=initialfile,
        defaultextension=defaultextension,
        filetypes=filetypes,
    )
    return dialog.result


def ask_open_file(
    parent,
    title: str,
    *,
    initialdir: str | None = None,
    filetypes: list[tuple[str, str]] | None = None,
) -> str | None:
    """In-app open-file dialog (no auto-focused button)."""

    return _ask_file(parent, title, initialdir=initialdir, filetypes=filetypes, mode="open")


def ask_save_file(
    parent,
    title: str,
    *,
    initialdir: str | None = None,
    initialfile: str = "",
    defaultextension: str = "",
    filetypes: list[tuple[str, str]] | None = None,
) -> str | None:
    """In-app save-file dialog (no Save button auto-focus)."""

    return _ask_file(
        parent,
        title,
        initialdir=initialdir,
        filetypes=filetypes,
        mode="save",
        initialfile=initialfile,
        defaultextension=defaultextension,
    )


def ask_yes_no(
    title: str,
    message: str,
    *,
    parent=None,
    yes_label: str = "",
    no_label: str = "",
    **kwargs,
) -> bool:
    """Confirm dialog with NO default/focused button; returns True / False."""

    dialog = MessageDialog(
        parent,
        title,
        message,
        kind=kwargs.pop("kind", "question"),
        buttons=[
            (no_label or tr("取消"), False, "secondary"),
            (yes_label or tr("确定"), True, "primary"),
        ],
        cancel_value=False,
    )
    return bool(dialog.result)


def ask_yes_no_cancel(
    title: str,
    message: str,
    *,
    parent=None,
    yes_label: str = "",
    no_label: str = "",
    cancel_label: str = "",
    **kwargs,
) -> bool | None:
    """Three-way dialog with NO default/focused button; returns True/False/None."""

    dialog = MessageDialog(
        parent,
        title,
        message,
        kind=kwargs.pop("kind", "question"),
        buttons=[
            (cancel_label or tr("取消"), None, "secondary"),
            (no_label or tr("否"), False, "secondary"),
            (yes_label or tr("是"), True, "primary"),
        ],
        cancel_value=None,
    )
    return dialog.result  # type: ignore[return-value]


def ask_subject(parent, title: str, current: str) -> str | None:
    """Pick a subject from common presets or enter a custom one.

    Returns the stored subject string (empty for unclassified) or ``None`` when
    the dialog was cancelled.
    """

    dialog = InputDialog(
        parent,
        title,
        tr("选择常见科目，或直接输入自定义科目名称："),
        value=subject_display(current),
        values=subject_choices(current),
        hint=tr("留空或选择“未分类”表示不设置科目。"),
    )
    if dialog.result is None:
        return None
    return subject_from_display(dialog.result)


def _show_message(title: str, message: str, *, kind: str, parent=None, **kwargs) -> None:
    MessageDialog(parent, title, message, kind=kind, cancel_value=None)


def show_info(title: str, message: str, *, parent=None, **kwargs) -> None:
    _show_message(title, message, kind="info", parent=parent, **kwargs)


def show_warning(title: str, message: str, *, parent=None, **kwargs) -> None:
    _show_message(title, message, kind="warning", parent=parent, **kwargs)


def show_error(title: str, message: str, *, parent=None, **kwargs) -> None:
    _show_message(title, message, kind="error", parent=parent, **kwargs)
