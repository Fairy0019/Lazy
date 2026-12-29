"""Application data locations and small filesystem helpers.

The study library, history database and settings live in the per-user data
directory (``%APPDATA%/LazyQuiz`` on Windows).  ``LAZYQUIZ_DATA_DIR`` overrides
it for tests and portable setups.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

APP_DIR_NAME = "LazyQuiz"


def resolve_data_dir(explicit: str | Path | None = None) -> Path:
    """Return the writable per-user data directory (created on demand)."""

    if explicit is not None:
        root = Path(explicit).expanduser()
    else:
        env_dir = os.environ.get("LAZYQUIZ_DATA_DIR")
        if env_dir:
            root = Path(env_dir).expanduser()
        elif sys.platform == "win32":
            base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
            root = Path(base) / APP_DIR_NAME
        elif sys.platform == "darwin":
            root = Path.home() / "Library" / "Application Support" / APP_DIR_NAME
        else:
            base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
            root = Path(base) / "lazyquiz"
    root.mkdir(parents=True, exist_ok=True)
    return root


def app_base_dir() -> Path:
    """Directory of the executable (frozen) or current working directory."""

    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd()


def resource_dir() -> Path:
    """Directory where bundled resources (examples, docs) can be found."""

    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path.cwd()


def safe_filename(name: str, fallback: str = "未命名题库") -> str:
    """Turn a display name into a safe file stem (no path traversal)."""

    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(name or "")).strip(" .")
    cleaned = cleaned[:80].strip(" .")
    return cleaned or fallback


def example_path() -> Path | None:
    candidates = [
        resource_dir() / "examples" / "demo_bank.docx",
        app_base_dir() / "examples" / "demo_bank.docx",
        Path.cwd() / "examples" / "demo_bank.docx",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def icon_path() -> Path | None:
    candidates = [
        resource_dir() / "assets" / "app.ico",
        app_base_dir() / "assets" / "app.ico",
        Path(__file__).resolve().parents[2] / "assets" / "app.ico",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def docs_path() -> Path | None:
    candidates = [
        resource_dir() / "docs",
        app_base_dir() / "docs",
        Path.cwd() / "docs",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def ai_pack_dir() -> Path | None:
    """Directory of the optional local AI enhancement pack."""

    candidates = [
        app_base_dir() / "ai-pack",
        resource_dir() / "ai-pack",
        Path.cwd() / "ai-pack",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def open_folder(path: str | Path) -> None:
    """Open a folder in the system file manager."""

    target = Path(path)
    target.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(target))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        import subprocess

        subprocess.Popen(["open", str(target)])
    else:
        import subprocess

        subprocess.Popen(["xdg-open", str(target)])
