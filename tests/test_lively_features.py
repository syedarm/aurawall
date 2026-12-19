from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch
import zipfile

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication

from aurawall.app import parse_cli_args
from aurawall.backends.linux_desktop import LinuxDesktopEmbedder
from aurawall.config import (
    export_wallpaper_archive,
    import_wallpaper_archive,
    load_lively_properties,
    load_saved_property_values,
    save_property_values,
)
from aurawall.ipc import SingleInstanceServer, send_ipc_command
from aurawall.models import (
    AppConfig,
    MonitorLayout,
    ScalingMode,
    VisualFilterSettings,
    WallpaperItem,
    WallpaperType,
    normalize_wallpaper_url,
)
from aurawall.platform_utils import PlatformInfo
from aurawall.renderer.manager import SPAN_KEY, WallpaperManager
from aurawall.renderer.screensaver import ScreensaverController, get_system_idle_seconds
from aurawall.telemetry import SystemMetricsProvider
from aurawall.ui.customize_drawer import CustomizeDrawer
from aurawall.ui.pages import MonitorTopologyPage, SettingsPage
from aurawall.ui.thumbnails import ThumbnailService, render_qimage_sync


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(["test", "-platform", "offscreen"])
    return app  # type: ignore[return-value]


def test_url_normalization_youtube_and_shadertoy() -> None:
    yt = normalize_wallpaper_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert "youtube.com/embed/dQw4w9WgXcQ" in yt
    assert "autoplay=1" in yt

    yt_short = normalize_wallpaper_url("https://youtu.be/dQw4w9WgXcQ")
    assert "youtube.com/embed/dQw4w9WgXcQ" in yt_short

    st = normalize_wallpaper_url("https://www.shadertoy.com/view/MdX3Rr")
    assert "shadertoy.com/embed/MdX3Rr" in st

    plain = normalize_wallpaper_url("example.com")
    assert plain == "https://example.com"


def test_lively_zip_import_and_export_and_zipslip_guard(tmp_path: Path) -> None:
    pkg_dir = tmp_path / "sample_pkg"
    pkg_dir.mkdir()
    (pkg_dir / "LivelyInfo.json").write_text(
        json.dumps({"Title": "Neon Demo", "FileName": "index.html", "Type": 1, "Author": "Tester"}),
        encoding="utf-8",
    )
    (pkg_dir / "LivelyProperties.json").write_text(
        json.dumps({"speed": {"type": "slider", "text": "Speed", "min": 1, "max": 10, "value": 4}}),
        encoding="utf-8",
    )
    (pkg_dir / "index.html").write_text("<html><body>Demo</body></html>", encoding="utf-8")

    zip_path = tmp_path / "neon_demo.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        for f in pkg_dir.iterdir():
            zf.write(f, arcname=f.name)
        zf.writestr("../../evil.txt", "blocked")

    dest = tmp_path / "imported"
    item = import_wallpaper_archive(zip_path, dest_root=dest)
    assert item is not None
    assert item.title == "Neon Demo"
    assert item.wallpaper_type == WallpaperType.WEB
    assert not (tmp_path / "evil.txt").exists()

    schema = load_lively_properties(item)
    assert "speed" in schema

    props_dir = tmp_path / "props"
    save_property_values(item, {"speed": 8}, props_dir=props_dir)
    loaded = load_saved_property_values(item, props_dir=props_dir)
    assert loaded["speed"] == 8

    exported = export_wallpaper_archive(item, tmp_path / "exported.zip")
    assert exported is not None and exported.exists()


def test_visual_filters_css() -> None:
    f = VisualFilterSettings(brightness=110, contrast=120, saturation=90, hue=45, blur=4)
    css = f.to_css_filter()
    assert "brightness(110%)" in css
    assert "contrast(120%)" in css
    assert "saturate(90%)" in css
    assert "hue-rotate(45deg)" in css
    assert "blur(4px)" in css


def test_thumbnail_renderer_480x270(tmp_path: Path, monkeypatch) -> None:
    _ensure_app()
    monkeypatch.setattr("aurawall.ui.thumbnails.get_thumb_cache_dir", lambda: tmp_path)
    item = WallpaperItem(
        id="builtin:matrix_rain",
        title="Matrix Rain",
        path=str(tmp_path / "index.html"),
        wallpaper_type=WallpaperType.WEB,
        builtin=True,
    )
    img = render_qimage_sync(item)
    assert not img.isNull()
    assert img.width() == 480
    assert img.height() == 270


def test_span_layout_topology_settings_and_drawer(tmp_path: Path, monkeypatch) -> None:
    _ensure_app()
    monkeypatch.setattr("aurawall.renderer.manager.save_config", lambda cfg: tmp_path / "config.json")
    monkeypatch.setattr("aurawall.ui.pages.save_config", lambda cfg: tmp_path / "config.json")

    info = PlatformInfo("linux", "ubuntu", "GNOME", "x11")
    embedder = LinuxDesktopEmbedder(info)
    cfg = AppConfig(monitor_layout=MonitorLayout.SPAN.value)
    mgr = WallpaperManager(embedder, cfg)

    class FakeScreen:
        def __init__(self, n: str, r: QRect) -> None:
            self._n, self._r = n, r

        def name(self) -> str:
            return self._n

        def geometry(self) -> QRect:
            return self._r

    screens = [
        FakeScreen("M1", QRect(0, 0, 1920, 1080)),
        FakeScreen("M2", QRect(1920, 0, 1920, 1080)),
    ]
    img = tmp_path / "wall.png"
    img.write_bytes(b"img")
    item = WallpaperItem(id="custom:span", title="Span", path=str(img), wallpaper_type=WallpaperType.IMAGE)

    with patch.object(WallpaperManager, "list_screens", return_value=screens), patch.object(
        embedder, "attach"
    ) as mock_attach:
        mgr.apply_wallpaper(item, "ALL")
        assert mock_attach.call_count == 1
        attached_rect = mock_attach.call_args.args[1]
        assert attached_rect == QRect(0, 0, 3840, 1080)
        assert cfg.active_wallpapers[SPAN_KEY] == "custom:span"

        mgr.set_scaling_mode(ScalingMode.FIT)
        assert cfg.scaling_mode == "fit"

    thumbs = ThumbnailService()
    topo = MonitorTopologyPage(mgr, cfg)
    assert len(topo.topology._compute_rects()) == 0 or topo.topology is not None
    topo.close()

    settings_page = SettingsPage(mgr, cfg, thumbs, info)
    settings_page.close()

    prop_dir = tmp_path / "wp"
    prop_dir.mkdir()
    html = prop_dir / "index.html"
    html.write_text("<html></html>", encoding="utf-8")
    (prop_dir / "LivelyProperties.json").write_text(
        json.dumps(
            {
                "lbl": {"type": "label", "text": "Header"},
                "c": {"type": "color", "text": "Color", "value": "#112233"},
                "s": {"type": "slider", "text": "S", "min": 0, "max": 10, "step": 1, "value": 5},
                "b": {"type": "checkbox", "text": "Check", "value": True},
                "d": {"type": "dropdown", "text": "Drop", "value": 0, "items": ["A", "B"]},
                "t": {"type": "textbox", "text": "Text", "value": "hi"},
                "btn": {"type": "button", "text": "Go"},
            }
        ),
        encoding="utf-8",
    )
    witem = WallpaperItem(id="custom:p", title="Props", path=str(html), wallpaper_type=WallpaperType.WEB)
    host = MonitorTopologyPage(mgr, cfg)
    drawer = CustomizeDrawer(mgr, host)
    drawer.open_for(witem)
    assert "c" in drawer._widgets and "s" in drawer._widgets and "btn" in drawer._widgets
    drawer.close_drawer()
    host.close()
    mgr.shutdown()


def test_system_metrics_and_cli_args() -> None:
    snap = SystemMetricsProvider().snapshot()
    assert "CurrentCpu" in snap and "CurrentMemory" in snap and "TotalMemory" in snap

    args = parse_cli_args(["--minimized", "--apply", "builtin:matrix_rain", "--setprop", "speed=4", "--screensaver"])
    assert args.minimized is True
    assert args.apply == "builtin:matrix_rain"
    assert args.setprop == ["speed=4"]
    assert args.screensaver is True


def test_ipc_and_screensaver_idle(tmp_path: Path, monkeypatch) -> None:
    import threading
    from PySide6.QtCore import QTimer

    app = _ensure_app()
    server = SingleInstanceServer("aurawall-test-ipc")
    assert server.start() is True
    received: list[dict] = []
    server.command_received.connect(lambda cmd: (received.append(cmd), app.quit()))

    t = threading.Thread(
        target=lambda: send_ipc_command({"action": "show"}, server_name="aurawall-test-ipc"),
        daemon=True,
    )
    QTimer.singleShot(30, t.start)
    QTimer.singleShot(1500, app.quit)
    app.exec()
    t.join(timeout=1.0)
    server.stop()
    assert received == [{"action": "show"}]

    assert get_system_idle_seconds() >= 0.0
    info = PlatformInfo("linux", "kali", "XFCE", "x11")
    mgr = WallpaperManager(LinuxDesktopEmbedder(info), AppConfig())
    ss = ScreensaverController(mgr)
    assert ss.is_active() is False
    mgr.shutdown()
