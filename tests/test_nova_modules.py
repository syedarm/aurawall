from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from aurawall.backends.linux_de_adapters import set_native_static_wallpaper
from aurawall.backends.linux_desktop import LinuxDesktopEmbedder
from aurawall.database import LibraryDatabase, extract_media_metadata
from aurawall.diagnostics import apply_render_mode_env, run_system_audit
from aurawall.models import AppConfig, ScheduleRule, WallpaperItem, WallpaperType
from aurawall.platform_utils import PlatformInfo
from aurawall.providers import build_wallhaven_search_url, parse_wallhaven_response
from aurawall.renderer.manager import WallpaperManager
from aurawall.scheduler import WallpaperScheduler, current_day_phase
from aurawall.studio import StudioProjectSpec, build_studio_wallpaper
from aurawall.ui.main_window import MainWindow
from aurawall.ui.nova_pages import WallpaperDetailsDialog
from aurawall.ui.thumbnails import ThumbnailService


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(["test", "-platform", "offscreen"])
    return app  # type: ignore[return-value]


def test_sqlite_database_favorites_collections_and_diagnostics(tmp_path: Path) -> None:
    _ensure_app()
    db = LibraryDatabase(tmp_path / "lib.db")
    img = tmp_path / "sample.png"
    from PySide6.QtGui import QColor, QImage

    qimg = QImage(32, 18, QImage.Format.Format_RGB32)
    qimg.fill(QColor("#11AAEE"))
    assert qimg.save(str(img), "PNG")

    meta = extract_media_metadata(img, WallpaperType.IMAGE)
    assert meta["resolution"] == "32x18"
    assert meta["file_size"] > 0
    assert meta["dominant_color"].startswith("#")

    it1 = WallpaperItem(
        id="custom:img1",
        title="Cyan Pic",
        path=str(img),
        wallpaper_type=WallpaperType.IMAGE,
        resolution=meta["resolution"],
        file_size=meta["file_size"],
        dominant_color=meta["dominant_color"],
    )
    it2 = WallpaperItem(
        id="custom:missing",
        title="Broken Pic",
        path=str(tmp_path / "deleted.png"),
        wallpaper_type=WallpaperType.IMAGE,
    )
    db.sync_items([it1, it2])
    db.update_file_metadata(it1.id, meta)
    db.mark_used(it1.id)
    assert db.recent_ids(5) == [it1.id]

    db.set_favorite(it1.id, True)
    assert db.is_favorite(it1.id) is True
    assert it1.id in db.favorite_ids()

    cid = db.create_collection("Kali Setups")
    assert cid > 0
    db.add_to_collection(cid, it1.id)
    assert it1.id in db.collection_wallpaper_ids(cid)

    broken = db.find_broken_items()
    assert any(b["id"] == "custom:missing" for b in broken)


def test_wallhaven_url_and_parser() -> None:
    url = build_wallhaven_search_url(
        query="cyberpunk",
        category="general",
        atleast="1920x1080",
        ratios="16x9",
        colors="#00ffcc",
        sorting="toplist",
    )
    assert "purity=100" in url
    assert "atleast=1920x1080" in url
    assert "colors=00ffcc" in url

    raw = json.dumps(
        {
            "data": [
                {
                    "id": "abc123",
                    "url": "https://wallhaven.cc/w/abc123",
                    "path": "https://w.wallhaven.cc/full/ab/wallhaven-abc123.jpg",
                    "resolution": "3840x2160",
                    "ratio": "1.78",
                    "file_size": 2048000,
                    "category": "general",
                    "colors": ["#112233"],
                    "thumbs": {"large": "https://th.wallhaven.cc/lg/ab/abc123.jpg"},
                }
            ]
        }
    ).encode("utf-8")
    items = parse_wallhaven_response(raw)
    assert len(items) == 1
    assert items[0].resolution == "3840x2160"
    assert items[0].provider == "Wallhaven"


def test_scheduler_and_studio_builder(tmp_path: Path) -> None:
    _ensure_app()
    db = LibraryDatabase(tmp_path / "sch.db")
    cfg = AppConfig(scheduler_enabled=True)
    sched = WallpaperScheduler(cfg, db)
    phase = current_day_phase(13)
    assert phase == "day"

    rule = ScheduleRule(
        id="r1",
        name="Current Phase",
        mode="day_phase",
        wallpaper_id="builtin:neon_orbital_3d",
        day_phase=current_day_phase(),
        enabled=True,
    )
    db.save_schedule(rule)
    picked = sched.evaluate_now(force=True)
    assert picked == "builtin:neon_orbital_3d"
    sched.stop()

    studio_item = build_studio_wallpaper(
        StudioProjectSpec(title="Neon Test", particle_effect="fireflies", show_clock=True),
        out_root=tmp_path / "studio",
    )
    assert studio_item.wallpaper_type == WallpaperType.WEB
    assert Path(studio_item.path).exists()
    assert Path(studio_item.properties_path).exists()


def test_diagnostics_and_linux_de_adapter(tmp_path: Path, monkeypatch) -> None:
    rep = run_system_audit()
    md = rep.to_markdown()
    assert "NOVA Wallpaper" in md
    assert len(rep.entries) >= 1

    apply_render_mode_env("low_resource")

    img = tmp_path / "bg.jpg"
    img.write_bytes(b"img")
    monkeypatch.setattr("aurawall.backends.linux_de_adapters.shutil.which", lambda t: "/usr/bin/xfconf-query" if t == "xfconf-query" else None)
    monkeypatch.setattr("aurawall.backends.linux_de_adapters.backup_xfce_wallpapers", lambda: {})
    monkeypatch.setattr(
        "aurawall.backends.linux_de_adapters.subprocess.check_output",
        lambda *a, **kw: "/backdrop/screen0/monitor0/workspace0/last-image\n",
    )
    calls = []
    monkeypatch.setattr("aurawall.backends.linux_de_adapters.subprocess.run", lambda cmd, **kw: calls.append(cmd))

    kali = PlatformInfo("linux", "kali", "XFCE", "x11")
    ok, msg = set_native_static_wallpaper(img, kali)
    assert ok is True
    assert "xfconf-query" in msg
    assert len(calls) == 1


def test_nova_8_page_mainwindow_and_details(tmp_path: Path, monkeypatch) -> None:
    _ensure_app()
    monkeypatch.setattr("aurawall.ui.main_window.save_config", lambda cfg: tmp_path / "config.json")
    monkeypatch.setattr("aurawall.renderer.manager.save_config", lambda cfg: tmp_path / "config.json")

    info = PlatformInfo("linux", "kali", "XFCE", "x11")
    embedder = LinuxDesktopEmbedder(info)
    cfg = AppConfig()
    db = LibraryDatabase(tmp_path / "ui.db")
    mgr = WallpaperManager(embedder, cfg)

    with patch.object(WallpaperManager, "list_screens", return_value=[]):
        win = MainWindow(mgr, cfg, info, db=db)
        assert win.stack.count() == 8
        for idx in range(8):
            win._switch_page(idx)
            assert win.stack.currentIndex() == idx

        w = win.library[0]
        dlg = WallpaperDetailsDialog(w, db, ThumbnailService())
        dlg.close()

        mgr.shutdown()
        win.scheduler.stop()
        win.force_close()
