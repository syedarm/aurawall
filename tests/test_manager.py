from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication

from aurawall.backends.base import DesktopEmbedder
from aurawall.models import AppConfig, WallpaperItem, WallpaperType
from aurawall.renderer.manager import WallpaperManager


class FakeEmbedder(DesktopEmbedder):
    def __init__(self) -> None:
        self.attached: list[tuple[str | None, QRect]] = []
        self.detached: int = 0
        self.fullscreen: bool = False

    def attach(
        self,
        window,
        screen_geometry: QRect,
        screen_name: str | None = None,
        mouse_interaction: bool = False,
    ) -> None:
        self.attached.append((screen_name, screen_geometry))

    def detach(self, window) -> None:
        self.detached += 1
        window.close()

    def is_fullscreen_app_active(self) -> bool:
        return self.fullscreen


class FakeScreen:
    def __init__(self, name: str, rect: QRect) -> None:
        self._name = name
        self._rect = rect

    def name(self) -> str:
        return self._name

    def geometry(self) -> QRect:
        return self._rect


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(["test", "-platform", "offscreen"])
    return app  # type: ignore[return-value]


def test_manager_apply_pause_and_stop(tmp_path: Path, monkeypatch) -> None:
    _ensure_app()
    monkeypatch.setattr("aurawall.renderer.manager.save_config", lambda cfg: tmp_path / "config.json")

    img = tmp_path / "bg.png"
    img.write_bytes(b"not-a-real-png")
    item = WallpaperItem(
        id="custom:img1",
        title="BG",
        path=str(img),
        wallpaper_type=WallpaperType.IMAGE,
    )

    embedder = FakeEmbedder()
    cfg = AppConfig()
    mgr = WallpaperManager(embedder=embedder, config=cfg)

    screens = [FakeScreen("DISPLAY1", QRect(0, 0, 1920, 1080))]
    with patch.object(WallpaperManager, "list_screens", return_value=screens):
        mgr.apply_wallpaper(item, monitor_name="ALL")
        assert len(embedder.attached) == 1
        assert cfg.active_wallpapers["DISPLAY1"] == "custom:img1"

        mgr.set_manual_pause(True)
        assert mgr.is_paused() is True

        # Strict monitor restore ignores disconnected monitor instead of overwriting DISPLAY1
        cfg.active_wallpapers["HDMI-GONE"] = "custom:img1"
        mgr.restore_saved_wallpapers([item])
        assert "HDMI-GONE" not in cfg.active_wallpapers

        mgr.stop_wallpaper_id("custom:img1")
        assert embedder.detached >= 1
        assert cfg.active_wallpapers == {}
