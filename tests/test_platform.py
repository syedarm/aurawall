from pathlib import Path

from aurawall.models import WallpaperType
from aurawall.platform_utils import PlatformInfo, _read_os_release_id, detect_platform


def test_detect_platform_returns_valid_info() -> None:
    info = detect_platform()
    assert isinstance(info, PlatformInfo)
    assert info.os_name in {"windows", "linux", "darwin"}


def test_read_os_release_id_parses_distros(tmp_path: Path) -> None:
    for distro in ("kali", "ubuntu", "linuxmint"):
        f = tmp_path / f"os-release-{distro}"
        f.write_text(f'PRETTY_NAME="Test"\nID={distro}\n', encoding="utf-8")
        assert _read_os_release_id(f) == distro


def test_wallpaper_type_detection(tmp_path: Path) -> None:
    assert WallpaperType.from_path(Path("clip.mp4")) == WallpaperType.VIDEO
    assert WallpaperType.from_path(Path("clip.webm")) == WallpaperType.VIDEO
    assert WallpaperType.from_path(Path("anim.gif")) == WallpaperType.GIF
    assert WallpaperType.from_path(Path("scene.html")) == WallpaperType.WEB
    assert WallpaperType.from_path(Path("photo.png")) == WallpaperType.IMAGE
    assert WallpaperType.from_path(Path("notes.txt")) == WallpaperType.UNKNOWN

    web_dir = tmp_path / "web_scene"
    web_dir.mkdir()
    (web_dir / "index.html").write_text("<html></html>", encoding="utf-8")
    assert WallpaperType.from_path(web_dir) == WallpaperType.WEB
