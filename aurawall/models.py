"""Data models for AuraWall (Lively Wallpaper compatible)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse


class WallpaperType(str, Enum):
    VIDEO = "video"
    GIF = "gif"
    WEB = "web"
    URL = "url"
    IMAGE = "image"
    UNKNOWN = "unknown"

    @classmethod
    def from_path(cls, path: Path) -> "WallpaperType":
        suffix = path.suffix.lower()
        if path.is_dir():
            if (path / "LivelyInfo.json").exists() or (path / "index.html").exists():
                return cls.WEB
            return cls.UNKNOWN
        if suffix in {".mp4", ".webm", ".mkv", ".avi", ".mov", ".m4v", ".wmv"}:
            return cls.VIDEO
        if suffix in {".gif", ".webp"}:
            return cls.GIF
        if suffix in {".html", ".htm"}:
            return cls.WEB
        if suffix in {".png", ".jpg", ".jpeg", ".bmp"}:
            return cls.IMAGE
        return cls.UNKNOWN


class MonitorLayout(str, Enum):
    PER_DISPLAY = "per_display"
    DUPLICATE = "duplicate"
    SPAN = "span"


class ScalingMode(str, Enum):
    FILL = "fill"       # KeepAspectRatioByExpanding (cover)
    FIT = "fit"         # KeepAspectRatio (contain)
    STRETCH = "stretch" # IgnoreAspectRatio


def normalize_wallpaper_url(raw_url: str) -> str:
    """Convert YouTube / Shadertoy / web URLs into embed-friendly wallpaper URLs."""
    url = raw_url.strip()
    if not url:
        return url
    if "://" not in url:
        url = "https://" + url

    parsed = urlparse(url)
    host = parsed.netloc.lower()

    # YouTube -> autoplay muted loop embed URL
    if "youtube.com" in host and parsed.path == "/watch":
        vid = parse_qs(parsed.query).get("v", [""])[0]
        if vid:
            return f"https://www.youtube.com/embed/{vid}?autoplay=1&mute=1&loop=1&playlist={vid}&controls=0&rel=0"
    if "youtu.be" in host:
        vid = parsed.path.strip("/").split("/")[0]
        if vid:
            return f"https://www.youtube.com/embed/{vid}?autoplay=1&mute=1&loop=1&playlist={vid}&controls=0&rel=0"

    # Shadertoy -> clean embed URL
    if "shadertoy.com" in host and parsed.path.startswith("/view/"):
        sid = parsed.path.split("/view/", 1)[1].strip("/").split("/")[0]
        if sid:
            return f"https://www.shadertoy.com/embed/{sid}?gui=false&paused=false&muted=true"

    return url


@dataclass
class VisualFilterSettings:
    brightness: int = 100   # 20..200 (%)
    contrast: int = 100     # 20..200 (%)
    saturation: int = 100   # 0..200 (%)
    hue: int = 0            # 0..360 (deg)
    blur: int = 0           # 0..30 (px)

    def to_dict(self) -> dict[str, int]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "VisualFilterSettings":
        if not data:
            return cls()
        return cls(
            brightness=int(data.get("brightness", 100)),
            contrast=int(data.get("contrast", 100)),
            saturation=int(data.get("saturation", 100)),
            hue=int(data.get("hue", 0)),
            blur=int(data.get("blur", 0)),
        )

    def to_css_filter(self) -> str:
        return (
            f"brightness({self.brightness}%) "
            f"contrast({self.contrast}%) "
            f"saturate({self.saturation}%) "
            f"hue-rotate({self.hue}deg) "
            f"blur({self.blur}px)"
        )


@dataclass
class WallpaperItem:
    id: str
    title: str
    path: str
    wallpaper_type: WallpaperType
    author: str = "Local"
    description: str = ""
    thumbnail: str = ""
    builtin: bool = False
    arguments: str = ""
    properties_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["wallpaper_type"] = self.wallpaper_type.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "WallpaperItem":
        wtype = WallpaperType(data.get("wallpaper_type", "unknown"))
        return cls(
            id=data["id"],
            title=data["title"],
            path=data["path"],
            wallpaper_type=wtype,
            author=data.get("author", "Local"),
            description=data.get("description", ""),
            thumbnail=data.get("thumbnail", ""),
            builtin=bool(data.get("builtin", False)),
            arguments=str(data.get("arguments", "")),
            properties_path=str(data.get("properties_path", "")),
        )


@dataclass
class AppConfig:
    active_wallpapers: dict[str, str] = field(default_factory=dict)  # monitor_name or "__SPAN__" -> id
    monitor_layout: str = MonitorLayout.PER_DISPLAY.value
    scaling_mode: str = ScalingMode.FILL.value
    volume: int = 0  # 0..100
    playback_speed: float = 1.0
    pause_on_fullscreen: bool = True
    pause_on_maximized: bool = False
    pause_on_battery: bool = True
    pause_on_remote: bool = True
    mouse_interaction: bool = False
    enable_audio_reactive: bool = True
    enable_system_stats: bool = True
    autostart: bool = False
    start_minimized: bool = False
    screensaver_enabled: bool = False
    screensaver_idle_minutes: int = 5
    screensaver_wallpaper_id: str = ""
    visual_filters: dict[str, Any] = field(default_factory=lambda: VisualFilterSettings().to_dict())
    custom_wallpapers: list[dict[str, Any]] = field(default_factory=list)

    def get_filters(self) -> VisualFilterSettings:
        return VisualFilterSettings.from_dict(self.visual_filters)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppConfig":
        return cls(
            active_wallpapers=dict(data.get("active_wallpapers", {})),
            monitor_layout=str(data.get("monitor_layout", MonitorLayout.PER_DISPLAY.value)),
            scaling_mode=str(data.get("scaling_mode", ScalingMode.FILL.value)),
            volume=int(data.get("volume", 0)),
            playback_speed=float(data.get("playback_speed", 1.0)),
            pause_on_fullscreen=bool(data.get("pause_on_fullscreen", True)),
            pause_on_maximized=bool(data.get("pause_on_maximized", False)),
            pause_on_battery=bool(data.get("pause_on_battery", True)),
            pause_on_remote=bool(data.get("pause_on_remote", True)),
            mouse_interaction=bool(data.get("mouse_interaction", False)),
            enable_audio_reactive=bool(data.get("enable_audio_reactive", True)),
            enable_system_stats=bool(data.get("enable_system_stats", True)),
            autostart=bool(data.get("autostart", False)),
            start_minimized=bool(data.get("start_minimized", False)),
            screensaver_enabled=bool(data.get("screensaver_enabled", False)),
            screensaver_idle_minutes=int(data.get("screensaver_idle_minutes", 5)),
            screensaver_wallpaper_id=str(data.get("screensaver_wallpaper_id", "")),
            visual_filters=dict(data.get("visual_filters", VisualFilterSettings().to_dict())),
            custom_wallpapers=list(data.get("custom_wallpapers", [])),
        )
