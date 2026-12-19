"""Application entry point for AuraWall."""

from __future__ import annotations

import logging
import os
import sys

if sys.platform.startswith("linux"):
    # Avoid QtWebEngine Chromium zygote/userns sandbox failures on Ubuntu 24.04+ and Kali
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")

from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from aurawall.backends import create_embedder
from aurawall.config import load_all_wallpapers, load_config
from aurawall.platform_utils import detect_platform
from aurawall.renderer.manager import WallpaperManager
from aurawall.ui.main_window import MainWindow
from aurawall.ui.tray import AuraTrayIcon


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(name)s: %(message)s")

    app = QApplication(sys.argv)
    app.setApplicationName("AuraWall")
    tray_available = QSystemTrayIcon.isSystemTrayAvailable()
    app.setQuitOnLastWindowClosed(not tray_available)

    platform_info = detect_platform()
    config = load_config()
    embedder = create_embedder(platform_info)
    manager = WallpaperManager(embedder=embedder, config=config)

    window = MainWindow(manager=manager, config=config, platform_info=platform_info)
    tray = AuraTrayIcon(parent=window)

    def show_window() -> None:
        window.showNormal()
        window.raise_()
        window.activateWindow()

    def quit_app() -> None:
        manager.stop_all()
        if tray_available:
            tray.hide()
        window.force_close()
        app.quit()

    def on_tray_activated(reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            show_window()

    def sync_tray_pause(paused: bool) -> None:
        tray.action_pause.setText("Resume" if paused else "Pause")

    manager.pause_changed.connect(sync_tray_pause)
    window.quit_requested.connect(quit_app)

    if tray_available:
        tray.action_open.triggered.connect(show_window)
        tray.action_pause.triggered.connect(window.toggle_pause)
        tray.action_stop.triggered.connect(manager.stop_all)
        tray.action_quit.triggered.connect(quit_app)
        tray.activated.connect(on_tray_activated)
        tray.show()

    library = load_all_wallpapers(config)
    manager.restore_saved_wallpapers(library)

    if not config.start_minimized or not tray_available:
        window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
