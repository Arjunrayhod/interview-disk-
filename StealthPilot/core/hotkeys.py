"""Global hotkey listener using pynput so shortcuts work without focus."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QObject, pyqtSignal

try:
    from pynput import keyboard
except ImportError:  # pragma: no cover
    keyboard = None  # type: ignore[assignment]


class GlobalHotkeyManager(QObject):
    """Registers system-wide hotkeys and emits Qt signals on the main loop."""

    toggle_hide_requested = pyqtSignal()
    toggle_listen_requested = pyqtSignal()
    screen_solve_requested = pyqtSignal()
    read_screen_requested = pyqtSignal()
    clear_requested = pyqtSignal()
    opacity_up_requested = pyqtSignal()
    opacity_down_requested = pyqtSignal()
    error_occurred = pyqtSignal(str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._listener: Optional[object] = None

    def start(self) -> None:
        if keyboard is None:
            self.error_occurred.emit(
                "pynput is not installed. Global hotkeys disabled."
            )
            return
        if self._listener is not None:
            return

        bindings = {
            "<ctrl>+<shift>+h": self.toggle_hide_requested.emit,
            "<ctrl>+<shift>+l": self.toggle_listen_requested.emit,
            "<ctrl>+<shift>+s": self.screen_solve_requested.emit,
            "<ctrl>+<shift>+r": self.read_screen_requested.emit,
            "<ctrl>+<shift>+c": self.clear_requested.emit,
            "<ctrl>+<shift>+<up>": self.opacity_up_requested.emit,
            "<ctrl>+<shift>+<down>": self.opacity_down_requested.emit,
        }
        try:
            listener = keyboard.GlobalHotKeys(bindings)
            listener.daemon = True
            listener.start()
            self._listener = listener
        except Exception as exc:
            self.error_occurred.emit(f"Hotkey registration failed: {exc}")

    def stop(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()  # type: ignore[attr-defined]
            except Exception:
                pass
            self._listener = None
