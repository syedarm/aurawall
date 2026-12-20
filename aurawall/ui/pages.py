"""Stacked navigation pages: LibraryPage, AddWallpaperPage, MonitorTopologyPage, SettingsPage."""

from __future__ import annotations

import html as html_lib
import json
from pathlib import Path
import re
from typing import Any

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QRect,
    Qt,
    QTimer,
    QUrl,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from aurawall import __version__
from aurawall.config import get_config_dir, load_lively_properties, save_config, set_autostart
from aurawall.models import (
    AppConfig,
    MonitorLayout,
    ScalingMode,
    VisualFilterSettings,
    WallpaperItem,
    WallpaperType,
    normalize_wallpaper_url,
)
from aurawall.platform_utils import PlatformInfo
from aurawall.renderer.manager import SPAN_KEY, WallpaperManager
from aurawall.telemetry import SystemMetricsProvider, is_on_battery
from aurawall.ui.thumbnails import ThumbnailService
from aurawall.ui.theme import SvgIconCache, TOKENS, make_font
from aurawall.ui.widgets import KpiCard, ResponsiveFlowLayout, WallpaperCard


class LibraryPage(QWidget):
    """NOVA / Lively My Library page with Search, Filter Pills, Favorites, Collections, KPI Strip & Grid."""

    apply_requested = Signal(object)
    customize_requested = Signal(object)
    details_requested = Signal(object)
    export_requested = Signal(object)
    remove_requested = Signal(object)
    target_pill_clicked = Signal()
    add_cta_clicked = Signal()

    def __init__(
        self,
        manager: WallpaperManager,
        thumbs: ThumbnailService,
        platform_info: PlatformInfo,
        db=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.manager = manager
        self.thumbs = thumbs
        self.platform_info = platform_info
        self.db = db
        self._items: list[WallpaperItem] = []
        self._cards: dict[str, WallpaperCard] = {}
        self._selected_type = "all"
        self._selected_scope = "all"  # "all" | "builtin" | "custom" | "favorites"
        self._target_monitor_text = "All Displays"
        self._metrics = SystemMetricsProvider()

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 48px compact utility header
        header = QFrame()
        header.setFixedHeight(52)
        header.setStyleSheet(
            f"QFrame {{ background-color: {TOKENS['bg_canvas']}; border-bottom: 1px solid {TOKENS['border_subtle']}; }}"
        )
        hl = QHBoxLayout(header)
        hl.setContentsMargins(24, 8, 24, 8)
        hl.setSpacing(10)

        self.search_edit = QLineEdit()
        self.search_edit.setFixedHeight(34)
        self.search_edit.setPlaceholderText("Search My Library (Ctrl+F)...")
        self.search_edit.addAction(
            SvgIconCache.icon("search", TOKENS["text_secondary"], 15),
            QLineEdit.ActionPosition.TrailingPosition,
        )
        self.search_edit.textChanged.connect(self._rebuild_grid)
        hl.addWidget(self.search_edit, stretch=1)

        self._filter_group = QButtonGroup(self)
        self._filter_group.setExclusive(True)
        for label, key in [
            ("All", "all"),
            ("Web", WallpaperType.WEB.value),
            ("Video", WallpaperType.VIDEO.value),
            ("URL", WallpaperType.URL.value),
            ("GIF", WallpaperType.GIF.value),
            ("Image", WallpaperType.IMAGE.value),
        ]:
            pill = QPushButton(label)
            pill.setCheckable(True)
            pill.setFixedHeight(30)
            pill.setFont(make_font(8.5, QFont.Weight.Medium))
            pill.setStyleSheet(
                f"QPushButton {{ background: {TOKENS['bg_card']}; color: {TOKENS['text_secondary']}; border: 1px solid {TOKENS['border_subtle']}; border-radius: 10px; padding: 0 10px; }}"
                f"QPushButton:hover {{ color: {TOKENS['text_primary']}; border-color: {TOKENS['border_hover']}; }}"
                f"QPushButton:checked {{ background: {TOKENS['bg_selected']}; color: {TOKENS['accent_primary']}; border: 1px solid {TOKENS['accent_primary']}; }}"
            )
            pill.setProperty("filter_key", key)
            self._filter_group.addButton(pill)
            if key == "all":
                pill.setChecked(True)
            hl.addWidget(pill)
        self._filter_group.buttonClicked.connect(self._on_filter_clicked)

        self._target_pill = QPushButton("Display 1")
        self._target_pill.setFixedHeight(30)
        self._target_pill.setFont(make_font(8.5, QFont.Weight.DemiBold))
        self._target_pill.setIcon(SvgIconCache.icon("monitor", TOKENS["accent_primary"], 14))
        self._target_pill.setStyleSheet(
            f"QPushButton {{ background: {TOKENS['bg_pill']}; color: {TOKENS['text_primary']}; border: 1px solid {TOKENS['border_subtle']}; border-radius: 10px; padding: 0 12px; }}"
            f"QPushButton:hover {{ border-color: {TOKENS['accent_primary']}; }}"
        )
        self._target_pill.clicked.connect(self.target_pill_clicked.emit)
        hl.addWidget(self._target_pill)

        root.addWidget(header)

        # Scrollable main gallery
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._content = QWidget()
        self._content.setStyleSheet(f"background-color: {TOKENS['bg_canvas']};")
        self._vbox = QVBoxLayout(self._content)
        self._vbox.setContentsMargins(0, 18, 0, 24)
        self._vbox.setSpacing(12)

        # Title + KPI Strip (inside 24px horizontal margin)
        top_pad = QWidget()
        tp_layout = QVBoxLayout(top_pad)
        tp_layout.setContentsMargins(24, 0, 24, 4)
        tp_layout.setSpacing(12)

        title_row = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        h1 = QLabel("My Library")
        h1.setFont(make_font(15.0, QFont.Weight.Bold))
        sub = QLabel("Live wallpapers on your system — official gallery scenes and custom media.")
        sub.setFont(make_font(9.0))
        sub.setStyleSheet(f"color: {TOKENS['text_secondary']};")
        title_col.addWidget(h1)
        title_col.addWidget(sub)
        title_row.addLayout(title_col, stretch=1)

        # Scope tabs (All / Built-in Gallery / My Wallpapers / Favorites)
        self._scope_group = QButtonGroup(self)
        self._scope_group.setExclusive(True)
        self._scope_btns: dict[str, QPushButton] = {}
        for skey, slabel in [("all", "All"), ("builtin", "Gallery"), ("custom", "My Wallpapers"), ("favorites", "Favorites")]:
            sb = QPushButton(slabel)
            sb.setCheckable(True)
            sb.setFixedHeight(30)
            sb.setFont(make_font(8.5, QFont.Weight.DemiBold))
            sb.setProperty("scope_key", skey)
            sb.setStyleSheet(
                f"QPushButton {{ background: {TOKENS['bg_chrome']}; color: {TOKENS['text_secondary']}; border: 1px solid {TOKENS['border_subtle']}; border-radius: 6px; padding: 0 12px; }}"
                f"QPushButton:checked {{ background: {TOKENS['bg_nav_checked']}; color: {TOKENS['text_primary']}; border-color: {TOKENS['accent_primary']}; }}"
            )
            self._scope_group.addButton(sb)
            self._scope_btns[skey] = sb
            title_row.addWidget(sb)
        self._scope_btns["all"].setChecked(True)
        self._scope_group.buttonClicked.connect(self._on_scope_clicked)
        tp_layout.addLayout(title_row)

        # 4 High-Visibility Color-Graded KPI Telemetry Cards
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)
        self._kpi_active = KpiCard("Active Wallpaper", "play", TOKENS["kpi_violet"])
        self._kpi_displays = KpiCard("Displays & Layout", "monitor", TOKENS["kpi_cyan"])
        self._kpi_system = KpiCard("CPU & Memory", "cpu", TOKENS["kpi_emerald"])
        self._kpi_engine = KpiCard("Desktop Engine", "activity", TOKENS["kpi_amber"])
        for kc in (self._kpi_active, self._kpi_displays, self._kpi_system, self._kpi_engine):
            kpi_row.addWidget(kc, stretch=1)
        tp_layout.addLayout(kpi_row)
        self._vbox.addWidget(top_pad)

        # Section 1: Built-in Gallery
        self._sec_builtin_hdr = self._make_section_header("Gallery", "Official customizable scenes built into AuraWall")
        self._vbox.addWidget(self._sec_builtin_hdr)
        self._builtin_host = QWidget()
        self._builtin_flow = ResponsiveFlowLayout(self._builtin_host)
        self._vbox.addWidget(self._builtin_host)

        # Section 2: My Wallpapers
        self._sec_custom_hdr = self._make_section_header("My Wallpapers", "Videos, GIFs, HTML, .zip packages & URLs added by you")
        self._vbox.addWidget(self._sec_custom_hdr)
        self._custom_host = QWidget()
        self._custom_flow = ResponsiveFlowLayout(self._custom_host)
        self._vbox.addWidget(self._custom_host)

        # Empty state
        self._empty_box = QFrame()
        self._empty_box.setStyleSheet("background: transparent;")
        el = QVBoxLayout(self._empty_box)
        el.setContentsMargins(24, 36, 24, 36)
        el.setAlignment(Qt.AlignmentFlag.AlignCenter)
        e_title = QLabel("No matching wallpapers found")
        e_title.setFont(make_font(13.0, QFont.Weight.DemiBold))
        e_sub = QLabel("Drop a video, GIF, HTML, or .zip package anywhere, or click Add Wallpaper.")
        e_sub.setFont(make_font(9.5))
        e_sub.setStyleSheet(f"color: {TOKENS['text_secondary']};")
        e_btn = QPushButton("Add Wallpaper")
        e_btn.setObjectName("PrimaryCTA")
        e_btn.setFixedHeight(34)
        e_btn.clicked.connect(self.add_cta_clicked.emit)
        el.addWidget(e_title, alignment=Qt.AlignmentFlag.AlignCenter)
        el.addWidget(e_sub, alignment=Qt.AlignmentFlag.AlignCenter)
        el.addSpacing(8)
        el.addWidget(e_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        self._empty_box.hide()
        self._vbox.addWidget(self._empty_box)

        self._vbox.addStretch(1)
        self._scroll.setWidget(self._content)
        root.addWidget(self._scroll, stretch=1)

        self.thumbs.thumbnail_ready.connect(self._on_thumb_ready)

        self._relayout_timer = QTimer(self)
        self._relayout_timer.setSingleShot(True)
        self._relayout_timer.setInterval(16)
        self._relayout_timer.timeout.connect(self._trigger_flow_update)

        self._kpi_timer = QTimer(self)
        self._kpi_timer.setInterval(1500)
        self._kpi_timer.timeout.connect(self.refresh_kpis)
        self._kpi_timer.start()
        QTimer.singleShot(50, self.refresh_kpis)

    @staticmethod
    def _make_section_header(title: str, subtitle: str) -> QWidget:
        w = QWidget()
        hl = QHBoxLayout(w)
        hl.setContentsMargins(24, 6, 24, 0)
        hl.setSpacing(10)
        t = QLabel(title)
        t.setFont(make_font(12.0, QFont.Weight.DemiBold))
        s = QLabel(subtitle)
        s.setFont(make_font(8.5))
        s.setStyleSheet(f"color: {TOKENS['text_secondary']};")
        hl.addWidget(t)
        hl.addWidget(s)
        hl.addStretch(1)
        return w

    def _on_filter_clicked(self, btn) -> None:
        self._selected_type = str(btn.property("filter_key"))
        self._rebuild_grid()

    def _on_scope_clicked(self, btn) -> None:
        self._selected_scope = str(btn.property("scope_key"))
        self._rebuild_grid()

    def set_target_pill(self, text: str) -> None:
        self._target_monitor_text = text
        self._target_pill.setText(f" {text}")
        self.refresh_kpis()

    def set_library(self, items: list[WallpaperItem]) -> None:
        self._items = items
        builtin_cnt = sum(1 for i in items if i.builtin)
        custom_cnt = sum(1 for i in items if not i.builtin)
        fav_cnt = len(self.db.favorite_ids()) if self.db is not None else 0
        self._scope_btns["all"].setText(f"All ({len(items)})")
        self._scope_btns["builtin"].setText(f"Gallery ({builtin_cnt})")
        self._scope_btns["custom"].setText(f"My Wallpapers ({custom_cnt})")
        if "favorites" in self._scope_btns:
            self._scope_btns["favorites"].setText(f"Favorites ({fav_cnt})")
        self._rebuild_grid()
        self.refresh_kpis()

    def update_active_markers(self, active_map: dict[str, str]) -> None:
        screens = self.manager.list_screens()
        screen_idx = {s.name(): i + 1 for i, s in enumerate(screens)}
        active_ids: dict[str, list[str]] = {}
        for mon, wid in active_map.items():
            if mon == SPAN_KEY:
                label = "SPAN"
            elif len(active_map) <= 1:
                label = "ACTIVE"
            else:
                idx = screen_idx.get(mon)
                label = f"D{idx}" if idx is not None else "LIVE"
            active_ids.setdefault(wid, []).append(label)

        for wid, card in self._cards.items():
            badges = active_ids.get(wid)
            if badges:
                card.set_active(True, badges[0])
            else:
                card.set_active(False, "")
        self.refresh_kpis()

    def refresh_kpis(self) -> None:
        active_items = self.manager.active_wallpaper_items()
        if active_items:
            self._kpi_active.set_metric(
                active_items[0].title,
                f"{len(active_items)} running • {active_items[0].wallpaper_type.value.upper()}",
                TOKENS["kpi_violet"],
            )
        else:
            self._kpi_active.set_metric("None Active", "Click any card below to set", TOKENS["text_muted"])

        screens = self.manager.list_screens()
        layout_label = self.manager.config.monitor_layout.replace("_", " ").title()
        self._kpi_displays.set_metric(
            f"{len(screens)} Display{'s' if len(screens) != 1 else ''}",
            f"Layout: {layout_label} • {self._target_monitor_text}",
            TOKENS["kpi_cyan"],
        )

        snap = self._metrics.snapshot()
        used_gb = round((snap["TotalMemory"] - snap["MemoryAvailable"]) / 1024.0, 1) if snap["TotalMemory"] else 0.0
        tot_gb = round(snap["TotalMemory"] / 1024.0, 1) if snap["TotalMemory"] else 0.0
        self._kpi_system.set_metric(
            f"CPU {snap['CurrentCpu']:.0f}% • RAM {snap['CurrentMemory']:.0f}%",
            f"{used_gb}/{tot_gb} GB" + (" • On Battery" if is_on_battery() else " • AC Power"),
            TOKENS["kpi_emerald"],
        )

        paused = self.manager.is_paused() or bool(self.manager._auto_pause_reason)
        if self.platform_info.is_linux:
            eng = f"{self.platform_info.distro_id.title()} • {self.platform_info.desktop_env}"
            sub = f"Session: {self.platform_info.session_type.upper()}"
        else:
            eng = "Windows WorkerW"
            sub = self.manager.embedder.capability_notes()[:44]
        self._kpi_engine.set_metric(
            f"{'PAUSED' if paused else 'LIVE'} • {eng}",
            sub,
            TOKENS["kpi_amber"] if paused else TOKENS["kpi_emerald"],
        )

    @staticmethod
    def _clear_flow(flow: ResponsiveFlowLayout) -> None:
        while flow.count():
            li = flow.takeAt(0)
            if li and li.widget():
                li.widget().deleteLater()

    def _rebuild_grid(self) -> None:
        self._clear_flow(self._builtin_flow)
        self._clear_flow(self._custom_flow)
        self._cards.clear()

        query = self.search_edit.text().strip().lower()
        fav_ids = self.db.favorite_ids() if (self.db is not None and self._selected_scope == "favorites") else set()
        filtered = []
        for it in self._items:
            if self._selected_type != "all" and it.wallpaper_type.value != self._selected_type:
                continue
            if self._selected_scope == "builtin" and not it.builtin:
                continue
            if self._selected_scope == "custom" and it.builtin:
                continue
            if self._selected_scope == "favorites" and it.id not in fav_ids:
                continue
            if query and query not in it.title.lower() and query not in it.description.lower() and not any(query in t.lower() for t in it.tags):
                continue
            filtered.append(it)

        builtin_items = [i for i in filtered if i.builtin]
        custom_items = [i for i in filtered if not i.builtin]

        self._sec_builtin_hdr.setVisible(bool(builtin_items))
        self._builtin_host.setVisible(bool(builtin_items))
        self._sec_custom_hdr.setVisible(bool(custom_items))
        self._custom_host.setVisible(bool(custom_items))
        self._empty_box.setVisible(not filtered)

        for it in builtin_items:
            self._builtin_flow.addWidget(self._make_card(it))
        for it in custom_items:
            self._custom_flow.addWidget(self._make_card(it))

        self.update_active_markers(self.manager.config.active_wallpapers)
        self._trigger_flow_update()

    def _make_card(self, item: WallpaperItem) -> WallpaperCard:
        has_props = bool(load_lively_properties(item))
        card = WallpaperCard(item=item, has_properties=has_props)
        card.clicked.connect(self.apply_requested.emit)
        card.customize_requested.connect(self.customize_requested.emit)
        card.details_requested.connect(self.details_requested.emit)
        card.export_requested.connect(self.export_requested.emit)
        card.remove_requested.connect(self.remove_requested.emit)
        pm = self.thumbs.get_or_request(item)
        if pm is not None:
            card.set_thumbnail(pm)
        self._cards[item.id] = card
        return card

    def _on_thumb_ready(self, item_id: str, pixmap: QPixmap) -> None:
        card = self._cards.get(item_id)
        if card is not None:
            card.set_thumbnail(pixmap)

    def _trigger_flow_update(self) -> None:
        self._builtin_flow.invalidate()
        self._custom_flow.invalidate()
        self._builtin_host.updateGeometry()
        self._custom_host.updateGeometry()
        self._content.updateGeometry()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._relayout_timer.start()


class DropzoneCanvas(QFrame):
    """240px dashed Drag-and-Drop hero canvas with 160ms OutCubic drag pulse."""

    paths_dropped = Signal(list)
    urls_dropped = Signal(list)
    browse_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setMinimumHeight(230)
        self._drag_t = 0.0

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(10)

        self._icon_lbl = QLabel()
        self._icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon_lbl.setPixmap(SvgIconCache.pixmap("upload", TOKENS["text_secondary"], 48))
        layout.addWidget(self._icon_lbl)

        title = QLabel("Drop video, GIF, image, HTML, or Lively .zip package")
        title.setFont(make_font(12.0, QFont.Weight.DemiBold))
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        cap = QLabel("Supports MP4, WebM, MKV, GIF, WebP, PNG/JPG, HTML/WebGL, .zip/.lively, or Web URLs")
        cap.setFont(make_font(9.0))
        cap.setStyleSheet(f"color: {TOKENS['text_secondary']};")
        cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(cap)

        btn = QPushButton("Browse Files")
        btn.setFixedHeight(34)
        btn.clicked.connect(self.browse_clicked.emit)
        layout.addWidget(btn, alignment=Qt.AlignmentFlag.AlignCenter)

    def _on_anim(self, val: object) -> None:
        self._drag_t = float(val)  # type: ignore[arg-type]
        col = TOKENS["accent_primary"] if self._drag_t > 0.5 else TOKENS["text_secondary"]
        sz = int(round(48 * (1.0 + 0.12 * self._drag_t)))
        self._icon_lbl.setPixmap(SvgIconCache.pixmap("upload", col, sz))
        self.update()

    def _animate_to(self, target: float) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._drag_t)
        self._anim.setEndValue(target)
        self._anim.start()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self._animate_to(1.0)

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:  # noqa: N802
        self._animate_to(0.0)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        self._animate_to(0.0)
        local_paths: list[Path] = []
        web_urls: list[str] = []
        for u in event.mimeData().urls():
            if u.isLocalFile():
                local_paths.append(Path(u.toLocalFile()))
            else:
                web_urls.append(u.toString())
        if local_paths:
            self.paths_dropped.emit(local_paths)
        if web_urls:
            self.urls_dropped.emit(web_urls)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect().adjusted(2, 2, -2, -2)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(TOKENS["bg_stage"]))
        p.drawRoundedRect(r, 12, 12)

        if self._drag_t > 0.01:
            tint = QColor(TOKENS["accent_primary"])
            tint.setAlpha(int(26 * self._drag_t))
            p.setBrush(tint)
            p.drawRoundedRect(r, 12, 12)

        c0 = QColor(TOKENS["border_dashed"])
        c1 = QColor(TOKENS["accent_primary"])
        mixed = QColor(
            int(c0.red() + (c1.red() - c0.red()) * self._drag_t),
            int(c0.green() + (c1.green() - c0.green()) * self._drag_t),
            int(c0.blue() + (c1.blue() - c0.blue()) * self._drag_t),
        )
        pen = QPen(mixed, 2)
        pen.setDashPattern([6, 6])
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 12, 12)


class AddWallpaperPage(QWidget):
    """Dedicated Add Wallpaper view with Dropzone, Quick Source Tiles, and Safe URL Preview."""

    import_files = Signal(list)
    import_folder = Signal(Path)
    import_url = Signal(str, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._nam = QNetworkAccessManager(self)
        self._active_reply: QNetworkReply | None = None
        self._probed_title = ""

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        wrapper = QWidget()
        wrapper.setObjectName("PageCanvas")
        wrapper.setStyleSheet(f"QWidget#PageCanvas {{ background-color: {TOKENS['bg_canvas']}; }}")
        wl = QHBoxLayout(wrapper)
        wl.setContentsMargins(28, 24, 28, 28)

        col = QWidget()
        col.setMaximumWidth(920)
        vbox = QVBoxLayout(col)
        vbox.setSpacing(18)

        h1 = QLabel("Add Wallpaper")
        h1.setFont(make_font(15.0, QFont.Weight.Bold))
        sub = QLabel("Import videos, animated GIFs, HTML/WebGL scenes, Lively .zip packages, or live URLs.")
        sub.setFont(make_font(9.5))
        sub.setStyleSheet(f"color: {TOKENS['text_secondary']};")
        vbox.addWidget(h1)
        vbox.addWidget(sub)

        self.dropzone = DropzoneCanvas()
        self.dropzone.browse_clicked.connect(self._browse_files)
        self.dropzone.paths_dropped.connect(self.import_files.emit)
        self.dropzone.urls_dropped.connect(self._on_urls_dropped)
        vbox.addWidget(self.dropzone)

        # 3 Quick Source Tiles
        tiles_row = QHBoxLayout()
        tiles_row.setSpacing(14)
        for icon_n, t_title, t_desc, cb in [
            ("file-plus", "Local File or .zip", "Videos, GIF, HTML, or Lively .zip", self._browse_files),
            ("link", "Web / Shadertoy URL", "YouTube, Shadertoy, or live webpage", lambda: self.url_edit.setFocus()),
            ("folder-open", "Import Folder", "Folder with LivelyInfo / index.html", self._browse_folder),
        ]:
            tile = QPushButton()
            tile.setFixedHeight(110)
            tile.setCursor(Qt.CursorShape.PointingHandCursor)
            tile.setStyleSheet(
                f"QPushButton {{ background: {TOKENS['bg_card']}; border: 1px solid {TOKENS['border_subtle']}; border-radius: 10px; text-align: left; }}"
                f"QPushButton:hover {{ background: {TOKENS['bg_hover']}; border-color: {TOKENS['border_hover']}; }}"
            )
            tl = QVBoxLayout(tile)
            tl.setContentsMargins(14, 12, 14, 12)
            tl.setSpacing(5)
            ic = QLabel()
            ic.setPixmap(SvgIconCache.pixmap(icon_n, TOKENS["accent_primary"], 20))
            ic.setStyleSheet("background: transparent; border: none;")
            tt = QLabel(t_title)
            tt.setFont(make_font(10.0, QFont.Weight.DemiBold))
            tt.setWordWrap(True)
            tt.setStyleSheet("background: transparent; border: none;")
            td = QLabel(t_desc)
            td.setFont(make_font(8.5))
            td.setWordWrap(True)
            td.setStyleSheet(f"color: {TOKENS['text_secondary']}; background: transparent; border: none;")
            tl.addWidget(ic)
            tl.addWidget(tt)
            tl.addWidget(td)
            tl.addStretch(1)
            tile.clicked.connect(cb)
            tiles_row.addWidget(tile, stretch=1)
        vbox.addLayout(tiles_row)

        # Instant URL Preview Bar
        url_group = QGroupBox("Web / YouTube / Shadertoy URL")
        ug_l = QVBoxLayout(url_group)
        ug_l.setSpacing(10)

        self.url_edit = QLineEdit()
        self.url_edit.setFixedHeight(40)
        self.url_edit.setPlaceholderText("Paste YouTube, Shadertoy, or https:// wallpaper URL...")
        self.url_edit.textChanged.connect(self._on_url_changed)
        ug_l.addWidget(self.url_edit)

        self._url_preview = QFrame()
        self._url_preview.setFixedHeight(68)
        self._url_preview.setStyleSheet(
            f"QFrame {{ background: {TOKENS['bg_stage']}; border: 1px solid {TOKENS['border_subtle']}; border-radius: 8px; }}"
        )
        pl = QHBoxLayout(self._url_preview)
        pl.setContentsMargins(12, 8, 12, 8)
        pl.setSpacing(12)

        self._url_icon = QLabel()
        self._url_icon.setPixmap(SvgIconCache.pixmap("globe", TOKENS["accent_primary"], 22))
        self._url_icon.setStyleSheet("border: none; background: transparent;")
        pl.addWidget(self._url_icon)

        url_meta = QVBoxLayout()
        self._url_title = QLabel("Paste a valid http/https URL above")
        self._url_title.setFont(make_font(10.0, QFont.Weight.DemiBold))
        self._url_title.setStyleSheet("border: none; background: transparent;")
        self._url_status = QLabel("Supports YouTube embeds, Shadertoy shaders, and live HTML pages")
        self._url_status.setFont(make_font(8.5))
        self._url_status.setStyleSheet(f"color: {TOKENS['text_secondary']}; border: none; background: transparent;")
        url_meta.addWidget(self._url_title)
        url_meta.addWidget(self._url_status)
        pl.addLayout(url_meta, stretch=1)

        self._btn_add_url = QPushButton("Add URL")
        self._btn_add_url.setObjectName("PrimaryCTA")
        self._btn_add_url.setFixedHeight(34)
        self._btn_add_url.setEnabled(False)
        self._btn_add_url.clicked.connect(self._submit_url)
        pl.addWidget(self._btn_add_url)

        ug_l.addWidget(self._url_preview)
        vbox.addWidget(url_group)
        vbox.addStretch(1)

        wl.addStretch(1)
        wl.addWidget(col, stretch=1)
        wl.addStretch(1)
        scroll.setWidget(wrapper)

        self._probe_timer = QTimer(self)
        self._probe_timer.setSingleShot(True)
        self._probe_timer.setInterval(350)
        self._probe_timer.timeout.connect(self._probe_url)

    def _browse_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Select Wallpapers or Lively .zip Packages",
            str(Path.home()),
            "Wallpapers (*.mp4 *.webm *.mkv *.avi *.mov *.m4v *.wmv *.gif *.webp *.html *.htm *.png *.jpg *.jpeg *.bmp *.zip *.lively);;All Files (*)",
        )
        if files:
            self.import_files.emit([Path(f) for f in files])

    def _browse_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Wallpaper Folder", str(Path.home()))
        if folder:
            self.import_folder.emit(Path(folder))

    def _on_urls_dropped(self, urls: list[str]) -> None:
        if urls:
            self.url_edit.setText(urls[0])

    def _on_url_changed(self, text: str) -> None:
        if self._active_reply is not None:
            self._active_reply.abort()
            self._active_reply = None

        raw = text.strip()
        if not raw:
            self._btn_add_url.setEnabled(False)
            self._url_title.setText("Paste a valid http/https URL above")
            self._url_status.setText("Supports YouTube embeds, Shadertoy shaders, and live HTML pages")
            return

        candidate = raw if "://" in raw else f"https://{raw}"
        u = QUrl(candidate)
        valid = u.isValid() and u.scheme() in ("http", "https") and "." in u.host()
        self._btn_add_url.setEnabled(valid)
        if not valid:
            self._url_title.setText("Invalid URL")
            self._url_status.setText("Enter a valid domain (e.g. https://shadertoy.com/view/...)")
            return

        self._probed_title = u.host()
        self._url_title.setText(normalize_wallpaper_url(candidate))
        self._url_status.setText("Checking metadata...")
        self._probe_timer.start()

    def _probe_url(self) -> None:
        raw = self.url_edit.text().strip()
        candidate = raw if "://" in raw else f"https://{raw}"
        u = QUrl(candidate)
        if not (u.isValid() and u.scheme() in ("http", "https") and u.host()):
            return
        req = QNetworkRequest(u)
        req.setTransferTimeout(5000)
        req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, "AuraWall/1.0")
        reply = self._nam.get(req)
        self._active_reply = reply
        buf = bytearray()

        def on_ready() -> None:
            if len(buf) < 131072:
                buf.extend(bytes(reply.readAll()))
            if len(buf) >= 131072:
                reply.abort()

        def on_done() -> None:
            text = buf.decode("utf-8", errors="ignore")
            m = re.search(r"<title[^>]*>(.*?)</title>", text, re.IGNORECASE | re.DOTALL)
            if m:
                cleaned = html_lib.unescape(re.sub(r"\s+", " ", m.group(1)).strip())
                if cleaned:
                    self._probed_title = cleaned[:80]
                    self._url_title.setText(self._probed_title)
            self._url_status.setText(f"Ready • {u.host()}")
            if self._active_reply is reply:
                self._active_reply = None
            reply.deleteLater()

        reply.readyRead.connect(on_ready)
        reply.finished.connect(on_done)

    def _submit_url(self) -> None:
        raw = self.url_edit.text().strip()
        if not raw:
            return
        norm = normalize_wallpaper_url(raw)
        title = self._probed_title or QUrl(norm).host() or "Web Wallpaper"
        self.import_url.emit(norm, title)
        self.url_edit.clear()


class MonitorTopologyWidget(QWidget):
    """Interactive painted virtual-desktop monitor selector stage."""

    screen_selected = Signal(int)

    def __init__(self, manager: WallpaperManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.manager = manager
        self.setMinimumHeight(210)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self._selected_idx = 0
        self._hover_idx = -1
        self._screen_rects: list[tuple[int, QRect, str, str]] = []

    def selected_index(self) -> int:
        return self._selected_idx

    def selected_screen_name(self) -> str:
        screens = self.manager.list_screens()
        if 0 <= self._selected_idx < len(screens):
            return screens[self._selected_idx].name()
        return "ALL"

    def set_selected_index(self, idx: int) -> None:
        self._selected_idx = idx
        self.update()

    def _compute_rects(self) -> list[tuple[int, QRect, str, str]]:
        screens = self.manager.list_screens()
        if not screens:
            return []
        union = QRect()
        for s in screens:
            union = union.united(s.geometry())
        if union.width() <= 0 or union.height() <= 0:
            return []

        stage = self.rect().adjusted(20, 20, -20, -20)
        scale = min(stage.width() / union.width(), stage.height() / union.height())
        total_w = union.width() * scale
        total_h = union.height() * scale
        ox = stage.x() + (stage.width() - total_w) / 2.0
        oy = stage.y() + (stage.height() - total_h) / 2.0

        out: list[tuple[int, QRect, str, str]] = []
        for idx, s in enumerate(screens):
            g = s.geometry()
            rx = int(ox + (g.x() - union.x()) * scale) + 3
            ry = int(oy + (g.y() - union.y()) * scale) + 3
            rw = max(48, int(g.width() * scale) - 6)
            rh = max(36, int(g.height() * scale) - 6)
            res_str = f"{g.width()}x{g.height()} • {s.name()}"
            out.append((idx, QRect(rx, ry, rw, rh), str(idx + 1), res_str))
        return out

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        pos = event.position().toPoint()
        new_h = -1
        for idx, r, _, _ in self._screen_rects:
            if r.contains(pos):
                new_h = idx
                break
        if new_h != self._hover_idx:
            self._hover_idx = new_h
            self.setCursor(Qt.CursorShape.PointingHandCursor if new_h >= 0 else Qt.CursorShape.ArrowCursor)
            self.update()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            for idx, r, _, _ in self._screen_rects:
                if r.contains(pos):
                    self._selected_idx = idx
                    self.screen_selected.emit(idx)
                    self.update()
                    return

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        screens = self.manager.list_screens()
        if not screens:
            return
        if event.key() in (Qt.Key.Key_Right, Qt.Key.Key_Down):
            self._selected_idx = (self._selected_idx + 1) % len(screens)
            self.screen_selected.emit(self._selected_idx)
            self.update()
        elif event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Up):
            self._selected_idx = (self._selected_idx - 1) % len(screens)
            self.screen_selected.emit(self._selected_idx)
            self.update()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        stage_r = self.rect().adjusted(1, 1, -1, -1)

        p.setBrush(QColor(TOKENS["bg_stage"]))
        p.setPen(QPen(QColor(TOKENS["border_subtle"]), 1))
        p.drawRoundedRect(stage_r, 12, 12)

        self._screen_rects = self._compute_rects()
        for idx, mr, num_txt, cap_txt in self._screen_rects:
            selected = idx == self._selected_idx
            hovered = idx == self._hover_idx
            if selected:
                fill = QColor(TOKENS["bg_selected"])
                border = QPen(QColor(TOKENS["accent_primary"]), 2)
            elif hovered:
                fill = QColor(TOKENS["bg_hover"])
                border = QPen(QColor(TOKENS["border_hover"]), 1)
            else:
                fill = QColor(TOKENS["bg_card"])
                border = QPen(QColor(TOKENS["border_monitor_idle"]), 1)

            if self.hasFocus() and selected:
                p.setPen(QPen(QColor(TOKENS["accent_primary"]), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(mr.adjusted(-3, -3, 3, 3), 8, 8)

            p.setBrush(fill)
            p.setPen(border)
            p.drawRoundedRect(mr, 6, 6)

            num_font = make_font(16.5, QFont.Weight.Bold)
            cap_font = make_font(8.5)
            p.setFont(num_font)
            p.setPen(QColor(TOKENS["text_primary"]))
            p.drawText(QRect(mr.left(), mr.center().y() - 20, mr.width(), 26), Qt.AlignmentFlag.AlignCenter, num_txt)

            fm = QFontMetrics(cap_font)
            elided = fm.elidedText(cap_txt, Qt.TextElideMode.ElideRight, mr.width() - 14)
            p.setFont(cap_font)
            p.setPen(QColor(TOKENS["text_secondary"]))
            p.drawText(QRect(mr.left() + 7, mr.center().y() + 8, mr.width() - 14, 18), Qt.AlignmentFlag.AlignCenter, elided)


class MonitorTopologyPage(QWidget):
    """Dedicated Displays & Picture Filters control panel page."""

    target_changed = Signal(str, str)  # monitor_name_or_ALL, human_label

    def __init__(self, manager: WallpaperManager, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.manager = manager
        self.config = config

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        wrapper = QWidget()
        wrapper.setObjectName("PageCanvas")
        wrapper.setStyleSheet(f"QWidget#PageCanvas {{ background-color: {TOKENS['bg_canvas']}; }}")
        wl = QHBoxLayout(wrapper)
        wl.setContentsMargins(28, 24, 28, 28)

        col = QWidget()
        col.setMaximumWidth(920)
        vbox = QVBoxLayout(col)
        vbox.setSpacing(18)

        h1 = QLabel("Displays & Picture Control")
        h1.setFont(make_font(15.0, QFont.Weight.Bold))
        sub = QLabel("Click a monitor to route wallpapers, switch multi-monitor layout, and tune live filters.")
        sub.setFont(make_font(9.5))
        sub.setStyleSheet(f"color: {TOKENS['text_secondary']};")
        vbox.addWidget(h1)
        vbox.addWidget(sub)

        self.topology = MonitorTopologyWidget(manager)
        self.topology.screen_selected.connect(self._emit_target)
        vbox.addWidget(self.topology)

        # Placement / Layout Mode cards
        lay_lbl = QLabel("Placement Method")
        lay_lbl.setFont(make_font(12.0, QFont.Weight.DemiBold))
        vbox.addWidget(lay_lbl)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(12)
        self._layout_group = QButtonGroup(self)
        self._layout_group.setExclusive(True)
        self._layout_btns: dict[str, QPushButton] = {}
        for mode, mtitle, mdesc in [
            (MonitorLayout.PER_DISPLAY.value, "Per Display", "Independent wallpaper per monitor"),
            (MonitorLayout.DUPLICATE.value, "Duplicate", "Same wallpaper mirrored on all"),
            (MonitorLayout.SPAN.value, "Span", "Stretch one canvas across all screens"),
        ]:
            btn = QPushButton()
            btn.setCheckable(True)
            btn.setMinimumHeight(96)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setProperty("layout_mode", mode)
            btn.setStyleSheet(
                f"QPushButton {{ background: {TOKENS['bg_card']}; border: 1px solid {TOKENS['border_subtle']}; border-radius: 10px; text-align: left; }}"
                f"QPushButton:hover {{ background: {TOKENS['bg_hover']}; border-color: {TOKENS['border_hover']}; }}"
                f"QPushButton:checked {{ background: {TOKENS['bg_selected']}; border: 2px solid {TOKENS['accent_primary']}; }}"
            )
            bl = QVBoxLayout(btn)
            bl.setContentsMargins(14, 10, 14, 10)
            bl.setSpacing(4)
            t = QLabel(mtitle)
            t.setFont(make_font(10.0, QFont.Weight.DemiBold))
            t.setStyleSheet("background: transparent; border: none;")
            d = QLabel(mdesc)
            d.setWordWrap(True)
            d.setFont(make_font(8.5))
            d.setStyleSheet(f"color: {TOKENS['text_secondary']}; background: transparent; border: none;")
            bl.addWidget(t)
            bl.addWidget(d)
            bl.addStretch(1)
            self._layout_group.addButton(btn)
            self._layout_btns[mode] = btn
            cards_row.addWidget(btn)
        if config.monitor_layout in self._layout_btns:
            self._layout_btns[config.monitor_layout].setChecked(True)
        self._layout_group.buttonClicked.connect(self._on_layout_clicked)
        vbox.addLayout(cards_row)

        # Scaling + Mouse interaction row
        opts_box = QFrame()
        opts_box.setStyleSheet(
            f"QFrame {{ background: {TOKENS['bg_card']}; border: 1px solid {TOKENS['border_subtle']}; border-radius: 10px; }}"
        )
        ol = QHBoxLayout(opts_box)
        ol.setContentsMargins(16, 12, 16, 12)
        ol.setSpacing(16)
        sl_lbl = QLabel("Video / Image Scaling:")
        sl_lbl.setStyleSheet("border: none;")
        ol.addWidget(sl_lbl)
        scale_combo = QComboBox()
        scale_combo.addItem("Fill (Cover Crop)", ScalingMode.FILL.value)
        scale_combo.addItem("Fit (Contain)", ScalingMode.FIT.value)
        scale_combo.addItem("Stretch", ScalingMode.STRETCH.value)
        sidx = scale_combo.findData(config.scaling_mode)
        scale_combo.setCurrentIndex(max(0, sidx))
        scale_combo.currentIndexChanged.connect(
            lambda: self.manager.set_scaling_mode(ScalingMode(scale_combo.currentData()))
        )
        ol.addWidget(scale_combo)
        ol.addStretch(1)

        chk_mouse = QCheckBox("Desktop Mouse Interaction (interactive WebGL/HTML)")
        chk_mouse.setChecked(config.mouse_interaction)
        chk_mouse.toggled.connect(self.manager.set_mouse_interaction)
        ol.addWidget(chk_mouse)
        vbox.addWidget(opts_box)

        # Picture Adjustments (16ms debounced)
        f_hdr = QHBoxLayout()
        flbl = QLabel("Picture Adjustments")
        flbl.setFont(make_font(12.0, QFont.Weight.DemiBold))
        btn_reset = QPushButton(" Reset")
        btn_reset.setFixedHeight(28)
        btn_reset.setIcon(SvgIconCache.icon("rotate-ccw", TOKENS["text_secondary"], 13))
        btn_reset.clicked.connect(self._reset_filters)
        f_hdr.addWidget(flbl)
        f_hdr.addStretch(1)
        f_hdr.addWidget(btn_reset)
        vbox.addLayout(f_hdr)

        filter_panel = QFrame()
        filter_panel.setStyleSheet(
            f"QFrame {{ background: {TOKENS['bg_card']}; border: 1px solid {TOKENS['border_subtle']}; border-radius: 10px; }}"
        )
        fpl = QVBoxLayout(filter_panel)
        fpl.setContentsMargins(16, 14, 16, 14)
        fpl.setSpacing(12)

        self._filter_debounce = QTimer(self)
        self._filter_debounce.setSingleShot(True)
        self._filter_debounce.setInterval(16)
        self._filter_debounce.timeout.connect(self._apply_filters)

        cur_f = config.get_filters()
        self._filter_controls: dict[str, tuple[QSlider, QLabel, int]] = {}
        for attr, title, mn, mx, default_v, val in [
            ("brightness", "Brightness (%)", 20, 200, 100, cur_f.brightness),
            ("contrast", "Contrast (%)", 20, 200, 100, cur_f.contrast),
            ("saturation", "Saturation (%)", 0, 200, 100, cur_f.saturation),
            ("hue", "Hue Rotate (deg)", 0, 360, 0, cur_f.hue),
            ("blur", "Blur (px)", 0, 30, 0, cur_f.blur),
        ]:
            row = QHBoxLayout()
            lbl_name = QLabel(title)
            lbl_name.setFixedWidth(135)
            lbl_name.setStyleSheet("border: none;")
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(mn, mx)
            slider.setValue(val)
            pill = QLabel(str(val))
            pill.setFixedWidth(42)
            pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pill.setFont(make_font(8.5, QFont.Weight.Medium))
            pill.setStyleSheet(
                f"background: {TOKENS['bg_hover']}; color: {TOKENS['text_primary']}; border: none; border-radius: 10px; padding: 2px 6px;"
            )

            def on_f_slide(v: int, p_lbl=pill) -> None:
                p_lbl.setText(str(v))
                self._filter_debounce.start()

            slider.valueChanged.connect(on_f_slide)
            row.addWidget(lbl_name)
            row.addWidget(slider, stretch=1)
            row.addWidget(pill)
            fpl.addLayout(row)
            self._filter_controls[attr] = (slider, pill, default_v)

        vbox.addWidget(filter_panel)
        vbox.addStretch(1)

        wl.addStretch(1)
        wl.addWidget(col, stretch=1)
        wl.addStretch(1)
        scroll.setWidget(wrapper)

    def _on_layout_clicked(self, btn) -> None:
        mode = MonitorLayout(str(btn.property("layout_mode")))
        self.manager.set_monitor_layout(mode)
        self._emit_target()

    def set_target_state(self, layout_mode: str, target_name: str) -> None:
        if layout_mode in self._layout_btns:
            self._layout_btns[layout_mode].blockSignals(True)
            self._layout_btns[layout_mode].setChecked(True)
            self._layout_btns[layout_mode].blockSignals(False)
        screens = self.manager.list_screens()
        for idx, s in enumerate(screens):
            if s.name() == target_name:
                self.topology.set_selected_index(idx)
                break
        self.config.monitor_layout = layout_mode
        self._emit_target()

    def current_target(self) -> tuple[str, str]:
        mode = MonitorLayout(self.config.monitor_layout)
        if mode == MonitorLayout.SPAN:
            return SPAN_KEY, "Span Across All"
        if mode == MonitorLayout.DUPLICATE:
            return "ALL", "All (Duplicate)"
        screens = self.manager.list_screens()
        idx = self.topology.selected_index()
        if 0 <= idx < len(screens):
            s = screens[idx]
            return s.name(), f"Display {idx + 1}"
        return "ALL", "All Displays"

    def _emit_target(self, _idx: int = 0) -> None:
        target, label = self.current_target()
        self.target_changed.emit(target, label)

    def _apply_filters(self) -> None:
        f = VisualFilterSettings(
            brightness=self._filter_controls["brightness"][0].value(),
            contrast=self._filter_controls["contrast"][0].value(),
            saturation=self._filter_controls["saturation"][0].value(),
            hue=self._filter_controls["hue"][0].value(),
            blur=self._filter_controls["blur"][0].value(),
        )
        self.manager.set_visual_filters(f)

    def _reset_filters(self) -> None:
        for attr, (slider, pill, def_v) in self._filter_controls.items():
            slider.blockSignals(True)
            slider.setValue(def_v)
            pill.setText(str(def_v))
            slider.blockSignals(False)
        self.manager.set_visual_filters(VisualFilterSettings())


class SettingsPage(QWidget):
    """Dedicated Settings, Screensaver & About page (folded out of rail)."""

    screensaver_preview_requested = Signal()

    def __init__(
        self,
        manager: WallpaperManager,
        config: AppConfig,
        thumbs: ThumbnailService,
        platform_info: PlatformInfo,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.manager = manager
        self.config = config
        self.thumbs = thumbs

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        wrapper = QWidget()
        wrapper.setObjectName("PageCanvas")
        wrapper.setStyleSheet(f"QWidget#PageCanvas {{ background-color: {TOKENS['bg_canvas']}; }}")
        wl = QHBoxLayout(wrapper)
        wl.setContentsMargins(28, 24, 28, 28)

        col = QWidget()
        col.setMaximumWidth(920)
        vbox = QVBoxLayout(col)
        vbox.setSpacing(16)

        h1 = QLabel("Settings")
        h1.setFont(make_font(15.0, QFont.Weight.Bold))
        vbox.addWidget(h1)

        # Performance & Auto-Pause
        perf_box = QGroupBox("Performance & Auto-Pause Rules")
        pl = QVBoxLayout(perf_box)
        pl.setSpacing(10)
        for attr, text in [
            ("pause_on_fullscreen", "Pause playback when a fullscreen application or game is active"),
            ("pause_on_maximized", "Pause playback when any window is maximized"),
            ("pause_on_battery", "Pause automatically when running on battery power"),
            ("pause_on_remote", "Pause during Remote Desktop or SSH X11 sessions"),
        ]:
            chk = QCheckBox(text)
            chk.setChecked(bool(getattr(config, attr)))
            chk.toggled.connect(lambda v, a=attr: self.manager.set_rule(a, v))
            pl.addWidget(chk)
        vbox.addWidget(perf_box)

        # Interactive Hooks & Startup
        sys_box = QGroupBox("Interactive Hooks & Startup")
        sl = QVBoxLayout(sys_box)
        sl.setSpacing(10)
        chk_audio = QCheckBox("Enable Audio-Reactive Spectrum Hook (livelyAudioListener)")
        chk_audio.setChecked(config.enable_audio_reactive)
        chk_audio.toggled.connect(lambda v: self.manager.set_rule("enable_audio_reactive", v))
        sl.addWidget(chk_audio)

        chk_sys = QCheckBox("Enable Live System Metrics Hook (livelySystemInformation)")
        chk_sys.setChecked(config.enable_system_stats)
        chk_sys.toggled.connect(lambda v: self.manager.set_rule("enable_system_stats", v))
        sl.addWidget(chk_sys)

        chk_min = QCheckBox("Start minimized to system tray")
        chk_min.setChecked(config.start_minimized)
        chk_min.toggled.connect(lambda v: self.manager.set_rule("start_minimized", v))
        sl.addWidget(chk_min)

        chk_auto = QCheckBox("Launch AuraWall automatically on OS login")
        chk_auto.setChecked(config.autostart)

        def on_auto(enabled: bool) -> None:
            if set_autostart(enabled):
                config.autostart = enabled
                save_config(config)
            else:
                chk_auto.blockSignals(True)
                chk_auto.setChecked(config.autostart)
                chk_auto.blockSignals(False)
                QMessageBox.warning(self, "Autostart", "Could not update OS login startup setting.")

        chk_auto.toggled.connect(on_auto)
        sl.addWidget(chk_auto)
        vbox.addWidget(sys_box)

        # Screensaver Mode (Lively parity)
        ss_box = QGroupBox("Screensaver Mode")
        ssl = QHBoxLayout(ss_box)
        ssl.setSpacing(12)
        chk_ss = QCheckBox("Enable idle screensaver")
        chk_ss.setChecked(config.screensaver_enabled)
        chk_ss.toggled.connect(lambda v: self.manager.set_rule("screensaver_enabled", v))
        ssl.addWidget(chk_ss)

        ssl.addWidget(QLabel("Idle delay:"))
        ss_combo = QComboBox()
        for mins in (1, 3, 5, 10, 15, 30):
            ss_combo.addItem(f"{mins} min", mins)
        ss_idx = ss_combo.findData(config.screensaver_idle_minutes)
        ss_combo.setCurrentIndex(max(0, ss_idx))
        ss_combo.currentIndexChanged.connect(
            lambda: self.manager.set_rule("screensaver_idle_minutes", int(ss_combo.currentData()))
        )
        ssl.addWidget(ss_combo)
        ssl.addStretch(1)

        btn_ss_preview = QPushButton("Preview Screensaver")
        btn_ss_preview.setObjectName("PrimaryCTA")
        btn_ss_preview.clicked.connect(self.screensaver_preview_requested.emit)
        ssl.addWidget(btn_ss_preview)
        vbox.addWidget(ss_box)

        # Rendering Mode (Auto / Hardware / Software / Low-Resource for GT 730 / Nouveau)
        rend_box = QGroupBox("Rendering Backend & Compatibility Diagnostics")
        rl = QVBoxLayout(rend_box)
        rl.setSpacing(10)
        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Rendering Mode (takes effect on restart):"))
        mode_combo = QComboBox()
        for k, lbl in [
            ("auto", "Automatic (Recommended)"),
            ("hardware", "Hardware Accelerated (OpenGL / WebGL)"),
            ("software", "Software Fallback (CPU / llvmpipe)"),
            ("low_resource", "Low-Resource Mode (GT 730 / Older GPUs)"),
        ]:
            mode_combo.addItem(lbl, k)
        midx = mode_combo.findData(config.render_mode)
        mode_combo.setCurrentIndex(max(0, midx))
        mode_combo.currentIndexChanged.connect(
            lambda: self.manager.set_rule("render_mode", str(mode_combo.currentData()))
        )
        mode_row.addWidget(mode_combo, stretch=1)
        rl.addLayout(mode_row)

        diag_row = QHBoxLayout()
        self._diag_lbl = QLabel("Click 'Run System Audit' to inspect GPU, OpenGL, GStreamer & DE integration.")
        self._diag_lbl.setWordWrap(True)
        self._diag_lbl.setFont(make_font(8.5))
        self._diag_lbl.setStyleSheet(f"color: {TOKENS['text_secondary']};")
        btn_audit = QPushButton("Run System Audit")
        btn_audit.clicked.connect(self._run_audit)
        btn_export_md = QPushButton("Save Report .md")
        btn_export_md.clicked.connect(self._export_audit_md)
        diag_row.addWidget(self._diag_lbl, stretch=1)
        diag_row.addWidget(btn_audit)
        diag_row.addWidget(btn_export_md)
        rl.addLayout(diag_row)
        vbox.addWidget(rend_box)

        # Cache Management
        cache_box = QGroupBox("Thumbnail Cache & Storage")
        cl = QHBoxLayout(cache_box)
        self._cache_lbl = QLabel()
        self._update_cache_label()
        btn_clear = QPushButton("Clear Thumbnail Cache")
        btn_clear.clicked.connect(self._clear_cache)
        cl.addWidget(self._cache_lbl, stretch=1)
        cl.addWidget(btn_clear)
        vbox.addWidget(cache_box)

        # Folded About Section
        about_box = QGroupBox("About AuraWall")
        al = QVBoxLayout(about_box)
        al.setSpacing(6)
        ab_top = QHBoxLayout()
        ab_ic = QLabel()
        ab_ic.setPixmap(SvgIconCache.pixmap("info", TOKENS["accent_primary"], 18))
        ab_title = QLabel(f"AuraWall v{__version__} • Lively-Compatible Live Wallpaper Engine")
        ab_title.setFont(make_font(10.5, QFont.Weight.DemiBold))
        ab_top.addWidget(ab_ic)
        ab_top.addWidget(ab_title, stretch=1)
        al.addLayout(ab_top)

        env_lbl = QLabel(
            f"Platform: {platform_info.summary}\n"
            f"Backend: {manager.embedder.capability_notes()}\n"
            f"Config directory: {get_config_dir()}"
        )
        env_lbl.setFont(make_font(9.0))
        env_lbl.setStyleSheet(f"color: {TOKENS['text_secondary']};")
        env_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        al.addWidget(env_lbl)
        vbox.addWidget(about_box)

        vbox.addStretch(1)
        wl.addStretch(1)
        wl.addWidget(col, stretch=1)
        wl.addStretch(1)
        scroll.setWidget(wrapper)

    def _update_cache_label(self) -> None:
        mb = self.thumbs.disk_cache_size_bytes() / (1024 * 1024)
        self._cache_lbl.setText(f"Disk thumbnail cache: {mb:.2f} MB")

    def _clear_cache(self) -> None:
        self.thumbs.clear_cache()
        self._update_cache_label()

    def _run_audit(self) -> None:
        from aurawall.diagnostics import run_system_audit

        rep = run_system_audit()
        summary_lines = [
            f"OS: {rep.distro} ({rep.session_type}) • DE: {rep.desktop_env} / {rep.window_manager}",
            f"GPU: {rep.gpu_summary} • GL: {rep.opengl_renderer} • Recommended: {rep.recommended_render_mode}",
        ]
        for e in rep.entries:
            summary_lines.append(f"[{e.status}] {e.feature}: {e.detail}")
        self._diag_lbl.setText("\n".join(summary_lines))

    def _export_audit_md(self) -> None:
        from aurawall.diagnostics import run_system_audit

        rep = run_system_audit()
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Compatibility Report",
            str(Path.home() / "nova-compatibility-report.md"),
            "Markdown (*.md)",
        )
        if out_path:
            Path(out_path).write_text(rep.to_markdown(), encoding="utf-8")
