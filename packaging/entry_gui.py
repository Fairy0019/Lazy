"""PyInstaller entry point for the windowed LazyQuiz application."""

from __future__ import annotations

import multiprocessing
import sys


def main() -> int:
    from lazyquiz.gui.app import main as gui_main

    return gui_main()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
