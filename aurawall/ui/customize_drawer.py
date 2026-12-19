"""Non-modal slide-over Customize Inspector Drawer for LivelyProperties.json."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QRect,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QColorDialog,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from aurawall.config import load_lively_properties, load_saved_property_values
from aurawall.models import WallpaperItem
from aurawall.renderer.manager import WallpaperManager
from aurawall.ui.theme import SvgIconCache, TOKENS, make_font


class FluentSwitch(QAbstractButton):
    """Custom painted 38x20 toggle switch."""

    def __init__(self, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(38, 20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect()
        if self.isChecked():
            p.setBrush(QColor(TOKENS["accent_primary"]))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(r, 10, 10)
            p.setBrush(QColor(TOKENS["on_accent"]))
            p.drawEllipse(r.width() - 17, 3, 14, 14)
        else:
            p.setBrush(QColor("#2A2A32"))
            p.setPen(QPen(QColor("#4B5563"), 1))
            p.drawRoundedRect(r.adjusted(0, 0, -1, -1), 10, 10)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#9A9AA6"))
            p.drawEllipse(3, 3, 14, 14)


class CustomizeDrawer(QWidget):
    """352px parented slide-over overlay (12px painted scrim + 340px #222229 body)."""

    closed = Signal()

    SCRIM_W = 12
    BODY_W = 340

    def __init__(self, manager: WallpaperManager, parent: QWidget) -> None:
        super().__init__(parent)
        self.manager = manager
        self.item: WallpaperItem | None = None
        self.schema: dict[str, dict[str, Any]] = {}
        self.values: dict[str, Any] = {}
        self._widgets: dict[str, tuple[str, Any, dict[str, Any]]] = {}
        self._is_open = False
        self._pending_updates: dict[str, Any] = {}
        self._color_dialog: QColorDialog | None = None

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(16)
        self._debounce.timeout.connect(self._flush_updates)

        self._anim = QPropertyAnimation(self, b"pos", self)
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.finished.connect(self._on_anim_finished)

        root = QHBoxLayout(self)
        root.setContentsMargins(self.SCRIM_W, 0, 0, 0)
        root.setSpacing(0)

        self._body = QFrame(self)
        self._body.setStyleSheet(
            f"QFrame#DrawerBody {{ background-color: {TOKENS['bg_drawer']}; border-left: 1px solid {TOKENS['border_subtle']}; }}"
        )
        self._body.setObjectName("DrawerBody")
        root.addWidget(self._body)

        body_layout = QVBoxLayout(self._body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        # Sticky 52px header
        header = QFrame()
        header.setFixedHeight(52)
        header.setStyleSheet(f"border-bottom: 1px solid {TOKENS['border_subtle']}; background: transparent;")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 0, 12, 0)
        self._title_lbl = QLabel("Customize")
        self._title_lbl.setFont(make_font(10.5, QFont.Weight.DemiBold))
        self._title_lbl.setStyleSheet(f"color: {TOKENS['text_primary']}; border: none;")
        hl.addWidget(self._title_lbl, stretch=1)

        btn_close = QPushButton()
        btn_close.setFixedSize(28, 28)
        btn_close.setIcon(SvgIconCache.icon("x", TOKENS["text_secondary"], 16))
        btn_close.setStyleSheet(
            "QPushButton { background: transparent; border: none; border-radius: 6px; padding: 0; } "
            "QPushButton:hover { background: #2E2E38; }"
        )
        btn_close.clicked.connect(self.close_drawer)
        hl.addWidget(btn_close)
        body_layout.addWidget(header)

        # Scrollable body
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._form_container = QWidget()
        self._form_container.setStyleSheet("background: transparent;")
        self._form = QFormLayout(self._form_container)
        self._form.setContentsMargins(16, 16, 16, 16)
        self._form.setSpacing(14)
        scroll.setWidget(self._form_container)
        body_layout.addWidget(scroll, stretch=1)

        # Sticky 56px footer
        footer = QFrame()
        footer.setFixedHeight(56)
        footer.setStyleSheet(f"border-top: 1px solid {TOKENS['border_subtle']}; background: transparent;")
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(16, 0, 16, 0)
        self._btn_reset = QPushButton(" Restore Defaults")
        self._btn_reset.setFixedHeight(34)
        self._btn_reset.setIcon(SvgIconCache.icon("rotate-ccw", TOKENS["text_secondary"], 14))
        self._btn_reset.clicked.connect(self._restore_defaults)
        fl.addWidget(self._btn_reset)
        fl.addStretch(1)
        body_layout.addWidget(footer)

        self.hide()

    def is_open(self) -> bool:
        return self._is_open

    def _target_size(self) -> tuple[int, int]:
        pw = self.parentWidget().width() if self.parentWidget() else 960
        ph = self.parentWidget().height() if self.parentWidget() else 640
        body_w = min(self.BODY_W, max(240, pw - 56))
        return body_w + self.SCRIM_W, max(240, ph - 56)

    def sync_geometry(self) -> None:
        if self.parentWidget() is None:
            return
        w, h = self._target_size()
        pw = self.parentWidget().width()
        self.setFixedSize(w, h)
        if self._is_open and self._anim.state() != QPropertyAnimation.State.Running:
            self.move(pw - w, 0)

    def open_for(self, item: WallpaperItem) -> None:
        self.item = item
        self._title_lbl.setText(item.title)
        self.schema = load_lively_properties(item)
        self.values = load_saved_property_values(item)
        self._build_controls()

        w, h = self._target_size()
        pw = self.parentWidget().width() if self.parentWidget() else 960
        self.setFixedSize(w, h)

        if not self._is_open:
            self._is_open = True
            self.move(pw, 0)
            self.show()
            self.raise_()
            self._anim.stop()
            self._anim.setStartValue(QPoint(pw, 0))
            self._anim.setEndValue(QPoint(pw - w, 0))
            self._anim.start()
        else:
            self.move(pw - w, 0)
            self.raise_()

    def close_drawer(self) -> None:
        if not self._is_open:
            return
        self._is_open = False
        pw = self.parentWidget().width() if self.parentWidget() else 960
        self._anim.stop()
        self._anim.setStartValue(self.pos())
        self._anim.setEndValue(QPoint(pw, 0))
        self._anim.start()
        self.closed.emit()

    def _on_anim_finished(self) -> None:
        if not self._is_open:
            self.hide()

    def _queue_update(self, key: str, value: Any) -> None:
        self._pending_updates[key] = value
        if not self._debounce.isActive():
            self._debounce.start()

    def _flush_updates(self) -> None:
        if self.item is None or not self._pending_updates:
            return
        for k, v in list(self._pending_updates.items()):
            self.manager.update_property(self.item, k, v)
        self._pending_updates.clear()

    def _build_controls(self) -> None:
        while self._form.rowCount():
            self._form.removeRow(0)
        self._widgets.clear()

        if self.item is None or not self.schema:
            empty = QLabel("This wallpaper has no customizable properties.")
            empty.setFont(make_font(9.5))
            empty.setWordWrap(True)
            empty.setStyleSheet(f"color: {TOKENS['text_secondary']};")
            self._form.addRow(empty)
            self._btn_reset.setEnabled(False)
            return

        self._btn_reset.setEnabled(True)
        wallpaper_dir = Path(self.item.path).parent

        for key, spec in self.schema.items():
            if not isinstance(spec, dict):
                continue
            ctype = str(spec.get("type", "")).lower()
            label_text = str(spec.get("text", key))
            help_text = str(spec.get("help", ""))
            cur_val = self.values.get(key, spec.get("value"))

            if ctype == "label":
                lbl = QLabel(label_text)
                lbl.setFont(make_font(9.5, QFont.Weight.DemiBold))
                lbl.setStyleSheet(f"color: {TOKENS['accent_primary']}; padding-top: 6px;")
                self._form.addRow(lbl)
                continue

            if ctype == "slider":
                step = float(spec.get("step", 1) or 1)
                mn = float(spec.get("min", 0))
                mx = float(spec.get("max", 100))
                scale = max(1, int(round(1.0 / step))) if step < 1 else 1
                slider = QSlider(Qt.Orientation.Horizontal)
                slider.setRange(int(round(mn * scale)), int(round(mx * scale)))
                val_num = float(cur_val if cur_val is not None else mn)
                slider.setValue(int(round(val_num * scale)))

                pill = QLabel(f"{val_num:g}")
                pill.setFont(make_font(8.5, QFont.Weight.Medium))
                pill.setFixedWidth(44)
                pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
                pill.setStyleSheet(
                    f"background-color: {TOKENS['bg_hover']}; color: {TOKENS['text_primary']}; border-radius: 10px; padding: 2px 6px;"
                )

                def on_slide(raw_v: int, k=key, sc=scale, st=step, lbl=pill) -> None:
                    actual = round(raw_v / sc, 4) if sc > 1 else raw_v / sc
                    if st >= 1 and float(st).is_integer():
                        actual = int(round(actual))
                    lbl.setText(f"{actual:g}")
                    self._queue_update(k, actual)

                slider.valueChanged.connect(on_slide)
                row_w = QWidget()
                row_l = QHBoxLayout(row_w)
                row_l.setContentsMargins(0, 0, 0, 0)
                row_l.setSpacing(8)
                row_l.addWidget(slider, stretch=1)
                row_l.addWidget(pill)
                if help_text:
                    row_w.setToolTip(help_text)
                self._form.addRow(self._make_row_label(label_text), row_w)
                self._widgets[key] = ("slider", (slider, pill, scale), spec)

            elif ctype == "color":
                hex_col = str(cur_val or "#FFFFFF").upper()
                swatch = QPushButton()
                swatch.setFixedSize(26, 26)
                swatch.setCursor(Qt.CursorShape.PointingHandCursor)
                self._style_swatch(swatch, hex_col)

                hex_lbl = QLabel(hex_col)
                hex_lbl.setFont(make_font(8.5, QFont.Weight.Medium))
                hex_lbl.setStyleSheet(f"color: {TOKENS['text_secondary']};")

                def pick_color(_=False, k=key, b=swatch, hl=hex_lbl) -> None:
                    dlg = QColorDialog(QColor(hl.text()), self)
                    dlg.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog, True)
                    dlg.currentColorChanged.connect(
                        lambda c: (
                            hl.setText(c.name().upper()),
                            self._style_swatch(b, c.name().upper()),
                            self._queue_update(k, c.name().upper()),
                        )
                    )
                    dlg.show()
                    self._color_dialog = dlg

                swatch.clicked.connect(pick_color)
                row_w = QWidget()
                row_l = QHBoxLayout(row_w)
                row_l.setContentsMargins(0, 0, 0, 0)
                row_l.setSpacing(8)
                row_l.addWidget(swatch)
                row_l.addWidget(hex_lbl)
                row_l.addStretch(1)
                self._form.addRow(self._make_row_label(label_text), row_w)
                self._widgets[key] = ("color", swatch, spec)

            elif ctype == "checkbox":
                sw = FluentSwitch(bool(cur_val))
                sw.toggled.connect(lambda state, k=key: self.manager.update_property(self.item, k, state))  # type: ignore[arg-type]
                if help_text:
                    sw.setToolTip(help_text)
                self._form.addRow(self._make_row_label(label_text), sw)
                self._widgets[key] = ("checkbox", sw, spec)

            elif ctype == "dropdown":
                combo = QComboBox()
                combo.setFixedHeight(34)
                items = [str(x) for x in spec.get("items", [])]
                combo.addItems(items)
                idx = int(cur_val) if cur_val is not None else 0
                if 0 <= idx < len(items):
                    combo.setCurrentIndex(idx)
                combo.currentIndexChanged.connect(
                    lambda i, k=key: self.manager.update_property(self.item, k, int(i))  # type: ignore[arg-type]
                )
                self._form.addRow(self._make_row_label(label_text), combo)
                self._widgets[key] = ("dropdown", combo, spec)

            elif ctype == "folderdropdown":
                combo = QComboBox()
                combo.setFixedHeight(34)
                rel_folder = str(spec.get("folder", ""))
                target_dir = wallpaper_dir / rel_folder
                if target_dir.is_dir():
                    for p in sorted(target_dir.iterdir()):
                        if p.is_file():
                            combo.addItem(p.name, f"{rel_folder}/{p.name}".lstrip("/"))
                if cur_val:
                    idx = combo.findData(str(cur_val))
                    if idx >= 0:
                        combo.setCurrentIndex(idx)
                combo.currentIndexChanged.connect(
                    lambda _i, c=combo, k=key: self.manager.update_property(
                        self.item, k, str(c.currentData() or "")  # type: ignore[arg-type]
                    )
                )
                self._form.addRow(self._make_row_label(label_text), combo)
                self._widgets[key] = ("folderdropdown", combo, spec)

            elif ctype == "textbox":
                edit = QLineEdit(str(cur_val or ""))
                edit.textChanged.connect(lambda txt, k=key: self._queue_update(k, txt))
                self._form.addRow(self._make_row_label(label_text), edit)
                self._widgets[key] = ("textbox", edit, spec)

            elif ctype == "button":
                btn = QPushButton(label_text)
                btn.setFixedHeight(32)
                btn.clicked.connect(lambda _=False, k=key: self.manager.update_property(self.item, k, True))  # type: ignore[arg-type]
                self._form.addRow("", btn)
                self._widgets[key] = ("button", btn, spec)

    @staticmethod
    def _make_row_label(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setFont(make_font(9.5))
        lbl.setStyleSheet(f"color: {TOKENS['text_primary']};")
        return lbl

    @staticmethod
    def _style_swatch(btn: QPushButton, hex_color: str) -> None:
        btn.setStyleSheet(
            f"background-color: {hex_color}; border: 1px solid #4A4A55; border-radius: 6px; padding: 0;"
        )

    def _restore_defaults(self) -> None:
        if self.item is None:
            return
        self.values = self.manager.reset_properties(self.item)
        self._build_controls()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        scrim = QLinearGradient(0, 0, self.SCRIM_W, 0)
        scrim.setColorAt(0.0, QColor(0, 0, 0, 0))
        scrim.setColorAt(1.0, QColor(0, 0, 0, 90))
        p.fillRect(QRect(0, 0, self.SCRIM_W, self.height()), scrim)


# Backward-compatible export alias if tests or callers import CustomizeDialog
CustomizeDialog = CustomizeDrawer
