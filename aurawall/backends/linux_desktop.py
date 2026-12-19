"""Linux desktop embedder for Kali Linux (XFCE), Ubuntu (GNOME), and Linux Mint (Cinnamon)."""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
from typing import TYPE_CHECKING

from aurawall.backends.base import DesktopEmbedder
from aurawall.platform_utils import PlatformInfo

if TYPE_CHECKING:
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QWidget

logger = logging.getLogger(__name__)


class LinuxDesktopEmbedder(DesktopEmbedder):
    """Places a Qt window on the Linux desktop layer (X11 & Wayland-aware)."""

    def __init__(self, platform_info: PlatformInfo) -> None:
        self.platform_info = platform_info
        self._has_xprop = shutil.which("xprop") is not None
        self._has_wmctrl = shutil.which("wmctrl") is not None

    def _apply_x11_desktop_hints(self, win_id: int) -> None:
        if self._has_xprop:
            try:
                subprocess.run(
                    [
                        "xprop",
                        "-id",
                        str(win_id),
                        "-f",
                        "_NET_WM_WINDOW_TYPE",
                        "32a",
                        "-set",
                        "_NET_WM_WINDOW_TYPE",
                        "_NET_WM_WINDOW_TYPE_DESKTOP",
                    ],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                subprocess.run(
                    [
                        "xprop",
                        "-id",
                        str(win_id),
                        "-f",
                        "_NET_WM_STATE",
                        "32a",
                        "-set",
                        "_NET_WM_STATE",
                        "_NET_WM_STATE_BELOW,_NET_WM_STATE_SKIP_TASKBAR,_NET_WM_STATE_SKIP_PAGER,_NET_WM_STATE_STICKY",
                    ],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except OSError as exc:
                logger.warning("xprop failed: %s", exc)

        if self._has_wmctrl:
            try:
                subprocess.run(
                    ["wmctrl", "-i", "-r", hex(win_id), "-b", "add,below,sticky,skip_taskbar,skip_pager"],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except OSError:
                pass

    def attach(
        self,
        window: "QWidget",
        screen_geometry: "QRect",
        screen_name: str | None = None,
    ) -> None:
        from PySide6.QtCore import Qt, QTimer

        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnBottomHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput
        )
        if self.platform_info.session_type == "x11":
            flags |= Qt.WindowType.Tool

        window.setWindowFlags(flags)
        window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        window.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        window.setGeometry(screen_geometry)
        window.show()

        if self.platform_info.session_type == "x11":
            win_id = int(window.winId())
            self._apply_x11_desktop_hints(win_id)
            # Re-apply after WM finishes mapping window (prevents race on xfwm4/muffin/mutter)
            QTimer.singleShot(120, lambda wid=win_id: self._apply_x11_desktop_hints(wid))
        else:
            window.lower()

    def detach(self, window: "QWidget") -> None:
        window.close()

    def is_fullscreen_app_active(self) -> bool:
        if self.platform_info.session_type != "x11" or not self._has_xprop:
            return False
        try:
            root_out = subprocess.check_output(
                ["xprop", "-root", "_NET_ACTIVE_WINDOW"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=1.0,
            )
            match = re.search(r"0x[0-9a-fA-F]+", root_out)
            if not match:
                return False
            active_id = match.group(0)
            if active_id == "0x0":
                return False
            state_out = subprocess.check_output(
                ["xprop", "-id", active_id, "_NET_WM_STATE"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=1.0,
            )
            return "_NET_WM_STATE_FULLSCREEN" in state_out
        except (OSError, subprocess.SubprocessError):
            return False

    def capability_notes(self) -> str:
        session = self.platform_info.session_type
        de = self.platform_info.desktop_env
        if session == "x11":
            if not self._has_xprop:
                return f"Linux X11 ({de}). Install xprop (x11-utils) for desktop-layer integration."
            return f"Linux X11 ({de}) desktop-layer integration active."
        if session == "wayland":
            if "gnome" in de.lower():
                return (
                    "Ubuntu GNOME Wayland detected: GNOME restricts background desktop windows. "
                    "Switch to 'Ubuntu on Xorg' at login for behind-icons mode."
                )
            return f"Linux Wayland ({de}) mode active (lowered frameless layer)."
        return f"Linux ({de}, {session}) fallback mode."
