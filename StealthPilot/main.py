"""StealthPilot — Undetectable Windows 11 AI Interview Copilot."""

from __future__ import annotations

import sys

from PyQt6.QtWidgets import QApplication

from core.config import ConfigManager
from ui.overlay import StealthOverlayWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("StealthPilot")
    app.setQuitOnLastWindowClosed(True)

    config_manager = ConfigManager()
    window = StealthOverlayWindow(config_manager)
    window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
