"""Windows 11 screen-capture and taskbar stealth utilities via user32.dll."""

from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass

# Windows Display Affinity flags
WDA_NONE = 0x00000000
WDA_MONITOR = 0x00000001
WDA_EXCLUDEFROMCAPTURE = 0x00000011

# Extended Window Style constants
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000

# SetWindowPos flags
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020


@dataclass
class StealthStatus:
    """Result of applying Windows stealth attributes to an HWND."""

    capture_excluded: bool
    toolwindow_applied: bool
    error_message: str = ""

    @property
    def is_active(self) -> bool:
        return self.capture_excluded


def _get_user32():
    if sys.platform != "win32":
        return None
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.SetWindowDisplayAffinity.restype = wintypes.BOOL

    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long

    user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    user32.SetWindowLongW.restype = ctypes.c_long

    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    return user32


def apply_window_stealth(hwnd: int) -> StealthStatus:
    """Apply WDA_EXCLUDEFROMCAPTURE and WS_EX_TOOLWINDOW to a window handle.

    Returns a StealthStatus indicating whether SetWindowDisplayAffinity succeeded.
    """
    if sys.platform != "win32":
        return StealthStatus(
            capture_excluded=False,
            toolwindow_applied=False,
            error_message="Windows-only stealth API",
        )

    if not hwnd:
        return StealthStatus(
            capture_excluded=False,
            toolwindow_applied=False,
            error_message="Invalid HWND (0)",
        )

    try:
        user32 = _get_user32()
        assert user32 is not None

        # 1. Hide from Taskbar & Alt+Tab switcher (and Zoom/Meet window pickers)
        ctypes.set_last_error(0)
        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        new_style = (ex_style | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_style)
        user32.SetWindowPos(
            hwnd,
            0,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
        tool_err = ctypes.get_last_error()
        toolwindow_ok = tool_err == 0

        # 2. Exclude window from all screen capture / screen sharing / screenshots
        ctypes.set_last_error(0)
        affinity_ok = bool(user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE))
        aff_err = ctypes.get_last_error()

        err_msg = ""
        if not affinity_ok:
            err_msg = f"SetWindowDisplayAffinity failed (WinError {aff_err})"

        return StealthStatus(
            capture_excluded=affinity_ok,
            toolwindow_applied=toolwindow_ok,
            error_message=err_msg,
        )
    except Exception as exc:
        return StealthStatus(
            capture_excluded=False,
            toolwindow_applied=False,
            error_message=str(exc),
        )
