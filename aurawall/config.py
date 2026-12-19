"""Persistent configuration and wallpaper library discovery."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from aurawall.models import AppConfig, WallpaperItem, WallpaperType


def get_config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "AuraWall"
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg_config) if xdg_config else (Path.home() / ".config")
    return base / "aurawall"


def get_config_path() -> Path:
    return get_config_dir() / "config.json"


def get_builtin_wallpapers_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        frozen_dir = Path(sys._MEIPASS) / "aurawall" / "wallpapers"
        if frozen_dir.exists():
            return frozen_dir
    return Path(__file__).resolve().parent / "wallpapers"


def set_autostart(enabled: bool) -> bool:
    """Enable or disable launch on OS login (Windows Registry / Linux XDG autostart)."""
    if sys.platform == "win32":
        try:
            import winreg

            key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
                if enabled:
                    if getattr(sys, "frozen", False):
                        cmd = f'"{sys.executable}"'
                    else:
                        main_py = Path(__file__).resolve().parent.parent / "main.py"
                        cmd = f'"{sys.executable}" "{main_py}"'
                    winreg.SetValueEx(key, "AuraWall", 0, winreg.REG_SZ, cmd)
                else:
                    try:
                        winreg.DeleteValue(key, "AuraWall")
                    except FileNotFoundError:
                        pass
            return True
        except OSError:
            return False

    if sys.platform.startswith("linux"):
        xdg_config = os.environ.get("XDG_CONFIG_HOME")
        autostart_dir = (Path(xdg_config) if xdg_config else (Path.home() / ".config")) / "autostart"
        desktop_file = autostart_dir / "aurawall.desktop"
        try:
            if enabled:
                autostart_dir.mkdir(parents=True, exist_ok=True)
                main_py = Path(__file__).resolve().parent.parent / "main.py"
                exec_cmd = f'"{sys.executable}" "{main_py}"'
                desktop_file.write_text(
                    "[Desktop Entry]\n"
                    "Type=Application\n"
                    "Name=AuraWall\n"
                    "Comment=Live Wallpaper Engine\n"
                    f"Exec={exec_cmd}\n"
                    "Terminal=false\n"
                    "X-GNOME-Autostart-enabled=true\n",
                    encoding="utf-8",
                )
            elif desktop_file.exists():
                desktop_file.unlink()
            return True
        except OSError:
            return False

    return False


def load_config(config_path: Path | None = None) -> AppConfig:
    path = config_path or get_config_path()
    if not path.exists():
        return AppConfig()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return AppConfig.from_dict(data)
    except (OSError, json.JSONDecodeError, KeyError, ValueError):
        return AppConfig()


def save_config(config: AppConfig, config_path: Path | None = None) -> Path:
    path = config_path or get_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config.to_dict(), indent=2), encoding="utf-8")
    return path


def discover_builtin_wallpapers() -> list[WallpaperItem]:
    items: list[WallpaperItem] = []
    root = get_builtin_wallpapers_dir()
    if not root.exists():
        return items

    for entry in sorted(root.iterdir()):
        if not entry.is_dir():
            continue
        index_html = entry / "index.html"
        meta_json = entry / "meta.json"
        if not index_html.exists():
            continue

        title = entry.name.replace("_", " ").title()
        author = "AuraWall"
        description = ""
        if meta_json.exists():
            try:
                meta = json.loads(meta_json.read_text(encoding="utf-8"))
                title = meta.get("title", title)
                author = meta.get("author", author)
                description = meta.get("description", description)
            except (OSError, json.JSONDecodeError):
                pass

        items.append(
            WallpaperItem(
                id=f"builtin:{entry.name}",
                title=title,
                path=str(index_html),
                wallpaper_type=WallpaperType.WEB,
                author=author,
                description=description,
                builtin=True,
            )
        )
    return items


def load_all_wallpapers(config: AppConfig) -> list[WallpaperItem]:
    items = discover_builtin_wallpapers()
    seen_ids = {item.id for item in items}
    for raw in config.custom_wallpapers:
        try:
            item = WallpaperItem.from_dict(raw)
        except (KeyError, ValueError):
            continue
        if item.id not in seen_ids and Path(item.path).exists():
            items.append(item)
            seen_ids.add(item.id)
    return items
