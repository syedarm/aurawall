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


def test_video_codec_hint_and_av1_webengine_routing(tmp_path: Path) -> None:
    _ensure_app()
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
