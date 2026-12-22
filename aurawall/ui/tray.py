"""System tray icon for quick background wallpaper and screensaver controls."""

from __future__ import annotations

from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon


def create_app_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#0078D4"))
    painter.setPen(QColor("#38BDF8"))
    painter.drawRoundedRect(4, 4, 56, 56, 14, 14)
    painter.setBrush(QColor("#38BDF8"))
    painter.setPen(QColor("#38BDF8"))
    painter.drawEllipse(18, 18, 28, 28)
    painter.setBrush(QColor("#121216"))
    painter.drawEllipse(26, 26, 12, 12)
    painter.end()
    return QIcon(pixmap)


class AuraTrayIcon(QSystemTrayIcon):
    """System tray icon with Open, Pause/Resume, Next, Screensaver, Stop, and Quit."""

    def __init__(self, parent=None) -> None:
        super().__init__(create_app_icon(), parent)
        self.setToolTip("AuraWall — Running in Background")

        menu = QMenu()
        self.action_open = QAction("Open AuraWall", menu)
        self.action_power = QAction("Turn Wallpaper OFF", menu)
        self.action_pause = QAction("Pause", menu)
        self.action_next = QAction("Next Wallpaper", menu)
        self.action_screensaver = QAction("Start Screensaver", menu)
        self.action_stop = QAction("Stop All Wallpapers", menu)
        self.action_quit = QAction("Quit Background Engine", menu)

        menu.addAction(self.action_open)
        menu.addSeparator()
        menu.addAction(self.action_power)
        menu.addAction(self.action_pause)
        menu.addAction(self.action_next)
        menu.addAction(self.action_screensaver)
        menu.addAction(self.action_stop)
        menu.addSeparator()
        menu.addAction(self.action_quit)
        self.setContextMenu(menu)
