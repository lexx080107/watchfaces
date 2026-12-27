#!/usr/bin/env python3
"""GloryDial Studio Next entry point."""
from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from glorydial_next.ui.main_window import MainWindow


def resource_path(relative_path: str) -> Path:
    """Resolve bundled resources in both source and PyInstaller builds."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / relative_path


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("GloryDial Studio Next")
    app.setOrganizationName("GloryDial")

    icon_path = resource_path("assets/glorydial.ico")
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
