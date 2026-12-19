"""Cross-platform Lively-compatible Screensaver controller with idle detection."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import shutil
import subprocess
import sys
import time

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from aurawall.config import load_saved_property_values
from aurawall.models import ScalingMode, WallpaperItem
from aurawall.renderer.wallpaper_window import WallpaperWindow


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


class _XScreenSaverInfo(ctypes.Structure):
    _fields_ = [
        ("window", ctypes.c_ulong),
        ("state", ctypes.c_int),
        ("kind", ctypes.c_int),
        ("til_or_since", ctypes.c_ulong),
        ("idle", ctypes.c_ulong),
        ("event_mask", ctypes.c_ulong),
    ]


def get_system_idle_seconds() -> float:
    """Return seconds since last user mouse/keyboard input (Windows & Linux X11)."""
    if sys.platform == "win32":
        try:
            lii = _LASTINPUTINFO()
            lii.cbSize = ctypes.sizeof(_LASTINPUTINFO)
            if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
                tick = ctypes.windll.kernel32.GetTickCount()
                return max(0.0, (tick - lii.dwTime) / 1000.0)
        except Exception:
            return 0.0

    if sys.platform.startswith("linux"):
        try:
            x11 = ctypes.CDLL("libX11.so.6")
            xss = ctypes.CDLL("libXss.so.1")
            x11.XOpenDisplay.restype = ctypes.c_void_p
            xss.XScreenSaverAllocInfo.restype = ctypes.POINTER(_XScreenSaverInfo)
            dpy = x11.XOpenDisplay(None)
            if dpy:
                try:
                    dpy_p = ctypes.c_void_p(dpy)
                    root = x11.XDefaultRootWindow(dpy_p)
                    info = xss.XScreenSaverAllocInfo()
                    if info:
                        try:
                            xss.XScreenSaverQueryInfo(dpy_p, ctypes.c_ulong(root), info)
                            return max(0.0, info.contents.idle / 1000.0)
                        finally:
                            x11.XFree(info)
                finally:
                    x11.XCloseDisplay(dpy_p)
        except OSError:
            pass

        xprintidle = shutil.which("xprintidle")
        if xprintidle:
            try:
                out = subprocess.check_output([xprintidle], text=True, stderr=subprocess.DEVNULL, timeout=0.5)
                return max(0.0, int(out.strip()) / 1000.0)
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
    return 0.0


class ScreensaverController(QObject):
    """Launches fullscreen wallpaper screensaver on idle or manual preview."""

    state_changed = Signal(bool)

    def __init__(self, manager, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.manager = manager
        self._windows: list[WallpaperWindow] = []
        self._active = False
        self._started_at = 0.0

        self._idle_timer = QTimer(self)
        self._idle_timer.setInterval(5000)
        self._idle_timer.timeout.connect(self._check_idle)
        self._idle_timer.start()

    def is_active(self) -> bool:
        return self._active

    def start(self, item: WallpaperItem | None = None) -> bool:
        if self._active:
            return True
        if item is None:
            active = self.manager.active_wallpaper_items()
            if not active:
                return False
            item = active[0]

        screens = list(QGuiApplication.screens())
        if not screens:
            return False

        self._active = True
        self._started_at = time.monotonic()
        props = load_saved_property_values(item)

        for screen in screens:
            win = WallpaperWindow(
                item=item,
                volume=0,
                speed=self.manager.config.playback_speed,
                scaling=ScalingMode(self.manager.config.scaling_mode),
                filters=self.manager.config.get_filters(),
                initial_properties=props,
                mouse_interaction=False,
            )
            win.setWindowFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.BypassWindowManagerHint
            )
            win.setCursor(Qt.CursorShape.BlankCursor)
            win.setGeometry(screen.geometry())
            win.showFullScreen()
            self._windows.append(win)

        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
        self.state_changed.emit(True)
        return True

    def stop(self) -> None:
        if not self._active:
            return
        self._active = False
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        for win in self._windows:
            win.close()
        self._windows.clear()
        self.state_changed.emit(False)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if self._active and (time.monotonic() - self._started_at) > 0.7:
            if event.type() in (
                QEvent.Type.KeyPress,
                QEvent.Type.MouseButtonPress,
                QEvent.Type.MouseMove,
                QEvent.Type.Wheel,
            ):
                self.stop()
                return True
        return super().eventFilter(watched, event)

    def _check_idle(self) -> None:
        cfg = self.manager.config
        if not cfg.screensaver_enabled or self._active:
            return
        threshold_sec = max(60, int(cfg.screensaver_idle_minutes) * 60)
        if get_system_idle_seconds() >= threshold_sec:
            if self.manager.embedder.is_fullscreen_app_active():
                return
            self.start(None)
