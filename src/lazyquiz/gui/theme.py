"""Shared light/dark palettes and small UI helpers.

Color tokens are module-level globals updated by :func:`apply_theme`.  GUI
modules must reference them through the module (``T.BG``) instead of importing
the values, so switching themes at runtime changes every new widget.
"""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont

LIGHT: dict[str, str] = {
    "BG": "#f4f6fa",
    "SURFACE": "#ffffff",
    "BORDER": "#e2e8f0",
    "TEXT": "#111827",
    "MUTED": "#6b7280",
    "PRIMARY": "#2563eb",
    "PRIMARY_HOVER": "#1d4ed8",
    "PRIMARY_SOFT": "#eaf2ff",
    "PRIMARY_DARK": "#1d4ed8",
    "SUCCESS": "#15803d",
    "SUCCESS_SOFT": "#e8f7ee",
    "WARNING": "#b45309",
    "WARNING_SOFT": "#fff4e5",
    "DANGER": "#dc2626",
    "DANGER_SOFT": "#fdecec",
    "HEADER_BG": "#f8fafc",
    "SELECT_BG": "#dbeafe",
    "HOVER_BG": "#f1f5f9",
    "SCROLL_BG": "#cbd5e1",
    "TROUGH_BG": "#f4f6fa",
    "DISABLED": "#9ca3af",
    "ON_PRIMARY": "#ffffff",
    "INPUT_BG": "#ffffff",
}

DARK: dict[str, str] = {
    "BG": "#0f1115",
    "SURFACE": "#171b22",
    "BORDER": "#2a313c",
    "TEXT": "#e6eaf0",
    "MUTED": "#94a0b2",
    "PRIMARY": "#4c8dff",
    "PRIMARY_HOVER": "#3b7ae6",
    "PRIMARY_SOFT": "#1c2c46",
    "PRIMARY_DARK": "#8ab4ff",
    "SUCCESS": "#3ddc84",
    "SUCCESS_SOFT": "#123024",
    "WARNING": "#f5a524",
    "WARNING_SOFT": "#3a2a12",
    "DANGER": "#ff7b7b",
    "DANGER_SOFT": "#3a1c1c",
    "HEADER_BG": "#1c222b",
    "SELECT_BG": "#1d2b44",
    "HOVER_BG": "#232b37",
    "SCROLL_BG": "#2b3340",
    "TROUGH_BG": "#12161c",
    "DISABLED": "#6b7686",
    "ON_PRIMARY": "#ffffff",
    "INPUT_BG": "#1c222b",
}

PALETTES = {"light": LIGHT, "dark": DARK}
_theme_name = "light"

# Static declarations so linters/type-checkers see the names; at runtime the
# values are overwritten by ``globals().update(...)`` below and in apply_theme.
BG = SURFACE = BORDER = TEXT = MUTED = ""
PRIMARY = PRIMARY_HOVER = PRIMARY_SOFT = PRIMARY_DARK = ""
SUCCESS = SUCCESS_SOFT = WARNING = WARNING_SOFT = DANGER = DANGER_SOFT = ""
HEADER_BG = SELECT_BG = HOVER_BG = SCROLL_BG = TROUGH_BG = ""
DISABLED = ON_PRIMARY = INPUT_BG = ""

# Initialize module globals with the light palette.
globals().update(LIGHT)


def apply_theme(name: str) -> str:
    """Activate ``"light"`` or ``"dark"`` and update all color globals."""

    global _theme_name
    mode = "dark" if str(name).strip().lower() == "dark" else "light"
    _theme_name = mode
    globals().update(PALETTES[mode])
    return mode


def current_theme() -> str:
    return _theme_name


def is_dark() -> bool:
    return _theme_name == "dark"


def mode_icon_colors() -> dict[str, tuple[str, str]]:
    """Icon badge (background, foreground) colors for the six study modes."""

    if is_dark():
        return {
            "quick": ("#1e2a3b", "#8ab4ff"),
            "sequential": ("#1b2f28", "#6ee7b7"),
            "random": ("#3a2f1b", "#fbbf24"),
            "exam": ("#2f2440", "#c4b5fd"),
            "wrong": ("#3a1f1f", "#ff8a8a"),
            "recite": ("#163044", "#7dd3fc"),
        }
    return {
        "quick": (PRIMARY_SOFT, PRIMARY_DARK),
        "sequential": (SUCCESS_SOFT, SUCCESS),
        "random": (WARNING_SOFT, WARNING),
        "exam": ("#f3e8ff", "#6b46c1"),
        "wrong": (DANGER_SOFT, DANGER),
        "recite": ("#e0f2fe", "#0369a1"),
    }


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
        "primary": (PRIMARY, ON_PRIMARY, PRIMARY_HOVER, ""),
        "secondary": (SURFACE, TEXT, HOVER_BG, BORDER),
        "ghost": (SURFACE, PRIMARY_DARK, PRIMARY_SOFT, ""),
        "danger": (DANGER_SOFT, DANGER, DANGER_SOFT, ""),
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
        disabledforeground=DISABLED,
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


def _colorref(hex_color: str) -> int:
    """Convert ``#rrggbb`` to Windows COLORREF (0x00bbggrr)."""

    value = str(hex_color or "").lstrip("#")
    if len(value) != 6:
        return 0
    try:
        red = int(value[0:2], 16)
        green = int(value[2:4], 16)
        blue = int(value[4:6], 16)
    except ValueError:
        return 0
    return red | (green << 8) | (blue << 16)


def apply_titlebar_theme(window: tk.Misc) -> None:
    """Match the native Windows title bar / window border to the active theme.

    By default Windows keeps a white title bar and light border even when the
    Tk client area uses the dark palette.  DWM's immersive dark-mode attribute
    (20, falling back to 19 on older Windows 10 builds) fixes that.  Windows 11
    additionally accepts border / caption colour attributes; failures on older
    builds are ignored so this stays a harmless enhancement.
    """

    if sys.platform != "win32":
        return
    try:
        import ctypes

        window.update_idletasks()
        hwnd = int(window.winfo_id())
        user32 = ctypes.windll.user32
        parent = int(user32.GetParent(hwnd) or 0)
        if parent:
            hwnd = parent
        dark = 1 if is_dark() else 0
        dwmapi = ctypes.windll.dwmapi
        flag = ctypes.c_int(dark)
        for attribute in (20, 19):
            try:
                if dwmapi.DwmSetWindowAttribute(
                    hwnd, attribute, ctypes.byref(flag), ctypes.sizeof(flag)
                ) == 0:
                    break
            except Exception:
                continue
        # Windows 11: remove the light 1px outer frame / make the caption blend
        # with the app header.  Unsupported attributes just return an error.
        for attribute, color in ((34, BORDER), (35, SURFACE), (36, TEXT)):
            try:
                color_value = ctypes.c_int(_colorref(color))
                dwmapi.DwmSetWindowAttribute(
                    hwnd, attribute, ctypes.byref(color_value), ctypes.sizeof(color_value)
                )
            except Exception:
                pass
    except Exception:
        pass


def apply_icon(window: tk.Misc) -> None:
    """Set the window icon when the bundled .ico is available."""

    try:
        from ..storage import icon_path

        path = icon_path()
        if path is not None:
            window.iconbitmap(default=str(path))
    except Exception:
        pass
    apply_titlebar_theme(window)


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
