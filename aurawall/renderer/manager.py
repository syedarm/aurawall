"""Multi-monitor wallpaper manager."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QScreen

from aurawall.backends.base import DesktopEmbedder
from aurawall.config import save_config
from aurawall.models import AppConfig, WallpaperItem
from aurawall.renderer.wallpaper_window import WallpaperWindow


class WallpaperManager(QObject):
    """Coordinates wallpaper windows across monitors and handles fullscreen auto-pause."""

    status_changed = Signal(str)
    pause_changed = Signal(bool)

    def __init__(self, embedder: DesktopEmbedder, config: AppConfig) -> None:
        super().__init__()
        self.embedder = embedder
        self.config = config
        self._windows: dict[str, WallpaperWindow] = {}
        self._manual_pause = False
        self._auto_paused = False

        self._fullscreen_timer = QTimer(self)
        self._fullscreen_timer.setInterval(1000)
        self._fullscreen_timer.timeout.connect(self._check_fullscreen)
        self._fullscreen_timer.start()

    @staticmethod
    def list_screens() -> list[QScreen]:
        return list(QGuiApplication.screens())

    def apply_wallpaper(
        self,
        item: WallpaperItem,
        monitor_name: str = "ALL",
        strict_monitor: bool = False,
    ) -> None:
        screens = self.list_screens()
        if not screens:
            self.status_changed.emit("No displays detected.")
            return

        if monitor_name == "ALL":
            targets = screens
        else:
            targets = [s for s in screens if s.name() == monitor_name]
            if not targets:
                if strict_monitor:
                    self.config.active_wallpapers.pop(monitor_name, None)
                    save_config(self.config)
                    return
                targets = [screens[0]]

        for screen in targets:
            sname = screen.name()
            self.stop_monitor(sname)
            win = WallpaperWindow(
                item=item,
                volume=self.config.volume,
                speed=self.config.playback_speed,
            )
            self.embedder.attach(win, screen.geometry(), screen_name=sname)
            win.set_paused(self._manual_pause or self._auto_paused)
            self._windows[sname] = win
            self.config.active_wallpapers[sname] = item.id

        save_config(self.config)
        self.status_changed.emit(f"Active: {item.title} ({monitor_name})")

    def stop_monitor(self, monitor_name: str) -> None:
        win = self._windows.pop(monitor_name, None)
        if win is not None:
            self.embedder.detach(win)
        self.config.active_wallpapers.pop(monitor_name, None)

    def stop_wallpaper_id(self, wallpaper_id: str) -> None:
        stopped_any = False
        for sname, win in list(self._windows.items()):
            if win.item.id == wallpaper_id:
                self.stop_monitor(sname)
                stopped_any = True
        if stopped_any:
            save_config(self.config)
            self.status_changed.emit("Stopped removed wallpaper.")

    def stop_all(self) -> None:
        for sname in list(self._windows.keys()):
            self.stop_monitor(sname)
        save_config(self.config)
        self.status_changed.emit("All wallpapers stopped.")

    def set_manual_pause(self, paused: bool) -> None:
        self._manual_pause = paused
        self._sync_pause_state()
        self.pause_changed.emit(paused)
        self.status_changed.emit("Paused" if paused else "Resumed")

    def is_paused(self) -> bool:
        return self._manual_pause

    def set_volume(self, volume: int) -> None:
        self.config.volume = max(0, min(100, volume))
        for win in self._windows.values():
            win.set_volume(self.config.volume)
        save_config(self.config)

    def set_speed(self, speed: float) -> None:
        self.config.playback_speed = max(0.25, min(3.0, speed))
        for win in self._windows.values():
            win.set_speed(self.config.playback_speed)
        save_config(self.config)

    def set_pause_on_fullscreen(self, enabled: bool) -> None:
        self.config.pause_on_fullscreen = enabled
        if not enabled:
            self._auto_paused = False
            self._sync_pause_state()
        save_config(self.config)

    def restore_saved_wallpapers(self, library: list[WallpaperItem]) -> None:
        by_id = {item.id: item for item in library}
        for monitor_name, wallpaper_id in list(self.config.active_wallpapers.items()):
            item = by_id.get(wallpaper_id)
            if item is not None:
                self.apply_wallpaper(item, monitor_name=monitor_name, strict_monitor=True)
            else:
                self.config.active_wallpapers.pop(monitor_name, None)
                save_config(self.config)

    def _sync_pause_state(self) -> None:
        effective = self._manual_pause or self._auto_paused
        for win in self._windows.values():
            win.set_paused(effective)

    def _check_fullscreen(self) -> None:
        if not self.config.pause_on_fullscreen or not self._windows:
            return
        fs = self.embedder.is_fullscreen_app_active()
        if fs != self._auto_paused:
            self._auto_paused = fs
            self._sync_pause_state()
