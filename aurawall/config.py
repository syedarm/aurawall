"""Persistent configuration, LivelyInfo/LivelyProperties parsing, and .zip import/export."""

from __future__ import annotations

import json
import os
import shutil
import sys
import uuid
import zipfile
from pathlib import Path
from typing import Any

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


def get_media_cache_dir(sub: str = "") -> Path:
    """Return an unvirtualized media/thumbnail cache dir accessible to subprocesses (e.g. ffmpeg)."""
    if sys.platform == "win32":
        import tempfile

        base = Path(tempfile.gettempdir()) / "aurawall_cache"
    else:
        xdg_cache = os.environ.get("XDG_CACHE_HOME")
        base = (Path(xdg_cache) if xdg_cache else (Path.home() / ".cache")) / "aurawall"
    target = base / sub if sub else base
    target.mkdir(parents=True, exist_ok=True)
    return target


def resolve_ffmpeg_exe() -> str | None:
    """Return system ffmpeg or bundled imageio-ffmpeg static executable if installed."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return exe
    except Exception:
        pass
    return None


def get_imported_wallpapers_dir() -> Path:
    return get_config_dir() / "wallpapers"


def get_properties_dir() -> Path:
    return get_config_dir() / "properties"


def get_builtin_wallpapers_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        frozen_dir = Path(sys._MEIPASS) / "aurawall" / "wallpapers"
        if frozen_dir.exists():
            return frozen_dir
    return Path(__file__).resolve().parent / "wallpapers"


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


def _lively_type_to_wallpaper_type(raw_type: str | int | None, entry_path: Path) -> WallpaperType:
    if isinstance(raw_type, int):
        # Lively Wallpaper enum: 0=app, 1=web, 2=webaudio, 3=url, 4=bizhawk, 5=unity, 6=godot, 7=video, 8=gif, 9=videostream, 10=picture
        mapping = {
            1: WallpaperType.WEB,
            2: WallpaperType.WEB,
            3: WallpaperType.URL,
            7: WallpaperType.VIDEO,
            8: WallpaperType.GIF,
            9: WallpaperType.URL,
            10: WallpaperType.IMAGE,
        }
        if raw_type in mapping:
            return mapping[raw_type]
    if isinstance(raw_type, str):
        low = raw_type.lower().strip()
        if low in {"web", "webaudio", "shader"}:
            return WallpaperType.WEB
        if low in {"url", "videostream"}:
            return WallpaperType.URL
        if low == "video":
            return WallpaperType.VIDEO
        if low == "gif":
            return WallpaperType.GIF
        if low in {"picture", "image"}:
            return WallpaperType.IMAGE
    return WallpaperType.from_path(entry_path)


def parse_wallpaper_directory(
    folder: Path,
    item_id: str | None = None,
    builtin: bool = False,
) -> WallpaperItem | None:
    """Parse a folder containing LivelyInfo.json and/or meta.json + index.html."""
    if not folder.is_dir():
        return None

    lively_info_path = folder / "LivelyInfo.json"
    meta_json_path = folder / "meta.json"
    props_path = folder / "LivelyProperties.json"

    title = folder.name.replace("_", " ").replace("-", " ").title()
    author = "AuraWall" if builtin else "Local"
    description = ""
    arguments = ""
    thumbnail = ""
    entry_file = "index.html"
    raw_type: str | int | None = None

    if lively_info_path.exists():
        try:
            info = json.loads(lively_info_path.read_text(encoding="utf-8-sig"))
            title = info.get("Title", title)
            author = info.get("Author", author)
            description = info.get("Desc", description)
            arguments = info.get("Arguments", arguments)
            entry_file = info.get("FileName", entry_file)
            raw_type = info.get("Type")
            thumb = info.get("Thumbnail", "")
            if thumb and (folder / thumb).exists():
                thumbnail = str(folder / thumb)
        except (OSError, json.JSONDecodeError):
            pass
    elif meta_json_path.exists():
        try:
            meta = json.loads(meta_json_path.read_text(encoding="utf-8"))
            title = meta.get("title", title)
            author = meta.get("author", author)
            description = meta.get("description", description)
            arguments = meta.get("arguments", arguments)
        except (OSError, json.JSONDecodeError):
            pass

    if raw_type in {3, 9, "url", "videostream"} or str(entry_file).startswith(("http://", "https://")):
        return WallpaperItem(
            id=item_id or f"custom:{uuid.uuid4().hex[:10]}",
            title=title,
            path=str(entry_file),
            wallpaper_type=WallpaperType.URL,
            author=author,
            description=description,
            thumbnail=thumbnail,
            builtin=builtin,
            arguments=arguments,
            properties_path=str(props_path) if props_path.exists() else "",
        )

    target = folder / entry_file
    if not target.exists():
        fallback = folder / "index.html"
        if not fallback.exists():
            return None
        target = fallback

    wtype = _lively_type_to_wallpaper_type(raw_type, target)
    return WallpaperItem(
        id=item_id or f"custom:{uuid.uuid4().hex[:10]}",
        title=title,
        path=str(target),
        wallpaper_type=wtype,
        author=author,
        description=description,
        thumbnail=thumbnail,
        builtin=builtin,
        arguments=arguments,
        properties_path=str(props_path) if props_path.exists() else "",
    )


def discover_builtin_wallpapers() -> list[WallpaperItem]:
    items: list[WallpaperItem] = []
    root = get_builtin_wallpapers_dir()
    if not root.exists():
        return items

    for entry in sorted(root.iterdir()):
        item = parse_wallpaper_directory(entry, item_id=f"builtin:{entry.name}", builtin=True)
        if item is not None:
            items.append(item)
    priority = {
        "builtin:nova_3d_reactor": 0,
        "builtin:mastery_hacker": 1,
        "builtin:phantom_breach": 2,
        "builtin:neon_orbital_3d": 3,
        "builtin:matrix_rain": 4,
        "builtin:cyberpunk_rain": 5,
    }
    items.sort(key=lambda w: (priority.get(w.id, 99), w.title.lower()))
    return items


def load_all_wallpapers(config: AppConfig) -> list[WallpaperItem]:
    items = discover_builtin_wallpapers()
    seen_ids = {item.id for item in items}
    for raw in config.custom_wallpapers:
        try:
            item = WallpaperItem.from_dict(raw)
        except (KeyError, ValueError):
            continue
        if item.id in seen_ids:
            continue
        if item.wallpaper_type == WallpaperType.URL or Path(item.path).exists():
            if not item.properties_path and item.wallpaper_type != WallpaperType.URL:
                candidate = Path(item.path).parent / "LivelyProperties.json"
                if candidate.exists():
                    item.properties_path = str(candidate)
            items.append(item)
            seen_ids.add(item.id)
    return items


def load_lively_properties(item: WallpaperItem) -> dict[str, dict[str, Any]]:
    """Load LivelyProperties.json schema for a wallpaper, if present."""
    prop_file = Path(item.properties_path) if item.properties_path else (Path(item.path).parent / "LivelyProperties.json")
    if not prop_file.exists():
        return {}
    try:
        data = json.loads(prop_file.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _safe_prop_filename(wallpaper_id: str) -> str:
    return wallpaper_id.replace(":", "_").replace("/", "_").replace("\\", "_") + ".json"


def load_saved_property_values(
    item: WallpaperItem,
    props_dir: Path | None = None,
) -> dict[str, Any]:
    """Load user-customized property overrides merged over schema defaults."""
    schema = load_lively_properties(item)
    defaults = {k: v.get("value") for k, v in schema.items() if isinstance(v, dict) and "value" in v}

    base_dir = props_dir or get_properties_dir()
    save_file = base_dir / _safe_prop_filename(item.id)
    if not save_file.exists():
        return defaults
    try:
        saved = json.loads(save_file.read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            defaults.update(saved)
    except (OSError, json.JSONDecodeError):
        pass
    return defaults


def save_property_values(
    item: WallpaperItem,
    values: dict[str, Any],
    props_dir: Path | None = None,
) -> Path:
    base_dir = props_dir or get_properties_dir()
    base_dir.mkdir(parents=True, exist_ok=True)
    save_file = base_dir / _safe_prop_filename(item.id)
    save_file.write_text(json.dumps(values, indent=2), encoding="utf-8")
    return save_file


def import_wallpaper_archive(
    archive_path: Path,
    dest_root: Path | None = None,
) -> WallpaperItem | None:
    """Safely extract a .zip / .lively wallpaper package and return a WallpaperItem."""
    if not archive_path.exists() or not zipfile.is_zipfile(archive_path):
        return None

    target_root = (dest_root or get_imported_wallpapers_dir()) / f"{archive_path.stem}_{uuid.uuid4().hex[:6]}"
    target_root.mkdir(parents=True, exist_ok=True)
    root_resolved = target_root.resolve()

    with zipfile.ZipFile(archive_path, "r") as zf:
        for member in zf.infolist():
            member_path = (target_root / member.filename).resolve()
            if not str(member_path).startswith(str(root_resolved)):
                continue  # Prevent zip-slip traversal
            if member.is_dir():
                member_path.mkdir(parents=True, exist_ok=True)
            else:
                member_path.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member) as src, open(member_path, "wb") as dst:
                    shutil.copyfileobj(src, dst)

    # Handle archives that wrap everything in one top-level folder
    candidate_dir = target_root
    children = [p for p in target_root.iterdir() if p.name != "__MACOSX"]
    if len(children) == 1 and children[0].is_dir():
        if (children[0] / "LivelyInfo.json").exists() or (children[0] / "index.html").exists():
            candidate_dir = children[0]

    item = parse_wallpaper_directory(candidate_dir, builtin=False)
    if item is not None:
        return item

    # Fallback: find first supported media file inside archive
    for f in sorted(target_root.rglob("*")):
        if f.is_file() and WallpaperType.from_path(f) != WallpaperType.UNKNOWN:
            return WallpaperItem(
                id=f"custom:{uuid.uuid4().hex[:10]}",
                title=archive_path.stem.replace("_", " ").replace("-", " ").title(),
                path=str(f),
                wallpaper_type=WallpaperType.from_path(f),
                author="Imported",
                description=f"Imported from {archive_path.name}",
                builtin=False,
            )
    return None


def export_wallpaper_archive(item: WallpaperItem, out_zip: Path) -> Path | None:
    """Export a wallpaper folder (or single file) as a Lively-compatible .zip package."""
    src = Path(item.path)
    if item.wallpaper_type == WallpaperType.URL or not src.exists():
        return None

    out_zip.parent.mkdir(parents=True, exist_ok=True)
    source_dir = src.parent if src.name == "index.html" or (src.parent / "LivelyInfo.json").exists() else None
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if source_dir is not None:
            for file in source_dir.rglob("*"):
                if file.is_file():
                    zf.write(file, arcname=file.relative_to(source_dir))
        else:
            zf.write(src, arcname=src.name)
            info = {
                "AppVersion": "1.0.0",
                "Title": item.title,
                "Desc": item.description,
                "Author": item.author,
                "FileName": src.name,
                "Type": item.wallpaper_type.value,
            }
            zf.writestr("LivelyInfo.json", json.dumps(info, indent=2))
    return out_zip


def set_autostart(enabled: bool) -> bool:
    """Enable or disable launch on OS login (Windows Registry / Linux XDG autostart)."""
    if sys.platform == "win32":
        try:
            import winreg

            key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
                if enabled:
                    if getattr(sys, "frozen", False):
                        cmd = f'"{sys.executable}" --minimized'
                    else:
                        main_py = Path(__file__).resolve().parent.parent / "main.py"
                        cmd = f'"{sys.executable}" "{main_py}" --minimized'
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
                exec_cmd = f'"{sys.executable}" "{main_py}" --minimized'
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
