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
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79
SM_REMOTESESSION = 0x1000
SMTO_NORMAL = 0x0000
GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_CHILD = 0x40000000
WS_CLIPSIBLINGS = 0x04000000
WS_POPUP = 0x80000000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TRANSPARENT = 0x00000020
SW_SHOW = 5
SW_SHOWNA = 8
HWND_BOTTOM = 1
GW_HWNDNEXT = 2
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_NOOWNERZORDER = 0x0200
MONITOR_DEFAULTTONEAREST = 2
DWMWA_CLOAKED = 14
SPI_SETDESKWALLPAPER = 0x0014
SPIF_SENDCHANGE = 0x0002
CCHDEVICENAME = 32
_SHELL_CLASSES = {
    "Progman",
    "WorkerW",
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "NotifyIconOverflowWindow",
    "Windows.UI.Core.CoreWindow",
}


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
        self._configure_user32_signatures()
        try:
            self._dwmapi = ctypes.windll.dwmapi
        except OSError:
            self._dwmapi = None
        self._workerw: int | None = None
        self._progman: int | None = None
        self._shell_parent: int | None = None
        self._shell_hwnd: int | None = None
        self._attached_children: list[int] = []
        self._fallback_hwnds: list[int] = []
        self._child_mouse_interaction: dict[int, bool] = {}
        self._child_phys_rects: dict[int, tuple[int, int, int, int]] = {}
        self._screen_name_by_hmon: dict[int, str] = {}
        self._last_mode: str = "Fallback"

    def _configure_user32_signatures(self) -> None:
        try:
            func_ptr = getattr(ctypes, "_FuncPtr", None)
            if func_ptr is not None and isinstance(getattr(self._user32, "SetWindowLongW", None), func_ptr):
                self._user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
                self._user32.GetWindowLongW.restype = wintypes.LONG
                self._user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
                self._user32.SetWindowLongW.restype = wintypes.LONG
        except Exception:
            pass

    @staticmethod
    def _to_long(value: int) -> int:
        return ctypes.c_long(int(value)).value

    def _has_defview(self, hwnd: int) -> bool:
        return bool(hwnd and self._user32.FindWindowExW(hwnd, 0, "SHELLDLL_DefView", None))

    def _is_explorer_desktop_workerw(self, candidate: int, progman: int, top_handle: int) -> bool:
        if not candidate or candidate == top_handle or self._has_defview(candidate):
            return False
        if isinstance(self._user32, ctypes.WinDLL):
            p_cand = wintypes.DWORD(0)
            p_prog = wintypes.DWORD(0)
            self._user32.GetWindowThreadProcessId(candidate, ctypes.byref(p_cand))
            self._user32.GetWindowThreadProcessId(progman, ctypes.byref(p_prog))
            if p_prog.value and p_cand.value and p_cand.value != p_prog.value:
                return False
            rect = wintypes.RECT()
            if self._user32.GetWindowRect(candidate, ctypes.byref(rect)):
                if (rect.right - rect.left) < 200 or (rect.bottom - rect.top) < 200:
                    return False
        return True

    def _is_window_behind(self, target: int, anchor: int) -> bool:
        if not target or not anchor or not isinstance(self._user32, ctypes.WinDLL):
            return False
        cur = anchor
        seen: set[int] = {anchor}
        for _ in range(1024):
            cur = self._user32.GetWindow(cur, GW_HWNDNEXT)
            if not cur or cur in seen:
                return False
            seen.add(cur)
            if cur == target:
                return True
        return False

    def _apply_input_passthrough(self, hwnd: int, mouse_interaction: bool) -> None:
        """Disable hit-testing & focus capture on wallpaper HWND + Chromium child HWNDs."""
        if not hwnd:
            return
        try:
            def apply_one(target_hwnd: int) -> None:
                ex = int(self._user32.GetWindowLongW(target_hwnd, GWL_EXSTYLE) or 0)
                desired_ex = ex | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
                if not mouse_interaction:
                    desired_ex |= WS_EX_TRANSPARENT
                else:
                    desired_ex &= ~WS_EX_TRANSPARENT
                if desired_ex != ex:
                    self._user32.SetWindowLongW(target_hwnd, GWL_EXSTYLE, self._to_long(desired_ex))
                if isinstance(self._user32, ctypes.WinDLL):
                    self._user32.EnableWindow(target_hwnd, bool(mouse_interaction))

            apply_one(hwnd)
            if isinstance(self._user32, ctypes.WinDLL):
                enum_child_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

                def on_child(ch: int, _lp: int) -> bool:
                    apply_one(ch)
                    return True

                self._user32.EnumChildWindows(hwnd, enum_child_type(on_child), 0)
        except Exception:
            pass

    def _probe_workerw(self, progman: int) -> tuple[int | None, int | None, int | None, str]:
        """Locate the WorkerW or Progman surface strictly behind SHELLDLL_DefView icons."""
        holder: dict[str, int | None] = {"workerw": None, "shell": None, "shell_parent": None}
        enum_proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def enum_windows_proc(top_handle: int, _lparam: int) -> bool:
            shell_view = self._user32.FindWindowExW(top_handle, 0, "SHELLDLL_DefView", None)
            if not shell_view:
                return True
            holder["shell"] = shell_view
            holder["shell_parent"] = top_handle
            if top_handle != progman:
                # Pass 1: find Explorer desktop WorkerW strictly after top_handle
                cursor = top_handle
                seen: set[int] = {top_handle}
                for _ in range(32):
                    nxt = self._user32.FindWindowExW(0, cursor, "WorkerW", None)
                    if not nxt or nxt in seen:
                        break
                    seen.add(nxt)
                    if self._is_explorer_desktop_workerw(nxt, progman, top_handle):
                        holder["workerw"] = nxt
                        return False
                    cursor = nxt
                # Pass 2: recover an Explorer desktop WorkerW even if previously raised above top_handle
                cursor = 0
                seen2: set[int] = {top_handle}
                for _ in range(48):
                    nxt = self._user32.FindWindowExW(0, cursor, "WorkerW", None)
                    if not nxt or nxt in seen2:
                        break
                    seen2.add(nxt)
                    if self._is_explorer_desktop_workerw(nxt, progman, top_handle):
                        holder["workerw"] = nxt
                        return False
                    cursor = nxt
            return False

        self._user32.EnumWindows(enum_proc_type(enum_windows_proc), 0)

        if holder["workerw"] and holder["shell_parent"]:
            return holder["workerw"], holder["shell"], holder["shell_parent"], "WorkerW"

        # Verify whether SHELLDLL_DefView lives directly inside Progman (Win11 24H2 or classic split)
        shell_in_progman = self._user32.FindWindowExW(progman, 0, "SHELLDLL_DefView", None)
        if shell_in_progman:
            cursor = shell_in_progman
            seen_child: set[int] = {shell_in_progman}
            for _ in range(16):
                child_workerw = self._user32.FindWindowExW(progman, cursor, "WorkerW", None)
                if not child_workerw or child_workerw in seen_child:
                    break
                seen_child.add(child_workerw)
                if not self._has_defview(child_workerw):
                    return child_workerw, shell_in_progman, progman, "Progman-ChildWorkerW"
                cursor = child_workerw
            return progman, shell_in_progman, progman, "Progman-BehindShell"

        return None, None, None, "Fallback"

    def _find_workerw(self) -> tuple[int | None, int | None]:
        progman = self._user32.FindWindowW("Progman", None)
        self._progman = progman or None
        self._shell_parent = None
        self._shell_hwnd = None
        if not progman:
            self._last_mode = "Fallback"
            return None, None

        result = ctypes.c_ulong(0)
        # First try modern Win10/11 split message (0xD, 0x1) alone; only try (0x0, 0x0) if needed
        self._user32.SendMessageTimeoutW(
            progman, 0x052C, 0xD, 0x1, SMTO_NORMAL, 1000, ctypes.byref(result)
        )
        parent, shell, shell_parent, mode = self._probe_workerw(progman)

        if mode not in ("WorkerW", "Progman-ChildWorkerW"):
            self._user32.SendMessageTimeoutW(
                progman, 0x052C, 0x0, 0x0, SMTO_NORMAL, 1000, ctypes.byref(result)
            )
            parent2, shell2, shell_parent2, mode2 = self._probe_workerw(progman)
            if parent2 and (mode == "Fallback" or mode2 in ("WorkerW", "Progman-ChildWorkerW")):
                parent, shell, shell_parent, mode = parent2, shell2, shell_parent2, mode2

        if parent:
            if mode in ("WorkerW", "Progman-ChildWorkerW"):
                if not self._user32.IsWindowVisible(parent):
                    self._user32.ShowWindow(parent, SW_SHOWNA)
                anchor = shell if mode == "Progman-ChildWorkerW" else shell_parent
                if anchor:
                    self._user32.SetWindowPos(
                        parent,
                        anchor,
                        0,
                        0,
                        0,
                        0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER,
                    )
            self._shell_parent = shell_parent
            self._shell_hwnd = shell
            self._last_mode = mode
            return parent, shell

        self._last_mode = "Fallback"
        return None, None

    def _ensure_child_behind_icons(self, child_hwnd: int) -> None:
        """Keep WorkerW / child wallpaper strictly behind SHELLDLL_DefView icons."""
        if not child_hwnd or not self._workerw:
            return
        try:
            style = self._user32.GetWindowLongW(child_hwnd, GWL_STYLE)
            if style is not None:
                fixed_style = (int(style) & ~WS_POPUP) | WS_CHILD | WS_CLIPSIBLINGS
                if int(style) != fixed_style:
                    self._user32.SetWindowLongW(child_hwnd, GWL_STYLE, self._to_long(fixed_style))

            if self._workerw == self._progman and self._shell_hwnd:
                self._user32.SetWindowPos(
                    child_hwnd,
                    self._shell_hwnd,
                    0,
                    0,
                    0,
                    0,
                    SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER,
                )
            else:
                self._user32.SetWindowPos(
                    child_hwnd,
                    HWND_BOTTOM,
                    0,
                    0,
                    0,
                    0,
                    SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER,
                )
                anchor = self._shell_hwnd if self._last_mode == "Progman-ChildWorkerW" else self._shell_parent
                if anchor and self._workerw and not self._is_window_behind(self._workerw, anchor):
                    self._user32.SetWindowPos(
                        self._workerw,
                        anchor,
                        0,
                        0,
                        0,
                        0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
                    )
        except Exception:
            pass

    def maintain_desktop_layer(self) -> None:
        """Re-assert desktop Z-order and recover automatically if Explorer restarts."""
        if self._attached_children and self._workerw and not self._user32.IsWindow(self._workerw):
            new_parent, new_shell = self._find_workerw()
            if new_parent:
                self._workerw = new_parent
                for child_hwnd in list(self._attached_children):
                    if not self._user32.IsWindow(child_hwnd):
                        continue
                    self._user32.SetParent(child_hwnd, new_parent)
                    phys = self._child_phys_rects.get(child_hwnd)
                    if phys:
                        px, py, pw, ph = phys
                        pr = wintypes.RECT()
                        if self._user32.GetWindowRect(new_parent, ctypes.byref(pr)):
                            rx, ry = px - pr.left, py - pr.top
                        else:
                            rx, ry = px, py
                        z_after = new_shell if (new_parent == self._progman and new_shell) else HWND_BOTTOM
                        self._user32.SetWindowPos(
                            child_hwnd,
                            z_after,
                            rx,
                            ry,
                            pw,
                            ph,
                            SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_NOOWNERZORDER,
                        )
        for child_hwnd in list(self._attached_children):
            self._ensure_child_behind_icons(child_hwnd)
            self._apply_input_passthrough(child_hwnd, self._child_mouse_interaction.get(child_hwnd, False))
        for fb_hwnd in list(self._fallback_hwnds):
            if isinstance(self._user32, ctypes.WinDLL) and not self._user32.IsWindow(fb_hwnd):
                continue
            self._user32.SetWindowPos(
                fb_hwnd,
                HWND_BOTTOM,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER,
            )
            self._apply_input_passthrough(fb_hwnd, self._child_mouse_interaction.get(fb_hwnd, False))

    def _get_physical_monitor_rect(
        self,
        screen_name: str | None,
        screen_geometry: "QRect",
        dpr: float,
    ) -> tuple[int, int, int, int]:
        if screen_name == "__SPAN__":
            vx = self._user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
            vy = self._user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
            vw = self._user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
            vh = self._user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
            if vw > 0 and vh > 0:
                return (vx, vy, vw, vh)

        hmon = self._user32.MonitorFromPoint(
            wintypes.POINT(screen_geometry.x() + 10, screen_geometry.y() + 10),
            MONITOR_DEFAULTTONEAREST,
        )
        if hmon:
            if screen_name and screen_name != "__SPAN__":
                self._screen_name_by_hmon[int(hmon)] = screen_name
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
        mouse_interaction: bool = False,
    ) -> None:
        from PySide6.QtCore import Qt, QTimer

        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        if not mouse_interaction:
            flags |= Qt.WindowType.WindowTransparentForInput

        window.setWindowFlags(flags)
        window.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        window.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not mouse_interaction)
        window.setGeometry(screen_geometry)

        # Create native HWND BEFORE show() so it never flashes as a floating popup
        hwnd = int(window.winId())
        dpr = float(window.devicePixelRatioF() or 1.0)
        phys_x, phys_y, phys_w, phys_h = self._get_physical_monitor_rect(
            screen_name, screen_geometry, dpr
        )

        parent_hwnd, shell_hwnd = self._find_workerw()
        self._workerw = parent_hwnd
        self._child_mouse_interaction[hwnd] = bool(mouse_interaction)
        self._apply_input_passthrough(hwnd, mouse_interaction)

        if parent_hwnd:
            # Convert WS_POPUP -> WS_CHILD | WS_CLIPSIBLINGS before SetParent so icons never get clipped over
            style = int(self._user32.GetWindowLongW(hwnd, GWL_STYLE) or 0)
            self._user32.SetWindowLongW(
                hwnd, GWL_STYLE, self._to_long((style & ~WS_POPUP) | WS_CHILD | WS_CLIPSIBLINGS)
            )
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

            window.show()
            z_after = shell_hwnd if (parent_hwnd == self._progman and shell_hwnd) else HWND_BOTTOM
            self._user32.SetWindowPos(
                hwnd,
                z_after,
                rel_x,
                rel_y,
                phys_w,
                phys_h,
                SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_NOOWNERZORDER,
            )
            self._apply_input_passthrough(hwnd, mouse_interaction)
            if hwnd not in self._attached_children:
                self._attached_children.append(hwnd)
            self._child_phys_rects[hwnd] = (phys_x, phys_y, phys_w, phys_h)
            self._ensure_child_behind_icons(hwnd)
            QTimer.singleShot(
                150,
                lambda h=hwnd: (
                    self._ensure_child_behind_icons(h),
                    self._apply_input_passthrough(h, self._child_mouse_interaction.get(h, False)),
                ),
            )
            QTimer.singleShot(
                600,
                lambda h=hwnd: self._apply_input_passthrough(h, self._child_mouse_interaction.get(h, False)),
            )
            logger.info("Attached wallpaper HWND=%s to %s (%s)", hwnd, parent_hwnd, self._last_mode)
        else:
            window.show()
            self._user32.SetWindowPos(
                hwnd,
                HWND_BOTTOM,
                phys_x,
                phys_y,
                phys_w,
                phys_h,
                SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_NOOWNERZORDER,
            )
            self._apply_input_passthrough(hwnd, mouse_interaction)
            if hwnd not in self._fallback_hwnds:
                self._fallback_hwnds.append(hwnd)
            QTimer.singleShot(
                200,
                lambda h=hwnd: self._apply_input_passthrough(h, self._child_mouse_interaction.get(h, False)),
            )
            logger.warning("WorkerW not found; placed HWND=%s at HWND_BOTTOM.", hwnd)

    def detach(self, window: "QWidget") -> None:
        try:
            window.hide()
            hwnd = int(window.winId())
            if hwnd in self._attached_children:
                self._attached_children.remove(hwnd)
            if hwnd in self._fallback_hwnds:
                self._fallback_hwnds.remove(hwnd)
            self._child_mouse_interaction.pop(hwnd, None)
            self._child_phys_rects.pop(hwnd, None)
            if isinstance(self._user32, ctypes.WinDLL):
                self._user32.EnableWindow(hwnd, True)
            style = int(self._user32.GetWindowLongW(hwnd, GWL_STYLE) or 0)
            self._user32.SetWindowLongW(
                hwnd, GWL_STYLE, self._to_long((style & ~WS_CHILD & ~WS_CLIPSIBLINGS) | WS_POPUP)
            )
            self._user32.SetParent(hwnd, 0)
        except Exception:
            pass
        window.close()
        if self._workerw:
            self._user32.InvalidateRect(self._workerw, None, True)
            self._user32.SystemParametersInfoW(SPI_SETDESKWALLPAPER, 0, None, SPIF_SENDCHANGE)

    def _valid_foreground_hwnd(self) -> int | None:
        fg = self._user32.GetForegroundWindow()
        if not fg or not self._user32.IsWindowVisible(fg) or self._user32.IsIconic(fg):
            return None

        if self._dwmapi is not None:
            cloaked = ctypes.c_int(0)
            if self._dwmapi.DwmGetWindowAttribute(
                fg, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
            ) == 0 and cloaked.value != 0:
                return None

        class_buf = ctypes.create_unicode_buffer(256)
        self._user32.GetClassNameW(fg, class_buf, 256)
        if class_buf.value in _SHELL_CLASSES:
            return None
        return fg

    def is_fullscreen_app_active(self) -> bool:
        try:
            fg = self._valid_foreground_hwnd()
            if not fg:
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

    def is_maximized_app_active(self) -> bool:
        try:
            fg = self._valid_foreground_hwnd()
            if not fg:
                return False
            return bool(self._user32.IsZoomed(fg))
        except Exception:
            return False

    def occluded_monitors(
        self,
        include_fullscreen: bool = True,
        include_maximized: bool = True,
    ) -> set[str]:
        """Return Qt screen names covered whole-screen by any visible fullscreen/maximized window."""
        if not include_fullscreen and not include_maximized:
            return set()
        occluded: set[str] = set()
        try:
            from PySide6.QtGui import QGuiApplication

            hmon_to_name = dict(self._screen_name_by_hmon)
            for s in QGuiApplication.screens():
                g = s.geometry()
                hm = self._user32.MonitorFromPoint(
                    wintypes.POINT(g.x() + 10, g.y() + 10),
                    MONITOR_DEFAULTTONEAREST,
                )
                if hm:
                    hmon_to_name[int(hm)] = s.name()

            enum_proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

            def on_window(hwnd: int, _lparam: int) -> bool:
                if not self._user32.IsWindowVisible(hwnd) or self._user32.IsIconic(hwnd):
                    return True
                ex = int(self._user32.GetWindowLongW(hwnd, GWL_EXSTYLE) or 0)
                if ex & WS_EX_TOOLWINDOW:
                    return True
                if self._dwmapi is not None:
                    cloaked = ctypes.c_int(0)
                    if (
                        self._dwmapi.DwmGetWindowAttribute(
                            hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
                        )
                        == 0
                        and cloaked.value != 0
                    ):
                        return True
                cbuf = ctypes.create_unicode_buffer(256)
                self._user32.GetClassNameW(hwnd, cbuf, 256)
                if cbuf.value in _SHELL_CLASSES:
                    return True

                rect = wintypes.RECT()
                if not self._user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                    return True
                if (rect.right - rect.left) < 200 or (rect.bottom - rect.top) < 200:
                    return True

                hmon = self._user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
                if not hmon:
                    return True
                mon_info = MONITORINFOEXW()
                mon_info.cbSize = ctypes.sizeof(MONITORINFOEXW)
                if not self._user32.GetMonitorInfoW(hmon, ctypes.byref(mon_info)):
                    return True

                mr = mon_info.rcMonitor
                wr = mon_info.rcWork
                is_fs = (
                    rect.left <= mr.left
                    and rect.top <= mr.top
                    and rect.right >= mr.right
                    and rect.bottom >= mr.bottom
                )
                is_max = bool(self._user32.IsZoomed(hwnd)) or (
                    (rect.right - rect.left) >= (wr.right - wr.left - 8)
                    and (rect.bottom - rect.top) >= (wr.bottom - wr.top - 8)
                )
                if (include_fullscreen and is_fs) or (include_maximized and is_max):
                    occluded.add(hmon_to_name.get(int(hmon), mon_info.szDevice))
                return True

            self._user32.EnumWindows(enum_proc_type(on_window), 0)
        except Exception:
            pass
        return occluded

    def is_remote_session(self) -> bool:
        try:
            return bool(self._user32.GetSystemMetrics(SM_REMOTESESSION))
        except Exception:
            return False

    def capability_notes(self) -> str:
        if self._last_mode == "Fallback":
            return "Windows HWND_BOTTOM fallback mode."
        return f"Windows {self._last_mode} embedding active (renders behind desktop icons)."
