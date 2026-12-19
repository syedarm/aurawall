"""System tray icon for quick wallpaper controls."""

from __future__ import annotations

from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon


def create_app_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#6C5CE7"))
    painter.setPen(QColor("#A29BFE"))
    painter.drawRoundedRect(4, 4, 56, 56, 14, 14)
    painter.setBrush(QColor("#00CEC9"))
    painter.setPen(QColor("#00CEC9"))
    painter.drawEllipse(18, 18, 28, 28)
    painter.end()
    return QIcon(pixmap)


class AuraTrayIcon(QSystemTrayIcon):
    """System tray icon with Open, Pause/Resume, Stop, and Quit actions."""

    def __init__(self, parent=None) -> None:
        super().__init__(create_app_icon(), parent)
        self.setToolTip("AuraWall Live Wallpaper")

        menu = QMenu()
        self.action_open = QAction("Open AuraWall", menu)
        self.action_pause = QAction("Pause", menu)
        self.action_stop = QAction("Stop All Wallpapers", menu)
        self.action_quit = QAction("Quit", menu)

        menu.addAction(self.action_open)
        menu.addSeparator()
        menu.addAction(self.action_pause)
        menu.addAction(self.action_stop)
        menu.addSeparator()
        menu.addAction(self.action_quit)
        self.setContextMenu(menu)
