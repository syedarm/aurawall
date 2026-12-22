"""Single-window NOVA Wallpaper / Lively-compatible Fluent shell."""

from __future__ import annotations

from pathlib import Path
import uuid

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from aurawall.backends.linux_de_adapters import set_native_static_wallpaper
from aurawall.config import (
    export_wallpaper_archive,
    import_wallpaper_archive,
    load_all_wallpapers,
    parse_wallpaper_directory,
    save_config,
)
from aurawall.database import LibraryDatabase, extract_media_metadata
from aurawall.models import (
    AppConfig,
    MonitorLayout,
    WallpaperItem,
    WallpaperType,
    normalize_wallpaper_url,
)
from aurawall.platform_utils import PlatformInfo
from aurawall.renderer.manager import SPAN_KEY, WallpaperManager
from aurawall.scheduler import WallpaperScheduler
from aurawall.ui.customize_drawer import CustomizeDrawer
from aurawall.ui.nova_pages import (
    DiscoverPage,
    HomeDashboardPage,
    SchedulerPage,
    StudioPage,
    WallpaperDetailsDialog,
)
from aurawall.ui.pages import (
    AddWallpaperPage,
    LibraryPage,
    MonitorTopologyPage,
    SettingsPage,
)
from aurawall.ui.theme import GLOBAL_QSS, SvgIconCache, TOKENS, make_font
from aurawall.ui.thumbnails import ThumbnailService
from aurawall.ui.tray import create_app_icon
from aurawall.ui.widgets import NavigationRail, NowPlayingBar, ToastBanner


class ScreenPickerDialog(QDialog):
    """Multi-monitor chooser shown when applying a wallpaper with 2+ connected screens."""

    def __init__(
        self,
        item: WallpaperItem,
        screens: list,
        parent: QWidget | None = None,
        thumb: "QPixmap | None" = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Select Target Screen")
        self.setMinimumWidth(460)
        self.setModal(True)
        self.chosen_layout: MonitorLayout = MonitorLayout.PER_DISPLAY
        self.chosen_target: str = "ALL"
        self.chosen_label: str = "All Monitors"

        self.setStyleSheet(
            f"QDialog {{ background: {TOKENS['bg_chrome']}; color: {TOKENS['text_primary']}; border: 1px solid rgba(56, 189, 248, 0.25); }}"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(12)
        if thumb is not None and not thumb.isNull():
            t_lbl = QLabel()
            t_lbl.setFixedSize(96, 54)
            t_lbl.setPixmap(thumb.scaled(96, 54, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))
            t_lbl.setStyleSheet(f"border-radius: 6px; border: 1px solid {TOKENS['border_subtle']};")
            hdr_row.addWidget(t_lbl)
        h_col = QVBoxLayout()
        h_col.setSpacing(2)
        hdr = QLabel("Choose Display Target")
        hdr.setFont(make_font(12.5, QFont.Weight.Bold))
        sub = QLabel(f"Where should \"{item.title}\" be displayed?")
        sub.setFont(make_font(9.2))
        sub.setWordWrap(True)
        sub.setStyleSheet(f"color: {TOKENS['text_secondary']};")
        h_col.addWidget(hdr)
        h_col.addWidget(sub)
        hdr_row.addLayout(h_col, stretch=1)
        root.addLayout(hdr_row)

        btn_qss = (
            f"QPushButton {{ background: {TOKENS['bg_card']}; color: {TOKENS['text_primary']}; "
            f"border: 1px solid {TOKENS['border_subtle']}; border-radius: 10px; padding: 10px 14px; text-align: left; }}"
            f"QPushButton:hover {{ background: {TOKENS['bg_selected']}; border-color: {TOKENS['accent_primary']}; }}"
        )

        for idx, scr in enumerate(screens, start=1):
            g = scr.geometry()
            btn = QPushButton(f"  Screen {idx}  •  {scr.name()}   ({g.width()}×{g.height()})")
            btn.setFont(make_font(9.5, QFont.Weight.DemiBold))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(btn_qss)
            btn.setIcon(SvgIconCache.icon("monitor", TOKENS["accent_primary"], 16))
            btn.clicked.connect(
                lambda _=False, sname=scr.name(), num=idx: self._pick(
                    MonitorLayout.PER_DISPLAY, sname, f"Screen {num} ({sname})"
                )
            )
            root.addWidget(btn)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background: {TOKENS['border_subtle']};")
        root.addWidget(sep)

        row = QHBoxLayout()
        row.setSpacing(8)
        btn_all = QPushButton("All Screens (Duplicate)")
        btn_all.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_all.setStyleSheet(btn_qss)
        btn_all.clicked.connect(
            lambda: self._pick(MonitorLayout.DUPLICATE, "ALL", "All Screens")
        )
        btn_span = QPushButton("Span Across All")
        btn_span.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_span.setStyleSheet(btn_qss)
        btn_span.clicked.connect(
            lambda: self._pick(MonitorLayout.SPAN, SPAN_KEY, "Span Across All")
        )
        btn_cancel = QPushButton("Cancel")
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.clicked.connect(self.reject)
        row.addWidget(btn_all, stretch=1)
        row.addWidget(btn_span, stretch=1)
        row.addWidget(btn_cancel)
        root.addLayout(row)

    def _pick(self, layout: MonitorLayout, target: str, label: str) -> None:
        self.chosen_layout = layout
        self.chosen_target = target
        self.chosen_label = label
        self.accept()


class MainWindow(QMainWindow):
    """Single-window Fluent shell with 8 NOVA views, CustomizeDrawer, and NowPlayingBar."""

    quit_requested = Signal()

    def __init__(
        self,
        manager: WallpaperManager,
        config: AppConfig,
        platform_info: PlatformInfo,
        db: LibraryDatabase | None = None,
        scheduler: WallpaperScheduler | None = None,
    ) -> None:
        super().__init__()
        self.manager = manager
        self.config = config
        self.platform_info = platform_info
        self.db = db or LibraryDatabase()
        self.scheduler = scheduler or WallpaperScheduler(config, self.db, self)
        self.library: list[WallpaperItem] = load_all_wallpapers(config)
        self.db.sync_items(self.library)
        self.thumbs = ThumbnailService(self)
        self._allow_close = False
        self._rail_before_drawer: bool | None = None
        self._last_saved_volume: int = max(25, config.volume)
        self._undo_state: tuple[str, WallpaperItem] | None = None

        self.setWindowTitle("NOVA Wallpaper — Live Wallpaper Engine")
        self.setWindowIcon(create_app_icon())
        self.setMinimumSize(880, 580)
        self.resize(1160, 760)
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
        self.home_page = HomeDashboardPage(self.db, self.thumbs, self)
        self.discover_page = DiscoverPage(config, self.db, self)
        self.library_page = LibraryPage(manager, self.thumbs, platform_info, db=self.db, parent=self)
        self.studio_page = StudioPage(self)
        self.scheduler_page = SchedulerPage(config, self.db, self.scheduler, self)
        self.add_page = AddWallpaperPage(self)
        self.monitors_page = MonitorTopologyPage(manager, config, self)
        self.settings_page = SettingsPage(manager, config, self.thumbs, platform_info, self)

        for pg in (
            self.home_page,       # 0
            self.discover_page,   # 1
            self.library_page,    # 2
            self.studio_page,     # 3
            self.scheduler_page,  # 4
            self.add_page,        # 5
            self.monitors_page,   # 6
            self.settings_page,   # 7
        ):
            self.stack.addWidget(pg)

        workspace.addWidget(self.stack, stretch=1)
        outer.addLayout(workspace, stretch=1)

        self.now_playing = NowPlayingBar(config.volume, config.playback_speed, self)
        outer.addWidget(self.now_playing)

        self.customize_drawer = CustomizeDrawer(manager, self)
        self.toast = ToastBanner(self)

        self._wire_signals()
        self._register_shortcuts()
        self._sync_target_display()
        self._refresh_all_views()

        if platform_info.is_linux and platform_info.session_type == "wayland" and "gnome" in platform_info.desktop_env.lower():
            self.home_page.set_compatibility_warning(
                "GNOME Wayland session detected: GNOME blocks third-party desktop-layer live windows. "
                "Static wallpapers work natively; switch to 'Ubuntu on Xorg' (or XFCE/KDE) for animated desktop mode."
            )

    def _refresh_all_views(self) -> None:
        self.library = load_all_wallpapers(self.config)
        self.db.sync_items(self.library)
        self.library_page.set_library(self.library)
        self.home_page.refresh(self.library)
        self.scheduler_page.set_library(self.library)
        self._sync_now_playing_identity()

    def _wire_signals(self) -> None:
        self.rail.page_selected.connect(self._switch_page)
        self.rail.quit_clicked.connect(self.quit_requested.emit)

        self.home_page.apply_requested.connect(self._apply_item_from_gallery)
        self.home_page.customize_requested.connect(self._open_customize)
        self.home_page.navigate_to.connect(self._switch_page)

        self.discover_page.wallpaper_downloaded.connect(self._register_and_apply)
        self.studio_page.studio_created.connect(self._register_and_apply)
        self.scheduler.wallpaper_scheduled.connect(self._on_scheduled_wallpaper)

        self.library_page.apply_requested.connect(self._apply_item_from_gallery)
        self.library_page.customize_requested.connect(self._open_customize)
        self.library_page.details_requested.connect(self._open_details)
        self.library_page.export_requested.connect(self._export_item)
        self.library_page.remove_requested.connect(self._remove_item)
        self.library_page.target_pill_clicked.connect(lambda: self._switch_page(6))
        self.library_page.add_cta_clicked.connect(lambda: self._switch_page(5))

        self.add_page.import_files.connect(self._import_paths)
        self.add_page.import_folder.connect(lambda p: self._import_paths([p]))
        self.add_page.import_url.connect(self._import_url)

        self.monitors_page.target_changed.connect(self._on_target_changed)

        self.now_playing.pause_toggled.connect(self.toggle_pause)
        self.now_playing.power_toggled.connect(self.set_wallpaper_power)
        self.now_playing.volume_changed.connect(self._on_volume_changed)
        self.now_playing.mute_toggled.connect(self._toggle_mute)
        self.now_playing.speed_cycled.connect(self.manager.set_speed)
        self.now_playing.route_clicked.connect(lambda: self._switch_page(6))
        self.now_playing.customize_clicked.connect(self._open_active_customize)

        self.customize_drawer.closed.connect(self._on_drawer_closed)
        self.toast.action_clicked.connect(self._on_toast_undo)

        self.manager.status_changed.connect(self._on_status_changed)
        self.manager.pause_changed.connect(self._on_pause_changed)
        self.manager.engine_power_changed.connect(self._on_power_changed)
        self.now_playing.set_power_ui(self.manager.is_wallpaper_enabled())

    def _register_shortcuts(self) -> None:
        sc_space = QShortcut(QKeySequence(Qt.Key.Key_Space), self)
        sc_space.activated.connect(self._shortcut_play_pause)

        sc_mute = QShortcut(QKeySequence("M"), self)
        sc_mute.activated.connect(self._shortcut_mute)

        sc_find = QShortcut(QKeySequence.StandardKey.Find, self)
        sc_find.activated.connect(self._shortcut_find)

        sc_settings = QShortcut(QKeySequence("Ctrl+,"), self)
        sc_settings.activated.connect(lambda: self._switch_page(7))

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
        self._switch_page(2)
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
        if idx == 0:
            self.home_page.refresh(self.library)
        elif idx == 7:
            self.settings_page._update_cache_label()

    def _sync_target_display(self) -> None:
        _target, label = self.monitors_page.current_target()
        self.library_page.set_target_pill(label)

    def _on_target_changed(self, _target: str, label: str) -> None:
        self.library_page.set_target_pill(label)
        self._sync_now_playing_identity()

    def _on_scheduled_wallpaper(self, wid: str, rule_name: str) -> None:
        match = next((w for w in self.library if w.id == wid), None)
        if match is not None:
            self._apply_item_from_gallery(match, ask_screen=False)
            self.toast.show_message(f"Schedule '{rule_name}': {match.title}")

    def _apply_item_from_gallery(self, item: WallpaperItem, ask_screen: bool = True) -> None:
        # On GNOME Wayland, static images must use native gsettings so they truly set desktop wallpaper
        if (
            item.wallpaper_type == WallpaperType.IMAGE
            and self.platform_info.is_linux
            and self.platform_info.session_type == "wayland"
            and "gnome" in self.platform_info.desktop_env.lower()
        ):
            ok, msg = set_native_static_wallpaper(Path(item.path), self.platform_info)
            self.db.mark_used(item.id)
            self.toast.show_message(msg if ok else f"Static wallpaper failed: {msg}")
            return

        target, route_label = self.monitors_page.current_target()
        screens = self.manager.list_screens()
        if ask_screen and len(screens) > 1:
            picker = ScreenPickerDialog(item, screens, parent=self, thumb=self.thumbs.get_or_request(item))
            if picker.exec() != QDialog.DialogCode.Accepted:
                return
            target = picker.chosen_target
            route_label = picker.chosen_label
            self.manager.config.monitor_layout = picker.chosen_layout.value
            self.monitors_page.set_target_state(picker.chosen_layout.value, target)

        prev_items = self.manager.active_wallpaper_items()
        prev_item = prev_items[0] if prev_items and prev_items[0].id != item.id else None

        self.manager.apply_wallpaper(item, monitor_name=target)
        self.db.mark_used(item.id)
        self.library_page.update_active_markers(self.manager.config.active_wallpapers)
        self.home_page.refresh(self.library)
        self._sync_now_playing_identity()

        if self.customize_drawer.is_open():
            self.customize_drawer.open_for(item)

        if prev_item is not None:
            self._undo_state = (target, prev_item)
            self.toast.show_message(f"Applied {item.title} ({route_label})", "Undo")
        else:
            self._undo_state = None
            if len(screens) > 1:
                self.toast.show_message(f"Applied {item.title} -> {route_label}")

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

    def _open_active_customize(self) -> None:
        active = self.manager.active_wallpaper_items()
        target = active[0] if active else (self.library[0] if self.library else None)
        if target is not None:
            self._open_customize(target)

    def _open_details(self, item: WallpaperItem) -> None:
        dlg = WallpaperDetailsDialog(item, self.db, self.thumbs, self)
        dlg.apply_clicked.connect(self._apply_item_from_gallery)
        dlg.favorite_toggled.connect(lambda _id, _fav: self.library_page.set_library(self.library))
        dlg.exec()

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
        self._refresh_all_views()
        self.toast.show_message(f"Removed {item.title}")

    def _register_and_apply(self, item: WallpaperItem) -> None:
        self.config.custom_wallpapers.append(item.to_dict())
        save_config(self.config)
        self._refresh_all_views()
        self._switch_page(2)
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
                meta = extract_media_metadata(path, wtype)
                item = WallpaperItem(
                    id=f"custom:{uuid.uuid4().hex[:10]}",
                    title=path.stem.replace("_", " ").replace("-", " ").title(),
                    path=str(path),
                    wallpaper_type=wtype,
                    author="Local",
                    description=str(path),
                    resolution=meta["resolution"],
                    file_size=meta["file_size"],
                    fps=meta["fps"],
                    dominant_color=meta["dominant_color"],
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
            source_provider="url",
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

    def set_wallpaper_power(self, enabled: bool) -> None:
        self.manager.set_wallpaper_enabled(enabled, library=self.library)
        if hasattr(self, "toast"):
            self.toast.show_message("Live Wallpaper turned ON" if enabled else "Live Wallpaper turned OFF")

    def toggle_wallpaper_power(self) -> None:
        self.set_wallpaper_power(not self.manager.is_wallpaper_enabled())

    def _on_power_changed(self, enabled: bool) -> None:
        self.now_playing.set_power_ui(enabled)
        self.now_playing.set_state(self.manager.is_paused(), "LIVE" if enabled else "OFF")
        self.library_page.update_active_markers(self.manager.config.active_wallpapers)
        self.library_page.refresh_kpis()
        self._sync_now_playing_identity()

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

    def force_close(self) -> None:
        self._allow_close = True
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._allow_close:
            event.accept()
            return
        event.ignore()
        self.hide()
