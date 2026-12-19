"""Platform, distro, and display-server detection helpers."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PlatformInfo:
    os_name: str  # "windows" | "linux" | "darwin"
    distro_id: str  # e.g. "kali", "ubuntu", "linuxmint", "windows"
    desktop_env: str  # e.g. "XFCE", "X-Cinnamon", "GNOME", "KDE", "Windows"
    session_type: str  # "windows" | "x11" | "wayland" | "unknown"

    @property
    def is_windows(self) -> bool:
        return self.os_name == "windows"

    @property
    def is_linux(self) -> bool:
        return self.os_name == "linux"

    @property
    def summary(self) -> str:
        if self.is_windows:
            return "Windows (WorkerW Desktop Engine)"
        return f"Linux ({self.distro_id}, {self.desktop_env}, {self.session_type})"


def _read_os_release_id(os_release_path: Path = Path("/etc/os-release")) -> str:
    if not os_release_path.exists():
        return "linux"
    try:
        for line in os_release_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("ID="):
                return line.split("=", 1)[1].strip().strip('"').lower()
    except OSError:
        pass
    return "linux"


def detect_platform() -> PlatformInfo:
    if sys.platform == "win32":
        return PlatformInfo(
            os_name="windows",
            distro_id="windows",
            desktop_env="Windows",
            session_type="windows",
        )

    if sys.platform.startswith("linux"):
        distro = _read_os_release_id()
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "unknown")
        session = os.environ.get("XDG_SESSION_TYPE", "").lower()
        if not session:
            if os.environ.get("WAYLAND_DISPLAY"):
                session = "wayland"
            elif os.environ.get("DISPLAY"):
                session = "x11"
            else:
                session = "unknown"
        return PlatformInfo(
            os_name="linux",
            distro_id=distro,
            desktop_env=desktop,
            session_type=session,
        )

    return PlatformInfo(
        os_name=sys.platform,
        distro_id=sys.platform,
        desktop_env="unknown",
        session_type="unknown",
    )
