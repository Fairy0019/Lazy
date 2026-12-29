"""Shared palette and small UI helpers for all Tk windows."""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont

BG = "#f4f6fa"
SURFACE = "#ffffff"
BORDER = "#e2e8f0"
TEXT = "#111827"
MUTED = "#6b7280"
PRIMARY = "#2563eb"
PRIMARY_HOVER = "#1d4ed8"
PRIMARY_SOFT = "#eaf2ff"
PRIMARY_DARK = "#1d4ed8"
SUCCESS = "#15803d"
SUCCESS_SOFT = "#e8f7ee"
WARNING = "#b45309"
WARNING_SOFT = "#fff4e5"
DANGER = "#dc2626"
DANGER_SOFT = "#fdecec"
HEADER_BG = "#f8fafc"
SELECT_BG = "#dbeafe"


def ui_scale(widget: tk.Misc) -> float:
    try:
        return max(1.0, widget.winfo_fpixels("1i") / 96.0)
    except Exception:
        return 1.0


def px(widget: tk.Misc, value: float) -> int:
    return int(round(value * ui_scale(widget)))


def pick_font_family(widget: tk.Misc) -> str:
    try:
        families = set(tkfont.families(widget))
    except Exception:
        families = set()
    for candidate in ("Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC"):
        if candidate in families:
            return candidate
    try:
        return str(tkfont.nametofont("TkDefaultFont").actual("family"))
    except Exception:
        return "TkDefaultFont"


def font(widget: tk.Misc, size: int = 10, *styles: str) -> tuple:
    return (pick_font_family(widget), size, *styles)


def make_button(
    parent: tk.Misc,
    text: str,
    command,
    *,
    kind: str = "secondary",
    size: int = 10,
    **kwargs,
) -> tk.Button:
    presets = {
        "primary": (PRIMARY, "#ffffff", PRIMARY_HOVER, ""),
        "secondary": (SURFACE, TEXT, "#f1f5f9", BORDER),
        "ghost": (SURFACE, PRIMARY_DARK, PRIMARY_SOFT, ""),
        "danger": (DANGER_SOFT, DANGER, "#fbdcdc", ""),
    }
    bg, fg, hover, border = presets[kind]
    pad_x = px(parent, 14 if size >= 10 else 9)
    pad_y = px(parent, 7 if size >= 10 else 4)
    button = tk.Button(
        parent,
        text=text,
        command=command,
        bg=bg,
        fg=fg,
        activebackground=hover,
        activeforeground=fg,
        disabledforeground="#9ca3af",
        relief="flat",
        bd=0,
        highlightthickness=1 if border else 0,
        highlightbackground=border or bg,
        highlightcolor=border or bg,
        font=font(parent, size, "bold" if kind == "primary" else "normal"),
        padx=pad_x,
        pady=pad_y,
        cursor="hand2",
        **kwargs,
    )

    def enter(_event=None):
        if str(button.cget("state")) != "disabled":
            button.configure(bg=hover)

    def leave(_event=None):
        if str(button.cget("state")) != "disabled":
            button.configure(bg=bg)

    button.bind("<Enter>", enter, add="+")
    button.bind("<Leave>", leave, add="+")
    return button


def make_card(parent: tk.Misc) -> tk.Frame:
    return tk.Frame(
        parent,
        bg=SURFACE,
        highlightbackground=BORDER,
        highlightthickness=1,
        bd=0,
    )


def bind_click(widget: tk.Misc, command) -> None:
    """Bind left click on a widget and every descendant."""

    widget.bind("<Button-1>", lambda _event: command(), add="+")
    for child in widget.winfo_children():
        bind_click(child, command)


def apply_icon(window: tk.Misc) -> None:
    """Set the window icon when the bundled .ico is available."""

    try:
        from ..storage import icon_path

        path = icon_path()
        if path is not None:
            window.iconbitmap(default=str(path))
    except Exception:
        pass


def enable_dpi_awareness() -> None:
    import sys

    if sys.platform != "win32":
        return
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        return
