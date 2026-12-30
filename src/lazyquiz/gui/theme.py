"""Shared light/dark palettes and small UI helpers.

Color tokens are module-level globals updated by :func:`apply_theme`.  GUI
modules must reference them through the module (``T.BG``) instead of importing
the values, so switching themes at runtime changes every new widget.
"""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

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


def _widget_bg(widget: tk.Misc) -> str:
    """Best-effort parent background colour (used behind rounded corners)."""

    for option in ("bg", "background"):
        try:
            value = str(widget.cget(option))
            if value:
                return value
        except Exception:
            continue
    return BG


def draw_rounded_rect(canvas: tk.Canvas, x1: float, y1: float, x2: float, y2: float, radius: float, **kwargs):
    """Draw a rounded rectangle polygon on a Canvas and return its item id."""

    width = max(1.0, x2 - x1)
    height = max(1.0, y2 - y1)
    radius = max(0.0, min(float(radius), width / 2.0, height / 2.0))
    if radius <= 0:
        return canvas.create_rectangle(x1, y1, x2, y2, **kwargs)
    r = radius
    points = [
        x1 + r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, splinesteps=24, **kwargs)


class RoundedCard(tk.Frame):
    """A Frame that paints a rounded surface + border behind its children.

    Existing code can keep using it as a normal Frame parent (grid/pack
    children, rowconfigure, etc.); the rounded surface is a lowered Canvas
    that redraws on resize.  ``configure(bg=..., highlightbackground=...)``
    updates the painted fill / outline for callers that restyle rows.
    """

    def __init__(
        self,
        parent: tk.Misc,
        *,
        fill: str | None = None,
        outline: str | None = None,
        radius: int = 12,
        parent_bg: str | None = None,
        **kwargs,
    ) -> None:
        self._outer_bg = parent_bg or _widget_bg(parent)
        self._fill = fill or SURFACE
        self._outline = outline or BORDER
        self._radius = int(radius)
        self._ready = False
        super().__init__(parent, bg=self._outer_bg, highlightthickness=0, bd=0, **kwargs)
        self._canvas = tk.Canvas(self, bg=self._outer_bg, highlightthickness=0, bd=0)
        self._canvas.place(x=0, y=0, relwidth=1, relheight=1)
        try:
            self._canvas.tk.call("lower", self._canvas._w)
        except Exception:
            pass
        self._ready = True
        self.bind("<Configure>", self._on_configure, add="+")

    def _on_configure(self, _event=None) -> None:
        self._redraw()

    def _redraw(self) -> None:
        if not getattr(self, "_ready", False):
            return
        width = self.winfo_width()
        height = self.winfo_height()
        if width <= 2 or height <= 2:
            return
        try:
            self._canvas.delete("all")
            draw_rounded_rect(
                self._canvas,
                1,
                1,
                width - 1,
                height - 1,
                self._radius,
                fill=self._fill,
                outline=self._outline,
                width=1,
            )
        except Exception:
            pass

    def configure(self, cnf=None, **kwargs):
        if cnf is not None:
            if isinstance(cnf, dict):
                kwargs = {**cnf, **kwargs}
            else:
                return super().configure(cnf)
        if not getattr(self, "_ready", False):
            return super().configure(**kwargs)
        fill = kwargs.pop("bg", None)
        if fill is None:
            fill = kwargs.pop("background", None)
        outline = kwargs.pop("highlightbackground", None)
        if outline is None:
            outline = kwargs.pop("highlightcolor", None)
        for ignored in ("highlightthickness", "bd", "relief"):
            kwargs.pop(ignored, None)
        changed = False
        if fill is not None and fill != self._fill:
            self._fill = fill
            changed = True
        if outline is not None and outline != self._outline:
            self._outline = outline
            changed = True
        result = super().configure(**kwargs) if kwargs else None
        if changed:
            self._redraw()
        return result

    config = configure


class RoundedButton(tk.Canvas):
    """Canvas-drawn rounded button compatible with the tk.Button API used here."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        text: str = "",
        command=None,
        bg: str | None = None,
        fg: str | None = None,
        activebackground: str | None = None,
        activeforeground: str | None = None,
        disabledforeground: str | None = None,
        border_color: str = "",
        font=None,
        padx: int = 12,
        pady: int = 6,
        radius: int = 8,
        anchor: str = "center",
        cursor: str = "hand2",
        state: str = "normal",
        **kwargs,
    ) -> None:
        self._outer_bg = _widget_bg(parent)
        self._text = str(text)
        self._command = command
        self._fill = bg or SURFACE
        self._fg = fg or TEXT
        self._hover_fill = activebackground or self._fill
        self._hover_fg = activeforeground or self._fg
        self._disabled_fg = disabledforeground or DISABLED
        self._border = border_color or ""
        self._font_spec = font or ("TkDefaultFont", 10)
        self._font_obj = tkfont.Font(root=parent, font=self._font_spec)
        self._padx = int(padx)
        self._pady = int(pady)
        self._radius = int(radius)
        self._anchor = anchor if anchor in ("w", "e") else "center"
        self._state = str(state)
        self._hover = False
        self._ready = False
        super().__init__(
            parent,
            bg=self._outer_bg,
            highlightthickness=0,
            bd=0,
            cursor=cursor,
            takefocus=0 if kwargs.pop("takefocus", 0) in (0, False, None) else 1,
        )
        self._ready = True
        self._update_size()
        self.bind("<Configure>", self._on_configure, add="+")
        self.bind("<Enter>", self._on_enter, add="+")
        self.bind("<Leave>", self._on_leave, add="+")
        self.bind("<Button-1>", self._on_click, add="+")

    # -- sizing / drawing -------------------------------------------------

    def _update_size(self) -> None:
        linespace = self._font_obj.metrics("linespace")
        width = self._font_obj.measure(self._text) + 2 * self._padx + 2
        height = linespace + 2 * self._pady + 2
        try:
            super().configure(width=max(8, width), height=max(8, height))
        except Exception:
            pass

    def _draw(self) -> None:
        if not getattr(self, "_ready", False):
            return
        width = self.winfo_width()
        height = self.winfo_height()
        if width <= 2 or height <= 2:
            return
        try:
            self.delete("all")
        except Exception:
            return
        disabled = self._state == "disabled"
        active = self._hover and not disabled
        fill = self._hover_fill if active else self._fill
        fg = self._disabled_fg if disabled else (self._hover_fg if active else self._fg)
        if self._border:
            draw_rounded_rect(
                self, 1, 1, width - 1, height - 1, self._radius,
                fill=fill, outline=self._border, width=1,
            )
        else:
            draw_rounded_rect(
                self, 0, 0, width, height, self._radius,
                fill=fill, outline=fill, width=1,
            )
        if self._anchor == "w":
            x, text_anchor = self._padx, "w"
        elif self._anchor == "e":
            x, text_anchor = width - self._padx, "e"
        else:
            x, text_anchor = width / 2.0, "center"
        self.create_text(
            x,
            height / 2.0,
            text=self._text,
            fill=fg,
            font=self._font_spec,
            anchor=text_anchor,
        )

    def _on_configure(self, _event=None) -> None:
        self._draw()

    def _on_enter(self, _event=None) -> None:
        if self._state == "disabled":
            return
        self._hover = True
        self._draw()

    def _on_leave(self, _event=None) -> None:
        self._hover = False
        self._draw()

    def _on_click(self, _event=None):
        if self._state != "disabled" and callable(self._command):
            self._command()
        return "break"

    # -- tk.Button-like API ----------------------------------------------

    def invoke(self):
        self._on_click()

    def configure(self, cnf=None, **kwargs):
        if cnf is not None:
            if isinstance(cnf, dict):
                kwargs = {**cnf, **kwargs}
            else:
                return super().configure(cnf)
        if not getattr(self, "_ready", False):
            return None
        if "text" in kwargs:
            self._text = str(kwargs.pop("text"))
        if "command" in kwargs:
            self._command = kwargs.pop("command")
        if "state" in kwargs:
            self._state = str(kwargs.pop("state"))
        fill = kwargs.pop("bg", None)
        if fill is None:
            fill = kwargs.pop("background", None)
        if fill is not None:
            self._fill = fill
        fg = kwargs.pop("fg", None)
        if fg is None:
            fg = kwargs.pop("foreground", None)
        if fg is not None:
            self._fg = fg
        hover = kwargs.pop("activebackground", None)
        if hover is not None:
            self._hover_fill = hover
        hover_fg = kwargs.pop("activeforeground", None)
        if hover_fg is not None:
            self._hover_fg = hover_fg
        disabled_fg = kwargs.pop("disabledforeground", None)
        if disabled_fg is not None:
            self._disabled_fg = disabled_fg
        border = kwargs.pop("border_color", None)
        if border is None:
            border = kwargs.pop("highlightbackground", None)
        if border is not None:
            self._border = str(border)
        new_font = kwargs.pop("font", None)
        if new_font is not None:
            self._font_spec = new_font
            self._font_obj = tkfont.Font(root=self, font=new_font)
        for key in ("padx", "pady", "radius"):
            if key in kwargs:
                try:
                    setattr(self, f"_{key}", int(kwargs.pop(key)))
                except (TypeError, ValueError):
                    kwargs.pop(key, None)
        if "anchor" in kwargs:
            value = str(kwargs.pop("anchor"))
            self._anchor = value if value in ("w", "e") else "center"
        if kwargs.get("cursor"):
            self.configure_cursor = kwargs.pop("cursor")
            try:
                super().configure(cursor=self.configure_cursor)
            except Exception:
                pass
        self._update_size()
        self._draw()
        return None

    config = configure

    def cget(self, key: str):
        mapping = {
            "text": self._text,
            "state": self._state,
            "bg": self._fill,
            "background": self._fill,
            "fg": self._fg,
            "foreground": self._fg,
            "activebackground": self._hover_fill,
            "activeforeground": self._hover_fg,
            "disabledforeground": self._disabled_fg,
            "font": self._font_spec,
            "padx": self._padx,
            "pady": self._pady,
            "anchor": self._anchor,
        }
        if key in mapping:
            return mapping[key]
        return super().cget(key)


class _RoundedField(tk.Canvas):
    """Shared rounded-pill chrome for single-line inputs."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        font_spec=None,
        width_chars: int = 16,
        padx: int | None = None,
        pady: int | None = None,
        radius: int = 8,
    ) -> None:
        self._outer_bg = _widget_bg(parent)
        self._font_spec = font_spec or ("TkDefaultFont", 10)
        self._font_obj = tkfont.Font(root=parent, font=self._font_spec)
        self._width_chars = max(1, int(width_chars or 16))
        self._padx = int(px(parent, 9) if padx is None else padx)
        self._pady = int(px(parent, 5) if pady is None else pady)
        self._radius = int(radius)
        self._focused = False
        self._ready = False
        super().__init__(parent, bg=self._outer_bg, highlightthickness=0, bd=0)
        self._ready = True
        self._update_request_size()
        self.bind("<Configure>", self._on_configure, add="+")

    def _update_request_size(self) -> None:
        linespace = self._font_obj.metrics("linespace")
        char_w = self._font_obj.measure("0")
        width = char_w * self._width_chars + 2 * self._padx + 2
        height = linespace + 2 * self._pady + 4
        try:
            super().configure(width=max(40, width), height=max(24, height))
        except Exception:
            pass

    def _on_configure(self, _event=None) -> None:
        self._layout_field()
        self._draw_chrome()

    def _layout_field(self) -> None:
        width = self.winfo_width()
        height = self.winfo_height()
        if width <= 4 or height <= 4:
            return
        try:
            self._place_field(self._padx, 3, max(10, width - 2 * self._padx), max(10, height - 6))
        except Exception:
            pass

    def _place_field(self, x: int, y: int, width: int, height: int) -> None:  # pragma: no cover
        raise NotImplementedError

    def _focus_in(self, _event=None) -> None:
        self._focused = True
        self._draw_chrome()

    def _focus_out(self, _event=None) -> None:
        self._focused = False
        self._draw_chrome()

    def _draw_chrome(self) -> None:
        if not getattr(self, "_ready", False):
            return
        width = self.winfo_width()
        height = self.winfo_height()
        if width <= 2 or height <= 2:
            return
        try:
            self.delete("chrome")
            draw_rounded_rect(
                self,
                1,
                1,
                width - 1,
                height - 1,
                self._radius,
                fill=INPUT_BG,
                outline=PRIMARY if self._focused else BORDER,
                width=1,
                tags="chrome",
            )
            self.tag_lower("chrome")
        except Exception:
            pass


class RoundedEntry(_RoundedField):
    """Borderless text entry embedded in a rounded pill (tk.Entry-compatible API)."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        textvariable=None,
        font=None,
        width: int = 16,
        show: str = "",
        state: str = "normal",
        **kwargs,
    ) -> None:
        super().__init__(parent, font_spec=font, width_chars=width)
        entry_kwargs = {
            "textvariable": textvariable,
            "font": self._font_spec,
            "show": show or "",
            "state": state,
            "relief": "flat",
            "bd": 0,
            "highlightthickness": 0,
            "bg": INPUT_BG,
            "fg": TEXT,
            "disabledbackground": INPUT_BG,
            "disabledforeground": DISABLED,
            "insertbackground": TEXT,
            "selectbackground": PRIMARY_SOFT,
            "selectforeground": PRIMARY_DARK,
        }
        if "justify" in kwargs:
            entry_kwargs["justify"] = kwargs.pop("justify")
        self._entry = tk.Entry(self, **entry_kwargs)
        self._entry.bind("<FocusIn>", self._focus_in, add="+")
        self._entry.bind("<FocusOut>", self._focus_out, add="+")
        self._layout_field()

    def _place_field(self, x: int, y: int, width: int, height: int) -> None:
        self._entry.place(x=x, y=y, width=width, height=height)

    def configure(self, cnf=None, **kwargs):
        if cnf is not None:
            if isinstance(cnf, dict):
                kwargs = {**cnf, **kwargs}
            else:
                return super().configure(cnf)
        delegated = {}
        for key in ("show", "state", "textvariable", "justify", "insertbackground"):
            if key in kwargs:
                delegated[key] = kwargs.pop(key)
        if "font" in kwargs:
            self._font_spec = kwargs.pop("font")
            self._font_obj = tkfont.Font(root=self, font=self._font_spec)
            delegated["font"] = self._font_spec
            self._update_request_size()
        if "bg" in kwargs or "background" in kwargs:
            kwargs.pop("bg", None)
            kwargs.pop("background", None)
        if kwargs:
            return super().configure(**kwargs)
        if delegated:
            return self._entry.configure(**delegated)
        return None

    config = configure

    def get(self) -> str:
        return self._entry.get()

    def delete(self, first, last=None) -> None:
        self._entry.delete(first, last)

    def insert(self, index, text) -> None:
        self._entry.insert(index, text)

    def focus_set(self) -> None:
        self._entry.focus_set()


class RoundedCombobox(_RoundedField):
    """Read-only/editable ttk.Combobox inside rounded chrome."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        textvariable=None,
        values=None,
        state: str = "readonly",
        width: int = 12,
        font=None,
        **kwargs,
    ) -> None:
        super().__init__(parent, font_spec=font, width_chars=width)
        self._combo = ttk.Combobox(
            self,
            textvariable=textvariable,
            values=list(values or []),
            state=state,
            font=self._font_spec,
            style="Flat.TCombobox",
        )
        self._combo.bind("<FocusIn>", self._focus_in, add="+")
        self._combo.bind("<FocusOut>", self._focus_out, add="+")
        self._layout_field()

    def _place_field(self, x: int, y: int, width: int, height: int) -> None:
        self._combo.place(x=x - 2, y=y, width=width + 4, height=height)

    def configure(self, cnf=None, **kwargs):
        if cnf is not None:
            if isinstance(cnf, dict):
                kwargs = {**cnf, **kwargs}
            else:
                return super().configure(cnf)
        delegated = {}
        for key in ("values", "state", "textvariable", "width"):
            if key in kwargs:
                delegated[key] = kwargs.pop(key)
        if "font" in kwargs:
            self._font_spec = kwargs.pop("font")
            self._font_obj = tkfont.Font(root=self, font=self._font_spec)
            delegated["font"] = self._font_spec
            self._update_request_size()
        for ignored in ("bg", "fg", "background", "foreground", "cursor"):
            kwargs.pop(ignored, None)
        if delegated:
            self._combo.configure(**delegated)
        if kwargs:
            return super().configure(**kwargs)
        return None

    config = configure

    def bind(self, sequence=None, func=None, add=None):
        if (
            sequence
            and sequence.startswith("<<")
            and getattr(self, "_combo", None) is not None
        ):
            return self._combo.bind(sequence, func, add)
        return super().bind(sequence, func, add)

    def get(self):
        return self._combo.get()

    def set(self, value) -> None:
        self._combo.set(value)

    def current(self, newindex=None):
        return self._combo.current(newindex)

    def focus_set(self) -> None:
        self._combo.focus_set()


class RoundedSpinbox(_RoundedField):
    """ttk.Spinbox inside rounded chrome (supports configure(to=...))."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        textvariable=None,
        from_=0,
        to=100,
        width: int = 6,
        font=None,
        state: str = "normal",
        **kwargs,
    ) -> None:
        super().__init__(parent, font_spec=font, width_chars=width)
        self._spin = ttk.Spinbox(
            self,
            textvariable=textvariable,
            from_=from_,
            to=to,
            width=width,
            font=self._font_spec,
            state=state,
            style="Flat.TSpinbox",
        )
        self._spin.bind("<FocusIn>", self._focus_in, add="+")
        self._spin.bind("<FocusOut>", self._focus_out, add="+")
        self._layout_field()

    def _place_field(self, x: int, y: int, width: int, height: int) -> None:
        self._spin.place(x=x - 2, y=y, width=width + 4, height=height)

    def configure(self, cnf=None, **kwargs):
        if cnf is not None:
            if isinstance(cnf, dict):
                kwargs = {**cnf, **kwargs}
            else:
                return super().configure(cnf)
        delegated = {}
        for key in ("from_", "to", "state", "textvariable", "width"):
            if key in kwargs:
                delegated[key] = kwargs.pop(key)
        if "font" in kwargs:
            self._font_spec = kwargs.pop("font")
            self._font_obj = tkfont.Font(root=self, font=self._font_spec)
            delegated["font"] = self._font_spec
            self._update_request_size()
        for ignored in ("bg", "fg", "background", "foreground", "cursor"):
            kwargs.pop(ignored, None)
        if delegated:
            self._spin.configure(**delegated)
        if kwargs:
            return super().configure(**kwargs)
        return None

    config = configure

    def get(self):
        return self._spin.get()

    def set(self, value) -> None:
        self._spin.set(value)

    def focus_set(self) -> None:
        self._spin.focus_set()


def make_button(
    parent: tk.Misc,
    text: str,
    command,
    *,
    kind: str = "secondary",
    size: int = 10,
    **kwargs,
) -> RoundedButton:
    presets = {
        "primary": (PRIMARY, ON_PRIMARY, PRIMARY_HOVER, ""),
        "secondary": (SURFACE, TEXT, HOVER_BG, BORDER),
        "ghost": (SURFACE, PRIMARY_DARK, PRIMARY_SOFT, ""),
        "danger": (DANGER_SOFT, DANGER, DANGER_SOFT, ""),
    }
    fill, fg, hover, border = presets.get(kind, presets["secondary"])
    pad_x = px(parent, 14 if size >= 10 else 9)
    pad_y = px(parent, 7 if size >= 10 else 4)
    return RoundedButton(
        parent,
        text=text,
        command=command,
        bg=fill,
        fg=fg,
        activebackground=hover,
        activeforeground=fg,
        disabledforeground=DISABLED,
        border_color=border,
        font=font(parent, size, "bold" if kind == "primary" else "normal"),
        padx=pad_x,
        pady=pad_y,
        radius=8,
        **kwargs,
    )


def make_badge(
    parent: tk.Misc,
    text: str,
    fill: str,
    fg: str,
    *,
    size: int = 36,
    radius: int = 10,
    font=None,
) -> tk.Canvas:
    """Small rounded-square icon badge rendered on a Canvas."""

    side = px(parent, size)
    outer = _widget_bg(parent)
    badge = tk.Canvas(parent, width=side, height=side, bg=outer, highlightthickness=0, bd=0)
    draw_rounded_rect(badge, 0, 0, side, side, px(parent, radius), fill=fill, outline=fill)
    badge.create_text(
        side / 2.0,
        side / 2.0,
        text=text,
        fill=fg,
        font=font or font(parent, 14, "bold"),
    )
    return badge


def make_card(parent: tk.Misc, *, radius: int = 14, fill: str | None = None, outline: str | None = None) -> RoundedCard:
    return RoundedCard(
        parent,
        fill=fill or SURFACE,
        outline=outline or BORDER,
        radius=radius,
        parent_bg=_widget_bg(parent),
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
    # Toplevels often call ``transient()`` / geometry setup after apply_icon();
    # re-apply once the native window is mapped and its owner is final.
    try:
        window.bind(
            "<Map>",
            lambda _event, target=window: apply_titlebar_theme(target),
            add="+",
        )
        window.after(80, lambda target=window: apply_titlebar_theme(target))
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
