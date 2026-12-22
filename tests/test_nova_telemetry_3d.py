from __future__ import annotations

import ctypes
import json
from pathlib import Path
from unittest.mock import MagicMock

from PySide6.QtCore import QRect, QTimer
from PySide6.QtWidgets import QApplication, QWidget

from aurawall.backends.windows_workerw import SW_SHOWNA, WindowsWorkerWEmbedder
from aurawall.config import discover_builtin_wallpapers, load_lively_properties
from aurawall.models import AppConfig, ScalingMode, WallpaperItem, WallpaperType
from aurawall.renderer.manager import WallpaperManager
from aurawall.renderer.wallpaper_window import WallpaperWindow, detect_video_codec_hint
from aurawall.telemetry_engine import (
    CpuCollector,
    GpuCollector,
    MemoryCollector,
    NetworkCollector,
    TelemetryEngine,
    metric_entry,
)
from aurawall.ui.thumbnails import THUMB_H, THUMB_W, render_qimage_sync


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(["test", "-platform", "offscreen"])
    return app  # type: ignore[return-value]


def test_telemetry_engine_host_collect_once_no_fabrication() -> None:
    _ensure_app()
    eng = TelemetryEngine()
    s1 = eng.collect_once()
    s2 = eng.collect_once()
    assert s2["timestamp"] >= s1["timestamp"]
    assert "utilization" in s2["cpu"]
    assert s2["cpu"]["utilization"]["available"] is True
    assert s2["memory"]["total_mb"]["value"] > 0
    assert "down_bps" in s2["network"]
    # Unavailable sensors must explicitly have available=False and value=None
    for section in (s2["cpu"], s2["gpu"], s2["memory"], s2["network"]):
        for entry in section.values():
            if isinstance(entry, dict) and "available" in entry:
                if not entry["available"]:
                    assert entry["value"] is None
    lively = TelemetryEngine.to_lively_snapshot(s2)
    assert "CurrentCpu" in lively and "CurrentMemory" in lively


def test_telemetry_collectors_linux_proc_and_sys_fixtures(tmp_path: Path, monkeypatch) -> None:
    proc = tmp_path / "proc"
    sysfs = tmp_path / "sys"
    proc.mkdir()
    (proc / "net").mkdir()
    (proc / "pressure").mkdir()
    (sysfs / "devices" / "system" / "cpu" / "cpu0" / "cpufreq").mkdir(parents=True)
    (sysfs / "class" / "hwmon" / "hwmon0").mkdir(parents=True)
    (sysfs / "class" / "net" / "wlan0").mkdir(parents=True)
    (sysfs / "class" / "drm" / "card0" / "device" / "hwmon" / "hwmon1").mkdir(parents=True)

    (proc / "cpuinfo").write_text("model name\t: Kali Linux Virtual CPU\n", encoding="utf-8")
    (proc / "stat").write_text(
        "cpu  100 0 50 850 0 0 0 0\ncpu0 50 0 25 425 0 0 0 0\nctxt 9001\n",
        encoding="utf-8",
    )
    (sysfs / "devices" / "system" / "cpu" / "cpu0" / "cpufreq" / "scaling_cur_freq").write_text("2900000\n")
    (sysfs / "class" / "hwmon" / "hwmon0" / "name").write_text("coretemp\n")
    (sysfs / "class" / "hwmon" / "hwmon0" / "temp1_input").write_text("58500\n")
    (proc / "loadavg").write_text("1.25 0.90 0.70 2/312 1234\n")
    (proc / "uptime").write_text("3600.5 7200.0\n")
    (proc / "meminfo").write_text(
        "MemTotal: 16384000 kB\nMemAvailable: 8192000 kB\nCached: 2048000 kB\nBuffers: 512000 kB\nSwapTotal: 4096000 kB\nSwapFree: 3072000 kB\n"
    )
    (proc / "pressure" / "memory").write_text("some avg10=1.23 avg60=0.40 avg300=0.10 total=10\n")
    (proc / "net" / "dev").write_text(
        "Inter-|\n face |\nlo: 10 0 0 0 0 0 0 0 10 0\nwlan0: 2048 0 0 0 0 0 0 0 1024 0\n"
    )
    (sysfs / "class" / "net" / "wlan0" / "operstate").write_text("up\n")
    (proc / "net" / "tcp").write_text("sl\n 0: 0100007F:0035 00000000:0000 01 ...\n")
    (proc / "net" / "tcp6").write_text("sl\n")
    (proc / "net" / "wireless").write_text("Inter-|\n face |\n wlan0: 0000 60. -52. -95\n")
    (sysfs / "class" / "drm" / "card0" / "device" / "uevent").write_text("DRIVER=nouveau\n")
    (sysfs / "class" / "drm" / "card0" / "device" / "gpu_busy_percent").write_text("42\n")
    (sysfs / "class" / "drm" / "card0" / "device" / "hwmon" / "hwmon1" / "temp1_input").write_text("61000\n")

    cpu_col = CpuCollector(proc, sysfs)
    cpu_col._read_linux(1.0)
    (proc / "stat").write_text(
        "cpu  200 0 100 950 0 0 0 0\ncpu0 100 0 50 475 0 0 0 0\nctxt 9501\n",
        encoding="utf-8",
    )
    cpu_data = cpu_col._read_linux(2.0)
    assert cpu_data["name"] == "Kali Linux Virtual CPU"
    assert cpu_data["utilization"]["value"] == 60.0
    assert cpu_data["temperature_c"]["value"] == 58.5
    assert cpu_data["frequency_mhz"]["value"] == 2900.0
    assert cpu_data["threads"]["value"] == 312

    monkeypatch.setattr("aurawall.telemetry_engine.sys.platform", "linux")
    monkeypatch.setattr(GpuCollector, "_find_nvidia_smi", staticmethod(lambda: None))

    mem_data = MemoryCollector(proc).collect(2.0)
    assert mem_data["total_mb"]["value"] == 16000
    assert mem_data["percent"]["value"] == 50.0
    assert mem_data["pressure_pct"]["value"] == 1.23

    net_data = NetworkCollector(proc, sysfs).collect(2.0)
    assert net_data["interfaces"]["value"] == ["wlan0"]
    assert net_data["tcp_connections"]["value"] == 1
    assert net_data["wifi_signal_dbm"]["value"] == -52

    gpu_data = GpuCollector(sysfs).collect(2.0)
    assert "nouveau" in gpu_data["name"]
    assert gpu_data["utilization"]["value"] == 42.0
    assert gpu_data["temperature_c"]["value"] == 61.0
    assert gpu_data["power_w"]["available"] is False


def test_windows_workerw_zorder_preserves_icons_and_recovers() -> None:
    embedder = WindowsWorkerWEmbedder()
    progman = 1000
    icon_workerw = 1100
    defview = 1200
    wall_workerw = 1300
    bad_workerw_with_icons = 1150

    mock_u32 = MagicMock()
    mock_u32.FindWindowW.return_value = progman

    def fake_find_ex(parent, after, cls, _title):
        if parent == icon_workerw and cls == "SHELLDLL_DefView":
            return defview
        if parent == bad_workerw_with_icons and cls == "SHELLDLL_DefView":
            return defview
        if parent == 0 and cls == "WorkerW":
            if after == icon_workerw:
                return bad_workerw_with_icons
            if after == bad_workerw_with_icons:
                return wall_workerw
        return 0

    def fake_enum(cb, lparam):
        cb(icon_workerw, lparam)
        return True

    mock_u32.FindWindowExW.side_effect = fake_find_ex
    mock_u32.EnumWindows.side_effect = fake_enum
    mock_u32.IsWindowVisible.return_value = 0

    embedder._user32 = mock_u32
    parent, shell = embedder._find_workerw()

    assert parent == wall_workerw
    assert shell == defview
    assert embedder._last_mode == "WorkerW"
    # Never picked the WorkerW containing SHELLDLL_DefView
    assert parent != icon_workerw and parent != bad_workerw_with_icons
    # Only sent (0xD, 0x1) and did NOT send redundant (0x0, 0x0)
    sent_params = [(c.args[2], c.args[3]) for c in mock_u32.SendMessageTimeoutW.call_args_list]
    assert sent_params == [(0xD, 0x1)]
    mock_u32.ShowWindow.assert_called_with(wall_workerw, SW_SHOWNA)
    # Explorer restart recovery re-parents child cleanly
    embedder._workerw = wall_workerw
    embedder._attached_children = [9999]
    embedder._child_phys_rects[9999] = (0, 0, 1920, 1080)
    mock_u32.IsWindow.side_effect = lambda h: h != wall_workerw
    embedder.maintain_desktop_layer()
    assert any(c.args[:2] == (9999, wall_workerw) for c in mock_u32.SetParent.call_args_list)

    # Pass 2 recovery: finds WorkerW even if previously above icon_workerw in Z-order
    def fake_find_ex_above(parent, after, cls, _title):
        if parent == icon_workerw and cls == "SHELLDLL_DefView":
            return defview
        if parent == 0 and cls == "WorkerW" and after == 0:
            return wall_workerw
        return 0

    mock_u32.FindWindowExW.side_effect = fake_find_ex_above
    p2, s2 = embedder._find_workerw()
    assert p2 == wall_workerw and s2 == defview


def test_video_codec_hint_and_av1_webengine_routing(tmp_path: Path, monkeypatch) -> None:
    _ensure_app()
    monkeypatch.setattr("aurawall.renderer.wallpaper_window.resolve_ffmpeg_exe", lambda: None)

    av1_file = tmp_path / "demo_av1.mp4"
    av1_file.write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00av01mp42")
    hevc_file = tmp_path / "demo_hevc.mp4"
    hevc_file.write_bytes(b"\x00\x00\x00\x18ftypisom" + b"hvc1" * 4)
    h264_file = tmp_path / "demo_h264.mp4"
    h264_file.write_bytes(b"\x00\x00\x00\x18ftypisom" + b"avc1" * 4)

    assert detect_video_codec_hint(av1_file) == "av1"
    assert detect_video_codec_hint(hevc_file) == "hevc"
    assert detect_video_codec_hint(h264_file) == "h264"

    item = WallpaperItem(
        id="test:av1",
        title="AV1 Demo",
        path=str(av1_file),
        wallpaper_type=WallpaperType.VIDEO,
    )
    win = WallpaperWindow(item, volume=20, speed=1.25, scaling=ScalingMode.FIT)
    assert win._web_video_mode is True
    assert win.is_web_wallpaper() is False
    win.set_paused(True)
    win.set_speed(1.5)
    win.set_volume(0)
    win.set_scaling(ScalingMode.FILL)
    win.close()


def test_ffmpeg_bundled_audio_volume_and_linux_xfce_icons_overlay(tmp_path: Path, monkeypatch) -> None:
    import subprocess
    from aurawall.backends.linux_desktop import LinuxDesktopEmbedder
    from aurawall.config import resolve_ffmpeg_exe
    from aurawall.platform_utils import PlatformInfo
    from aurawall.renderer.wallpaper_window import get_transcode_cache_path
    from aurawall.ui.linux_icons_overlay import LinuxDesktopIconsOverlay, load_desktop_entries, parse_desktop_entry

    _ensure_app()
    assert AppConfig().volume == 40
    ffmpeg_exe = resolve_ffmpeg_exe()
    assert ffmpeg_exe is not None

    # Create a short dummy video with audio and verify cached transcode + unmuted QAudioOutput
    src_vid = tmp_path / "test_in.mkv"
    subprocess.run(
        [
            ffmpeg_exe, "-y",
            "-f", "lavfi", "-i", "color=c=blue:s=64x64:d=0.3:r=10",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=0.3",
            "-c:v", "libx264", "-c:a", "aac", str(src_vid),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
    )
    item = WallpaperItem(id="test:vid", title="Test Vid", path=str(src_vid), wallpaper_type=WallpaperType.VIDEO)
    win = WallpaperWindow(item, volume=55)
    assert win._audio is not None
    assert win._audio.isMuted() is False
    assert round(win._audio.volume(), 2) == 0.55
    win.set_volume(0)
    assert win._audio.isMuted() is True
    win.set_volume(70)
    assert win._audio.isMuted() is False
    win.close()

    # Check Linux XFCE Desktop Icon parsing + overlay lifecycle
    desk = tmp_path / "Desktop"
    desk.mkdir()
    launcher = desk / "Terminal.desktop"
    launcher.write_text("[Desktop Entry]\nName=Kali Term\nIcon=utilities-terminal\nExec=qterminal\n", encoding="utf-8")
    (desk / "notes.txt").write_text("hello", encoding="utf-8")
    parsed = parse_desktop_entry(launcher)
    assert parsed is not None and parsed.label == "Kali Term" and parsed.exec_cmd == "qterminal"
    entries = load_desktop_entries(desk, include_special=True)
    assert any(e.label == "Home" for e in entries)
    assert any(e.label == "Kali Term" for e in entries)
    assert any(e.label == "notes.txt" for e in entries)

    overlay = LinuxDesktopIconsOverlay(desktop_dir=desk)
    overlay.resize(1280, 720)
    assert len(overlay._rects) == len(entries)
    overlay.close()

    monkeypatch.setattr("aurawall.backends.linux_desktop.LinuxDesktopEmbedder._load_x11", staticmethod(lambda: None))
    hint_calls: list[tuple[int, str]] = []
    kali = PlatformInfo("linux", "kali", "XFCE", "x11")
    embedder = LinuxDesktopEmbedder(kali)
    monkeypatch.setattr(
        embedder,
        "_apply_x11_desktop_hints",
        lambda wid, window_type="_NET_WM_WINDOW_TYPE_DESKTOP": hint_calls.append((wid, window_type)),
    )
    dummy = QWidget()
    embedder.attach(dummy, QRect(0, 0, 1280, 720))
    assert embedder._icons_overlay is not None
    assert hint_calls[0][1] == "_NET_WM_WINDOW_TYPE_DESKTOP"
    assert any(wt == "_NET_WM_WINDOW_TYPE_NORMAL" for _wid, wt in hint_calls)
    embedder.detach(dummy)
    assert embedder._icons_overlay is None


def test_nova_3d_reactor_discovery_thumbnail_and_live_scene() -> None:
    app = _ensure_app()
    builtins = discover_builtin_wallpapers()
    assert builtins[0].id == "builtin:nova_3d_reactor"
    nova = builtins[0]

    schema = load_lively_properties(nova)
    assert len(schema["environment"]["items"]) == 8
    assert schema["perfProfile"]["value"] == 2  # GT-730 Balanced default

    img = render_qimage_sync(nova)
    assert not img.isNull()
    assert img.width() == THUMB_W and img.height() == THUMB_H

    win = WallpaperWindow(nova)
    assert win.is_web_wallpaper() is True
    snap = TelemetryEngine().collect_once()
    win.send_nova_telemetry(snap)
    for env_idx in range(8):
        win.send_property("environment", env_idx)

    # Pump events briefly so WebEngine completes initial load without crashing
    QTimer.singleShot(800, app.quit)
    app.exec()
    win.close()


def test_per_monitor_screen_occupied_pause_and_screen_picker(tmp_path: Path, monkeypatch) -> None:
    from types import SimpleNamespace
    from aurawall.models import MonitorLayout
    from aurawall.ui.main_window import ScreenPickerDialog

    _ensure_app()
    monkeypatch.setattr("aurawall.renderer.manager.save_config", lambda cfg: tmp_path / "cfg.json")

    s1 = SimpleNamespace(name=lambda: "Display1", geometry=lambda: QRect(0, 0, 1920, 1080))
    s2 = SimpleNamespace(name=lambda: "Display2", geometry=lambda: QRect(1920, 0, 1920, 1080))

    mock_embedder = MagicMock()
    mock_embedder.is_remote_session.return_value = False
    occluded_set: set[str] = {"Display1"}
    mock_embedder.occluded_monitors.side_effect = lambda **_kw: set(occluded_set)

    cfg = AppConfig(pause_on_fullscreen=True, pause_on_maximized=True, pause_on_battery=False)
    mgr = WallpaperManager(mock_embedder, cfg)
    monkeypatch.setattr(mgr, "list_screens", lambda: [s1, s2])

    item = discover_builtin_wallpapers()[0]
    mgr.apply_wallpaper(item, monitor_name="ALL")
    mgr._evaluate_rules_and_stats()
    assert mgr._windows["Display1"]._paused is True
    assert mgr._windows["Display2"]._paused is False

    # Floating / non-maximized window leaves both playing
    occluded_set.clear()
    mgr._evaluate_rules_and_stats()
    assert mgr._windows["Display1"]._paused is False
    assert mgr._windows["Display2"]._paused is False
    mgr.shutdown()

    # ScreenPickerDialog populates options for multi-monitor choice
    dlg = ScreenPickerDialog(item, [s1, s2])
    dlg._pick(MonitorLayout.PER_DISPLAY, "Display2", "Screen 2 (Display2)")
    assert dlg.chosen_layout == MonitorLayout.PER_DISPLAY
    assert dlg.chosen_target == "Display2"


def test_hacker_themes_thumbs_home_surface_and_restart_cli(tmp_path: Path) -> None:
    from aurawall.app import _forward_to_running_instance, parse_cli_args
    from aurawall.database import LibraryDatabase
    from aurawall.ui.nova_pages import HomeDashboardPage
    from aurawall.ui.thumbnails import ThumbnailService

    _ensure_app()
    builtins = discover_builtin_wallpapers()
    by_id = {w.id: w for w in builtins}
    assert "builtin:mastery_hacker" in by_id
    assert "builtin:phantom_breach" in by_id

    # Verify v5 thumbnails render cleanly for reactor + both hacker themes
    for wid in ("builtin:nova_3d_reactor", "builtin:mastery_hacker", "builtin:phantom_breach"):
        img = render_qimage_sync(by_id[wid])
        assert not img.isNull()
        assert img.width() == THUMB_W and img.height() == THUMB_H

    # Even with 4 older recent wallpapers in SQLite, HomeDashboardPage surfaces both hacker themes
    db = LibraryDatabase(db_path=tmp_path / "lib.db")
    db.sync_items(builtins)
    for old_id in ("builtin:matrix_rain", "builtin:system_hud", "builtin:fluid_particles", "builtin:cyberpunk_rain"):
        if old_id in by_id:
            db.mark_used(old_id)
    thumbs = ThumbnailService()
    home = HomeDashboardPage(db, thumbs)
    home.refresh(builtins)

    strip_titles: list[str] = []
    for i in range(home._recent_row.count()):
        w = home._recent_row.itemAt(i).widget()
        if w is not None and hasattr(w, "item"):
            strip_titles.append(w.item.id)
    assert "builtin:mastery_hacker" in strip_titles
    assert "builtin:phantom_breach" in strip_titles
    home.close()

    # --restart flag parses cleanly and proceeds to fresh startup when no instance is listening
    args = parse_cli_args(["--restart"])
    assert args.restart is True
    assert _forward_to_running_instance(args) is False


def test_desktop_input_passthrough_safe_insets_and_power_toggle(tmp_path: Path, monkeypatch) -> None:
    from types import SimpleNamespace
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import QEvent, Qt
    from aurawall.app import parse_cli_args
    from aurawall.ui.linux_icons_overlay import LinuxDesktopIconsOverlay
    from aurawall.ui.widgets import NowPlayingBar

    app = _ensure_app()

    # 1. Windows embedder disables input capture & focus on attach (never steals Ctrl+A / Shift+Del)
    emb = WindowsWorkerWEmbedder()
    mock_u32 = MagicMock()
    mock_u32.FindWindowW.return_value = 0
    mock_u32.GetWindowLongW.return_value = 0
    emb._user32 = mock_u32
    w = QWidget()
    emb.attach(w, QRect(0, 0, 800, 600), mouse_interaction=False)
    assert bool(w.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus)
    assert bool(w.windowFlags() & Qt.WindowType.WindowTransparentForInput)
    assert w.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert w.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents) is True
    emb.detach(w)

    # 2. Linux XFCE Desktop Icons overlay supports Ctrl+A & Shift+Delete cleanly
    desk = tmp_path / "DeskTest"
    desk.mkdir()
    f1 = desk / "temp_file.txt"
    f2 = desk / "folder_a"
    f1.write_text("x", encoding="utf-8")
    f2.mkdir()
    overlay = LinuxDesktopIconsOverlay(desktop_dir=desk)
    overlay.resize(1280, 720)
    overlay.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier))
    assert len(overlay._selected) == len(overlay._entries)
    overlay.delete_selected(permanent=True, confirm=False)
    assert not f1.exists() and not f2.exists()
    # Special Home & Trash entries remain intact
    assert any(e.is_special == "home" for e in overlay._entries)
    overlay.close()

    # 3. Screen taskbar safe insets calculation (Windows bottom taskbar vs Linux top panel)
    s_win = SimpleNamespace(
        name=lambda: "DP-1",
        geometry=lambda: QRect(0, 0, 1920, 1080),
        availableGeometry=lambda: QRect(0, 0, 1920, 1032),
    )
    insets = WallpaperManager._screen_safe_insets([s_win], "DP-1")
    assert insets == {"top": 0, "right": 0, "bottom": 48, "left": 0}

    # 4. Wallpaper ON / OFF master toggle preserves active_wallpapers and restores cleanly
    monkeypatch.setattr("aurawall.renderer.manager.save_config", lambda cfg: tmp_path / "cfg.json")
    item = discover_builtin_wallpapers()[0]
    cfg = AppConfig(wallpaper_enabled=True)
    mock_emb = MagicMock()
    mock_emb.is_remote_session.return_value = False
    mock_emb.occluded_monitors.return_value = set()
    mgr = WallpaperManager(mock_emb, cfg)
    monkeypatch.setattr(mgr, "list_screens", lambda: [s_win])

    mgr.apply_wallpaper(item, monitor_name="DP-1")
    assert len(mgr._windows) == 1
    assert cfg.active_wallpapers.get("DP-1") == item.id

    mgr.set_wallpaper_enabled(False, library=[item])
    assert cfg.wallpaper_enabled is False
    assert len(mgr._windows) == 0
    # Selection is preserved while OFF!
    assert cfg.active_wallpapers.get("DP-1") == item.id

    mgr.set_wallpaper_enabled(True, library=[item])
    assert cfg.wallpaper_enabled is True
    assert len(mgr._windows) == 1
    mgr.shutdown()

    bar = NowPlayingBar()
    bar.set_power_ui(False)
    assert bar._btn_power.text() == "Wallpaper: OFF"
    bar.set_power_ui(True)
    assert bar._btn_power.text() == "Wallpaper: ON"
    bar.close()

    assert parse_cli_args(["--on"]).on is True
    assert parse_cli_args(["--off"]).off is True
