"""Native Linux static wallpaper adapters for XFCE (Kali), Cinnamon (Mint), GNOME, KDE, and MATE."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys

from aurawall.config import get_config_dir
from aurawall.platform_utils import PlatformInfo, detect_platform


def _backup_file() -> Path:
    return get_config_dir() / "linux_static_backup.json"


def backup_xfce_wallpapers() -> dict[str, str]:
    """Read current XFCE xfce4-desktop last-image properties without altering anything."""
    if not shutil.which("xfconf-query"):
        return {}
    try:
        props = subprocess.check_output(
            ["xfconf-query", "-c", "xfce4-desktop", "-l"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=3.0,
        ).splitlines()
    except (OSError, subprocess.SubprocessError):
        return {}

    img_props = [p.strip() for p in props if p.strip().endswith("/last-image")]
    backup: dict[str, str] = {}
    for prop in img_props:
        try:
            val = subprocess.check_output(
                ["xfconf-query", "-c", "xfce4-desktop", "-p", prop],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=2.0,
            ).strip()
            backup[prop] = val
        except (OSError, subprocess.SubprocessError):
            pass

    if backup and not _backup_file().exists():
        _backup_file().parent.mkdir(parents=True, exist_ok=True)
        _backup_file().write_text(json.dumps(backup, indent=2), encoding="utf-8")
    return backup


def set_native_static_wallpaper(image_path: Path, platform_info: PlatformInfo | None = None) -> tuple[bool, str]:
    """Set a static wallpaper natively using the active OS / Linux DE interface."""
    if not image_path.exists():
        return False, f"Image not found: {image_path}"

    info = platform_info or detect_platform()
    if info.is_windows:
        import ctypes

        ok = bool(ctypes.windll.user32.SystemParametersInfoW(0x0014, 0, str(image_path.resolve()), 0x0003))
        return ok, "Windows SystemParametersInfoW" if ok else "Windows wallpaper API failed"

    de = info.desktop_env.lower()
    abs_path = str(image_path.resolve())
    file_uri = image_path.resolve().as_uri()

    # 1. XFCE (Kali Linux)
    if "xfce" in de and shutil.which("xfconf-query"):
        backup_xfce_wallpapers()
        try:
            props = subprocess.check_output(
                ["xfconf-query", "-c", "xfce4-desktop", "-l"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=3.0,
            ).splitlines()
            targets = [p.strip() for p in props if p.strip().endswith("/last-image")]
            if not targets:
                targets = ["/backdrop/screen0/monitor0/workspace0/last-image"]
            for prop in targets:
                subprocess.run(
                    ["xfconf-query", "-c", "xfce4-desktop", "-p", prop, "-n", "-t", "string", "-s", abs_path],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            return True, f"Applied natively via XFCE xfconf-query ({len(targets)} monitor prop(s))"
        except (OSError, subprocess.SubprocessError) as exc:
            return False, f"xfconf-query failed: {exc}"

    # 2. Cinnamon (Linux Mint)
    if "cinnamon" in de and shutil.which("gsettings"):
        subprocess.run(
            ["gsettings", "set", "org.cinnamon.desktop.background", "picture-uri", file_uri],
            check=False,
        )
        return True, "Applied natively via Cinnamon gsettings"

    # 3. GNOME / Ubuntu
    if "gnome" in de and shutil.which("gsettings"):
        subprocess.run(
            ["gsettings", "set", "org.gnome.desktop.background", "picture-uri", file_uri],
            check=False,
        )
        subprocess.run(
            ["gsettings", "set", "org.gnome.desktop.background", "picture-uri-dark", file_uri],
            check=False,
        )
        return True, "Applied natively via GNOME gsettings"

    # 4. MATE
    if "mate" in de and shutil.which("gsettings"):
        subprocess.run(
            ["gsettings", "set", "org.mate.background", "picture-filename", abs_path],
            check=False,
        )
        return True, "Applied natively via MATE gsettings"

    # 5. KDE Plasma
    if "kde" in de or "plasma" in de:
        if shutil.which("plasma-apply-wallpaperimage"):
            subprocess.run(["plasma-apply-wallpaperimage", abs_path], check=False)
            return True, "Applied natively via plasma-apply-wallpaperimage"

    # 6. Generic X11 fallback (feh / nitrogen)
    if shutil.which("feh"):
        subprocess.run(["feh", "--bg-fill", abs_path], check=False)
        return True, "Applied via feh"

    return False, f"No native static wallpaper backend detected for {info.desktop_env}"
