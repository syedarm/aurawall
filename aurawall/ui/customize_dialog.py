"""Dynamic Customize dialog generated from LivelyProperties.json."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFormLayout,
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


class CustomizeDialog(QDialog):
    """Generates live LivelyProperties controls (slider, color, checkbox, dropdown, etc.)."""

    def __init__(
        self,
        item: WallpaperItem,
        manager: WallpaperManager,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.item = item
        self.manager = manager
        self.schema = load_lively_properties(item)
        self.values = load_saved_property_values(item)
        self._widgets: dict[str, tuple[str, Any, dict[str, Any]]] = {}

        self.setWindowTitle(f"Customize — {item.title}")
        self.resize(460, 540)
        if parent is not None:
            self.setStyleSheet(parent.styleSheet())

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        header = QLabel(f"Customize: {item.title}")
        header.setStyleSheet("font-size: 16px; font-weight: 700;")
        root.addWidget(header)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        container = QWidget()
        self._form = QFormLayout(container)
        self._form.setSpacing(12)
        scroll.setWidget(container)
        root.addWidget(scroll, stretch=1)

        self._build_controls()

        btn_row = QHBoxLayout()
        btn_reset = QPushButton("Restore Defaults")
        btn_reset.clicked.connect(self._restore_defaults)
        btn_close = QPushButton("Done")
        btn_close.setObjectName("PrimaryButton")
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_reset)
        btn_row.addStretch(1)
        btn_row.addWidget(btn_close)
        root.addLayout(btn_row)

    def _build_controls(self) -> None:
        while self._form.rowCount():
            self._form.removeRow(0)
        self._widgets.clear()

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
                lbl.setStyleSheet("font-weight: 700; color: #8BE9FD; padding-top: 6px;")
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

                val_lbl = QLabel(f"{val_num:g}")
                val_lbl.setFixedWidth(48)
                val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

                def on_slide(raw_v: int, k=key, sc=scale, st=step, lbl=val_lbl) -> None:
                    actual = round(raw_v / sc, 4) if sc > 1 else (raw_v if st >= 1 and isinstance(st, int) else raw_v / sc)
                    if st >= 1 and float(st).is_integer():
                        actual = int(round(actual))
                    lbl.setText(f"{actual:g}")
                    self.manager.update_property(self.item, k, actual)

                slider.valueChanged.connect(on_slide)
                row_w = QWidget()
                row_l = QHBoxLayout(row_w)
                row_l.setContentsMargins(0, 0, 0, 0)
                row_l.addWidget(slider, stretch=1)
                row_l.addWidget(val_lbl)
                if help_text:
                    row_w.setToolTip(help_text)
                self._form.addRow(label_text, row_w)
                self._widgets[key] = ("slider", (slider, val_lbl, scale), spec)

            elif ctype == "color":
                hex_col = str(cur_val or "#FFFFFF")
                btn = QPushButton(hex_col.upper())
                self._style_color_btn(btn, hex_col)

                def pick_color(_=False, k=key, b=btn) -> None:
                    initial = QColor(b.text())
                    chosen = QColorDialog.getColor(initial, self, f"Pick Color — {k}")
                    if chosen.isValid():
                        hx = chosen.name().upper()
                        b.setText(hx)
                        self._style_color_btn(b, hx)
                        self.manager.update_property(self.item, k, hx)

                btn.clicked.connect(pick_color)
                if help_text:
                    btn.setToolTip(help_text)
                self._form.addRow(label_text, btn)
                self._widgets[key] = ("color", btn, spec)

            elif ctype == "checkbox":
                chk = QCheckBox(label_text)
                chk.setChecked(bool(cur_val))
                chk.toggled.connect(lambda state, k=key: self.manager.update_property(self.item, k, state))
                if help_text:
                    chk.setToolTip(help_text)
                self._form.addRow("", chk)
                self._widgets[key] = ("checkbox", chk, spec)

            elif ctype == "dropdown":
                combo = QComboBox()
                items = [str(x) for x in spec.get("items", [])]
                combo.addItems(items)
                idx = int(cur_val) if cur_val is not None else 0
                if 0 <= idx < len(items):
                    combo.setCurrentIndex(idx)
                combo.currentIndexChanged.connect(
                    lambda i, k=key: self.manager.update_property(self.item, k, int(i))
                )
                if help_text:
                    combo.setToolTip(help_text)
                self._form.addRow(label_text, combo)
                self._widgets[key] = ("dropdown", combo, spec)

            elif ctype == "folderdropdown":
                combo = QComboBox()
                rel_folder = str(spec.get("folder", ""))
                target_dir = wallpaper_dir / rel_folder
                files: list[str] = []
                if target_dir.is_dir():
                    files = sorted(
                        f"{rel_folder}/{p.name}".lstrip("/")
                        for p in target_dir.iterdir()
                        if p.is_file()
                    )
                for f in files:
                    combo.addItem(Path(f).name, f)
                if cur_val:
                    idx = combo.findData(str(cur_val))
                    if idx >= 0:
                        combo.setCurrentIndex(idx)
                combo.currentIndexChanged.connect(
                    lambda _i, c=combo, k=key: self.manager.update_property(self.item, k, str(c.currentData() or ""))
                )
                self._form.addRow(label_text, combo)
                self._widgets[key] = ("folderdropdown", combo, spec)

            elif ctype == "textbox":
                edit = QLineEdit(str(cur_val or ""))
                edit.textChanged.connect(lambda txt, k=key: self.manager.update_property(self.item, k, txt))
                if help_text:
                    edit.setToolTip(help_text)
                self._form.addRow(label_text, edit)
                self._widgets[key] = ("textbox", edit, spec)

            elif ctype == "button":
                btn = QPushButton(label_text)
                btn.clicked.connect(lambda _=False, k=key: self.manager.update_property(self.item, k, True))
                self._form.addRow("", btn)
                self._widgets[key] = ("button", btn, spec)

    @staticmethod
    def _style_color_btn(btn: QPushButton, hex_color: str) -> None:
        c = QColor(hex_color)
        fg = "#000000" if c.lightness() > 140 else "#FFFFFF"
        btn.setStyleSheet(f"background-color: {hex_color}; color: {fg}; border: 1px solid #444;")

    def _restore_defaults(self) -> None:
        self.values = self.manager.reset_properties(self.item)
        self._build_controls()
