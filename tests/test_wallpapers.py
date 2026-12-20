from pathlib import Path

from aurawall.config import discover_builtin_wallpapers, load_lively_properties
from aurawall.models import WallpaperType


def test_builtin_wallpapers_discovered() -> None:
    items = discover_builtin_wallpapers()
    ids = {it.id for it in items}
    assert "builtin:nova_3d_reactor" in ids
    assert "builtin:mastery_hacker" in ids
    assert "builtin:phantom_breach" in ids
    assert "builtin:matrix_rain" in ids
    assert "builtin:aurora_waves" not in ids
    assert "builtin:cyber_grid" not in ids
    assert "builtin:solar_horizon" not in ids
    assert "builtin:system_hud" in ids
    assert "builtin:fluid_particles" in ids
    assert "builtin:neon_orbital_3d" in ids
    assert "builtin:cyberpunk_rain" in ids
    for item in items:
        assert item.wallpaper_type == WallpaperType.WEB
        assert Path(item.path).exists()
        props = load_lively_properties(item)
        assert len(props) >= 3
