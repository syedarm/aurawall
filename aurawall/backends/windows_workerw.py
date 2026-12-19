"""Windows desktop embedder using the Progman / WorkerW technique."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import logging
from typing import TYPE_CHECKING

from aurawall.backends.base import DesktopEmbedder

if TYPE_CHECKING:
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QWidget

logger = logging.getLogger(__name__)

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SMTO_NORMAL = 0x0000
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
MONITOR_DEFAULTTONEAREST = 2
DWMWA_CLOAKED = 14
SPI_SETDESKWALLPAPER = 0x0014
SPIF_SENDCHANGE = 0x0002
CCHDEVICENAME = 32


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * CCHDEVICENAME),
    ]


class WindowsWorkerWEmbedder(DesktopEmbedder):
    """Places a Qt window inside the Windows WorkerW desktop layer (Win10 & Win11)."""

    def __init__(self) -> None:
        self._user32 = ctypes.windll.user32
        try:
            self._dwmapi = ctypes.windll.dwmapi
        except OSError:
            self._dwmapi = None
        self._workerw: int | None = None
        self._progman: int | None = None
        self._last_mode: str = "Fallback"

    def _find_workerw(self) -> tuple[int | None, int | None]:
        progman = self._user32.FindWindowW("Progman", None)
        self._progman = progman or None
        if not progman:
            self._last_mode = "Fallback"
            return None, None

        result = ctypes.c_ulong(0)
        # Spawn WorkerW behind desktop icons (works on Win10 and Win11)
        self._user32.SendMessageTimeoutW(
            progman,
            0x052C,
            0xD,
            0x1,
            SMTO_NORMAL,
            1000,
            ctypes.byref(result),
        )

        holder: dict[str, int | None] = {"workerw": None, "shell": None}
        enum_proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def enum_windows_proc(top_handle: int, _lparam: int) -> bool:
            shell_view = self._user32.FindWindowExW(top_handle, 0, "SHELLDLL_DefView", None)
            if shell_view:
                holder["shell"] = shell_view
                workerw = self._user32.FindWindowExW(0, top_handle, "WorkerW", None)
                if workerw:
                    holder["workerw"] = workerw
                    return False
            return True

        self._user32.EnumWindows(enum_proc_type(enum_windows_proc), 0)

        if holder["workerw"]:
            self._last_mode = "WorkerW"
            return holder["workerw"], holder["shell"]

        # Windows 11 24H2 fallback: WorkerW is often a child of Progman below SHELLDLL_DefView
        shell_in_progman = holder["shell"] or self._user32.FindWindowExW(
            progman, 0, "SHELLDLL_DefView", None
        )
        child_workerw = (
            self._user32.FindWindowExW(progman, shell_in_progman, "WorkerW", None)
            if shell_in_progman
            else 0
        ) or self._user32.FindWindowExW(progman, 0, "WorkerW", None)

        if child_workerw:
            self._last_mode = "Progman-ChildWorkerW"
            return child_workerw, shell_in_progman

        if shell_in_progman:
            self._last_mode = "Progman-BehindShell"
            return progman, shell_in_progman

        self._last_mode = "Fallback"
        return None, None

    def _get_physical_monitor_rect(
        self,
        screen_name: str | None,
        screen_geometry: "QRect",
        dpr: float,
    ) -> tuple[int, int, int, int]:
        """Resolve exact Win32 physical pixel bounds for the target monitor."""
        hmon = self._user32.MonitorFromPoint(
            wintypes.POINT(screen_geometry.x(), screen_geometry.y()),
            MONITOR_DEFAULTTONEAREST,
        )
        if hmon:
            info = MONITORINFOEXW()
            info.cbSize = ctypes.sizeof(MONITORINFOEXW)
            if self._user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                r = info.rcMonitor
                return (r.left, r.top, r.right - r.left, r.bottom - r.top)

        return (
            screen_geometry.x(),
            screen_geometry.y(),
            int(round(screen_geometry.width() * dpr)),
            int(round(screen_geometry.height() * dpr)),
        )

    def attach(
        self,
        window: "QWidget",
        screen_geometry: "QRect",
        screen_name: str | None = None,
    ) -> None:
        from PySide6.QtCore import Qt

        window.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        window.setGeometry(screen_geometry)
        window.show()

        hwnd = int(window.winId())
        dpr = float(window.devicePixelRatioF() or 1.0)
        phys_x, phys_y, phys_w, phys_h = self._get_physical_monitor_rect(
            screen_name, screen_geometry, dpr
        )

        parent_hwnd, shell_hwnd = self._find_workerw()
        self._workerw = parent_hwnd

        if parent_hwnd:
            self._user32.SetParent(hwnd, parent_hwnd)
            parent_rect = wintypes.RECT()
            if self._user32.GetWindowRect(parent_hwnd, ctypes.byref(parent_rect)):
                rel_x = phys_x - parent_rect.left
                rel_y = phys_y - parent_rect.top
            else:
                virt_x = self._user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
                virt_y = self._user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
                rel_x = phys_x - virt_x
                rel_y = phys_y - virt_y
            self._user32.MoveWindow(hwnd, rel_x, rel_y, phys_w, phys_h, True)

            if parent_hwnd == self._progman and shell_hwnd:
                self._user32.SetWindowPos(hwnd, shell_hwnd, rel_x, rel_y, phys_w, phys_h, 0x0010)

            logger.info("Attached wallpaper HWND=%s to %s (%s)", hwnd, parent_hwnd, self._last_mode)
        else:
            window.setGeometry(screen_geometry)
            window.lower()
            logger.warning("WorkerW not found; using lowered frameless window fallback.")

        ex_style = self._user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        self._user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex_style | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)

    def detach(self, window: "QWidget") -> None:
        try:
            window.hide()
            hwnd = int(window.winId())
            self._user32.SetParent(hwnd, 0)
        except Exception:
            pass
        window.close()
        if self._workerw:
            self._user32.InvalidateRect(self._workerw, None, True)
            self._user32.SystemParametersInfoW(SPI_SETDESKWALLPAPER, 0, None, SPIF_SENDCHANGE)

    def is_fullscreen_app_active(self) -> bool:
        try:
            fg = self._user32.GetForegroundWindow()
            if not fg:
                return False

            if not self._user32.IsWindowVisible(fg) or self._user32.IsIconic(fg):
                return False

            if self._dwmapi is not None:
                cloaked = ctypes.c_int(0)
                if self._dwmapi.DwmGetWindowAttribute(
                    fg, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
                ) == 0 and cloaked.value != 0:
                    return False

            class_buf = ctypes.create_unicode_buffer(256)
            self._user32.GetClassNameW(fg, class_buf, 256)
            if class_buf.value in {
                "Progman",
                "WorkerW",
                "Shell_TrayWnd",
                "Shell_SecondaryTrayWnd",
                "NotifyIconOverflowWindow",
                "Windows.UI.Core.CoreWindow",
            }:
                return False

            rect = wintypes.RECT()
            if not self._user32.GetWindowRect(fg, ctypes.byref(rect)):
                return False

            hmon = self._user32.MonitorFromWindow(fg, MONITOR_DEFAULTTONEAREST)
            if not hmon:
                return False

            mon_info = MONITORINFOEXW()
            mon_info.cbSize = ctypes.sizeof(MONITORINFOEXW)
            if not self._user32.GetMonitorInfoW(hmon, ctypes.byref(mon_info)):
                return False

            mr = mon_info.rcMonitor
            return (
                rect.left <= mr.left
                and rect.top <= mr.top
                and rect.right >= mr.right
                and rect.bottom >= mr.bottom
            )
        except Exception:
            return False

    def capability_notes(self) -> str:
        if self._last_mode == "Fallback":
            return "Windows lowered-window fallback mode."
        return f"Windows {self._last_mode} embedding active (renders behind desktop icons)."
