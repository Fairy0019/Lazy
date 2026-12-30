"""In-app dialogs that never grab keyboard focus or move the mouse cursor.

The native tkinter ``messagebox`` always gives one button the default focus
(Windows highlights it and moves the keyboard cursor there).  LazyQuiz's UX
rule is that no dialog may move the user's cursor/focus on its own, so all
confirm / info / error dialogs are drawn with ``RoundedButton`` widgets
(``takefocus=0``) and no widget is ever focused programmatically.  The user
clicks the desired button; pressing Enter/Space does nothing by default.
"""

from __future__ import annotations

import tkinter as tk

from . import theme as T
from .theme import apply_icon, make_badge, make_button, make_card


class MessageDialog(tk.Toplevel):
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
        super().__init__(parent)
        self.withdraw()
        self.result = cancel_value
        self._cancel_value = cancel_value
        self._buttons_spec = buttons or [("确定", True, "primary")]
        self._previous_grab = None
        self.configure(bg=T.BG)
        self.title(title)
        self.resizable(False, False)
        try:
            if parent is not None:
                self.transient(parent.winfo_toplevel())
        except Exception:
            pass
        apply_icon(self)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Escape>", lambda _event: self._on_close())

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
        # Display order is left -> right; pack(right) places the last item at
        # the far right.  No button is focused or styled as a default.
        for label, value, button_kind in self._buttons_spec:
            make_button(
                button_row,
                label,
                lambda selected=value: self._choose(selected),
                kind=button_kind,
                size=9,
                takefocus=0,
            ).pack(side="right", padx=(T.px(self, 6), 0))

        self.update_idletasks()
        width = max(T.px(self, 430), self.winfo_reqwidth())
        height = max(T.px(self, 150), self.winfo_reqheight())
        x, y = self._center(parent, width, height)
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(width, height)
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

    def _center(self, parent, width: int, height: int) -> tuple[int, int]:
        screen_w, screen_h = self.winfo_screenwidth(), self.winfo_screenheight()
        x = (screen_w - width) // 2
        y = (screen_h - height) // 3
        try:
            owner = parent.winfo_toplevel() if parent is not None else None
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

    def _choose(self, value: object) -> None:
        self.result = value
        self.destroy()

    def _on_close(self) -> None:
        self.result = self._cancel_value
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


def ask_yes_no(
    title: str,
    message: str,
    *,
    parent=None,
    yes_label: str = "确定",
    no_label: str = "取消",
    **kwargs,
) -> bool:
    """Confirm dialog with NO default/focused button; returns True / False."""

    dialog = MessageDialog(
        parent,
        title,
        message,
        kind=kwargs.pop("kind", "question"),
        buttons=[
            (no_label, False, "secondary"),
            (yes_label, True, "primary"),
        ],
        cancel_value=False,
    )
    return bool(dialog.result)


def ask_yes_no_cancel(
    title: str,
    message: str,
    *,
    parent=None,
    yes_label: str = "是",
    no_label: str = "否",
    cancel_label: str = "取消",
    **kwargs,
) -> bool | None:
    """Three-way dialog with NO default/focused button; returns True/False/None."""

    dialog = MessageDialog(
        parent,
        title,
        message,
        kind=kwargs.pop("kind", "question"),
        buttons=[
            (cancel_label, None, "secondary"),
            (no_label, False, "secondary"),
            (yes_label, True, "primary"),
        ],
        cancel_value=None,
    )
    return dialog.result  # type: ignore[return-value]


def _show_message(title: str, message: str, *, kind: str, parent=None, **kwargs) -> None:
    MessageDialog(parent, title, message, kind=kind, cancel_value=None)


def show_info(title: str, message: str, *, parent=None, **kwargs) -> None:
    _show_message(title, message, kind="info", parent=parent, **kwargs)


def show_warning(title: str, message: str, *, parent=None, **kwargs) -> None:
    _show_message(title, message, kind="warning", parent=parent, **kwargs)


def show_error(title: str, message: str, *, parent=None, **kwargs) -> None:
    _show_message(title, message, kind="error", parent=parent, **kwargs)
