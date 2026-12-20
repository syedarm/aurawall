"""Abstract base class for OS-specific desktop wallpaper embedding."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QWidget


class DesktopEmbedder(ABC):
    """Embeds a Qt wallpaper window behind desktop icons."""

    @abstractmethod
    def attach(
        self,
        window: "QWidget",
        screen_geometry: "QRect",
        screen_name: str | None = None,
        mouse_interaction: bool = False,
    ) -> None:
        """Attach and position the wallpaper window on the given monitor geometry."""

    @abstractmethod
    def detach(self, window: "QWidget") -> None:
        """Detach and clean up any OS-specific window handles."""

    def is_fullscreen_app_active(self) -> bool:
        """Return True if a foreground app is currently fullscreen."""
        return False

    def is_maximized_app_active(self) -> bool:
        """Return True if a foreground app is maximized."""
        return False

    def occluded_monitors(
        self,
        include_fullscreen: bool = True,
        include_maximized: bool = True,
    ) -> set[str]:
        """Return names of monitors currently covered whole-screen by an app window."""
        occluded: set[str] = set()
        if (include_fullscreen and self.is_fullscreen_app_active()) or (
            include_maximized and self.is_maximized_app_active()
        ):
            occluded.add("__ALL__")
        return occluded

    def is_remote_session(self) -> bool:
        """Return True if running inside an active Remote Desktop session."""
        return False

    def maintain_desktop_layer(self) -> None:
        """Ensure wallpaper remains correctly stacked in the OS desktop layer."""
        return None

    def capability_notes(self) -> str:
        """Human-readable status/notes for the current backend."""
        return ""
