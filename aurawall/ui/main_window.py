"""Main control panel window for AuraWall (Lively Wallpaper compatible)."""

from __future__ import annotations

from pathlib import Path
import uuid

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSystemTrayIcon,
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
from aurawall.ui.customize_dialog import CustomizeDialog
from aurawall.ui.settings_dialog import SettingsDialog
from aurawall.ui.tray import create_app_icon


DARK_STYLESHEET = """
QMainWindow, QWidget#RootWidget, QDialog {
    background-color: #0F111A;
    color: #E6E8F0;
    font-family: "Segoe UI", "Inter", "Ubuntu", sans-serif;
}
QFrame#HeaderBar, QFrame#FooterBar, QFrame#FilterBar {
    background-color: #161925;
    border: 1px solid #252A3D;
    border-radius: 12px;
}
QFrame#WallpaperCard {
    background-color: #181C2A;
    border: 1px solid #272D42;
    border-radius: 12px;
}
QFrame#WallpaperCard:hover {
    border: 1px solid #6C5CE7;
}
QPushButton {
    background-color: #252B40;
    color: #E6E8F0;
    border: 1px solid #353D5A;
    border-radius: 8px;
    padding: 6px 12px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #303854;
}
QPushButton#PrimaryButton {
    background-color: #6C5CE7;
    border: 1px solid #7D6FF0;
    color: #FFFFFF;
}
QPushButton#PrimaryButton:hover {
    background-color: #7B6CF0;
}
QPushButton#DangerButton {
    background-color: #3B2028;
    border: 1px solid #6B3140;
    color: #FF8A9B;
}
QPushButton#DangerButton:hover {
    background-color: #522833;
}
QComboBox, QLineEdit {
    background-color: #22273A;
    color: #E6E8F0;
    border: 1px solid #353D5A;
    border-radius: 8px;
    padding: 6px 10px;
}
QGroupBox {
    border: 1px solid #272D42;
    border-radius: 10px;
    margin-top: 10px;
    padding-top: 12px;
    font-weight: 700;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
}
QTabWidget::pane {
    border: 1px solid #272D42;
    border-radius: 8px;
    padding: 8px;
}
QTabBar::tab {
    background-color: #161925;
    color: #949BB3;
    padding: 8px 14px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
}
QTabBar::tab:selected {
    background-color: #252B40;
    color: #FFFFFF;
}
QLabel#BadgeLabel {
    background-color: #262C44;
    color: #8BE9FD;
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 700;
}
QLabel#MutedLabel {
    color: #949BB3;
    font-size: 12px;
}
"""


class MainWindow(QMainWindow):
    """AuraWall desktop control panel with gallery, drag-drop, customization, and settings."""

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
        self._allow_close = False

        self.setWindowTitle("AuraWall — Live Wallpaper Engine")
        self.setWindowIcon(create_app_icon())
        self.setMinimumSize(960, 640)
        self.resize(1040, 700)
        self.setAcceptDrops(True)
        self.setStyleSheet(DARK_STYLESHEET)

        root = QWidget(self)
        root.setObjectName("RootWidget")
        self.setCentralWidget(root)

        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(10)

        main_layout.addWidget(self._build_header())
        main_layout.addWidget(self._build_filter_bar())
        main_layout.addWidget(self._build_library_area(), stretch=1)
        main_layout.addWidget(self._build_footer())

        self.manager.status_changed.connect(self._on_status_changed)
        self.manager.pause_changed.connect(self._on_pause_changed)
        self._refresh_cards()

    def _build_header(self) -> QFrame:
        header = QFrame()
        header.setObjectName("HeaderBar")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)

        title_col = QVBoxLayout()
        title_lbl = QLabel("AuraWall")
        title_lbl.setStyleSheet("font-size: 20px; font-weight: 700;")
        sub_lbl = QLabel(f"{self.platform_info.summary} • {self.manager.embedder.capability_notes()}")
        sub_lbl.setObjectName("MutedLabel")
        sub_lbl.setWordWrap(True)
        title_col.addWidget(title_lbl)
        title_col.addWidget(sub_lbl)
        layout.addLayout(title_col, stretch=1)

        layout.addWidget(QLabel("Display:"))
        self.monitor_combo = QComboBox()
        self.monitor_combo.addItem("All Monitors", "ALL")
        for screen in self.manager.list_screens():
            geo = screen.geometry()
            self.monitor_combo.addItem(
                f"{screen.name()} ({geo.width()}x{geo.height()})",
                screen.name(),
            )
        layout.addWidget(self.monitor_combo)

        btn_add_file = QPushButton("+ Add File / Zip")
        btn_add_file.setObjectName("PrimaryButton")
        btn_add_file.clicked.connect(self._add_wallpaper_dialog)
        layout.addWidget(btn_add_file)

        btn_add_url = QPushButton("+ Add URL / Shadertoy")
        btn_add_url.clicked.connect(self._add_url_dialog)
        layout.addWidget(btn_add_url)

        btn_settings = QPushButton("Settings")
        btn_settings.clicked.connect(self._open_settings)
        layout.addWidget(btn_settings)

        return header

    def _build_filter_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("FilterBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(10)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search wallpapers or drag & drop files / .zip / URLs here...")
        self.search_edit.textChanged.connect(self._refresh_cards)
        layout.addWidget(self.search_edit, stretch=1)

        layout.addWidget(QLabel("Type:"))
        self.type_filter = QComboBox()
        self.type_filter.addItem("All Types", "all")
        self.type_filter.addItem("Web / Shaders", WallpaperType.WEB.value)
        self.type_filter.addItem("Video", WallpaperType.VIDEO.value)
        self.type_filter.addItem("URL / Stream", WallpaperType.URL.value)
        self.type_filter.addItem("GIF", WallpaperType.GIF.value)
        self.type_filter.addItem("Image", WallpaperType.IMAGE.value)
        self.type_filter.currentIndexChanged.connect(self._refresh_cards)
        layout.addWidget(self.type_filter)

        return bar

    def _build_library_area(self) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        self._cards_container = QWidget()
        self._cards_grid = QGridLayout(self._cards_container)
        self._cards_grid.setSpacing(14)
        self._cards_grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        scroll.setWidget(self._cards_container)
        return scroll

    def _build_footer(self) -> QFrame:
        footer = QFrame()
        footer.setObjectName("FooterBar")
        layout = QHBoxLayout(footer)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(12)

        self.status_label = QLabel("Ready")
        self.status_label.setObjectName("MutedLabel")
        layout.addWidget(self.status_label, stretch=1)

        layout.addWidget(QLabel("Volume:"))
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(self.config.volume)
        self.volume_slider.setFixedWidth(90)
        self.volume_slider.valueChanged.connect(self.manager.set_volume)
        layout.addWidget(self.volume_slider)

        layout.addWidget(QLabel("Speed:"))
        self.speed_combo = QComboBox()
        for spd in [0.5, 1.0, 1.5, 2.0]:
            self.speed_combo.addItem(f"{spd}x", spd)
        idx = self.speed_combo.findData(self.config.playback_speed)
        self.speed_combo.setCurrentIndex(idx if idx >= 0 else 1)
        self.speed_combo.currentIndexChanged.connect(
            lambda: self.manager.set_speed(float(self.speed_combo.currentData()))
        )
        layout.addWidget(self.speed_combo)

        self.btn_pause = QPushButton("Pause")
        self.btn_pause.clicked.connect(self.toggle_pause)
        layout.addWidget(self.btn_pause)

        btn_stop = QPushButton("Stop All")
        btn_stop.setObjectName("DangerButton")
        btn_stop.clicked.connect(self.manager.stop_all)
        layout.addWidget(btn_stop)

        return footer

    def _filtered_library(self) -> list[WallpaperItem]:
        query = self.search_edit.text().strip().lower()
        tfilter = str(self.type_filter.currentData())
        out = []
        for item in self.library:
            if tfilter != "all" and item.wallpaper_type.value != tfilter:
                continue
            if query and query not in item.title.lower() and query not in item.description.lower():
                continue
            out.append(item)
        return out

    def _refresh_cards(self) -> None:
        while self._cards_grid.count():
            child = self._cards_grid.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        cols = 3
        for index, item in enumerate(self._filtered_library()):
            card = self._create_card(item)
            self._cards_grid.addWidget(card, index // cols, index % cols)

    def _create_card(self, item: WallpaperItem) -> QFrame:
        card = QFrame()
        card.setObjectName("WallpaperCard")
        card.setFixedSize(305, 175)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        top_row = QHBoxLayout()
        title = QLabel(item.title)
        title.setStyleSheet("font-size: 14px; font-weight: 700;")
        badge = QLabel(item.wallpaper_type.value.upper())
        badge.setObjectName("BadgeLabel")
        top_row.addWidget(title, stretch=1)
        top_row.addWidget(badge)
        layout.addLayout(top_row)

        desc = QLabel(item.description or item.path)
        desc.setObjectName("MutedLabel")
        desc.setWordWrap(True)
        layout.addWidget(desc, stretch=1)

        btn_row = QHBoxLayout()
        btn_apply = QPushButton("Set")
        btn_apply.setObjectName("PrimaryButton")
        btn_apply.clicked.connect(lambda _=False, it=item: self._apply_item(it))
        btn_row.addWidget(btn_apply)

        has_props = bool(load_lively_properties(item))
        if has_props:
            btn_cust = QPushButton("Customize")
            btn_cust.clicked.connect(lambda _=False, it=item: self._customize_item(it))
            btn_row.addWidget(btn_cust)

        if item.wallpaper_type != WallpaperType.URL:
            btn_exp = QPushButton("Zip")
            btn_exp.setToolTip("Export as Lively .zip package")
            btn_exp.clicked.connect(lambda _=False, it=item: self._export_item(it))
            btn_row.addWidget(btn_exp)

        if not item.builtin:
            btn_del = QPushButton("Remove")
            btn_del.setObjectName("DangerButton")
            btn_del.clicked.connect(lambda _=False, it=item: self._remove_item(it))
            btn_row.addWidget(btn_del)

        layout.addLayout(btn_row)
        return card

    def _apply_item(self, item: WallpaperItem) -> None:
        monitor = str(self.monitor_combo.currentData())
        self.manager.apply_wallpaper(item, monitor_name=monitor)

    def _customize_item(self, item: WallpaperItem) -> None:
        dlg = CustomizeDialog(item=item, manager=self.manager, parent=self)
        dlg.exec()

    def _open_settings(self) -> None:
        dlg = SettingsDialog(manager=self.manager, config=self.config, parent=self)
        dlg.exec()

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
            self._on_status_changed(f"Exported: {res.name}")
        else:
            QMessageBox.warning(self, "Export Failed", "Could not export this wallpaper.")

    def _remove_item(self, item: WallpaperItem) -> None:
        self.manager.stop_wallpaper_id(item.id)
        self.config.custom_wallpapers = [
            raw for raw in self.config.custom_wallpapers if raw.get("id") != item.id
        ]
        save_config(self.config)
        self.library = load_all_wallpapers(self.config)
        self._refresh_cards()

    def _register_and_apply(self, item: WallpaperItem) -> None:
        self.config.custom_wallpapers.append(item.to_dict())
        save_config(self.config)
        self.library = load_all_wallpapers(self.config)
        self._refresh_cards()
        self._apply_item(item)

    def _import_local_path(self, path: Path) -> bool:
        if path.suffix.lower() in {".zip", ".lively"}:
            item = import_wallpaper_archive(path)
            if item is None:
                QMessageBox.warning(self, "Import Failed", f"No supported wallpaper found inside {path.name}.")
                return False
            self._register_and_apply(item)
            return True

        if path.is_dir():
            item = parse_wallpaper_directory(path, builtin=False)
            if item is None:
                QMessageBox.warning(self, "Invalid Folder", "Folder must contain LivelyInfo.json or index.html.")
                return False
            self._register_and_apply(item)
            return True

        wtype = WallpaperType.from_path(path)
        if wtype == WallpaperType.UNKNOWN:
            QMessageBox.warning(
                self,
                "Unsupported File",
                f"Unsupported file: {path.suffix}\nUse MP4, WebM, MKV, GIF, HTML, PNG/JPG, or .zip/.lively.",
            )
            return False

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
        return True

    def _add_wallpaper_dialog(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Live Wallpaper or Lively .zip Package",
            str(Path.home()),
            "Wallpapers (*.mp4 *.webm *.mkv *.avi *.mov *.m4v *.wmv *.gif *.webp *.html *.htm *.png *.jpg *.jpeg *.bmp *.zip *.lively);;All Files (*)",
        )
        if file_path:
            self._import_local_path(Path(file_path))

    def _add_url_dialog(self) -> None:
        raw_url, ok = QInputDialog.getText(
            self,
            "Add Web / YouTube / Shadertoy URL",
            "Enter website, YouTube, or Shadertoy URL:",
            QLineEdit.EchoMode.Normal,
            "https://",
        )
        if not ok or not raw_url.strip():
            return
        url = normalize_wallpaper_url(raw_url)
        title, ok_title = QInputDialog.getText(
            self,
            "Wallpaper Title",
            "Display name for this URL wallpaper:",
            QLineEdit.EchoMode.Normal,
            raw_url.strip()[:40],
        )
        if not ok_title:
            return
        item = WallpaperItem(
            id=f"url:{uuid.uuid4().hex[:10]}",
            title=(title.strip() or "Web Wallpaper"),
            path=url,
            wallpaper_type=WallpaperType.URL,
            author="Web",
            description=url,
            builtin=False,
        )
        self._register_and_apply(item)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        mime = event.mimeData()
        if mime.hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        for url in event.mimeData().urls():
            if url.isLocalFile():
                self._import_local_path(Path(url.toLocalFile()))
            else:
                raw = url.toString()
                norm = normalize_wallpaper_url(raw)
                item = WallpaperItem(
                    id=f"url:{uuid.uuid4().hex[:10]}",
                    title=url.host() or "Web Wallpaper",
                    path=norm,
                    wallpaper_type=WallpaperType.URL,
                    author="Web",
                    description=norm,
                    builtin=False,
                )
                self._register_and_apply(item)

    def toggle_pause(self) -> None:
        self.manager.set_manual_pause(not self.manager.is_paused())

    def _on_pause_changed(self, paused: bool) -> None:
        self.btn_pause.setText("Resume" if paused else "Pause")

    def _on_status_changed(self, text: str) -> None:
        self.status_label.setText(text)

    def force_close(self) -> None:
        self._allow_close = True
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._allow_close or not QSystemTrayIcon.isSystemTrayAvailable():
            if not self._allow_close:
                self.quit_requested.emit()
            event.accept()
            return
        event.ignore()
        self.hide()
