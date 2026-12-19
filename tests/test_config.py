from pathlib import Path

from aurawall.config import load_all_wallpapers, load_config, save_config
from aurawall.models import AppConfig, WallpaperItem, WallpaperType


def test_config_roundtrip(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg = AppConfig(
        active_wallpapers={"DISPLAY1": "builtin:matrix_rain"},
        volume=25,
        playback_speed=1.5,
        pause_on_fullscreen=False,
        custom_wallpapers=[
            WallpaperItem(
                id="custom:abc",
                title="Test Video",
                path=str(tmp_path / "demo.mp4"),
                wallpaper_type=WallpaperType.VIDEO,
            ).to_dict()
        ],
    )
    save_config(cfg, cfg_path)
    loaded = load_config(cfg_path)

    assert loaded.active_wallpapers == {"DISPLAY1": "builtin:matrix_rain"}
    assert loaded.volume == 25
    assert loaded.playback_speed == 1.5
    assert loaded.pause_on_fullscreen is False
    assert len(loaded.custom_wallpapers) == 1


def test_load_all_wallpapers_filters_missing_custom_files(tmp_path: Path) -> None:
    existing = tmp_path / "present.mp4"
    existing.write_bytes(b"fake")
    missing = tmp_path / "missing.mp4"

    cfg = AppConfig(
        custom_wallpapers=[
            WallpaperItem(
                id="custom:present",
                title="Present",
                path=str(existing),
                wallpaper_type=WallpaperType.VIDEO,
            ).to_dict(),
            WallpaperItem(
                id="custom:missing",
                title="Missing",
                path=str(missing),
                wallpaper_type=WallpaperType.VIDEO,
            ).to_dict(),
        ]
    )
    items = load_all_wallpapers(cfg)
    ids = {it.id for it in items}
    assert "custom:present" in ids
    assert "custom:missing" not in ids
