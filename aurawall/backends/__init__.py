"""Backend factory for selecting Windows or Linux desktop embedding."""

from __future__ import annotations

from aurawall.backends.base import DesktopEmbedder
from aurawall.backends.linux_desktop import LinuxDesktopEmbedder
from aurawall.backends.windows_workerw import WindowsWorkerWEmbedder
from aurawall.platform_utils import PlatformInfo, detect_platform


def create_embedder(platform_info: PlatformInfo | None = None) -> DesktopEmbedder:
    info = platform_info or detect_platform()
    if info.is_windows:
        return WindowsWorkerWEmbedder()
    return LinuxDesktopEmbedder(info)
