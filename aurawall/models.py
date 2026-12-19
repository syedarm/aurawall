"""Data models for AuraWall."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path
from typing import Any


class WallpaperType(str, Enum):
    VIDEO = "video"
    GIF = "gif"
    WEB = "web"
    IMAGE = "image"
    UNKNOWN = "unknown"

    @classmethod
    def from_path(cls, path: Path) -> "WallpaperType":
        suffix = path.suffix.lower()
        if path.is_dir():
            if (path / "index.html").exists():
                return cls.WEB
            return cls.UNKNOWN
        if suffix in {".mp4", ".webm", ".mkv", ".avi", ".mov", ".m4v"}:
            return cls.VIDEO
        if suffix in {".gif", ".webp"}:
            return cls.GIF
        if suffix in {".html", ".htm"}:
            return cls.WEB
        if suffix in {".png", ".jpg", ".jpeg", ".bmp"}:
            return cls.IMAGE
        return cls.UNKNOWN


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
        )


@dataclass
class AppConfig:
    active_wallpapers: dict[str, str] = field(default_factory=dict)  # monitor_name -> wallpaper_id
    volume: int = 0  # 0..100, muted by default like Lively
    playback_speed: float = 1.0
    pause_on_fullscreen: bool = True
    autostart: bool = False
    start_minimized: bool = False
    custom_wallpapers: list[dict[str, Any]] = field(default_factory=list)
    linux_backend_preference: str = "auto"  # auto | x11 | wayland

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppConfig":
        return cls(
            active_wallpapers=dict(data.get("active_wallpapers", {})),
            volume=int(data.get("volume", 0)),
            playback_speed=float(data.get("playback_speed", 1.0)),
            pause_on_fullscreen=bool(data.get("pause_on_fullscreen", True)),
            autostart=bool(data.get("autostart", False)),
            start_minimized=bool(data.get("start_minimized", False)),
            custom_wallpapers=list(data.get("custom_wallpapers", [])),
            linux_backend_preference=str(data.get("linux_backend_preference", "auto")),
        )
