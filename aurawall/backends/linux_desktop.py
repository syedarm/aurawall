"""Linux desktop embedder for Kali Linux (XFCE), Ubuntu (GNOME), and Linux Mint (Cinnamon)."""

from __future__ import annotations

import ctypes
import logging
import os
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
    """Places a Qt window on the Linux desktop wallpaper layer BEFORE mapping (X11 & Wayland-aware)."""

    def __init__(self, platform_info: PlatformInfo) -> None:
        self.platform_info = platform_info
        self._has_xprop = shutil.which("xprop") is not None
        self._has_wmctrl = shutil.which("wmctrl") is not None
        self._attached_xids: list[int] = []
        self._icons_overlay = None
        self._icons_xid: int | None = None
        self._x11 = self._load_x11()
        self._xfixes = self._load_xfixes()

    @staticmethod
    def _load_x11():
        try:
            lib = ctypes.CDLL("libX11.so.6")
            lib.XOpenDisplay.restype = ctypes.c_void_p
            return lib
        except OSError:
            return None

    @staticmethod
    def _load_xfixes():
        try:
            return ctypes.CDLL("libXfixes.so.3")
        except OSError:
            return None

    def _apply_xfixes_passthrough(self, win_id: int) -> None:
        """Use libX11 + libXfixes to make X11 window completely click-through (ShapeInput=empty)."""
        if self._x11 is None or self._xfixes is None:
            return
        try:
            dpy = self._x11.XOpenDisplay(None)
            if not dpy:
                return
            try:
                region = self._xfixes.XFixesCreateRegion(ctypes.c_void_p(dpy), None, 0)
                self._xfixes.XFixesSetWindowShapeRegion(
                    ctypes.c_void_p(dpy),
                    ctypes.c_ulong(win_id),
                    2,  # ShapeInput
                    0,
                    0,
                    region,
                )
                self._xfixes.XFixesDestroyRegion(ctypes.c_void_p(dpy), region)
                self._x11.XFlush(ctypes.c_void_p(dpy))
            finally:
                self._x11.XCloseDisplay(ctypes.c_void_p(dpy))
        except Exception:
            pass

    def _set_x11_atoms_native(
        self, win_id: int, window_type: str = "_NET_WM_WINDOW_TYPE_DESKTOP"
    ) -> None:
        """Set EWMH window type and desktop _NET_WM_STATE via libX11 directly."""
        if self._x11 is None:
            return
        try:
            dpy = self._x11.XOpenDisplay(None)
            if not dpy:
                return
            try:
                dpy_p = ctypes.c_void_p(dpy)
                self._x11.XInternAtom.restype = ctypes.c_ulong
                xa_atom = ctypes.c_ulong(4)

                atom_type = self._x11.XInternAtom(dpy_p, b"_NET_WM_WINDOW_TYPE", False)
                atom_desktop = self._x11.XInternAtom(dpy_p, window_type.encode("ascii"), False)
                type_arr = (ctypes.c_ulong * 1)(atom_desktop)
                self._x11.XChangeProperty(
                    dpy_p,
                    ctypes.c_ulong(win_id),
                    ctypes.c_ulong(atom_type),
                    xa_atom,
                    32,
                    0,  # PropModeReplace
                    type_arr,
                    1,
                )

                atom_state = self._x11.XInternAtom(dpy_p, b"_NET_WM_STATE", False)
                state_names = [
                    b"_NET_WM_STATE_BELOW",
                    b"_NET_WM_STATE_SKIP_TASKBAR",
                    b"_NET_WM_STATE_SKIP_PAGER",
                    b"_NET_WM_STATE_STICKY",
                ]
                atoms = (ctypes.c_ulong * len(state_names))(
                    *[self._x11.XInternAtom(dpy_p, name, False) for name in state_names]
                )
                self._x11.XChangeProperty(
                    dpy_p,
                    ctypes.c_ulong(win_id),
                    ctypes.c_ulong(atom_state),
                    xa_atom,
                    32,
                    0,
                    atoms,
                    len(state_names),
                )
                self._x11.XFlush(dpy_p)
            finally:
                self._x11.XCloseDisplay(ctypes.c_void_p(dpy))
        except Exception:
            pass

    def _apply_x11_desktop_hints(
        self, win_id: int, window_type: str = "_NET_WM_WINDOW_TYPE_DESKTOP"
    ) -> None:
        """Set EWMH window type and below/sticky states via libX11 + xprop/wmctrl."""
        self._set_x11_atoms_native(win_id, window_type=window_type)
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
                        window_type,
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

    def maintain_desktop_layer(self) -> None:
        """Keep wallpaper above static desktop background when Show Desktop / Home is clicked."""
        self.keep_desktop_layer_on_top_of_static_bg()

    def keep_desktop_layer_on_top_of_static_bg(self) -> None:
        """Keep _NET_WM_WINDOW_TYPE_DESKTOP window above xfdesktop/nemo-desktop when Show Desktop is clicked.

        Because our window has _NET_WM_WINDOW_TYPE_DESKTOP + _NET_WM_STATE_BELOW,
        XRaiseWindow only raises it within the desktop background layer (above the static
        Kali/Mint wallpaper) and NEVER above panels, docks, or normal application windows.
        """
        if self.platform_info.session_type != "x11" or self._x11 is None or not self._attached_xids:
            return
        try:
            dpy = self._x11.XOpenDisplay(None)
            if not dpy:
                return
            try:
                dpy_p = ctypes.c_void_p(dpy)
                for wid in list(self._attached_xids):
                    self._x11.XRaiseWindow(dpy_p, ctypes.c_ulong(wid))
                # Always keep transparent XFCE ~/Desktop icons overlay strictly above wallpaper layer
                if self._icons_xid is not None:
                    self._x11.XRaiseWindow(dpy_p, ctypes.c_ulong(self._icons_xid))
                self._x11.XFlush(dpy_p)
            finally:
                self._x11.XCloseDisplay(ctypes.c_void_p(dpy))
        except Exception:
            pass

    def _ensure_xfce_icons_overlay(self, fallback_geometry: "QRect") -> None:
        """Show a clickable transparent ~/Desktop icon layer in EWMH below-normal layer (always above DESKTOP videos)."""
        if self.platform_info.session_type != "x11" or "xfce" not in self.platform_info.desktop_env.lower():
            return
        if self._icons_overlay is None:
            from PySide6.QtCore import Qt
            from PySide6.QtGui import QGuiApplication
            from aurawall.ui.linux_icons_overlay import LinuxDesktopIconsOverlay

            primary = QGuiApplication.primaryScreen()
            geo = primary.geometry() if primary is not None else fallback_geometry
            overlay = LinuxDesktopIconsOverlay()
            # Use NORMAL + WindowStaysOnBottomHint (_NET_WM_STATE_BELOW), NOT DESKTOP type:
            # EWMH stacks NORMAL+BELOW strictly above DESKTOP wallpapers (including videos)
            # and strictly below all normal app windows and panels. ClickFocus allows
            # Ctrl+A, Delete, Shift+Del, and Enter on icons without stealing focus on startup.
            overlay.setWindowFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnBottomHint
            )
            overlay.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
            overlay.setGeometry(geo)
            xid = int(overlay.winId())
            self._apply_x11_desktop_hints(xid, window_type="_NET_WM_WINDOW_TYPE_NORMAL")
            overlay.show()
            self._icons_overlay = overlay
            self._icons_xid = xid
        elif self._icons_xid is not None:
            self._apply_x11_desktop_hints(self._icons_xid, window_type="_NET_WM_WINDOW_TYPE_NORMAL")
        if self._icons_overlay is not None:
            self._icons_overlay.raise_()

    def _post_attach_sync(self, win_id: int) -> None:
        self._apply_x11_desktop_hints(win_id, window_type="_NET_WM_WINDOW_TYPE_DESKTOP")
        if self._icons_xid is not None:
            self._apply_x11_desktop_hints(self._icons_xid, window_type="_NET_WM_WINDOW_TYPE_NORMAL")
        self.keep_desktop_layer_on_top_of_static_bg()
        if self._icons_overlay is not None:
            self._icons_overlay.raise_()

    def attach(
        self,
        window: "QWidget",
        screen_geometry: "QRect",
        screen_name: str | None = None,
        mouse_interaction: bool = False,
    ) -> None:
        from PySide6.QtCore import Qt, QTimer

        # Do NOT use Qt.WindowType.Tool on X11 (it sets _NET_WM_WINDOW_TYPE_UTILITY popup!).
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnBottomHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        if not mouse_interaction:
            flags |= Qt.WindowType.WindowTransparentForInput

        window.setWindowFlags(flags)
        window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        window.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not mouse_interaction)
        if self.platform_info.session_type == "x11" and hasattr(Qt.WidgetAttribute, "WA_X11NetWmWindowTypeDesktop"):
            window.setAttribute(Qt.WidgetAttribute.WA_X11NetWmWindowTypeDesktop, True)

        window.setGeometry(screen_geometry)

        if self.platform_info.session_type == "x11":
            win_id = int(window.winId())
            if win_id not in self._attached_xids:
                self._attached_xids.append(win_id)
            self._apply_x11_desktop_hints(win_id, window_type="_NET_WM_WINDOW_TYPE_DESKTOP")
            if not mouse_interaction:
                self._apply_xfixes_passthrough(win_id)
            window.show()
            self._ensure_xfce_icons_overlay(screen_geometry)
            QTimer.singleShot(120, lambda wid=win_id: self._post_attach_sync(wid))
            QTimer.singleShot(500, lambda wid=win_id: self._post_attach_sync(wid))
        else:
            window.show()
            window.lower()

    def detach(self, window: "QWidget") -> None:
        try:
            wid = int(window.winId())
            if wid in self._attached_xids:
                self._attached_xids.remove(wid)
        except Exception:
            pass
        window.close()
        if not self._attached_xids and self._icons_overlay is not None:
            try:
                self._icons_overlay.close()
            except Exception:
                pass
            self._icons_overlay = None
            self._icons_xid = None

    def _active_x11_wm_state(self) -> str:
        if self.platform_info.session_type != "x11" or not self._has_xprop:
            return ""
        try:
            root_out = subprocess.check_output(
                ["xprop", "-root", "_NET_ACTIVE_WINDOW"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=1.0,
            )
            match = re.search(r"0x[0-9a-fA-F]+", root_out)
            if not match or match.group(0) == "0x0":
                return ""
            return subprocess.check_output(
                ["xprop", "-id", match.group(0), "_NET_WM_STATE"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=1.0,
            )
        except (OSError, subprocess.SubprocessError):
            return ""

    def is_fullscreen_app_active(self) -> bool:
        return "_NET_WM_STATE_FULLSCREEN" in self._active_x11_wm_state()

    def is_maximized_app_active(self) -> bool:
        state = self._active_x11_wm_state()
        return (
            "_NET_WM_STATE_MAXIMIZED_HORZ" in state
            and "_NET_WM_STATE_MAXIMIZED_VERT" in state
        )

    def occluded_monitors(
        self,
        include_fullscreen: bool = True,
        include_maximized: bool = True,
    ) -> set[str]:
        """Return screen names whose active X11 window is fullscreen or maximized."""
        if (not include_fullscreen and not include_maximized) or self.platform_info.session_type != "x11" or not self._has_xprop:
            return set()
        try:
            root_out = subprocess.check_output(
                ["xprop", "-root", "_NET_ACTIVE_WINDOW"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=1.0,
            )
            match = re.search(r"0x[0-9a-fA-F]+", root_out)
            if not match or match.group(0) == "0x0":
                return set()
            wid = match.group(0)
            state = subprocess.check_output(
                ["xprop", "-id", wid, "_NET_WM_STATE"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=1.0,
            )
            if "_NET_WM_STATE_HIDDEN" in state:
                return set()
            is_fs = "_NET_WM_STATE_FULLSCREEN" in state
            is_max = "_NET_WM_STATE_MAXIMIZED_HORZ" in state and "_NET_WM_STATE_MAXIMIZED_VERT" in state
            if not ((include_fullscreen and is_fs) or (include_maximized and is_max)):
                return set()

            from PySide6.QtCore import QPoint
            from PySide6.QtGui import QGuiApplication

            screens = QGuiApplication.screens()
            if not screens:
                return {"__ALL__"}
            if shutil.which("xwininfo"):
                try:
                    info = subprocess.check_output(
                        ["xwininfo", "-id", wid],
                        text=True,
                        stderr=subprocess.DEVNULL,
                        timeout=1.0,
                    )
                    mx = re.search(r"Absolute upper-left X:\s*(-?\d+)", info)
                    my = re.search(r"Absolute upper-left Y:\s*(-?\d+)", info)
                    mw = re.search(r"Width:\s*(\d+)", info)
                    mh = re.search(r"Height:\s*(\d+)", info)
                    if mx and my and mw and mh:
                        cx = int(mx.group(1)) + int(mw.group(1)) // 2
                        cy = int(my.group(1)) + int(mh.group(1)) // 2
                        scr = QGuiApplication.screenAt(QPoint(cx, cy))
                        if scr is not None:
                            return {scr.name()}
                except (OSError, subprocess.SubprocessError):
                    pass
            return {screens[0].name()}
        except (OSError, subprocess.SubprocessError):
            return set()

    def is_remote_session(self) -> bool:
        return bool(os.environ.get("XRDP_SESSION") or os.environ.get("SSH_CONNECTION"))

    def capability_notes(self) -> str:
        session = self.platform_info.session_type
        de = self.platform_info.desktop_env
        if session == "x11":
            if not self._has_xprop and self._x11 is None:
                return f"Linux X11 ({de}). Install xprop (x11-utils) for desktop-layer integration."
            if "xfce" in de.lower():
                return (
                    f"Linux X11 ({de}) desktop-layer integration active "
                    "with transparent ~/Desktop icons overlay above live wallpapers."
                )
            return f"Linux X11 ({de}) desktop-layer integration active."
        if session == "wayland":
            if "gnome" in de.lower():
                return (
                    "Ubuntu GNOME Wayland detected: GNOME blocks desktop-layer windows. "
                    "Select 'Ubuntu on Xorg' at login for true behind-icons wallpaper mode."
                )
            return f"Linux Wayland ({de}) mode active (lowered frameless layer)."
        return f"Linux ({de}, {session}) fallback mode."
