from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication

from aurawall.backends.linux_desktop import LinuxDesktopEmbedder
from aurawall.backends.windows_workerw import WindowsWorkerWEmbedder
from aurawall.config import discover_builtin_wallpapers
from aurawall.models import AppConfig, WallpaperItem, WallpaperType
from aurawall.platform_utils import PlatformInfo
from aurawall.renderer.manager import WallpaperManager
from aurawall.renderer.wallpaper_window import WallpaperWindow
from aurawall.ui.main_window import MainWindow


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(["test", "-platform", "offscreen"])
    return app  # type: ignore[return-value]


def test_linux_embedder_kali_mint_ubuntu_notes_and_xprop(monkeypatch) -> None:
    _ensure_app()
    monkeypatch.setattr("aurawall.backends.linux_desktop.shutil.which", lambda tool: f"/usr/bin/{tool}")
    calls: list[list[str]] = []
    monkeypatch.setattr(
        "aurawall.backends.linux_desktop.subprocess.run",
        lambda cmd, **kwargs: calls.append(cmd),
    )

    kali = PlatformInfo("linux", "kali", "XFCE", "x11")
    embedder = LinuxDesktopEmbedder(kali)
    assert "Linux X11 (XFCE)" in embedder.capability_notes()

    embedder._apply_x11_desktop_hints(12345)
    assert any("xprop" in c[0] and "_NET_WM_WINDOW_TYPE_DESKTOP" in c for c in calls)
    assert any("wmctrl" in c[0] for c in calls)

    ubuntu_wayland = PlatformInfo("linux", "ubuntu", "GNOME", "wayland")
    wl_embedder = LinuxDesktopEmbedder(ubuntu_wayland)
    assert "Ubuntu on Xorg" in wl_embedder.capability_notes()


def test_linux_fullscreen_and_maximized_detection(monkeypatch) -> None:
    monkeypatch.setattr("aurawall.backends.linux_desktop.shutil.which", lambda tool: f"/usr/bin/{tool}")
    mint = PlatformInfo("linux", "linuxmint", "X-Cinnamon", "x11")
    embedder = LinuxDesktopEmbedder(mint)

    def fake_check_output(cmd, **kwargs):
        if "_NET_ACTIVE_WINDOW" in cmd:
            return "_NET_ACTIVE_WINDOW(WINDOW): window id # 0x2400007\n"
        return "_NET_WM_STATE(ATOM) = _NET_WM_STATE_FULLSCREEN, _NET_WM_STATE_MAXIMIZED_HORZ, _NET_WM_STATE_MAXIMIZED_VERT\n"

    monkeypatch.setattr("aurawall.backends.linux_desktop.subprocess.check_output", fake_check_output)
    assert embedder.is_fullscreen_app_active() is True
    assert embedder.is_maximized_app_active() is True


def test_windows_workerw_fallback_mode_and_notes() -> None:
    embedder = WindowsWorkerWEmbedder()
    mock_user32 = MagicMock()
    mock_user32.FindWindowW.return_value = 0
    embedder._user32 = mock_user32
    workerw, shell = embedder._find_workerw()
    assert (workerw, shell) == (None, None)
    assert "fallback" in embedder.capability_notes().lower()


def test_wallpaper_window_web_gif_and_controls(tmp_path: Path) -> None:
    _ensure_app()
    builtin = discover_builtin_wallpapers()
    matrix = next(w for w in builtin if w.id == "builtin:matrix_rain")

    win = WallpaperWindow(matrix, volume=0, speed=1.0)
    win.set_volume(50)
    win.set_speed(1.5)
    win.set_paused(True)
    win.set_paused(False)
    win.close()

    bad = WallpaperItem(id="x", title="Bad", path=str(tmp_path / "nope.xyz"), wallpaper_type=WallpaperType.UNKNOWN)
    bad_win = WallpaperWindow(bad)
    bad_win.close()


def test_fluent_main_window_shell_and_shortcuts(tmp_path: Path, monkeypatch) -> None:
    _ensure_app()
    monkeypatch.setattr("aurawall.ui.main_window.save_config", lambda cfg: tmp_path / "config.json")
    monkeypatch.setattr("aurawall.renderer.manager.save_config", lambda cfg: tmp_path / "config.json")

    info = PlatformInfo("linux", "kali", "XFCE", "x11")
    embedder = LinuxDesktopEmbedder(info)
    cfg = AppConfig()
    mgr = WallpaperManager(embedder, cfg)

    with patch.object(WallpaperManager, "list_screens", return_value=[]):
        win = MainWindow(mgr, cfg, info)
        assert len(win.library) >= 4
        assert win.stack.count() == 4

        # Switch pages via NavigationRail
        win._switch_page(1)
        assert win.stack.currentIndex() == 1
        win._switch_page(2)
        assert win.stack.currentIndex() == 2
        win._switch_page(3)
        assert win.stack.currentIndex() == 3
        win._switch_page(0)
        assert win.stack.currentIndex() == 0

        # Toggle pause updates NowPlayingBar
        win.toggle_pause()
        assert mgr.is_paused() is True
        assert win.now_playing._paused is True

        # Open & close CustomizeDrawer
        matrix = next(w for w in win.library if w.id == "builtin:matrix_rain")
        win._open_customize(matrix)
        assert win.customize_drawer.is_open() is True
        win.customize_drawer.close_drawer()
        assert win.customize_drawer.is_open() is False

        # Close [X] hides window instead of exiting background engine
        win.show()
        win.close()
        assert win._allow_close is False
        assert win.isVisible() is False

        mgr.shutdown()
        win.force_close()
