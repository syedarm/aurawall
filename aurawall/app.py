"""Application entry point and Lively-style CLI support for AuraWall."""

from __future__ import annotations

import argparse
import logging
import os
import sys

if sys.platform.startswith("linux"):
    # Avoid QtWebEngine Chromium zygote/userns sandbox failures on Ubuntu 24.04+ and Kali
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from aurawall.backends import create_embedder
from aurawall.config import load_all_wallpapers, load_config, save_config
from aurawall.platform_utils import detect_platform
from aurawall.renderer.manager import WallpaperManager
from aurawall.ui.main_window import MainWindow
from aurawall.ui.theme import make_font
from aurawall.ui.tray import AuraTrayIcon


def parse_cli_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="aurawall", description="AuraWall Live Wallpaper Engine")
    parser.add_argument("--minimized", action="store_true", help="Start minimized to system tray")
    parser.add_argument("--apply", metavar="ID", help="Apply wallpaper by ID on startup")
    parser.add_argument("--monitor", default="ALL", help="Monitor name or ALL (default: ALL)")
    parser.add_argument(
        "--setprop",
        action="append",
        default=[],
        metavar="KEY=VAL",
        help="Update a LivelyProperties value for active wallpaper(s)",
    )
    parser.add_argument("--pause", action="store_true", help="Start in paused state")
    parser.add_argument("--stop", action="store_true", help="Clear saved active wallpapers and exit")
    return parser.parse_args(argv)


def _coerce_prop_value(raw: str):
    low = raw.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        return float(raw)
    except ValueError:
        return raw


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(name)s: %(message)s")
    args = parse_cli_args(sys.argv[1:] if argv is None else argv)

    config = load_config()
    if args.stop:
        config.active_wallpapers.clear()
        save_config(config)
        return 0

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("AuraWall")
    app.setFont(make_font(9.5))
    pal = app.palette()
    pal.setColor(QPalette.ColorRole.Window, QColor("#121216"))
    pal.setColor(QPalette.ColorRole.WindowText, QColor("#F4F4F8"))
    pal.setColor(QPalette.ColorRole.Base, QColor("#141419"))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#1E1E24"))
    pal.setColor(QPalette.ColorRole.Text, QColor("#F4F4F8"))
    pal.setColor(QPalette.ColorRole.Button, QColor("#1E1E24"))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor("#F4F4F8"))
    pal.setColor(QPalette.ColorRole.Highlight, QColor("#38BDF8"))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#09090B"))
    app.setPalette(pal)
    tray_available = QSystemTrayIcon.isSystemTrayAvailable()
    app.setQuitOnLastWindowClosed(not tray_available)

    platform_info = detect_platform()
    embedder = create_embedder(platform_info)
    manager = WallpaperManager(embedder=embedder, config=config)

    window = MainWindow(manager=manager, config=config, platform_info=platform_info)
    tray = AuraTrayIcon(parent=window)

    def show_window() -> None:
        window.showNormal()
        window.raise_()
        window.activateWindow()

    def quit_app() -> None:
        manager.shutdown()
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
    if args.apply:
        match = next((w for w in library if w.id == args.apply or w.title.lower() == args.apply.lower()), None)
        if match is not None:
            manager.apply_wallpaper(match, monitor_name=args.monitor)
    else:
        manager.restore_saved_wallpapers(library)

    for kv in args.setprop:
        if "=" in kv:
            k, v = kv.split("=", 1)
            for item in manager.active_wallpaper_items():
                manager.update_property(item, k.strip(), _coerce_prop_value(v.strip()))

    if args.pause:
        manager.set_manual_pause(True)

    window.library_page.update_active_markers(config.active_wallpapers)
    window._sync_now_playing_identity()

    start_min = args.minimized or config.start_minimized
    if not start_min or not tray_available:
        window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
