from pathlib import Path

from aurawall.config import discover_builtin_wallpapers, load_lively_properties
from aurawall.models import WallpaperType


def test_builtin_wallpapers_discovered() -> None:
    items = discover_builtin_wallpapers()
    ids = {it.id for it in items}
    assert "builtin:matrix_rain" in ids
    assert "builtin:aurora_waves" in ids
    assert "builtin:cyber_grid" in ids
    assert "builtin:system_hud" in ids
    assert "builtin:fluid_particles" in ids
    for item in items:
        assert item.wallpaper_type == WallpaperType.WEB
        assert Path(item.path).exists()
        props = load_lively_properties(item)
        assert len(props) >= 4
