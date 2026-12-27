#!/usr/bin/env python3
"""GloryDial Studio Next entry point."""
from __future__ import annotations
import sys
from PyQt6.QtWidgets import QApplication
from glorydial_next.ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("GloryDial Studio Next")
    app.setOrganizationName("GloryDial")
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
