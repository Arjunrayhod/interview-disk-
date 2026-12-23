"""StealthPilot — Undetectable Windows 11 AI Interview Copilot."""

from __future__ import annotations

import sys

from PyQt6.QtWidgets import QApplication

from core.config import ConfigManager
from ui.overlay import StealthOverlayWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("StealthPilot")
    # Keep running when hidden (— or Ctrl+Shift+H) so Ctrl+Shift+H can restore the overlay.
    # Clicking × (close_btn) explicitly calls QApplication.quit() via closeEvent.
    app.setQuitOnLastWindowClosed(False)

    config_manager = ConfigManager()
    window = StealthOverlayWindow(config_manager)
    window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
