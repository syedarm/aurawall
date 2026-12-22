"""Transparent X11 desktop icon overlay for XFCE (keeps ~/Desktop icons visible over live wallpapers)."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import time
from typing import Iterable

from PySide6.QtCore import QFileInfo, QFileSystemWatcher, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QKeyEvent, QPainter, QPen
from PySide6.QtWidgets import QFileIconProvider, QInputDialog, QMenu, QMessageBox, QWidget

logger = logging.getLogger(__name__)


@dataclass
class DesktopIconEntry:
    label: str
    path: Path
    icon_name: str = ""
    exec_cmd: str = ""
    is_desktop_file: bool = False
    is_special: str = ""  # "" | "home" | "trash"


def get_xdg_desktop_dir(home: Path | None = None) -> Path:
    """Resolve user Desktop directory from XDG user-dirs.dirs or ~/Desktop."""
    base_home = home or Path.home()
    user_dirs = base_home / ".config" / "user-dirs.dirs"
    if user_dirs.exists():
        try:
            for line in user_dirs.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if line.startswith("XDG_DESKTOP_DIR="):
                    val = line.split("=", 1)[1].strip().strip('"').strip("'")
                    val = val.replace("$HOME", str(base_home))
                    candidate = Path(val)
                    if candidate.exists():
                        return candidate
        except OSError:
            pass
    return base_home / "Desktop"


def parse_desktop_entry(file_path: Path) -> DesktopIconEntry | None:
    """Parse an XDG .desktop launcher into a DesktopIconEntry."""
    try:
        lines = file_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return None

    in_main = False
    data: dict[str, str] = {}
    for raw in lines:
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("["):
            in_main = s == "[Desktop Entry]"
            continue
        if in_main and "=" in s:
            k, v = s.split("=", 1)
            data.setdefault(k.strip(), v.strip())

    if data.get("Hidden", "").lower() == "true" or data.get("NoDisplay", "").lower() == "true":
        return None

    label = data.get("Name") or file_path.stem
    return DesktopIconEntry(
        label=label,
        path=file_path,
        icon_name=data.get("Icon", ""),
        exec_cmd=data.get("Exec", ""),
        is_desktop_file=True,
    )


def load_desktop_entries(desktop_dir: Path, include_special: bool = True) -> list[DesktopIconEntry]:
    """Collect special XFCE icons (Home/Trash) and all visible ~/Desktop entries."""
    entries: list[DesktopIconEntry] = []
    if include_special:
        entries.append(
            DesktopIconEntry(
                label="Home",
                path=Path.home(),
                icon_name="user-home",
                is_special="home",
            )
        )
        entries.append(
            DesktopIconEntry(
                label="Trash",
                path=Path.home() / ".local" / "share" / "Trash" / "files",
                icon_name="user-trash",
                is_special="trash",
            )
        )

    if desktop_dir.exists():
        items = sorted(desktop_dir.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        for p in items:
            if p.name.startswith(".") or p.name.endswith("~"):
                continue
            if p.suffix.lower() == ".desktop" and p.is_file():
                parsed = parse_desktop_entry(p)
                if parsed is not None:
                    entries.append(parsed)
            else:
                entries.append(DesktopIconEntry(label=p.name, path=p))
    return entries


class LinuxDesktopIconsOverlay(QWidget):
    """Transparent X11 _NET_WM_WINDOW_TYPE_DESKTOP window drawing clickable Kali XFCE icons."""

    CELL_W = 94
    CELL_H = 98
    MARGIN_X = 18
    MARGIN_Y = 38  # Clear top xfce4-panel safely

    def __init__(self, desktop_dir: Path | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._desktop_dir = desktop_dir or get_xdg_desktop_dir()
        self._entries: list[DesktopIconEntry] = []
        self._rects: list[QRect] = []
        self._selected: set[int] = set()
        self._anchor_idx: int = -1
        self._hover_idx: int = -1
        self._drag_origin: QPoint | None = None
        self._drag_rect: QRect = QRect()
        self._icon_provider = QFileIconProvider()

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMouseTracking(True)

        self._watcher = QFileSystemWatcher(self)
        if self._desktop_dir.exists():
            self._watcher.addPath(str(self._desktop_dir))
        self._watcher.directoryChanged.connect(lambda _p: self.refresh())

        self.refresh()

    def refresh(self) -> None:
        self._entries = load_desktop_entries(self._desktop_dir, include_special=True)
        self._selected.clear()
        self._anchor_idx = -1
        self._layout_grid()
        self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._layout_grid()

    def _layout_grid(self) -> None:
        h = max(320, self.height())
        usable_h = max(self.CELL_H, h - self.MARGIN_Y - 48)
        rows = max(1, usable_h // self.CELL_H)
        rects: list[QRect] = []
        for idx in range(len(self._entries)):
            col = idx // rows
            row = idx % rows
            x = self.MARGIN_X + col * (self.CELL_W + 8)
            y = self.MARGIN_Y + row * (self.CELL_H + 6)
            rects.append(QRect(x, y, self.CELL_W, self.CELL_H))
        self._rects = rects

    def _resolve_qicon(self, entry: DesktopIconEntry) -> QIcon:
        if entry.icon_name:
            if Path(entry.icon_name).exists():
                return QIcon(entry.icon_name)
            themed = QIcon.fromTheme(entry.icon_name)
            if not themed.isNull():
                return themed
        if entry.is_special == "home":
            return self._icon_provider.icon(QFileIconProvider.IconType.Folder)
        if entry.is_special == "trash":
            return self._icon_provider.icon(QFileIconProvider.IconType.Trashcan)
        if entry.path.exists():
            return self._icon_provider.icon(QFileInfo(str(entry.path)))
        return self._icon_provider.icon(QFileIconProvider.IconType.File)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setFont(QFont("Sans Serif", 9))

        for idx, (entry, rect) in enumerate(zip(self._entries, self._rects)):
            if idx in self._selected:
                p.setBrush(QColor(56, 189, 248, 85))
                p.setPen(QPen(QColor(56, 189, 248, 210), 1))
                p.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 8, 8)
            elif idx == self._hover_idx:
                p.setBrush(QColor(255, 255, 255, 36))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 8, 8)

            icon = self._resolve_qicon(entry)
            icon_rect = QRect(rect.x() + (rect.width() - 44) // 2, rect.y() + 8, 44, 44)
            icon.paint(p, icon_rect)

            text_rect = QRect(rect.x() + 4, rect.y() + 56, rect.width() - 8, 36)
            flags = Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap
            # Subtle shadow behind label for readability over bright or dark live wallpapers
            p.setPen(QColor(0, 0, 0, 215))
            p.drawText(text_rect.translated(1, 1), flags, entry.label)
            p.setPen(QColor(245, 247, 252))
            p.drawText(text_rect, flags, entry.label)

        if self._drag_origin is not None and not self._drag_rect.isEmpty():
            p.setBrush(QColor(56, 189, 248, 48))
            p.setPen(QPen(QColor(56, 189, 248, 200), 1))
            p.drawRect(self._drag_rect)

    def _hit_test(self, pos: QPoint) -> int:
        for idx, rect in enumerate(self._rects):
            if rect.contains(pos):
                return idx
        return -1

    def select_all(self) -> None:
        self._selected = set(range(len(self._entries)))
        if self._entries:
            self._anchor_idx = 0
        self.update()

    def _trash_or_delete_path(self, path: Path, permanent: bool) -> None:
        if permanent:
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)
            return
        gio = shutil.which("gio")
        if gio:
            res = subprocess.run([gio, "trash", str(path)], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if res.returncode == 0:
                return
        trash_files = Path.home() / ".local" / "share" / "Trash" / "files"
        trash_files.mkdir(parents=True, exist_ok=True)
        dest = trash_files / path.name
        if dest.exists():
            dest = trash_files / f"{path.stem}_{int(time.time())}{path.suffix}"
        shutil.move(str(path), str(dest))

    def delete_selected(self, permanent: bool = False, confirm: bool = True) -> None:
        targets = [
            self._entries[idx]
            for idx in sorted(self._selected)
            if 0 <= idx < len(self._entries) and not self._entries[idx].is_special
        ]
        if not targets:
            return
        if permanent and confirm:
            names = ", ".join(e.label for e in targets[:4])
            if len(targets) > 4:
                names += f" (+{len(targets) - 4} more)"
            ans = QMessageBox.question(
                self,
                "Delete Permanently",
                f"Permanently delete {len(targets)} desktop item(s)?\n\n{names}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
        for entry in targets:
            try:
                if entry.path.exists() or entry.path.is_symlink():
                    self._trash_or_delete_path(entry.path, permanent=permanent)
            except OSError as exc:
                logger.warning("Failed to remove %s: %s", entry.path, exc)
        self.refresh()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position().toPoint()
        if self._drag_origin is not None:
            self._drag_rect = QRect(self._drag_origin, pos).normalized()
            self._selected = {
                idx for idx, rect in enumerate(self._rects) if rect.intersects(self._drag_rect)
            }
            self.update()
            return
        hit = self._hit_test(pos)
        if hit != self._hover_idx:
            self._hover_idx = hit
            self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        pos = event.position().toPoint()
        hit = self._hit_test(pos)
        mods = event.modifiers()
        if event.button() == Qt.MouseButton.LeftButton:
            if hit >= 0:
                if mods & Qt.KeyboardModifier.ControlModifier:
                    if hit in self._selected:
                        self._selected.remove(hit)
                    else:
                        self._selected.add(hit)
                    self._anchor_idx = hit
                elif (mods & Qt.KeyboardModifier.ShiftModifier) and self._anchor_idx >= 0:
                    lo, hi = min(self._anchor_idx, hit), max(self._anchor_idx, hit)
                    self._selected = set(range(lo, hi + 1))
                else:
                    self._selected = {hit}
                    self._anchor_idx = hit
            else:
                if not (mods & Qt.KeyboardModifier.ControlModifier):
                    self._selected.clear()
                self._drag_origin = pos
                self._drag_rect = QRect(pos, pos)
            self.update()
        elif event.button() == Qt.MouseButton.RightButton and hit >= 0 and hit not in self._selected:
            self._selected = {hit}
            self._anchor_idx = hit
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._drag_origin is not None:
            self._drag_origin = None
            self._drag_rect = QRect()
            self.update()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        hit = self._hit_test(event.position().toPoint())
        if 0 <= hit < len(self._entries):
            self._launch_entry(self._entries[hit])

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        mods = event.modifiers()
        key = event.key()
        if (mods & Qt.KeyboardModifier.ControlModifier) and key == Qt.Key.Key_A:
            self.select_all()
            event.accept()
            return
        if key == Qt.Key.Key_Delete:
            permanent = bool(mods & Qt.KeyboardModifier.ShiftModifier)
            self.delete_selected(permanent=permanent, confirm=True)
            event.accept()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            for idx in sorted(self._selected)[:5]:
                if 0 <= idx < len(self._entries):
                    self._launch_entry(self._entries[idx])
            event.accept()
            return
        if key == Qt.Key.Key_F5:
            self.refresh()
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self._selected.clear()
            self.update()
            event.accept()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        hit = self._hit_test(event.position().toPoint())
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background: #1c1f2b; color: #f4f6fb; border: 1px solid #353b4d; padding: 4px; }"
            "QMenu::item { padding: 6px 18px; border-radius: 4px; }"
            "QMenu::item:selected { background: #38bdf8; color: #090d16; }"
        )
        if 0 <= hit < len(self._entries):
            entry = self._entries[hit]
            menu.addAction(f"Open '{entry.label}'", lambda e=entry: self._launch_entry(e))
            menu.addSeparator()
        removable = any(
            0 <= i < len(self._entries) and not self._entries[i].is_special for i in self._selected
        )
        if removable:
            menu.addAction("Move to Trash (Del)", lambda: self.delete_selected(permanent=False))
            menu.addAction("Delete Permanently (Shift+Del)", lambda: self.delete_selected(permanent=True))
            menu.addSeparator()
        menu.addAction("Select All (Ctrl+A)", self.select_all)
        menu.addAction("Open Terminal Here", self._open_terminal)
        menu.addAction("Create Folder...", self._create_folder)
        menu.addAction("Open Desktop Folder", lambda: self._open_path(self._desktop_dir))
        menu.addSeparator()
        menu.addAction("Refresh Icons", self.refresh)
        menu.exec(event.globalPos())

    def _launch_entry(self, entry: DesktopIconEntry) -> None:
        if entry.is_special == "trash":
            subprocess.Popen(["xdg-open", "trash:///"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        if entry.is_desktop_file:
            if shutil.which("gio"):
                subprocess.Popen(["gio", "launch", str(entry.path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
            if entry.exec_cmd:
                cleaned = re.sub(r"%[fFuUdDnNickvm]", "", entry.exec_cmd).strip()
                try:
                    parts = shlex.split(cleaned)
                    if parts:
                        subprocess.Popen(parts, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        return
                except Exception:
                    pass
        self._open_path(entry.path)

    @staticmethod
    def _open_path(path: Path) -> None:
        opener = shutil.which("xdg-open") or shutil.which("exo-open")
        if opener:
            subprocess.Popen([opener, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _open_terminal(self) -> None:
        for term in ("x-terminal-emulator", "xfce4-terminal", "qterminal", "gnome-terminal"):
            exe = shutil.which(term)
            if exe:
                subprocess.Popen([exe], cwd=str(self._desktop_dir), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return

    def _create_folder(self) -> None:
        name, ok = QInputDialog.getText(self, "Create Folder", "Folder name:")
        if ok and name.strip():
            target = self._desktop_dir / name.strip()
            target.mkdir(parents=True, exist_ok=True)
            self.refresh()
