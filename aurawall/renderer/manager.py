"""Multi-monitor wallpaper manager with Lively layouts, rules, properties, and telemetry."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QObject, QRect, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QScreen

from aurawall.backends.base import DesktopEmbedder
from aurawall.config import (
    load_lively_properties,
    load_saved_property_values,
    save_config,
    save_property_values,
)
from aurawall.models import (
    AppConfig,
    MonitorLayout,
    ScalingMode,
    VisualFilterSettings,
    WallpaperItem,
)
from aurawall.renderer.wallpaper_window import WallpaperWindow
from aurawall.telemetry import AudioSpectrumProvider, is_on_battery
from aurawall.telemetry_engine import TelemetryEngine


SPAN_KEY = "__SPAN__"


class WallpaperManager(QObject):
    """Coordinates wallpaper windows across monitors, performance rules, and Lively hooks."""

    status_changed = Signal(str)
    pause_changed = Signal(bool)
    engine_power_changed = Signal(bool)
    telemetry_snapshot = Signal(dict)

    def __init__(self, embedder: DesktopEmbedder, config: AppConfig) -> None:
        super().__init__()
        self.embedder = embedder
        self.config = config
        self._windows: dict[str, WallpaperWindow] = {}
        self._manual_pause = False
        self._auto_pause_reason = ""
        self._occluded_monitors: set[str] = set()

        self._telemetry = TelemetryEngine(parent=self)
        self._telemetry.snapshot_ready.connect(self._on_telemetry_snapshot)
        self._audio = AudioSpectrumProvider()

        self._rules_timer = QTimer(self)
        self._rules_timer.setInterval(1000)
        self._rules_timer.timeout.connect(self._evaluate_rules_and_stats)
        self._rules_timer.start()

        self._audio_timer = QTimer(self)
        self._audio_timer.setInterval(65)
        self._audio_timer.timeout.connect(self._push_audio_spectrum)
        self._audio_timer.start()

    @staticmethod
    def list_screens() -> list[QScreen]:
        return list(QGuiApplication.screens())

    @staticmethod
    def virtual_span_geometry(screens: list[QScreen]) -> QRect:
        rect = QRect()
        for screen in screens:
            rect = rect.united(screen.geometry())
        return rect

    @staticmethod
    def _screen_safe_insets(screens: list[QScreen], monitor_name: str) -> dict[str, int]:
        """Compute taskbar / panel inset margins from QScreen.availableGeometry()."""
        if not screens:
            return {"top": 0, "right": 0, "bottom": 0, "left": 0}
        if monitor_name == SPAN_KEY:
            top = right = bottom = left = 0
            for scr in screens:
                sg = scr.geometry()
                ag = getattr(scr, "availableGeometry", scr.geometry)()
                top = max(top, max(0, ag.top() - sg.top()))
                right = max(right, max(0, sg.right() - ag.right()))
                bottom = max(bottom, max(0, sg.bottom() - ag.bottom()))
                left = max(left, max(0, ag.left() - sg.left()))
            return {"top": top, "right": right, "bottom": bottom, "left": left}
        scr = next((s for s in screens if s.name() == monitor_name), screens[0])
        sg = scr.geometry()
        ag = getattr(scr, "availableGeometry", scr.geometry)()
        return {
            "top": max(0, ag.top() - sg.top()),
            "right": max(0, sg.right() - ag.right()),
            "bottom": max(0, sg.bottom() - ag.bottom()),
            "left": max(0, ag.left() - sg.left()),
        }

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

        if not self.config.wallpaper_enabled:
            self.config.wallpaper_enabled = True
            self.engine_power_changed.emit(True)

        layout = MonitorLayout(self.config.monitor_layout)
        scaling = ScalingMode(self.config.scaling_mode)
        filters = self.config.get_filters()
        initial_props = load_saved_property_values(item)

        if layout == MonitorLayout.SPAN or monitor_name == SPAN_KEY:
            self.stop_all(save=False)
            span_rect = self.virtual_span_geometry(screens)
            win = WallpaperWindow(
                item=item,
                volume=self.config.volume,
                speed=self.config.playback_speed,
                scaling=scaling,
                filters=filters,
                initial_properties=initial_props,
                mouse_interaction=self.config.mouse_interaction,
            )
            win.set_safe_insets(self._screen_safe_insets(screens, SPAN_KEY))
            self.embedder.attach(
                win,
                span_rect,
                screen_name=SPAN_KEY,
                mouse_interaction=self.config.mouse_interaction,
            )
            win.layer_sync_requested.connect(self.embedder.maintain_desktop_layer)
            win.set_paused(self._is_window_paused(SPAN_KEY))
            self._windows[SPAN_KEY] = win
            self.config.active_wallpapers[SPAN_KEY] = item.id
            save_config(self.config)
            self._kick_telemetry_if_needed()
            self.status_changed.emit(f"Active (Span): {item.title}")
            return

        # If switching out of SPAN into per-display/duplicate, clear SPAN window
        if SPAN_KEY in self._windows or SPAN_KEY in self.config.active_wallpapers:
            self.stop_monitor(SPAN_KEY)

        if layout == MonitorLayout.DUPLICATE or monitor_name == "ALL":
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
                scaling=scaling,
                filters=filters,
                initial_properties=initial_props,
                mouse_interaction=self.config.mouse_interaction,
            )
            win.set_safe_insets(self._screen_safe_insets(screens, sname))
            self.embedder.attach(
                win,
                screen.geometry(),
                screen_name=sname,
                mouse_interaction=self.config.mouse_interaction,
            )
            win.layer_sync_requested.connect(self.embedder.maintain_desktop_layer)
            win.set_paused(self._is_window_paused(sname))
            self._windows[sname] = win
            self.config.active_wallpapers[sname] = item.id

        save_config(self.config)
        self._kick_telemetry_if_needed()
        self.status_changed.emit(f"Active: {item.title} ({layout.value})")

    def _kick_telemetry_if_needed(self) -> None:
        if self.config.enable_system_stats and not self._is_effectively_paused():
            if any(win.is_web_wallpaper() for win in self._windows.values()):
                latest = self._telemetry.latest()
                if latest is not None:
                    self._on_telemetry_snapshot(latest)
                self._telemetry.request_async()

    def stop_monitor(self, monitor_name: str, clear_saved: bool = True) -> None:
        win = self._windows.pop(monitor_name, None)
        if win is not None:
            self.embedder.detach(win)
        if clear_saved:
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

    def stop_all(self, save: bool = True, clear_saved: bool = True) -> None:
        for sname in list(self._windows.keys()):
            self.stop_monitor(sname, clear_saved=clear_saved)
        if save:
            save_config(self.config)
            self.status_changed.emit("All wallpapers stopped.")

    def is_wallpaper_enabled(self) -> bool:
        return bool(self.config.wallpaper_enabled)

    def set_wallpaper_enabled(self, enabled: bool, library: list[WallpaperItem] | None = None) -> None:
        target = bool(enabled)
        self.config.wallpaper_enabled = target
        if not target:
            # Suspend all live wallpaper windows cleanly while preserving chosen monitors
            self.stop_all(save=True, clear_saved=False)
            self.engine_power_changed.emit(False)
            self.status_changed.emit("Stopped (Live Wallpaper OFF)")
            return

        save_config(self.config)
        self.engine_power_changed.emit(True)
        if library:
            if self.config.active_wallpapers:
                self.restore_saved_wallpapers(library)
            if not self._windows and library:
                self.apply_wallpaper(library[0], monitor_name="ALL")
        self.status_changed.emit("Live Wallpaper ON")

    def active_wallpaper_items(self) -> list[WallpaperItem]:
        seen: dict[str, WallpaperItem] = {}
        for win in self._windows.values():
            seen[win.item.id] = win.item
        return list(seen.values())

    def set_manual_pause(self, paused: bool) -> None:
        self._manual_pause = paused
        self._sync_pause_state()
        self.pause_changed.emit(paused)
        self.status_changed.emit("Paused" if paused else "Resumed")

    def is_paused(self) -> bool:
        return self._manual_pause

    def _is_window_paused(self, monitor_name: str) -> bool:
        if self._manual_pause or bool(self._auto_pause_reason):
            return True
        if not self._occluded_monitors:
            return False
        if "__ALL__" in self._occluded_monitors:
            return True
        if monitor_name == SPAN_KEY:
            screens = self.list_screens()
            return len(self._occluded_monitors) >= max(1, len(screens))
        return monitor_name in self._occluded_monitors

    def _is_effectively_paused(self) -> bool:
        if self._manual_pause or bool(self._auto_pause_reason):
            return True
        if not self._windows:
            return False
        return all(self._is_window_paused(sname) for sname in self._windows)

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

    def set_scaling_mode(self, mode: ScalingMode) -> None:
        self.config.scaling_mode = mode.value
        for win in self._windows.values():
            win.set_scaling(mode)
        save_config(self.config)

    def set_monitor_layout(self, layout: MonitorLayout) -> None:
        self.config.monitor_layout = layout.value
        save_config(self.config)
        # Re-apply first active wallpaper if switching into SPAN or DUPLICATE
        active = self.active_wallpaper_items()
        if active and layout in (MonitorLayout.SPAN, MonitorLayout.DUPLICATE):
            self.apply_wallpaper(active[0], monitor_name="ALL")

    def set_visual_filters(self, filters: VisualFilterSettings) -> None:
        self.config.visual_filters = filters.to_dict()
        for win in self._windows.values():
            win.set_visual_filters(filters)
        save_config(self.config)

    def set_mouse_interaction(self, enabled: bool) -> None:
        self.config.mouse_interaction = enabled
        for win in self._windows.values():
            win.set_mouse_interaction(enabled)
        save_config(self.config)

    def update_property(self, item: WallpaperItem, name: str, value: Any) -> None:
        values = load_saved_property_values(item)
        values[name] = value
        save_property_values(item, values)
        for win in self._windows.values():
            if win.item.id == item.id:
                win.send_property(name, value)

    def reset_properties(self, item: WallpaperItem) -> dict[str, Any]:
        schema = load_lively_properties(item)
        defaults = {
            k: v.get("value")
            for k, v in schema.items()
            if isinstance(v, dict) and "value" in v
        }
        save_property_values(item, defaults)
        for name, val in defaults.items():
            for win in self._windows.values():
                if win.item.id == item.id:
                    win.send_property(name, val)
        return defaults

    def set_rule(self, attr: str, enabled: bool) -> None:
        setattr(self.config, attr, enabled)
        save_config(self.config)
        self._evaluate_rules_and_stats()

    def restore_saved_wallpapers(self, library: list[WallpaperItem]) -> None:
        by_id = {item.id: item for item in library}
        for monitor_name, wallpaper_id in list(self.config.active_wallpapers.items()):
            item = by_id.get(wallpaper_id)
            if item is not None:
                self.apply_wallpaper(item, monitor_name=monitor_name, strict_monitor=True)
            else:
                self.config.active_wallpapers.pop(monitor_name, None)
                save_config(self.config)

    def shutdown(self) -> None:
        self._rules_timer.stop()
        self._audio_timer.stop()
        self._audio.stop()
        self.stop_all(save=True)

    def _sync_pause_state(self) -> None:
        for sname, win in self._windows.items():
            win.set_paused(self._is_window_paused(sname))

    def _evaluate_rules_and_stats(self) -> None:
        if not self._windows:
            return

        global_reason = ""
        if self.config.pause_on_remote and self.embedder.is_remote_session():
            global_reason = "Remote Desktop"
        elif self.config.pause_on_battery and is_on_battery():
            global_reason = "Battery Power"

        new_occluded: set[str] = set()
        if not global_reason and (self.config.pause_on_fullscreen or self.config.pause_on_maximized):
            new_occluded = self.embedder.occluded_monitors(
                include_fullscreen=self.config.pause_on_fullscreen,
                include_maximized=self.config.pause_on_maximized,
            )

        changed = (global_reason != self._auto_pause_reason) or (new_occluded != self._occluded_monitors)
        if changed:
            self._auto_pause_reason = global_reason
            self._occluded_monitors = set(new_occluded)
            self._sync_pause_state()
            if global_reason:
                self.status_changed.emit(f"Auto-paused ({global_reason})")
            elif self._is_effectively_paused() and not self._manual_pause:
                self.status_changed.emit("Auto-paused (Screen Occupied)")
            elif self._occluded_monitors:
                self.status_changed.emit(f"Paused on occupied screen ({len(self._occluded_monitors)})")
            elif not self._manual_pause:
                self.status_changed.emit("Resumed")

        if not self._is_effectively_paused():
            self.embedder.maintain_desktop_layer()

        if self.config.enable_system_stats and not self._is_effectively_paused():
            has_active_web = any(
                win.is_web_wallpaper() and not self._is_window_paused(sname)
                for sname, win in self._windows.items()
            )
            if has_active_web:
                self._telemetry.request_async()

    def _on_telemetry_snapshot(self, snap: dict[str, Any]) -> None:
        enriched = dict(snap)
        scr = QGuiApplication.primaryScreen()
        disp_str = (
            f"{scr.size().width()}x{scr.size().height()} @ {int(round(scr.refreshRate() or 60))}Hz"
            if scr is not None
            else "N/A"
        )
        enriched["meta"] = {
            "render_mode": self.config.render_mode,
            "mouse_interaction": self.config.mouse_interaction,
            "on_battery": bool(snap.get("system", {}).get("on_battery", {}).get("value")),
            "display": disp_str,
        }
        self.telemetry_snapshot.emit(enriched)
        if not self.config.enable_system_stats or self._is_effectively_paused():
            return
        screens = self.list_screens()
        lively_payload = TelemetryEngine.to_lively_snapshot(enriched)
        for sname, win in self._windows.items():
            if win.is_web_wallpaper() and not self._is_window_paused(sname):
                insets = self._screen_safe_insets(screens, sname)
                per_win = dict(enriched)
                per_meta = dict(enriched.get("meta", {}))
                per_meta["safe_insets"] = insets
                per_win["meta"] = per_meta
                win.set_safe_insets(insets)
                win.send_nova_telemetry(per_win)
                win.send_system_info(lively_payload)

    def _push_audio_spectrum(self) -> None:
        if not self.config.enable_audio_reactive or self._is_effectively_paused():
            return
        web_wins = [
            win
            for sname, win in self._windows.items()
            if win.is_web_wallpaper() and not self._is_window_paused(sname)
        ]
        if not web_wins:
            return
        bins = self._audio.read_spectrum()
        for win in web_wins:
            win.send_audio_spectrum(bins)
