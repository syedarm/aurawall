"""Time-of-day, day-phase, and interval wallpaper scheduler."""

from __future__ import annotations

from datetime import datetime
import time

from PySide6.QtCore import QObject, QTimer, Signal

from aurawall.database import LibraryDatabase
from aurawall.models import AppConfig, ScheduleRule


def current_day_phase(hour: int | None = None) -> str:
    h = datetime.now().hour if hour is None else hour
    if 5 <= h < 8:
        return "sunrise"
    if 8 <= h < 17:
        return "day"
    if 17 <= h < 20:
        return "sunset"
    return "night"


class WallpaperScheduler(QObject):
    """Evaluates time/day-phase/interval schedule rules and emits apply requests."""

    wallpaper_scheduled = Signal(str, str)  # wallpaper_id, rule_name

    def __init__(self, config: AppConfig, db: LibraryDatabase, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self.db = db
        self._last_applied_rule: str = ""
        self._last_interval_ts: float = 0.0

        self._timer = QTimer(self)
        self._timer.setInterval(30_000)  # Check every 30s
        self._timer.timeout.connect(self.evaluate_now)
        self._timer.start()

    def evaluate_now(self, force: bool = False) -> str | None:
        if not self.config.scheduler_enabled and not force:
            return None

        rules = [r for r in self.db.list_schedules() if r.enabled]
        if not rules:
            return None

        now = datetime.now()
        now_hhmm = now.strftime("%H:%M")
        phase = current_day_phase(now.hour)

        # 1. Day-phase rules take precedence if matching current phase
        for r in rules:
            if r.mode == "day_phase" and r.day_phase == phase:
                key = f"{r.id}:{phase}"
                if force or key != self._last_applied_rule:
                    self._last_applied_rule = key
                    self.wallpaper_scheduled.emit(r.wallpaper_id, r.name)
                    return r.wallpaper_id

        # 2. Time-based HH:MM rules (pick latest rule whose start_time <= now_hhmm)
        time_rules = sorted((r for r in rules if r.mode == "time"), key=lambda x: x.start_time)
        matched_time: ScheduleRule | None = None
        for r in time_rules:
            if r.start_time <= now_hhmm:
                matched_time = r
        if matched_time is None and time_rules:
            matched_time = time_rules[-1]
        if matched_time is not None:
            key = f"{matched_time.id}:{matched_time.start_time}"
            if force or key != self._last_applied_rule:
                self._last_applied_rule = key
                self.wallpaper_scheduled.emit(matched_time.wallpaper_id, matched_time.name)
                return matched_time.wallpaper_id

        # 3. Interval rotation rules
        interval_rules = [r for r in rules if r.mode == "interval"]
        if interval_rules:
            period_sec = max(60, interval_rules[0].interval_minutes * 60)
            if force or (time.monotonic() - self._last_interval_ts) >= period_sec:
                self._last_interval_ts = time.monotonic()
                idx = int(time.time() // period_sec) % len(interval_rules)
                chosen = interval_rules[idx]
                self.wallpaper_scheduled.emit(chosen.wallpaper_id, chosen.name)
                return chosen.wallpaper_id

        return None

    def stop(self) -> None:
        self._timer.stop()
