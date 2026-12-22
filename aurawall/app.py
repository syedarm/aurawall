"""Application entry point, single-instance background engine IPC, and CLI support."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time

if sys.platform.startswith("linux"):
    # Avoid QtWebEngine Chromium zygote/userns sandbox failures on Ubuntu 24.04+ and Kali
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from aurawall.backends import create_embedder
from aurawall.config import load_all_wallpapers, load_config, save_config
from aurawall.database import LibraryDatabase
from aurawall.diagnostics import apply_render_mode_env
from aurawall.ipc import SingleInstanceServer, send_ipc_command
from aurawall.platform_utils import detect_platform
from aurawall.renderer.manager import WallpaperManager
from aurawall.renderer.screensaver import ScreensaverController
from aurawall.scheduler import WallpaperScheduler
from aurawall.ui.main_window import MainWindow
from aurawall.ui.theme import make_font
from aurawall.ui.tray import AuraTrayIcon


def parse_cli_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="aurawall", description="AuraWall Live Wallpaper Engine")
    parser.add_argument("--minimized", action="store_true", help="Start minimized in background")
    parser.add_argument("--foreground", action="store_true", help="Stay attached to current terminal")
    parser.add_argument("--apply", metavar="ID", help="Apply wallpaper by ID or title")
    parser.add_argument("--monitor", default="ALL", help="Monitor name or ALL (default: ALL)")
    parser.add_argument(
        "--setprop",
        action="append",
        default=[],
        metavar="KEY=VAL",
        help="Update a LivelyProperties value for active wallpaper(s)",
    )
    parser.add_argument("--pause", action="store_true", help="Pause active wallpaper playback")
    parser.add_argument("--resume", action="store_true", help="Resume active wallpaper playback")
    parser.add_argument("--on", action="store_true", help="Turn live wallpaper ON")
    parser.add_argument("--off", action="store_true", help="Turn live wallpaper OFF (keeps selections)")
    parser.add_argument("--screensaver", action="store_true", help="Launch fullscreen screensaver")
    parser.add_argument("--stop", action="store_true", help="Stop active wallpapers")
    parser.add_argument("--quit", action="store_true", help="Quit background wallpaper engine")
    parser.add_argument(
        "--restart",
        action="store_true",
        help="Quit any already-running background instance and start fresh",
    )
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


def _apply_dark_palette(app: QApplication) -> None:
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


def _forward_to_running_instance(args: argparse.Namespace) -> bool:
    if args.restart:
        if send_ipc_command({"action": "quit"}):
            deadline = time.monotonic() + 4.0
            while time.monotonic() < deadline:
                time.sleep(0.15)
                if not send_ipc_command({"action": "ping"}, timeout_ms=200):
                    break
        return False
    if args.quit:
        return send_ipc_command({"action": "quit"})
    if args.stop:
        return send_ipc_command({"action": "stop"})
    if args.screensaver:
        return send_ipc_command({"action": "screensaver"})
    if args.pause:
        return send_ipc_command({"action": "pause"})
    if args.resume:
        return send_ipc_command({"action": "resume"})
    if args.on:
        return send_ipc_command({"action": "power", "enabled": True})
    if args.off:
        return send_ipc_command({"action": "power", "enabled": False})
    if args.apply:
        ok = send_ipc_command({"action": "apply", "id": args.apply, "monitor": args.monitor})
        if ok and args.setprop:
            send_ipc_command({"action": "setprop", "props": args.setprop})
        return ok
    if args.setprop:
        return send_ipc_command({"action": "setprop", "props": args.setprop})
    if not args.minimized:
        return send_ipc_command({"action": "show"})
    return send_ipc_command({"action": "ping"})


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(name)s: %(message)s")
    args = parse_cli_args(sys.argv[1:] if argv is None else argv)

    config = load_config()
    apply_render_mode_env(config.render_mode)

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("NOVA Wallpaper")
    app.setFont(make_font(9.5))
    _apply_dark_palette(app)

    # If NOVA/AuraWall is already running in background, forward command instead of duplicating
    if _forward_to_running_instance(args):
        return 0

    if args.stop or args.quit:
        config.active_wallpapers.clear()
        save_config(config)
        return 0

    # Keep running continuously in background when Control Panel window is closed
    app.setQuitOnLastWindowClosed(False)
    tray_available = QSystemTrayIcon.isSystemTrayAvailable()

    platform_info = detect_platform()
    embedder = create_embedder(platform_info)
    db = LibraryDatabase()
    manager = WallpaperManager(embedder=embedder, config=config)
    scheduler = WallpaperScheduler(config=config, db=db)
    screensaver = ScreensaverController(manager=manager)

    window = MainWindow(
        manager=manager,
        config=config,
        platform_info=platform_info,
        db=db,
        scheduler=scheduler,
    )
    tray = AuraTrayIcon(parent=window)
    ipc = SingleInstanceServer(parent=window)
    ipc.start()

    def show_window() -> None:
        window._refresh_all_views()
        window.showNormal()
        window.raise_()
        window.activateWindow()

    def start_screensaver() -> None:
        library = load_all_wallpapers(config)
        target = None
        if config.screensaver_wallpaper_id:
            target = next((w for w in library if w.id == config.screensaver_wallpaper_id), None)
        if target is None:
            active = manager.active_wallpaper_items()
            target = active[0] if active else (library[0] if library else None)
        if target is not None:
            screensaver.start(target)

    def quit_app() -> None:
        scheduler.stop()
        screensaver.stop()
        ipc.stop()
        manager.shutdown()
        if tray_available:
            tray.hide()
        window.force_close()
        app.quit()

    def on_ipc_command(cmd: dict) -> None:
        action = cmd.get("action")
        if action == "show":
            show_window()
        elif action == "quit":
            quit_app()
        elif action == "stop":
            manager.stop_all()
        elif action == "pause":
            manager.set_manual_pause(True)
        elif action == "resume":
            manager.set_manual_pause(False)
        elif action == "power":
            manager.set_wallpaper_enabled(bool(cmd.get("enabled", True)), library=window.library)
        elif action == "screensaver":
            start_screensaver()
        elif action == "apply":
            wid = str(cmd.get("id", ""))
            mon = str(cmd.get("monitor", "ALL"))
            library = load_all_wallpapers(config)
            match = next((w for w in library if w.id == wid or w.title.lower() == wid.lower()), None)
            if match is not None:
                manager.apply_wallpaper(match, monitor_name=mon)
        elif action == "setprop":
            for kv in cmd.get("props", []):
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    for item in manager.active_wallpaper_items():
                        manager.update_property(item, k.strip(), _coerce_prop_value(v.strip()))

    def on_tray_activated(reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            show_window()

    def sync_tray_pause(paused: bool) -> None:
        tray.action_pause.setText("Resume" if paused else "Pause")

    def sync_tray_power(enabled: bool) -> None:
        tray.action_power.setText("Turn Wallpaper OFF" if enabled else "Turn Wallpaper ON")

    ipc.command_received.connect(on_ipc_command)
    manager.pause_changed.connect(sync_tray_pause)
    manager.engine_power_changed.connect(sync_tray_power)
    window.settings_page.screensaver_preview_requested.connect(start_screensaver)
    window.quit_requested.connect(quit_app)

    if tray_available:
        tray.action_open.triggered.connect(show_window)
        tray.action_power.triggered.connect(window.toggle_wallpaper_power)
        tray.action_pause.triggered.connect(window.toggle_pause)
        tray.action_next.triggered.connect(window.next_wallpaper)
        tray.action_screensaver.triggered.connect(start_screensaver)
        tray.action_stop.triggered.connect(lambda: window.set_wallpaper_power(False))
        tray.action_quit.triggered.connect(quit_app)
        tray.activated.connect(on_tray_activated)
        sync_tray_power(config.wallpaper_enabled)
        tray.show()

    library = load_all_wallpapers(config)
    if args.apply:
        match = next((w for w in library if w.id == args.apply or w.title.lower() == args.apply.lower()), None)
        if match is not None:
            manager.apply_wallpaper(match, monitor_name=args.monitor)
    elif args.off:
        manager.set_wallpaper_enabled(False, library=library)
    elif args.on or config.wallpaper_enabled:
        manager.set_wallpaper_enabled(True, library=library)

    for kv in args.setprop:
        if "=" in kv:
            k, v = kv.split("=", 1)
            for item in manager.active_wallpaper_items():
                manager.update_property(item, k.strip(), _coerce_prop_value(v.strip()))

    if args.pause:
        manager.set_manual_pause(True)
    if args.screensaver:
        start_screensaver()

    window.library_page.update_active_markers(config.active_wallpapers)
    window.now_playing.set_power_ui(manager.is_wallpaper_enabled())
    if not manager.is_wallpaper_enabled():
        window.now_playing.set_state(False, "OFF")
    window._sync_now_playing_identity()

    start_min = args.minimized or config.start_minimized
    if not start_min:
        window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
