"""NOVA Wallpaper views: HomeDashboardPage, DiscoverPage, StudioPage, SchedulerPage, DetailsDialog."""

from __future__ import annotations

from pathlib import Path
import uuid

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from aurawall.database import LibraryDatabase, extract_media_metadata
from aurawall.models import AppConfig, ScheduleRule, WallpaperItem, WallpaperType
from aurawall.providers import DiscoverService, RemoteWallpaperResult
from aurawall.scheduler import WallpaperScheduler, current_day_phase
from aurawall.studio import StudioProjectSpec, build_studio_wallpaper
from aurawall.ui.theme import SvgIconCache, TOKENS, make_font
from aurawall.ui.thumbnails import ThumbnailService
from aurawall.ui.widgets import WallpaperCard


class WallpaperDetailsDialog(QDialog):
    """Wallpaper details view with metadata, favorite toggle, collection assignment, and apply."""

    apply_clicked = Signal(object)
    favorite_toggled = Signal(str, bool)

    def __init__(
        self,
        item: WallpaperItem,
        db: LibraryDatabase,
        thumbs: ThumbnailService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.item = item
        self.db = db
        self.setWindowTitle(f"Details — {item.title}")
        self.resize(520, 520)
        if parent is not None:
            self.setStyleSheet(parent.styleSheet())

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(12)

        preview = QLabel()
        preview.setFixedHeight(230)
        preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview.setStyleSheet(f"background: {TOKENS['bg_stage']}; border-radius: 10px; border: 1px solid {TOKENS['border_subtle']};")
        pm = thumbs.get_or_request(item)
        if pm is not None and not pm.isNull():
            preview.setPixmap(pm.scaled(460, 226, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        root.addWidget(preview)

        title = QLabel(item.title)
        title.setFont(make_font(14.0, QFont.Weight.Bold))
        root.addWidget(title)

        meta = extract_media_metadata(Path(item.path), item.wallpaper_type)
        if meta["file_size"] and not item.file_size:
            db.update_file_metadata(item.id, meta)
        res = item.resolution or meta["resolution"] or "Dynamic / Responsive"
        size_mb = (item.file_size or meta["file_size"]) / (1024 * 1024)
        fps = item.fps or meta["fps"]
        color_hex = item.dominant_color or meta["dominant_color"] or "—"

        info_text = (
            f"Type: {item.wallpaper_type.value.upper()}   •   Author: {item.author}\n"
            f"Resolution: {res}   •   Size: {size_mb:.2f} MB"
            + (f"   •   FPS: {fps:g}" if fps else "")
            + f"\nDominant Color: {color_hex}   •   Source: {item.source_provider}"
            + (f"\nLicense: {item.license_name}" if item.license_name else "")
            + (f"\nTags: {', '.join(item.tags)}" if item.tags else "")
        )
        info_lbl = QLabel(info_text)
        info_lbl.setFont(make_font(9.0))
        info_lbl.setWordWrap(True)
        info_lbl.setStyleSheet(f"color: {TOKENS['text_secondary']};")
        root.addWidget(info_lbl)

        if item.description:
            desc = QLabel(item.description)
            desc.setWordWrap(True)
            root.addWidget(desc)

        # Collection picker
        col_row = QHBoxLayout()
        col_row.addWidget(QLabel("Add to Collection:"))
        col_combo = QComboBox()
        for c in db.list_collections():
            col_combo.addItem(c["name"], c["id"])
        btn_add_col = QPushButton("Add")
        btn_add_col.clicked.connect(
            lambda: (
                db.add_to_collection(int(col_combo.currentData()), item.id),
                QMessageBox.information(self, "Collection", f"Added '{item.title}' to '{col_combo.currentText()}'."),
            )
            if col_combo.count() > 0
            else None
        )
        col_row.addWidget(col_combo, stretch=1)
        col_row.addWidget(btn_add_col)
        root.addLayout(col_row)

        btn_row = QHBoxLayout()
        is_fav = db.is_favorite(item.id)
        btn_fav = QPushButton("Unfavorite" if is_fav else "Favorite")
        btn_fav.setIcon(SvgIconCache.icon("heart", TOKENS["accent_primary"] if is_fav else TOKENS["text_secondary"], 15))

        def toggle_fav() -> None:
            new_state = not db.is_favorite(item.id)
            db.set_favorite(item.id, new_state)
            btn_fav.setText("Unfavorite" if new_state else "Favorite")
            self.favorite_toggled.emit(item.id, new_state)

        btn_fav.clicked.connect(toggle_fav)
        btn_apply = QPushButton("Set as Wallpaper")
        btn_apply.setObjectName("PrimaryCTA")
        btn_apply.clicked.connect(lambda: (self.apply_clicked.emit(item), self.accept()))
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.accept)

        btn_row.addWidget(btn_fav)
        btn_row.addStretch(1)
        btn_row.addWidget(btn_close)
        btn_row.addWidget(btn_apply)
        root.addLayout(btn_row)


class HomeDashboardPage(QWidget):
    """NOVA Home screen: Featured spotlight, Recently Used, Collections, and Quick Actions."""

    apply_requested = Signal(object)
    customize_requested = Signal(object)
    navigate_to = Signal(int)

    def __init__(
        self,
        db: LibraryDatabase,
        thumbs: ThumbnailService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.thumbs = thumbs
        self._library: list[WallpaperItem] = []
        self._featured: WallpaperItem | None = None

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        canvas = QWidget()
        canvas.setObjectName("HomeCanvas")
        canvas.setStyleSheet(f"QWidget#HomeCanvas {{ background-color: {TOKENS['bg_canvas']}; }}")
        self._vbox = QVBoxLayout(canvas)
        self._vbox.setContentsMargins(24, 20, 24, 24)
        self._vbox.setSpacing(18)

        # Hero Featured Card
        self._hero = QFrame()
        self._hero.setMinimumHeight(216)
        self._hero.setStyleSheet(
            "QFrame { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #131C33, stop:0.55 #18172B, stop:1 #22132F); "
            "border: 1px solid rgba(56, 189, 248, 0.35); border-radius: 14px; }"
        )
        hl = QHBoxLayout(self._hero)
        hl.setContentsMargins(20, 18, 20, 18)
        hl.setSpacing(22)

        self._hero_thumb = QLabel()
        self._hero_thumb.setFixedSize(320, 180)
        self._hero_thumb.setStyleSheet(
            f"background: {TOKENS['bg_stage']}; border-radius: 10px; border: 1px solid rgba(56, 189, 248, 0.25);"
        )
        hl.addWidget(self._hero_thumb)

        meta_col = QVBoxLayout()
        meta_col.setSpacing(7)
        tag = QLabel("  3D REAL-TIME TELEMETRY · FLAGSHIP SCENE  ")
        tag.setFont(make_font(8.0, QFont.Weight.Bold))
        tag.setStyleSheet(
            "color: #7DD3FC; background: rgba(56, 189, 248, 0.14); border: 1px solid rgba(56, 189, 248, 0.32); "
            "border-radius: 10px; padding: 3px 8px;"
        )
        self._hero_title = QLabel("NOVA: Living Reactor 3D")
        self._hero_title.setFont(make_font(16.5, QFont.Weight.Bold))
        self._hero_title.setStyleSheet("border: none; background: transparent;")
        self._hero_desc = QLabel("Real-time Three.js 3D reactor & shader worlds reactive to CPU, GPU, RAM, network streams, and storage.")
        self._hero_desc.setWordWrap(True)
        self._hero_desc.setFont(make_font(9.5))
        self._hero_desc.setStyleSheet(f"color: {TOKENS['text_secondary']}; border: none; background: transparent;")
        meta_col.addWidget(tag, alignment=Qt.AlignmentFlag.AlignLeft)
        meta_col.addWidget(self._hero_title)
        meta_col.addWidget(self._hero_desc, stretch=1)

        cta_row = QHBoxLayout()
        cta_row.setSpacing(8)
        btn_apply = QPushButton("Apply Featured")
        btn_apply.setObjectName("PrimaryCTA")
        btn_apply.setFixedHeight(36)
        btn_apply.setIcon(SvgIconCache.icon("play", "#FFFFFF", 14))
        btn_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_apply.clicked.connect(lambda: self.apply_requested.emit(self._featured) if self._featured else None)

        btn_cust = QPushButton("Customize 3D")
        btn_cust.setFixedHeight(36)
        btn_cust.setIcon(SvgIconCache.icon("sliders-h", TOKENS["accent_primary"], 14))
        btn_cust.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cust.clicked.connect(lambda: self.customize_requested.emit(self._featured) if self._featured else None)

        btn_studio = QPushButton("Studio")
        btn_studio.setFixedHeight(36)
        btn_studio.setIcon(SvgIconCache.icon("sparkles", TOKENS["kpi_violet"], 14))
        btn_studio.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_studio.clicked.connect(lambda: self.navigate_to.emit(3))

        btn_discover = QPushButton("Discover")
        btn_discover.setFixedHeight(36)
        btn_discover.setIcon(SvgIconCache.icon("compass", TOKENS["text_secondary"], 14))
        btn_discover.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_discover.clicked.connect(lambda: self.navigate_to.emit(1))

        cta_row.addWidget(btn_apply)
        cta_row.addWidget(btn_cust)
        cta_row.addWidget(btn_studio)
        cta_row.addWidget(btn_discover)
        cta_row.addStretch(1)
        meta_col.addLayout(cta_row)
        hl.addLayout(meta_col, stretch=1)
        self._vbox.addWidget(self._hero)

        # Compatibility Notice Banner (shown only if Wayland/limitations)
        self._compat_banner = QFrame()
        self._compat_banner.setStyleSheet(
            f"QFrame {{ background-color: #261F14; border: 1px solid {TOKENS['status_paused']}; border-radius: 8px; }}"
        )
        cbl = QHBoxLayout(self._compat_banner)
        cbl.setContentsMargins(14, 10, 14, 10)
        self._compat_lbl = QLabel("")
        self._compat_lbl.setWordWrap(True)
        self._compat_lbl.setStyleSheet("border: none; color: #FDE68A;")
        cbl.addWidget(self._compat_lbl, stretch=1)
        btn_diag = QPushButton("View Diagnostics")
        btn_diag.clicked.connect(lambda: self.navigate_to.emit(7))
        cbl.addWidget(btn_diag)
        self._compat_banner.hide()
        self._vbox.addWidget(self._compat_banner)

        # Featured Cyber / Hacker & Recently Used Visual Preview Strip
        rec_hdr_row = QHBoxLayout()
        rec_hdr = QLabel("Featured Hacker, 3D & Recent Wallpapers")
        rec_hdr.setFont(make_font(12.0, QFont.Weight.DemiBold))
        btn_all_lib = QPushButton("Browse All  →")
        btn_all_lib.setFlat(True)
        btn_all_lib.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_all_lib.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {TOKENS['accent_primary']}; font-weight: 600; }}")
        btn_all_lib.clicked.connect(lambda: self.navigate_to.emit(2))
        rec_hdr_row.addWidget(rec_hdr)
        rec_hdr_row.addStretch(1)
        rec_hdr_row.addWidget(btn_all_lib)
        self._vbox.addLayout(rec_hdr_row)

        self._recent_row = QHBoxLayout()
        self._recent_row.setSpacing(14)
        self._vbox.addLayout(self._recent_row)

        # Smart Workspaces & Collections
        col_hdr = QLabel("Smart Collections & Tools")
        col_hdr.setFont(make_font(12.0, QFont.Weight.DemiBold))
        self._vbox.addWidget(col_hdr)
        self._cols_row = QHBoxLayout()
        self._cols_row.setSpacing(12)
        self._vbox.addLayout(self._cols_row)

        self._vbox.addStretch(1)
        scroll.setWidget(canvas)

    def set_compatibility_warning(self, text: str) -> None:
        if text:
            self._compat_lbl.setText(text)
            self._compat_banner.show()
        else:
            self._compat_banner.hide()

    @staticmethod
    def _rounded_thumb(pm: QPixmap, w: int, h: int, radius: int = 10) -> QPixmap:
        scaled = pm.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
        sx = max(0, (scaled.width() - w) // 2)
        sy = max(0, (scaled.height() - h) // 2)
        cropped = scaled.copy(sx, sy, w, h)
        out = QPixmap(w, h)
        out.fill(Qt.GlobalColor.transparent)
        p = QPainter(out)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(0, 0, w, h, radius, radius)
        p.setClipPath(path)
        p.drawPixmap(0, 0, cropped)
        p.end()
        return out

    def refresh(self, library: list[WallpaperItem]) -> None:
        self._library = library
        by_id = {w.id: w for w in library}
        self._featured = by_id.get("builtin:nova_3d_reactor") or by_id.get("builtin:neon_orbital_3d") or (library[0] if library else None)
        if self._featured:
            self._hero_title.setText(self._featured.title)
            self._hero_desc.setText(self._featured.description or self._featured.path)
            pm = self.thumbs.get_or_request(self._featured)
            if pm is not None and not pm.isNull():
                self._hero_thumb.setPixmap(self._rounded_thumb(pm, 320, 180, 10))

        while self._recent_row.count():
            ch = self._recent_row.takeAt(0)
            if ch.widget():
                ch.widget().deleteLater()

        recent_ids = self.db.recent_ids(6)
        featured_id = self._featured.id if self._featured else None
        ordered_ids: list[str] = []
        # Always surface flagship hacker themes visibly on Home alongside user recents
        for fid in ("builtin:mastery_hacker", "builtin:phantom_breach", "builtin:neon_orbital_3d"):
            if fid in by_id and fid != featured_id and fid not in ordered_ids and len(ordered_ids) < 2:
                ordered_ids.append(fid)
        for rid in recent_ids:
            if rid in by_id and rid != featured_id and rid not in ordered_ids:
                ordered_ids.append(rid)
        for w in library:
            if len(ordered_ids) >= 4:
                break
            if w.id != featured_id and w.id not in ordered_ids:
                ordered_ids.append(w.id)
        rec_items = [by_id[rid] for rid in ordered_ids[:4]] or library[:4]
        for it in rec_items[:4]:
            card = WallpaperCard(it, has_properties=bool(it.properties_path), parent=self)
            card.setFixedHeight(152)
            pm = self.thumbs.get_or_request(it)
            if pm is not None and not pm.isNull():
                card.set_thumbnail(pm)
            card.clicked.connect(self.apply_requested.emit)
            card.customize_requested.connect(self.customize_requested.emit)
            self._recent_row.addWidget(card, stretch=1)

        while self._cols_row.count():
            ch = self._cols_row.takeAt(0)
            if ch.widget():
                ch.widget().deleteLater()

        built_cnt = sum(1 for w in library if w.builtin)
        custom_cnt = sum(1 for w in library if not w.builtin)
        fav_cnt = sum(1 for w in library if self.db.is_favorite(w.id))
        smart_cards = [
            ("library", TOKENS["accent_primary"], "Gallery Scenes", f"{built_cnt} built-in 3D & live", 2),
            ("film", TOKENS["kpi_violet"], "My Media", f"{custom_cnt} imported wallpapers", 2),
            ("heart", TOKENS["kpi_emerald"], "Favorites", f"{fav_cnt} starred items", 2),
            ("sparkles", TOKENS["kpi_amber"], "Wallpaper Studio", "Create custom 3D/shaders", 3),
        ]
        for icon_name, accent, title_txt, sub_txt, nav_idx in smart_cards:
            card = QPushButton()
            card.setFixedHeight(78)
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            card.setStyleSheet(
                f"QPushButton {{ background: {TOKENS['bg_card']}; border: 1px solid {TOKENS['border_subtle']}; "
                f"border-left: 3px solid {accent}; border-radius: 10px; text-align: left; }}"
                f"QPushButton:hover {{ background: {TOKENS['bg_hover']}; border-color: {accent}; }}"
            )
            hl_card = QHBoxLayout(card)
            hl_card.setContentsMargins(14, 10, 14, 10)
            hl_card.setSpacing(12)
            ic_lbl = QLabel()
            ic_lbl.setFixedSize(34, 34)
            ic_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ic_lbl.setPixmap(SvgIconCache.pixmap(icon_name, accent, 18, self.devicePixelRatioF() or 1.0))
            ic_lbl.setStyleSheet(f"background: {TOKENS['bg_stage']}; border-radius: 8px; border: none;")
            hl_card.addWidget(ic_lbl)

            cl = QVBoxLayout()
            cl.setSpacing(2)
            ct = QLabel(title_txt)
            ct.setFont(make_font(10.0, QFont.Weight.DemiBold))
            ct.setStyleSheet("border: none; background: transparent;")
            cc = QLabel(sub_txt)
            cc.setFont(make_font(8.5))
            cc.setStyleSheet(f"color: {TOKENS['text_secondary']}; border: none; background: transparent;")
            cl.addWidget(ct)
            cl.addWidget(cc)
            hl_card.addLayout(cl, stretch=1)
            card.clicked.connect(lambda _=False, idx=nav_idx: self.navigate_to.emit(idx))
            self._cols_row.addWidget(card, stretch=1)


class DiscoverPage(QWidget):
    """Online wallpaper discovery (Wallhaven) & Download Manager."""

    wallpaper_downloaded = Signal(object)

    def __init__(
        self,
        config: AppConfig,
        db: LibraryDatabase,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.service = DiscoverService(config, db, self)
        self.db = db
        self._thumb_nam = QNetworkAccessManager(self)
        self._results: list[RemoteWallpaperResult] = []
        self._thumb_labels: dict[str, QLabel] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)

        top = QHBoxLayout()
        h1 = QLabel("Discover Wallpapers")
        h1.setFont(make_font(15.0, QFont.Weight.Bold))
        top.addWidget(h1)
        top.addStretch(1)
        self._status_lbl = QLabel("Provider: Wallhaven SFW API (Attribution & license preserved)")
        self._status_lbl.setFont(make_font(8.5))
        self._status_lbl.setStyleSheet(f"color: {TOKENS['text_secondary']};")
        top.addWidget(self._status_lbl)
        root.addLayout(top)

        # Search + Filters
        flt = QHBoxLayout()
        flt.setSpacing(8)
        self._q = QLineEdit()
        self._q.setPlaceholderText("Search cyberpunk, nature, minimal, 4K...")
        self._q.returnPressed.connect(self._do_search)
        flt.addWidget(self._q, stretch=1)

        self._cat = QComboBox()
        for k, lbl in [("all", "All Categories"), ("general", "General"), ("anime", "Anime"), ("people", "People")]:
            self._cat.addItem(lbl, k)
        flt.addWidget(self._cat)

        self._res = QComboBox()
        for k, lbl in [("", "Any Res"), ("1920x1080", "1080p+"), ("2560x1440", "1440p+"), ("3840x2160", "4K+")]:
            self._res.addItem(lbl, k)
        flt.addWidget(self._res)

        self._sort = QComboBox()
        for k, lbl in [("toplist", "Trending"), ("date_added", "Latest"), ("favorites", "Most Favorited"), ("random", "Random")]:
            self._sort.addItem(lbl, k)
        flt.addWidget(self._sort)

        btn_go = QPushButton("Search")
        btn_go.setObjectName("PrimaryCTA")
        btn_go.clicked.connect(self._do_search)
        flt.addWidget(btn_go)
        root.addLayout(flt)

        # Results scroll area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._grid_host = QWidget()
        self._grid_host.setObjectName("DiscoverGrid")
        self._grid_host.setStyleSheet(f"QWidget#DiscoverGrid {{ background: {TOKENS['bg_canvas']}; }}")
        self._grid_l = QVBoxLayout(self._grid_host)
        self._grid_l.setSpacing(12)
        scroll.setWidget(self._grid_host)
        root.addWidget(scroll, stretch=1)

        self.service.search_completed.connect(self._on_results)
        self.service.search_failed.connect(self._on_search_error)
        self.service.download_progress.connect(lambda _id, pct: self._status_lbl.setText(f"Downloading... {pct}%"))
        self.service.download_completed.connect(self._on_downloaded)
        self.service.download_failed.connect(lambda _id, err: self._status_lbl.setText(f"Download failed: {err}"))

    def _do_search(self) -> None:
        self._status_lbl.setText("Searching Wallhaven...")
        self.service.search_wallhaven(
            query=self._q.text(),
            category=str(self._cat.currentData()),
            atleast=str(self._res.currentData()),
            sorting=str(self._sort.currentData()),
        )

    def _on_search_error(self, err: str) -> None:
        self._status_lbl.setText(f"Offline or provider error: {err}")

    def _on_results(self, results: list[RemoteWallpaperResult]) -> None:
        self._results = results
        self._thumb_labels.clear()
        while self._grid_l.count():
            ch = self._grid_l.takeAt(0)
            if ch.widget():
                ch.widget().deleteLater()

        self._status_lbl.setText(f"Showing {len(results)} results")
        # 2-column clean horizontal rows with thumbnail + metadata + Download & Apply
        for i in range(0, len(results), 2):
            row_w = QWidget()
            rl = QHBoxLayout(row_w)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(12)
            for item in results[i:i + 2]:
                card = self._make_remote_card(item)
                rl.addWidget(card, stretch=1)
            if len(results[i:i + 2]) == 1:
                rl.addStretch(1)
            self._grid_l.addWidget(row_w)
        self._grid_l.addStretch(1)

    def _make_remote_card(self, r: RemoteWallpaperResult) -> QFrame:
        card = QFrame()
        card.setFixedHeight(118)
        card.setStyleSheet(
            f"QFrame {{ background: {TOKENS['bg_card']}; border: 1px solid {TOKENS['border_subtle']}; border-radius: 10px; }}"
        )
        hl = QHBoxLayout(card)
        hl.setContentsMargins(10, 10, 12, 10)
        hl.setSpacing(12)

        thumb = QLabel("Loading...")
        thumb.setFixedSize(168, 96)
        thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        thumb.setStyleSheet(f"background: {TOKENS['bg_stage']}; border-radius: 6px; border: none;")
        hl.addWidget(thumb)
        self._thumb_labels[r.id] = thumb
        self._fetch_thumb(r.id, r.preview_url)

        col = QVBoxLayout()
        t = QLabel(r.title)
        t.setFont(make_font(10.0, QFont.Weight.DemiBold))
        t.setStyleSheet("border: none;")
        size_mb = r.file_size / (1024 * 1024) if r.file_size else 0.0
        sub = QLabel(f"{r.resolution} • {size_mb:.1f} MB • {r.license_name}")
        sub.setFont(make_font(8.0))
        sub.setWordWrap(True)
        sub.setStyleSheet(f"color: {TOKENS['text_secondary']}; border: none;")
        col.addWidget(t)
        col.addWidget(sub, stretch=1)

        btn_dl = QPushButton("Download && Apply")
        btn_dl.setObjectName("PrimaryCTA")
        btn_dl.setFixedHeight(30)
        btn_dl.clicked.connect(lambda _=False, res=r: self.service.download(res))
        col.addWidget(btn_dl, alignment=Qt.AlignmentFlag.AlignLeft)
        hl.addLayout(col, stretch=1)
        return card

    def _fetch_thumb(self, rid: str, url: str) -> None:
        if not url:
            return
        req = QNetworkRequest(QUrl(url))
        req.setTransferTimeout(8000)
        reply = self._thumb_nam.get(req)

        def done() -> None:
            try:
                if reply.error() == QNetworkReply.NetworkError.NoError:
                    pm = QPixmap()
                    if pm.loadFromData(bytes(reply.readAll())):
                        lbl = self._thumb_labels.get(rid)
                        if lbl is not None:
                            lbl.setPixmap(pm.scaled(168, 96, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))
            finally:
                reply.deleteLater()

        reply.finished.connect(done)

    def _on_downloaded(self, _dl_id: str, item: WallpaperItem) -> None:
        self._status_lbl.setText(f"Downloaded & saved: {item.title}")
        self.wallpaper_downloaded.emit(item)


class StudioPage(QWidget):
    """Interactive NOVA Wallpaper Studio: compose image/video/gradient + particles + clock + mouse FX."""

    studio_created = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._bg_media = ""
        self._top_col = "#090D1A"
        self._bot_col = "#1B1536"
        self._fx_col = "#38BDF8"

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        wrapper = QWidget()
        wrapper.setObjectName("StudioCanvas")
        wrapper.setStyleSheet(f"QWidget#StudioCanvas {{ background: {TOKENS['bg_canvas']}; }}")
        wl = QHBoxLayout(wrapper)
        wl.setContentsMargins(28, 24, 28, 28)

        col = QWidget()
        col.setMaximumWidth(860)
        vbox = QVBoxLayout(col)
        vbox.setSpacing(14)

        h1 = QLabel("NOVA Wallpaper Studio")
        h1.setFont(make_font(15.0, QFont.Weight.Bold))
        sub = QLabel("Build custom interactive live wallpapers combining backdrops, particle systems, clocks & mouse glow.")
        sub.setFont(make_font(9.5))
        sub.setStyleSheet(f"color: {TOKENS['text_secondary']};")
        vbox.addWidget(h1)
        vbox.addWidget(sub)

        box = QGroupBox("Project Composer")
        form = QFormLayout(box)
        form.setSpacing(12)

        self._title = QLineEdit("My Custom Studio Scene")
        form.addRow("Project Name:", self._title)

        self._bg_mode = QComboBox()
        self._bg_mode.addItem("Gradient Backdrop", "gradient")
        self._bg_mode.addItem("Custom Image Backdrop", "image")
        self._bg_mode.addItem("Custom Video Backdrop", "video")
        form.addRow("Base Layer:", self._bg_mode)

        media_row = QHBoxLayout()
        self._media_lbl = QLabel("No backdrop file selected (using gradient)")
        self._media_lbl.setStyleSheet(f"color: {TOKENS['text_secondary']};")
        btn_pick = QPushButton("Browse Image/Video...")
        btn_pick.clicked.connect(self._pick_media)
        media_row.addWidget(self._media_lbl, stretch=1)
        media_row.addWidget(btn_pick)
        form.addRow("Backdrop Media:", media_row)

        self._fx = QComboBox()
        for k, lbl in [
            ("constellation", "Constellation Network"),
            ("fireflies", "Glowing Fireflies"),
            ("snow", "Soft Snowfall"),
            ("rain", "Cyber Rain"),
            ("none", "None"),
        ]:
            self._fx.addItem(lbl, k)
        form.addRow("Particle Overlay:", self._fx)

        col_row = QHBoxLayout()
        self._btn_fx_col = QPushButton("Effect Color (#38BDF8)")
        self._btn_fx_col.clicked.connect(self._pick_fx_color)
        col_row.addWidget(self._btn_fx_col)
        col_row.addStretch(1)
        form.addRow("Accent Color:", col_row)

        self._density = QSlider(Qt.Orientation.Horizontal)
        self._density.setRange(20, 200)
        self._density.setValue(90)
        form.addRow("Particle Density:", self._density)

        self._chk_clock = QCheckBox("Overlay live clock && date")
        self._chk_clock.setChecked(True)
        form.addRow("HUD Clock:", self._chk_clock)

        self._chk_mouse = QCheckBox("Interactive mouse aura / glow")
        self._chk_mouse.setChecked(True)
        form.addRow("Interactivity:", self._chk_mouse)

        vbox.addWidget(box)

        btn_create = QPushButton("Create && Apply Live Wallpaper")
        btn_create.setObjectName("PrimaryCTA")
        btn_create.setFixedHeight(38)
        btn_create.clicked.connect(self._create_project)
        vbox.addWidget(btn_create, alignment=Qt.AlignmentFlag.AlignLeft)
        vbox.addStretch(1)

        wl.addStretch(1)
        wl.addWidget(col, stretch=1)
        wl.addStretch(1)
        scroll.setWidget(wrapper)

    def _pick_media(self) -> None:
        fp, _ = QFileDialog.getOpenFileName(
            self,
            "Select Studio Backdrop",
            str(Path.home()),
            "Media (*.png *.jpg *.jpeg *.webp *.mp4 *.webm *.mkv);;All Files (*)",
        )
        if fp:
            self._bg_media = fp
            self._media_lbl.setText(Path(fp).name)
            if Path(fp).suffix.lower() in {".mp4", ".webm", ".mkv"}:
                self._bg_mode.setCurrentIndex(2)
            else:
                self._bg_mode.setCurrentIndex(1)

    def _pick_fx_color(self) -> None:
        c = QColorDialog.getColor(QColor(self._fx_col), self, "Pick Particle Accent Color")
        if c.isValid():
            self._fx_col = c.name().upper()
            self._btn_fx_col.setText(f"Effect Color ({self._fx_col})")

    def _create_project(self) -> None:
        spec = StudioProjectSpec(
            title=self._title.text().strip() or "Studio Scene",
            bg_mode=str(self._bg_mode.currentData()),
            bg_media_path=self._bg_media,
            bg_color_top=self._top_col,
            bg_color_bottom=self._bot_col,
            particle_effect=str(self._fx.currentData()),
            particle_color=self._fx_col,
            particle_count=self._density.value(),
            show_clock=self._chk_clock.isChecked(),
            mouse_fx=self._chk_mouse.isChecked(),
        )
        item = build_studio_wallpaper(spec)
        self.studio_created.emit(item)


class SchedulerPage(QWidget):
    """Time-of-day, day-phase (sunrise/day/sunset/night), and rotation scheduler."""

    def __init__(
        self,
        config: AppConfig,
        db: LibraryDatabase,
        scheduler: WallpaperScheduler,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.db = db
        self.scheduler = scheduler
        self._library: list[WallpaperItem] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)

        top = QHBoxLayout()
        h1 = QLabel("Wallpaper Scheduler")
        h1.setFont(make_font(15.0, QFont.Weight.Bold))
        top.addWidget(h1)
        top.addStretch(1)
        self._phase_lbl = QLabel(f"Current Day Phase: {current_day_phase().title()}")
        self._phase_lbl.setStyleSheet(f"color: {TOKENS['accent_primary']};")
        top.addWidget(self._phase_lbl)
        root.addLayout(top)

        chk_row = QHBoxLayout()
        self._chk_enable = QCheckBox("Enable Automatic Wallpaper Scheduling")
        self._chk_enable.setChecked(config.scheduler_enabled)
        self._chk_enable.toggled.connect(self._toggle_scheduler)
        btn_eval = QPushButton("Run Schedule Now")
        btn_eval.clicked.connect(lambda: self.scheduler.evaluate_now(force=True))
        chk_row.addWidget(self._chk_enable)
        chk_row.addStretch(1)
        chk_row.addWidget(btn_eval)
        root.addLayout(chk_row)

        add_box = QGroupBox("Add Schedule Rule")
        al = QHBoxLayout(add_box)
        self._rule_name = QLineEdit()
        self._rule_name.setPlaceholderText("Rule name (e.g. Night Mode)")
        self._mode = QComboBox()
        self._mode.addItem("Day Phase", "day_phase")
        self._mode.addItem("Time (HH:MM)", "time")
        self._mode.addItem("Interval Rotation", "interval")

        self._phase = QComboBox()
        for ph in ("sunrise", "day", "sunset", "night"):
            self._phase.addItem(ph.title(), ph)

        self._time_edit = QLineEdit("18:00")
        self._time_edit.setFixedWidth(72)

        self._wp_combo = QComboBox()
        btn_add = QPushButton("Add Rule")
        btn_add.setObjectName("PrimaryCTA")
        btn_add.clicked.connect(self._add_rule)

        al.addWidget(self._rule_name, stretch=1)
        al.addWidget(self._mode)
        al.addWidget(self._phase)
        al.addWidget(self._time_edit)
        al.addWidget(self._wp_combo, stretch=1)
        al.addWidget(btn_add)
        root.addWidget(add_box)

        self._list = QListWidget()
        self._list.setStyleSheet(
            f"QListWidget {{ background: {TOKENS['bg_card']}; border: 1px solid {TOKENS['border_subtle']}; border-radius: 10px; padding: 6px; }}"
        )
        root.addWidget(self._list, stretch=1)

        btn_del = QPushButton("Delete Selected Rule")
        btn_del.setObjectName("DangerBtn")
        btn_del.clicked.connect(self._delete_selected)
        root.addWidget(btn_del, alignment=Qt.AlignmentFlag.AlignLeft)

        self._refresh_rules()

    def set_library(self, items: list[WallpaperItem]) -> None:
        self._library = items
        self._wp_combo.clear()
        for it in items:
            self._wp_combo.addItem(it.title, it.id)

    def _toggle_scheduler(self, enabled: bool) -> None:
        self.config.scheduler_enabled = enabled
        from aurawall.config import save_config

        save_config(self.config)
        if enabled:
            self.scheduler.evaluate_now(force=True)

    def _add_rule(self) -> None:
        if self._wp_combo.count() == 0:
            return
        rule = ScheduleRule(
            id=f"sch_{uuid.uuid4().hex[:8]}",
            name=self._rule_name.text().strip() or "Scheduled Wallpaper",
            mode=str(self._mode.currentData()),
            wallpaper_id=str(self._wp_combo.currentData()),
            start_time=self._time_edit.text().strip() or "08:00",
            day_phase=str(self._phase.currentData()),
            interval_minutes=30,
            enabled=True,
        )
        self.db.save_schedule(rule)
        self._rule_name.clear()
        self._refresh_rules()

    def _delete_selected(self) -> None:
        cur = self._list.currentItem()
        if cur is None:
            return
        rid = str(cur.data(Qt.ItemDataRole.UserRole))
        self.db.delete_schedule(rid)
        self._refresh_rules()

    def _refresh_rules(self) -> None:
        self._list.clear()
        by_id = {w.id: w.title for w in self._library}
        for r in self.db.list_schedules():
            wp_title = by_id.get(r.wallpaper_id, r.wallpaper_id)
            when = r.day_phase.title() if r.mode == "day_phase" else (r.start_time if r.mode == "time" else f"Every {r.interval_minutes}m")
            li = QListWidgetItem(f"{r.name}  —  [{r.mode}: {when}]  →  {wp_title}")
            li.setData(Qt.ItemDataRole.UserRole, r.id)
            self._list.addItem(li)
