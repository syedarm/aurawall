"""Single-window Lively-compatible Fluent shell for AuraWall."""

from __future__ import annotations

from pathlib import Path
import uuid

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QStackedWidget,
    QSystemTrayIcon,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from aurawall.config import (
    export_wallpaper_archive,
    import_wallpaper_archive,
    load_all_wallpapers,
    load_lively_properties,
    parse_wallpaper_directory,
    save_config,
)
from aurawall.models import (
    AppConfig,
    WallpaperItem,
    WallpaperType,
    normalize_wallpaper_url,
)
from aurawall.platform_utils import PlatformInfo
from aurawall.renderer.manager import WallpaperManager
from aurawall.ui.customize_drawer import CustomizeDrawer
from aurawall.ui.pages import (
    AddWallpaperPage,
    LibraryPage,
    MonitorTopologyPage,
    SettingsPage,
)
from aurawall.ui.theme import GLOBAL_QSS
from aurawall.ui.thumbnails import ThumbnailService
from aurawall.ui.tray import create_app_icon
from aurawall.ui.widgets import NavigationRail, NowPlayingBar, ToastBanner


class MainWindow(QMainWindow):
    """Single-window Fluent shell: NavigationRail + Stacked Pages + NowPlayingBar + CustomizeDrawer."""

    quit_requested = Signal()

    def __init__(
        self,
        manager: WallpaperManager,
        config: AppConfig,
        platform_info: PlatformInfo,
    ) -> None:
        super().__init__()
        self.manager = manager
        self.config = config
        self.platform_info = platform_info
        self.library: list[WallpaperItem] = load_all_wallpapers(config)
        self.thumbs = ThumbnailService(self)
        self._allow_close = False
        self._rail_before_drawer: bool | None = None
        self._last_saved_volume: int = max(25, config.volume)
        self._undo_state: tuple[str, WallpaperItem] | None = None

        self.setWindowTitle("AuraWall — Live Wallpaper Engine")
        self.setWindowIcon(create_app_icon())
        self.setMinimumSize(840, 560)
        self.resize(1120, 740)
        self.setAcceptDrops(True)
        self.setStyleSheet(GLOBAL_QSS)

        root = QWidget(self)
        root.setObjectName("RootWidget")
        self.setCentralWidget(root)

        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        workspace = QHBoxLayout()
        workspace.setContentsMargins(0, 0, 0, 0)
        workspace.setSpacing(0)

        self.rail = NavigationRail(self)
        workspace.addWidget(self.rail)

        self.stack = QStackedWidget(self)
        self.library_page = LibraryPage(manager, self.thumbs, platform_info, self)
        self.add_page = AddWallpaperPage(self)
        self.monitors_page = MonitorTopologyPage(manager, config, self)
        self.settings_page = SettingsPage(manager, config, self.thumbs, platform_info, self)

        self.stack.addWidget(self.library_page)
        self.stack.addWidget(self.add_page)
        self.stack.addWidget(self.monitors_page)
        self.stack.addWidget(self.settings_page)
        workspace.addWidget(self.stack, stretch=1)
        outer.addLayout(workspace, stretch=1)

        self.now_playing = NowPlayingBar(config.volume, config.playback_speed, self)
        outer.addWidget(self.now_playing)

        # Parented non-modal overlay drawer & non-blocking toast
        self.customize_drawer = CustomizeDrawer(manager, self)
        self.toast = ToastBanner(self)

        self._wire_signals()
        self._register_shortcuts()
        self._sync_target_display()
        self.library_page.set_library(self.library)
        self._sync_now_playing_identity()

    def _wire_signals(self) -> None:
        self.rail.page_selected.connect(self._switch_page)
        self.rail.quit_clicked.connect(self.quit_requested.emit)

        self.library_page.apply_requested.connect(self._apply_item_from_gallery)
        self.library_page.customize_requested.connect(self._open_customize)
        self.library_page.export_requested.connect(self._export_item)
        self.library_page.remove_requested.connect(self._remove_item)
        self.library_page.target_pill_clicked.connect(lambda: self._switch_page(2))
        self.library_page.add_cta_clicked.connect(lambda: self._switch_page(1))

        self.add_page.import_files.connect(self._import_paths)
        self.add_page.import_folder.connect(lambda p: self._import_paths([p]))
        self.add_page.import_url.connect(self._import_url)

        self.monitors_page.target_changed.connect(self._on_target_changed)

        self.now_playing.pause_toggled.connect(self.toggle_pause)
        self.now_playing.volume_changed.connect(self._on_volume_changed)
        self.now_playing.mute_toggled.connect(self._toggle_mute)
        self.now_playing.speed_cycled.connect(self.manager.set_speed)
        self.now_playing.route_clicked.connect(lambda: self._switch_page(2))

        self.customize_drawer.closed.connect(self._on_drawer_closed)
        self.toast.action_clicked.connect(self._on_toast_undo)

        self.manager.status_changed.connect(self._on_status_changed)
        self.manager.pause_changed.connect(self._on_pause_changed)

    def _register_shortcuts(self) -> None:
        sc_space = QShortcut(QKeySequence(Qt.Key.Key_Space), self)
        sc_space.activated.connect(self._shortcut_play_pause)

        sc_mute = QShortcut(QKeySequence("M"), self)
        sc_mute.activated.connect(self._shortcut_mute)

        sc_find = QShortcut(QKeySequence.StandardKey.Find, self)
        sc_find.activated.connect(self._shortcut_find)

        sc_settings = QShortcut(QKeySequence("Ctrl+,"), self)
        sc_settings.activated.connect(lambda: self._switch_page(3))

        sc_esc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        sc_esc.activated.connect(self._shortcut_esc)

    @staticmethod
    def _text_input_focused() -> bool:
        fw = QApplication.focusWidget()
        return isinstance(fw, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QComboBox))

    def _shortcut_play_pause(self) -> None:
        fw = QApplication.focusWidget()
        if self._text_input_focused() or isinstance(fw, QAbstractButton):
            return
        self.toggle_pause()

    def _shortcut_mute(self) -> None:
        if self._text_input_focused():
            return
        self._toggle_mute()

    def _shortcut_find(self) -> None:
        self._switch_page(0)
        self.library_page.search_edit.setFocus()
        self.library_page.search_edit.selectAll()

    def _shortcut_esc(self) -> None:
        if self.customize_drawer.is_open():
            self.customize_drawer.close_drawer()
        elif self.library_page.search_edit.hasFocus() and self.library_page.search_edit.text():
            self.library_page.search_edit.clear()

    def _switch_page(self, idx: int) -> None:
        self.stack.setCurrentIndex(idx)
        self.rail.select_index(idx)
        if idx == 3:
            self.settings_page._update_cache_label()

    def _sync_target_display(self) -> None:
        _target, label = self.monitors_page.current_target()
        self.library_page.set_target_pill(label)

    def _on_target_changed(self, _target: str, label: str) -> None:
        self.library_page.set_target_pill(label)
        self._sync_now_playing_identity()

    def _apply_item_from_gallery(self, item: WallpaperItem) -> None:
        target, _label = self.monitors_page.current_target()
        prev_items = self.manager.active_wallpaper_items()
        prev_item = prev_items[0] if prev_items and prev_items[0].id != item.id else None

        self.manager.apply_wallpaper(item, monitor_name=target)
        self.library_page.update_active_markers(self.manager.config.active_wallpapers)
        self._sync_now_playing_identity()

        if self.customize_drawer.is_open():
            self.customize_drawer.open_for(item)

        if prev_item is not None:
            self._undo_state = (target, prev_item)
            self.toast.show_message(f"Applied {item.title}", "Undo")
        else:
            self._undo_state = None

    def _on_toast_undo(self) -> None:
        if self._undo_state is None:
            return
        target, prev_item = self._undo_state
        self._undo_state = None
        self.manager.apply_wallpaper(prev_item, monitor_name=target)
        self.library_page.update_active_markers(self.manager.config.active_wallpapers)
        self._sync_now_playing_identity()

    def _open_customize(self, item: WallpaperItem) -> None:
        if self.width() < 1100 and self.rail.is_expanded():
            self._rail_before_drawer = True
            self.rail.set_expanded(False, animate=True)
        elif self._rail_before_drawer is None:
            self._rail_before_drawer = self.rail.is_expanded()
        self.customize_drawer.open_for(item)

    def _on_drawer_closed(self) -> None:
        if self._rail_before_drawer is True and self.width() >= 900:
            self.rail.set_expanded(True, animate=True)
        self._rail_before_drawer = None

    def _sync_now_playing_identity(self) -> None:
        active = self.manager.active_wallpaper_items()
        _target, route_label = self.monitors_page.current_target()
        if active:
            it = active[0]
            pm = self.thumbs.get_or_request(it)
            self.now_playing.set_active_info(it.title, route_label, pm)
        else:
            self.now_playing.set_active_info("No Wallpaper Active", route_label, None)

    def _on_volume_changed(self, vol: int) -> None:
        if vol > 0:
            self._last_saved_volume = vol
        self.manager.set_volume(vol)

    def _toggle_mute(self) -> None:
        if self.config.volume > 0:
            self._last_saved_volume = self.config.volume
            new_vol = 0
        else:
            new_vol = self._last_saved_volume or 40
        self.manager.set_volume(new_vol)
        self.now_playing.set_volume_ui(new_vol)

    def _export_item(self, item: WallpaperItem) -> None:
        default_name = f"{item.title.lower().replace(' ', '_')}.zip"
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Wallpaper Package",
            str(Path.home() / default_name),
            "Lively Zip Package (*.zip)",
        )
        if not out_path:
            return
        res = export_wallpaper_archive(item, Path(out_path))
        if res is not None:
            self.toast.show_message(f"Exported {res.name}")
        else:
            QMessageBox.warning(self, "Export Failed", "Could not export this wallpaper.")

    def _remove_item(self, item: WallpaperItem) -> None:
        self.manager.stop_wallpaper_id(item.id)
        self.config.custom_wallpapers = [
            raw for raw in self.config.custom_wallpapers if raw.get("id") != item.id
        ]
        save_config(self.config)
        self.library = load_all_wallpapers(self.config)
        self.library_page.set_library(self.library)
        self._sync_now_playing_identity()
        self.toast.show_message(f"Removed {item.title}")

    def _register_and_apply(self, item: WallpaperItem) -> None:
        self.config.custom_wallpapers.append(item.to_dict())
        save_config(self.config)
        self.library = load_all_wallpapers(self.config)
        self.library_page.set_library(self.library)
        self._switch_page(0)
        self._apply_item_from_gallery(item)

    def _import_paths(self, paths: list[Path]) -> None:
        for path in paths:
            if path.suffix.lower() in {".zip", ".lively"}:
                item = import_wallpaper_archive(path)
                if item is None:
                    QMessageBox.warning(self, "Import Failed", f"No supported wallpaper found inside {path.name}.")
                    continue
                self._register_and_apply(item)
            elif path.is_dir():
                item = parse_wallpaper_directory(path, builtin=False)
                if item is None:
                    QMessageBox.warning(self, "Invalid Folder", "Folder must contain LivelyInfo.json or index.html.")
                    continue
                self._register_and_apply(item)
            else:
                wtype = WallpaperType.from_path(path)
                if wtype == WallpaperType.UNKNOWN:
                    QMessageBox.warning(
                        self,
                        "Unsupported File",
                        f"Unsupported file: {path.suffix}\nUse MP4, WebM, MKV, GIF, HTML, PNG/JPG, or .zip/.lively.",
                    )
                    continue
                item = WallpaperItem(
                    id=f"custom:{uuid.uuid4().hex[:10]}",
                    title=path.stem.replace("_", " ").replace("-", " ").title(),
                    path=str(path),
                    wallpaper_type=wtype,
                    author="Local",
                    description=str(path),
                    builtin=False,
                )
                self._register_and_apply(item)

    def _import_url(self, norm_url: str, title: str) -> None:
        item = WallpaperItem(
            id=f"url:{uuid.uuid4().hex[:10]}",
            title=title,
            path=norm_url,
            wallpaper_type=WallpaperType.URL,
            author="Web",
            description=norm_url,
            builtin=False,
        )
        self._register_and_apply(item)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        local_paths: list[Path] = []
        for url in event.mimeData().urls():
            if url.isLocalFile():
                local_paths.append(Path(url.toLocalFile()))
            else:
                norm = normalize_wallpaper_url(url.toString())
                self._import_url(norm, url.host() or "Web Wallpaper")
        if local_paths:
            self._import_paths(local_paths)

    def toggle_pause(self) -> None:
        self.manager.set_manual_pause(not self.manager.is_paused())

    def _on_pause_changed(self, paused: bool) -> None:
        self.now_playing.set_state(paused, "PAUSED" if paused else "LIVE")
        self.library_page.refresh_kpis()

    def _on_status_changed(self, text: str) -> None:
        paused = self.manager.is_paused() or bool(self.manager._auto_pause_reason)
        self.now_playing.set_state(paused, text if paused or "stopped" in text.lower() else "LIVE")
        self.library_page.update_active_markers(self.manager.config.active_wallpapers)
        self._sync_now_playing_identity()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.width() < 900 and self.rail.is_expanded():
            self.rail.set_expanded(False, animate=False)
        self.customize_drawer.sync_geometry()
        if self.toast.isVisible():
            self.toast._reposition()

    def next_wallpaper(self) -> None:
        if not self.library:
            return
        active = self.manager.active_wallpaper_items()
        if not active:
            self._apply_item_from_gallery(self.library[0])
            return
        cur_id = active[0].id
        idx = next((i for i, w in enumerate(self.library) if w.id == cur_id), -1)
        nxt = self.library[(idx + 1) % len(self.library)]
        self._apply_item_from_gallery(nxt)

    def force_close(self) -> None:
        self._allow_close = True
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._allow_close:
            event.accept()
            return
        # Always hide Control Panel and keep wallpapers running continuously in background.
        # Only "Quit Engine" (tray or sidebar) exits the background engine.
        event.ignore()
        self.hide()
