"""Custom painted & animated Fluent UI widgets for AuraWall."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QParallelAnimationGroup,
    QPoint,
    QPropertyAnimation,
    QRect,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QMovie,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QMenu,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpacerItem,
    QVBoxLayout,
    QWidget,
)

from aurawall.models import WallpaperItem, WallpaperType
from aurawall.ui.theme import SvgIconCache, TOKENS, make_font


class ResponsiveFlowLayout(QLayout):
    """Responsive 16:9 card flow layout recalculating column widths cleanly on resize."""

    def __init__(
        self,
        parent: QWidget | None = None,
        margin: int = 24,
        gap: int = 16,
        min_w: int = 240,
        max_w: int = 340,
    ) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._margin = margin
        self._gap = gap
        self._min_w = min_w
        self._max_w = max_w

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), apply_geom=False)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, apply_geom=True)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        return QSize(self._min_w, 180)

    def _do_layout(self, rect: QRect, apply_geom: bool) -> int:
        avail = max(self._min_w, rect.width() - 2 * self._margin)
        cols = max(1, (avail + self._gap) // (self._min_w + self._gap))
        card_w = min(self._max_w, (avail - (cols - 1) * self._gap) // cols)
        media_w = max(160, card_w - 8)
        media_h = int(media_w * 9 / 16)
        card_h = media_h + 8

        x0 = rect.x() + self._margin
        y = rect.y() + self._margin

        for idx, item in enumerate(self._items):
            col = idx % cols
            row = idx // cols
            cx = x0 + col * (card_w + self._gap)
            cy = y + row * (card_h + self._gap)
            if apply_geom:
                item.setGeometry(QRect(cx, cy, card_w, card_h))

        rows = (len(self._items) + cols - 1) // cols if self._items else 0
        total_h = 2 * self._margin + (rows * card_h + max(0, rows - 1) * self._gap)
        return max(total_h, 60)


class KpiCard(QFrame):
    """High-contrast color-graded KPI metric card for live system & engine visibility."""

    def __init__(self, title: str, icon_name: str, accent_hex: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._accent = QColor(accent_hex)
        self.setMinimumSize(140, 72)
        self.setMaximumHeight(80)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 12, 10)
        layout.setSpacing(10)

        self._icon_lbl = QLabel()
        self._icon_lbl.setFixedSize(32, 32)
        self._icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon_lbl.setPixmap(SvgIconCache.pixmap(icon_name, color=accent_hex, size=17))
        tint = QColor(accent_hex)
        tint.setAlpha(28)
        self._icon_lbl.setStyleSheet(
            f"background-color: rgba({tint.red()},{tint.green()},{tint.blue()},28); border-radius: 8px;"
        )
        layout.addWidget(self._icon_lbl)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        self._lbl_title = QLabel(title.upper())
        self._lbl_title.setFont(make_font(7.5, QFont.Weight.DemiBold))
        self._lbl_title.setStyleSheet(f"color: {TOKENS['text_secondary']}; background: transparent;")

        self._lbl_val = QLabel("—")
        self._lbl_val.setFont(make_font(10.5, QFont.Weight.Bold))
        self._lbl_val.setStyleSheet(f"color: {TOKENS['text_primary']}; background: transparent;")

        self._lbl_sub = QLabel("")
        self._lbl_sub.setFont(make_font(8.0))
        self._lbl_sub.setStyleSheet(f"color: {TOKENS['text_secondary']}; background: transparent;")

        text_col.addWidget(self._lbl_title)
        text_col.addWidget(self._lbl_val)
        text_col.addWidget(self._lbl_sub)
        layout.addLayout(text_col, stretch=1)
        self._raw_val = "—"
        self._raw_sub = ""

    def set_metric(self, value: str, subtitle: str = "", accent_hex: str | None = None) -> None:
        self._raw_val = value
        self._raw_sub = subtitle
        self._apply_elide()
        if accent_hex:
            self._accent = QColor(accent_hex)
            self.update()

    def _apply_elide(self) -> None:
        avail = max(60, self._lbl_val.width() if self._lbl_val.width() > 20 else 150)
        fm_v = QFontMetrics(self._lbl_val.font())
        fm_s = QFontMetrics(self._lbl_sub.font())
        self._lbl_val.setText(fm_v.elidedText(self._raw_val, Qt.TextElideMode.ElideRight, avail))
        self._lbl_sub.setText(fm_s.elidedText(self._raw_sub, Qt.TextElideMode.ElideRight, avail))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_elide()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect().adjusted(0, 0, -1, -1)

        path = QPainterPath()
        path.addRoundedRect(r, 10, 10)
        p.setClipPath(path)

        # Subtle top-left tinted gradient on #1E1E24 card surface
        grad = QLinearGradient(0, 0, r.width(), r.height())
        accent_tint = QColor(self._accent)
        accent_tint.setAlpha(20)
        grad.setColorAt(0.0, QColor(TOKENS["bg_card"]).lighter(108))
        grad.setColorAt(1.0, QColor(TOKENS["bg_card"]))
        p.fillRect(r, grad)
        p.fillRect(QRect(0, 0, r.width() // 2, r.height()), accent_tint)

        # 3px color-graded left accent strip
        p.fillRect(QRect(0, 0, 4, self.height()), self._accent)

        p.setClipping(False)
        p.setPen(QPen(QColor(TOKENS["border_subtle"]), 1))
        p.drawRoundedRect(r, 10, 10)


class WallpaperCard(QWidget):
    """Lively v2.1 edge-to-edge 16:9 visual wallpaper tile with custom paintEvent."""

    clicked = Signal(object)
    customize_requested = Signal(object)
    details_requested = Signal(object)
    apply_to_monitor = Signal(object, str)
    export_requested = Signal(object)
    remove_requested = Signal(object)

    def __init__(
        self,
        item: WallpaperItem,
        has_properties: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.item = item
        self.has_properties = has_properties
        self._pixmap: QPixmap | None = None
        self._movie: QMovie | None = None
        self._active = False
        self._monitor_badge = ""
        self._hover_t = 0.0
        self._hovered_btn: str = ""  # "", "kebab", "cust"

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(140)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_anim_val)

    def _get_hover_t(self) -> float:
        return self._hover_t

    def _set_hover_t(self, val: float) -> None:
        self._hover_t = val
        self.update()

    hover_t = Property(float, _get_hover_t, _set_hover_t)

    def _on_anim_val(self, v: object) -> None:
        self._hover_t = float(v)  # type: ignore[arg-type]
        self.update()

    def set_thumbnail(self, pixmap: QPixmap) -> None:
        self._pixmap = pixmap
        self.update()

    def set_active(self, active: bool, monitor_badge: str = "") -> None:
        if self._active != active or self._monitor_badge != monitor_badge:
            self._active = active
            self._monitor_badge = monitor_badge
            self.update()

    def _media_rect(self) -> QRect:
        return self.rect().adjusted(4, 4, -4, -4)

    def _kebab_rect(self) -> QRect:
        mr = self._media_rect()
        return QRect(mr.right() - 8 - 28, mr.top() + 8, 28, 28)

    def _customize_rect(self) -> QRect:
        kr = self._kebab_rect()
        w = 88
        return QRect(kr.left() - 6 - w, kr.top(), w, 28)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover_t)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        if self.item.wallpaper_type == WallpaperType.GIF and Path(self.item.path).exists():
            if self._movie is None:
                self._movie = QMovie(self.item.path, parent=self)
                self._movie.frameChanged.connect(lambda _f: self.update())
            self._movie.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered_btn = ""
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover_t)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        if self._movie is not None:
            self._movie.stop()
        super().leaveEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        if self._movie is not None:
            self._movie.stop()
        super().hideEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        pos = event.position().toPoint()
        new_hover = ""
        if self._kebab_rect().contains(pos):
            new_hover = "kebab"
        elif self.has_properties and self._customize_rect().contains(pos):
            new_hover = "cust"
        if new_hover != self._hovered_btn:
            self._hovered_btn = new_hover
            self.update()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            self._show_context_menu(event.globalPosition().toPoint())
            return
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            if self._kebab_rect().contains(pos):
                self._show_context_menu(event.globalPosition().toPoint())
                return
            if self.has_properties and self._customize_rect().contains(pos):
                self.customize_requested.emit(self.item)
                return
            self.clicked.emit(self.item)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit(self.item)
            return
        super().keyPressEvent(event)

    def _show_context_menu(self, global_pos: QPoint) -> None:
        menu = QMenu(self)
        act_apply = menu.addAction(SvgIconCache.icon("play", "#38BDF8", 14), "Set as Wallpaper")
        act_apply.triggered.connect(lambda: self.clicked.emit(self.item))

        if self.has_properties:
            act_cust = menu.addAction(SvgIconCache.icon("sliders-h", "#F4F4F8", 14), "Customize Properties...")
            act_cust.triggered.connect(lambda: self.customize_requested.emit(self.item))

        act_det = menu.addAction(SvgIconCache.icon("info", "#9A9AA6", 14), "Wallpaper Details...")
        act_det.triggered.connect(lambda: self.details_requested.emit(self.item))

        if self.item.wallpaper_type != WallpaperType.URL:
            act_exp = menu.addAction(SvgIconCache.icon("download", "#9A9AA6", 14), "Export .zip Package...")
            act_exp.triggered.connect(lambda: self.export_requested.emit(self.item))

        if not self.item.builtin:
            menu.addSeparator()
            act_del = menu.addAction(SvgIconCache.icon("trash-2", "#EF4444", 14), "Remove")
            act_del.triggered.connect(lambda: self.remove_requested.emit(self.item))

        menu.exec(global_pos)

    @staticmethod
    def _type_icon_name(wtype: WallpaperType) -> str:
        return {
            WallpaperType.VIDEO: "film",
            WallpaperType.URL: "globe",
            WallpaperType.WEB: "cpu",
            WallpaperType.GIF: "image",
            WallpaperType.IMAGE: "image",
        }.get(wtype, "image")

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        mr = self._media_rect()
        dpr = self.devicePixelRatioF() or 1.0

        # Outer 4px halo for active wallpaper or keyboard focus
        if self._active:
            halo_pen = QPen(QColor(0, 212, 255, 72), 4)
            p.setPen(halo_pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(mr.adjusted(-1, -1, 1, 1), 11, 11)
        if self.hasFocus():
            focus_pen = QPen(QColor(TOKENS["accent_primary"]), 2)
            p.setPen(focus_pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(mr.adjusted(-2, -2, 2, 2), 12, 12)

        # Clip media to 10px rounded rect
        clip = QPainterPath()
        clip.addRoundedRect(mr, 10, 10)
        p.save()
        p.setClipPath(clip)

        # Placeholder background
        p.fillRect(mr, QColor(TOKENS["bg_card"]))

        # Thumbnail or active GIF frame with smooth 1.0 -> 1.04 zoom
        pm = (
            self._movie.currentPixmap()
            if (self._movie is not None and self._movie.state() == QMovie.MovieState.Running)
            else self._pixmap
        )
        if pm is not None and not pm.isNull():
            zoom = 1.0 + 0.04 * self._hover_t
            zw = mr.width() * zoom
            zh = mr.height() * zoom
            zx = mr.x() - (zw - mr.width()) / 2.0
            zy = mr.y() - (zh - mr.height()) / 2.0
            p.drawPixmap(QRect(int(zx), int(zy), int(zw), int(zh)), pm)

        # Top 1px specular edge
        p.setPen(QPen(QColor(255, 255, 255, 22), 1))
        p.drawLine(mr.left() + 8, mr.top() + 1, mr.right() - 8, mr.top() + 1)

        # Quick-Apply translucent play badge fading in on hover
        if self._hover_t > 0.05:
            p.setOpacity(min(0.95, self._hover_t))
            play_r = QRect(mr.center().x() - 20, mr.center().y() - 22, 40, 40)
            p.setPen(QPen(QColor(56, 189, 248, 190), 1.5))
            p.setBrush(QColor(12, 16, 28, 210))
            p.drawEllipse(play_r)
            p.drawPixmap(play_r.left() + 12, play_r.top() + 11, SvgIconCache.pixmap("play", "#38BDF8", 18, dpr))
            p.setOpacity(1.0)

        # Bottom gradient scrim (dynamic QFontMetrics height for DPI safety)
        title_font = make_font(10.5, QFont.Weight.DemiBold)
        badge_font = make_font(8.5, QFont.Weight.Medium)
        fm_title = QFontMetrics(title_font)
        fm_badge = QFontMetrics(badge_font)
        scrim_h = max(58, fm_title.height() + fm_badge.height() + 26)
        scrim_rect = QRect(mr.left(), mr.bottom() - scrim_h + 1, mr.width(), scrim_h)
        scrim_grad = QLinearGradient(0, scrim_rect.top(), 0, scrim_rect.bottom())
        scrim_grad.setColorAt(0.0, QColor(0, 0, 0, 0))
        scrim_grad.setColorAt(0.45, QColor(10, 12, 20, 145))
        scrim_grad.setColorAt(1.0, QColor(8, 10, 16, 242))
        p.fillRect(scrim_rect, scrim_grad)

        # Line 1: Single-line elided title
        p.setFont(title_font)
        p.setPen(QColor(TOKENS["text_primary"]))
        title_rect = QRect(mr.left() + 10, mr.bottom() - fm_badge.height() - fm_title.height() - 10, mr.width() - 20, fm_title.height() + 2)
        elided_title = fm_title.elidedText(self.item.title, Qt.TextElideMode.ElideRight, title_rect.width())
        p.drawText(title_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_title)

        # Line 2: Compact type badge pill + optional active monitor chip
        type_label = self.item.wallpaper_type.value.upper()
        badge_y = mr.bottom() - fm_badge.height() - 8
        badge_w = 14 + 6 + fm_badge.horizontalAdvance(type_label) + 12
        badge_rect = QRect(mr.left() + 10, badge_y, badge_w, fm_badge.height() + 4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(22, 22, 27, 210))
        p.drawRoundedRect(badge_rect, 4, 4)

        type_icon_pm = SvgIconCache.pixmap(self._type_icon_name(self.item.wallpaper_type), TOKENS["accent_primary"], 12, dpr)
        p.drawPixmap(badge_rect.left() + 5, badge_rect.top() + (badge_rect.height() - 12) // 2, type_icon_pm)
        p.setFont(badge_font)
        p.setPen(QColor(TOKENS["text_secondary"]))
        p.drawText(
            QRect(badge_rect.left() + 21, badge_rect.top(), badge_rect.width() - 24, badge_rect.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            type_label,
        )

        if self._active:
            chip_txt = self._monitor_badge or "ACTIVE"
            cw = fm_badge.horizontalAdvance(chip_txt) + 14
            chip_rect = QRect(mr.right() - 10 - cw, badge_y, cw, fm_badge.height() + 4)
            p.setBrush(QColor(TOKENS["accent_primary"]))
            p.drawRoundedRect(chip_rect, 4, 4)
            p.setPen(QColor(TOKENS["on_accent"]))
            p.drawText(chip_rect, Qt.AlignmentFlag.AlignCenter, chip_txt)

        # Top-right actions: Kebab (...) + conditional Customize pill
        kr = self._kebab_rect()
        kebab_alpha = 0.42 + 0.58 * max(self._hover_t, 1.0 if self.hasFocus() else 0.0)
        p.setOpacity(kebab_alpha)
        p.setBrush(QColor(22, 22, 27, 225) if self._hovered_btn != "kebab" else QColor(TOKENS["bg_hover"]))
        p.setPen(QPen(QColor(TOKENS["border_subtle"]), 1))
        p.drawRoundedRect(kr, 6, 6)
        k_icon = SvgIconCache.pixmap("more-vertical", TOKENS["text_primary"], 16, dpr)
        p.drawPixmap(kr.left() + 6, kr.top() + 6, k_icon)

        if self.has_properties:
            cust_alpha = max(self._hover_t, 1.0 if self.hasFocus() else 0.0)
            if cust_alpha > 0.02:
                cr = self._customize_rect()
                p.setOpacity(cust_alpha)
                p.setBrush(QColor(22, 22, 27, 225) if self._hovered_btn != "cust" else QColor(TOKENS["bg_hover"]))
                p.setPen(QPen(QColor(TOKENS["border_subtle"]), 1))
                p.drawRoundedRect(cr, 6, 6)
                c_icon = SvgIconCache.pixmap("sliders-h", TOKENS["accent_primary"], 14, dpr)
                p.drawPixmap(cr.left() + 8, cr.top() + 7, c_icon)
                p.setFont(badge_font)
                p.setPen(QColor(TOKENS["text_primary"]))
                p.drawText(
                    QRect(cr.left() + 26, cr.top(), cr.width() - 30, cr.height()),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    "Customize",
                )

        p.setOpacity(1.0)
        p.restore()

        # Crisp 1px card border (glows cyan when hovered or active)
        if self._active:
            p.setPen(QPen(QColor(TOKENS["accent_primary"]), 2))
        else:
            idle_c = QColor(TOKENS["border_subtle"])
            hov_c = QColor(TOKENS["accent_primary"])
            mix = QColor(
                int(idle_c.red() + (hov_c.red() - idle_c.red()) * self._hover_t),
                int(idle_c.green() + (hov_c.green() - idle_c.green()) * self._hover_t),
                int(idle_c.blue() + (hov_c.blue() - idle_c.blue()) * self._hover_t),
            )
            p.setPen(QPen(mix, 1.5 if self._hover_t > 0.25 else 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(mr, 10, 10)


class _NavButton(QAbstractButton):
    """40px-high sidebar item rendering 18x18 SVG icon and optional label."""

    def __init__(self, icon_name: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._label = label
        self._expanded = True
        self._hovered = False
        self.setCheckable(True)
        self.setFixedHeight(40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setToolTip(label)

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = expanded
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect()

        if self.isChecked():
            grad = QLinearGradient(0, 0, r.width(), 0)
            grad.setColorAt(0.0, QColor(56, 189, 248, 36))
            grad.setColorAt(1.0, QColor(168, 85, 247, 18))
            p.setBrush(grad)
            p.setPen(QPen(QColor(56, 189, 248, 65), 1))
        elif self._hovered:
            p.setBrush(QColor(TOKENS["bg_drawer"]))
            p.setPen(Qt.PenStyle.NoPen)
        else:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(r.adjusted(0, 1, 0, -1), 8, 8)
        if self.isChecked():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(TOKENS["accent_primary"]))
            p.drawRoundedRect(QRect(2, 10, 3, r.height() - 20), 1.5, 1.5)

        icon_col = TOKENS["accent_primary"] if self.isChecked() else TOKENS["text_secondary"]
        pm = SvgIconCache.pixmap(self._icon_name, icon_col, 18, self.devicePixelRatioF() or 1.0)
        p.drawPixmap(11, (r.height() - 18) // 2, pm)

        if self._expanded and self.width() > 90:
            p.setFont(make_font(9.5, QFont.Weight.DemiBold if self.isChecked() else QFont.Weight.Normal))
            p.setPen(QColor(TOKENS["text_primary"] if self.isChecked() else TOKENS["text_secondary"]))
            p.drawText(
                QRect(41, 0, r.width() - 48, r.height()),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                self._label,
            )


class NavigationRail(QFrame):
    """Collapsible 56px <-> 200px Fluent NavigationView sidebar with animated pill."""

    page_selected = Signal(int)
    quit_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._expanded = True
        self._pill_y = 60.0
        self.setFixedWidth(200)
        self.setStyleSheet(
            f"NavigationRail {{ background-color: {TOKENS['bg_chrome']}; border-right: 1px solid {TOKENS['border_subtle']}; }}"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 10, 8, 10)
        layout.setSpacing(4)

        self._btn_menu = _NavButton("menu", "NOVA Wallpaper", self)
        self._btn_menu.setCheckable(False)
        self._btn_menu.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._btn_menu.clicked.connect(self.toggle_expanded)
        layout.addWidget(self._btn_menu)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._nav_buttons: list[_NavButton] = []

        items = [
            (0, "home", "Home"),
            (1, "compass", "Discover"),
            (2, "library", "My Library"),
            (3, "sparkles", "Studio"),
            (4, "clock", "Scheduler"),
            (5, "plus-square", "Add Wallpaper"),
            (6, "monitor", "Monitors"),
        ]
        for idx, icon, label in items:
            btn = _NavButton(icon, label, self)
            self._group.addButton(btn, idx)
            self._nav_buttons.append(btn)
            layout.addWidget(btn)

        layout.addSpacerItem(QSpacerItem(1, 1, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding))

        btn_settings = _NavButton("settings", "Settings", self)
        self._group.addButton(btn_settings, 7)
        self._nav_buttons.append(btn_settings)
        layout.addWidget(btn_settings)

        self._btn_quit = _NavButton("x", "Quit Engine", self)
        self._btn_quit.setCheckable(False)
        self._btn_quit.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._btn_quit.setToolTip("Stop live wallpapers and exit background engine")
        self._btn_quit.clicked.connect(self.quit_clicked.emit)
        layout.addWidget(self._btn_quit)

        self._nav_buttons[0].setChecked(True)
        self._group.idClicked.connect(self._on_id_clicked)

        self._pill_anim = QVariantAnimation(self)
        self._pill_anim.setDuration(180)
        self._pill_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._pill_anim.valueChanged.connect(self._set_pill_y)

        self._width_anim = QParallelAnimationGroup(self)
        self._min_anim = QPropertyAnimation(self, b"minimumWidth")
        self._max_anim = QPropertyAnimation(self, b"maximumWidth")
        for a in (self._min_anim, self._max_anim):
            a.setDuration(200)
            a.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._width_anim.addAnimation(self._min_anim)
        self._width_anim.addAnimation(self._max_anim)

        QTimer.singleShot(0, self._snap_pill)

    def is_expanded(self) -> bool:
        return self._expanded

    def set_expanded(self, expanded: bool, animate: bool = True) -> None:
        if self._expanded == expanded:
            return
        self._expanded = expanded
        target_w = 200 if expanded else 56
        for b in [self._btn_menu, self._btn_quit, *self._nav_buttons]:
            b.set_expanded(expanded)
        if not animate:
            self.setMinimumWidth(target_w)
            self.setMaximumWidth(target_w)
            return
        self._width_anim.stop()
        cur_w = self.width()
        for a in (self._min_anim, self._max_anim):
            a.setStartValue(cur_w)
            a.setEndValue(target_w)
        self._width_anim.start()

    def toggle_expanded(self) -> None:
        self.set_expanded(not self._expanded, animate=True)

    def select_index(self, index: int) -> None:
        btn = self._group.button(index)
        if btn is not None:
            btn.setChecked(True)
            self._animate_pill_to(btn)

    def _on_id_clicked(self, index: int) -> None:
        btn = self._group.button(index)
        if btn is not None:
            self._animate_pill_to(btn)
        self.page_selected.emit(index)

    def _snap_pill(self) -> None:
        btn = self._group.checkedButton()
        if btn is not None:
            self._pill_y = float(btn.geometry().center().y() - 10)
            self.update()

    def _animate_pill_to(self, btn: QAbstractButton) -> None:
        target_y = float(btn.geometry().center().y() - 10)
        self._pill_anim.stop()
        self._pill_anim.setStartValue(self._pill_y)
        self._pill_anim.setEndValue(target_y)
        self._pill_anim.start()

    def _set_pill_y(self, y: object) -> None:
        self._pill_y = float(y)  # type: ignore[arg-type]
        self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._snap_pill()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)


class NowPlayingBar(QFrame):
    """58px docked transport & live telemetry bar."""

    pause_toggled = Signal()
    power_toggled = Signal(bool)
    volume_changed = Signal(int)
    mute_toggled = Signal()
    speed_cycled = Signal(float)
    route_clicked = Signal()
    customize_clicked = Signal()

    SPEEDS = [0.5, 1.0, 1.5, 2.0]

    def __init__(self, initial_volume: int = 0, initial_speed: float = 1.0, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(58)
        self.setStyleSheet(
            f"NowPlayingBar {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #141620, stop:0.5 #171925, stop:1 #141620); "
            f"border-top: 1px solid #2A3042; }}"
        )
        self._paused = False
        self._power_on = True
        self._muted = initial_volume == 0
        self._speed = initial_speed if initial_speed in self.SPEEDS else 1.0
        self._dot_color = QColor(TOKENS["status_live"])

        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 8, 20, 8)
        layout.setSpacing(12)

        # Left zone: 38x38 mini thumb + title + routing pill
        self._thumb_lbl = QLabel()
        self._thumb_lbl.setFixedSize(38, 38)
        self._thumb_lbl.setStyleSheet(
            f"background-color: {TOKENS['bg_card']}; border: 1px solid {TOKENS['border_subtle']}; border-radius: 7px;"
        )
        layout.addWidget(self._thumb_lbl)

        id_col = QVBoxLayout()
        id_col.setSpacing(2)
        self._title_lbl = QLabel("No Wallpaper Active")
        self._title_lbl.setFont(make_font(10.0, QFont.Weight.DemiBold))
        self._title_lbl.setStyleSheet(f"color: {TOKENS['text_primary']};")

        self._route_btn = QPushButton("All Displays")
        self._route_btn.setFont(make_font(8.5, QFont.Weight.Medium))
        self._route_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._route_btn.setStyleSheet(
            f"QPushButton {{ background-color: {TOKENS['bg_pill']}; color: {TOKENS['text_secondary']}; border: none; border-radius: 10px; padding: 1px 8px; }}"
            f"QPushButton:hover {{ color: {TOKENS['text_primary']}; background-color: {TOKENS['bg_hover']}; }}"
        )
        self._route_btn.clicked.connect(self.route_clicked.emit)
        id_col.addWidget(self._title_lbl)
        id_col.addWidget(self._route_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addLayout(id_col, stretch=1)

        # Center zone: 44x28 capsule play/pause + mute + 110px slider + speed chip
        self._btn_play = QPushButton()
        self._btn_play.setFixedSize(44, 28)
        self._btn_play.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_play.clicked.connect(self.pause_toggled.emit)
        layout.addWidget(self._btn_play)

        self._btn_mute = QPushButton()
        self._btn_mute.setFixedSize(28, 28)
        self._btn_mute.setStyleSheet("QPushButton { background: transparent; border: none; border-radius: 6px; padding: 0; } QPushButton:hover { background: #26262E; }")
        self._btn_mute.clicked.connect(self.mute_toggled.emit)
        layout.addWidget(self._btn_mute)

        self._vol_slider = QSlider(Qt.Orientation.Horizontal)
        self._vol_slider.setRange(0, 100)
        self._vol_slider.setValue(initial_volume)
        self._vol_slider.setFixedWidth(110)
        self._vol_slider.valueChanged.connect(self._on_slider_changed)
        layout.addWidget(self._vol_slider)

        self._btn_speed = QPushButton(f"{self._speed:g}x")
        self._btn_speed.setFixedSize(48, 28)
        self._btn_speed.setFont(make_font(8.5, QFont.Weight.DemiBold))
        self._btn_speed.setStyleSheet(
            f"QPushButton {{ background-color: {TOKENS['bg_pill']}; color: {TOKENS['text_primary']}; border: 1px solid {TOKENS['border_subtle']}; border-radius: 10px; padding: 0; }}"
            f"QPushButton:hover {{ background-color: {TOKENS['bg_hover']}; }}"
        )
        self._btn_speed.clicked.connect(self._cycle_speed)
        layout.addWidget(self._btn_speed)

        self._btn_customize = QPushButton("Customize")
        self._btn_customize.setFixedHeight(28)
        self._btn_customize.setFont(make_font(8.5, QFont.Weight.DemiBold))
        self._btn_customize.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_customize.setIcon(SvgIconCache.icon("sliders-h", TOKENS["accent_primary"], 13))
        self._btn_customize.setStyleSheet(
            f"QPushButton {{ background-color: {TOKENS['bg_pill']}; color: {TOKENS['text_primary']}; border: 1px solid {TOKENS['border_subtle']}; border-radius: 10px; padding: 0 10px; }}"
            f"QPushButton:hover {{ background-color: {TOKENS['bg_hover']}; border-color: {TOKENS['accent_primary']}; }}"
        )
        self._btn_customize.clicked.connect(self.customize_clicked.emit)
        layout.addWidget(self._btn_customize)

        layout.addSpacing(8)

        # Master Wallpaper ON / OFF Toggle (turns live desktop engine on or off cleanly)
        self._btn_power = QPushButton("Wallpaper: ON")
        self._btn_power.setObjectName("EnginePowerBtn")
        self._btn_power.setCheckable(True)
        self._btn_power.setChecked(True)
        self._btn_power.setFixedHeight(28)
        self._btn_power.setFont(make_font(8.5, QFont.Weight.Bold))
        self._btn_power.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_power.setToolTip("Turn live desktop wallpaper ON or OFF (keeps your selection saved)")
        self._btn_power.toggled.connect(self.power_toggled.emit)
        layout.addWidget(self._btn_power)

        # Right zone: status dot + LIVE / PAUSED label
        self._dot_widget = QWidget()
        self._dot_widget.setFixedSize(10, 10)
        layout.addWidget(self._dot_widget)

        self._status_lbl = QLabel("READY")
        self._status_lbl.setFont(make_font(8.5, QFont.Weight.DemiBold))
        self._status_lbl.setStyleSheet(f"color: {TOKENS['text_secondary']};")
        self._status_lbl.setMinimumWidth(84)
        layout.addWidget(self._status_lbl)

        self._refresh_power_style()
        self._refresh_transport_style()

    def _on_slider_changed(self, val: int) -> None:
        self._muted = val == 0
        self._refresh_mute_icon()
        self.volume_changed.emit(val)

    def _cycle_speed(self) -> None:
        idx = self.SPEEDS.index(self._speed) if self._speed in self.SPEEDS else 1
        self._speed = self.SPEEDS[(idx + 1) % len(self.SPEEDS)]
        self._btn_speed.setText(f"{self._speed:g}x")
        self.speed_cycled.emit(self._speed)

    def set_volume_ui(self, volume: int) -> None:
        self._vol_slider.blockSignals(True)
        self._vol_slider.setValue(volume)
        self._vol_slider.blockSignals(False)
        self._muted = volume == 0
        self._refresh_mute_icon()

    def set_active_info(self, title: str, route: str, thumb: QPixmap | None = None) -> None:
        self._title_lbl.setText(title or "No Wallpaper Active")
        self._route_btn.setText(route)
        if thumb is not None and not thumb.isNull():
            scaled = thumb.scaled(36, 36, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            rounded = QPixmap(36, 36)
            rounded.fill(Qt.GlobalColor.transparent)
            p = QPainter(rounded)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            path = QPainterPath()
            path.addRoundedRect(0, 0, 36, 36, 6, 6)
            p.setClipPath(path)
            p.drawPixmap(0, 0, scaled)
            p.end()
            self._thumb_lbl.setPixmap(rounded)
        else:
            self._thumb_lbl.clear()

    def set_power_ui(self, enabled: bool) -> None:
        self._power_on = bool(enabled)
        self._btn_power.blockSignals(True)
        self._btn_power.setChecked(self._power_on)
        self._btn_power.blockSignals(False)
        self._refresh_power_style()

    def _refresh_power_style(self) -> None:
        if self._power_on:
            self._btn_power.setText("Wallpaper: ON")
            self._btn_power.setStyleSheet(
                "QPushButton { background-color: rgba(16, 185, 129, 0.22); color: #6EE7B7; "
                "border: 1px solid #10B981; border-radius: 14px; padding: 0 12px; }"
                "QPushButton:hover { background-color: rgba(16, 185, 129, 0.34); color: #FFFFFF; }"
            )
        else:
            self._btn_power.setText("Wallpaper: OFF")
            self._btn_power.setStyleSheet(
                "QPushButton { background-color: #20222B; color: #94A3B8; "
                "border: 1px solid #3F4457; border-radius: 14px; padding: 0 12px; }"
                "QPushButton:hover { background-color: #2A2D39; color: #F4F4F8; }"
            )

    def set_state(self, paused: bool, status_text: str = "") -> None:
        self._paused = paused
        if not self._power_on or "off" in status_text.lower() or "stopped" in status_text.lower():
            self._dot_color = QColor(TOKENS["text_muted"])
            self._status_lbl.setText("OFF" if not self._power_on else status_text.upper())
        elif paused:
            self._dot_color = QColor(TOKENS["status_paused"])
            self._status_lbl.setText(status_text.upper() if status_text else "PAUSED")
        elif "error" in status_text.lower():
            self._dot_color = QColor(TOKENS["status_error"])
            self._status_lbl.setText(status_text.upper())
        else:
            self._dot_color = QColor(TOKENS["status_live"])
            self._status_lbl.setText("LIVE")
        self._refresh_transport_style()
        self.update()

    def _refresh_mute_icon(self) -> None:
        icon_name = "volume-x" if self._muted else "volume-2"
        self._btn_mute.setIcon(SvgIconCache.icon(icon_name, TOKENS["text_secondary"], 16))

    def _refresh_transport_style(self) -> None:
        self._refresh_mute_icon()
        if self._paused:
            self._btn_play.setIcon(SvgIconCache.icon("play", TOKENS["text_primary"], 16))
            self._btn_play.setStyleSheet(
                f"QPushButton {{ background-color: {TOKENS['bg_paused_pill']}; border: 1px solid {TOKENS['border_subtle']}; border-radius: 14px; }}"
            )
        else:
            self._btn_play.setIcon(SvgIconCache.icon("pause", TOKENS["on_accent"], 16))
            self._btn_play.setStyleSheet(
                f"QPushButton {{ background-color: {TOKENS['accent_primary']}; border: none; border-radius: 14px; }}"
                f"QPushButton:hover {{ background-color: {TOKENS['accent_hover']}; }}"
            )

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        dot_pos = self._dot_widget.pos()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._dot_color)
        p.drawEllipse(dot_pos.x() + 1, dot_pos.y() + 1, 8, 8)


class ToastBanner(QFrame):
    """Non-blocking bottom-right toast above NowPlayingBar."""

    action_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setStyleSheet(
            f"ToastBanner {{ background-color: {TOKENS['bg_drawer']}; border: 1px solid {TOKENS['border_subtle']}; border-radius: 8px; }}"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 12, 10)
        layout.setSpacing(10)

        self._msg = QLabel("")
        self._msg.setFont(make_font(9.5))
        self._msg.setStyleSheet(f"color: {TOKENS['text_primary']};")
        layout.addWidget(self._msg)

        self._btn = QPushButton("Undo")
        self._btn.setFont(make_font(8.5, QFont.Weight.DemiBold))
        self._btn.setStyleSheet(
            f"QPushButton {{ background-color: {TOKENS['bg_pill']}; color: {TOKENS['accent_primary']}; border: none; border-radius: 4px; padding: 4px 10px; }}"
        )
        self._btn.clicked.connect(self._on_action)
        layout.addWidget(self._btn)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def _on_action(self) -> None:
        self._timer.stop()
        self.hide()
        self.action_clicked.emit()

    def show_message(self, text: str, action_label: str = "") -> None:
        self._msg.setText(text)
        if action_label:
            self._btn.setText(action_label)
            self._btn.show()
        else:
            self._btn.hide()
        self.adjustSize()
        self._reposition()
        self.show()
        self.raise_()
        self._timer.start(2500)

    def _reposition(self) -> None:
        if self.parentWidget() is None:
            return
        pw = self.parentWidget().width()
        ph = self.parentWidget().height()
        self.move(max(16, pw - self.width() - 20), max(16, ph - 56 - self.height() - 14))
