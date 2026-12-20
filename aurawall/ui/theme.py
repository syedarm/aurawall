"""Fluent dark color tokens, DPI-safe typography, and cached SVG icon system."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QFont, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

TOKENS = {
    "bg_canvas": "#121216",
    "bg_chrome": "#18181D",
    "bg_stage": "#16161B",
    "bg_input": "#141419",
    "bg_card": "#1E1E24",
    "bg_hover": "#26262E",
    "bg_drawer": "#222229",
    "bg_pill": "#262630",
    "bg_selected": "#1A2630",
    "bg_nav_checked": "#2A2A32",
    "bg_paused_pill": "#2E2E3A",
    "border_subtle": "#2E2E38",
    "border_hover": "#4B5563",
    "border_dashed": "#3E3E4A",
    "border_monitor_idle": "#3C3C48",
    "accent_primary": "#38BDF8",
    "accent_hover": "#60CDFF",
    "accent_pressed": "#0EA5E9",
    "accent_halo": "#00D4FF47",
    "cta_solid": "#0078D4",
    "cta_hover": "#1084E0",
    "cta_pressed": "#006CBD",
    "text_primary": "#F4F4F8",
    "text_secondary": "#9A9AA6",
    "text_muted": "#71717A",
    "on_accent": "#09090B",
    "status_live": "#22C55E",
    "status_paused": "#F59E0B",
    "status_error": "#EF4444",
    "kpi_violet": "#A78BFA",
    "kpi_cyan": "#38BDF8",
    "kpi_emerald": "#22C55E",
    "kpi_amber": "#F59E0B",
}

FONT_FAMILIES = [
    "Inter",
    "Ubuntu",
    "Cantarell",
    "Noto Sans",
    "Segoe UI Variable",
    "Segoe UI",
]

GLOBAL_QSS = """
QMainWindow, QWidget#RootWidget, QDialog {
    background-color: #121216;
    color: #F4F4F8;
}
QLabel {
    color: #F4F4F8;
    background: transparent;
}
QScrollArea {
    background-color: transparent;
    border: none;
}
QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 2px 0;
}
QScrollBar::handle:vertical {
    background: #2E2E38;
    border-radius: 4px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: #4B5563;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QLineEdit {
    background-color: #141419;
    color: #F4F4F8;
    border: 1px solid #2E2E38;
    border-radius: 8px;
    padding: 6px 12px;
}
QLineEdit:focus {
    border: 2px solid #38BDF8;
    padding: 5px 11px;
}
QComboBox {
    background-color: #1E1E24;
    color: #F4F4F8;
    border: 1px solid #2E2E38;
    border-radius: 6px;
    padding: 5px 10px;
    min-height: 22px;
}
QComboBox:hover {
    background-color: #26262E;
    border-color: #4B5563;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QComboBox QAbstractItemView {
    background-color: #222229;
    color: #F4F4F8;
    border: 1px solid #2E2E38;
    selection-background-color: #2A2A32;
}
QPushButton {
    background-color: #1E1E24;
    color: #F4F4F8;
    border: 1px solid #2E2E38;
    border-radius: 6px;
    padding: 6px 14px;
}
QPushButton:hover {
    background-color: #26262E;
    border-color: #4B5563;
}
QPushButton:pressed {
    background-color: #2A2A32;
}
QPushButton#PrimaryCTA {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0284C7, stop:1 #2563EB);
    border: 1px solid #38BDF8;
    color: #FFFFFF;
    font-weight: 600;
}
QPushButton#PrimaryCTA:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0EA5E9, stop:1 #3B82F6);
    border-color: #7DD3FC;
}
QPushButton#PrimaryCTA:pressed {
    background: #0369A1;
}
QPushButton#DangerBtn {
    background-color: #2A191D;
    border: 1px solid #5C2831;
    color: #FCA5A5;
}
QPushButton#DangerBtn:hover {
    background-color: #3D2026;
    border-color: #EF4444;
}
QSlider::groove:horizontal {
    height: 4px;
    background: #33333A;
    border-radius: 2px;
}
QSlider::sub-page:horizontal {
    background: #38BDF8;
    border-radius: 2px;
}
QSlider::handle:horizontal {
    background: #F4F4F8;
    width: 12px;
    height: 12px;
    margin: -4px 0;
    border-radius: 6px;
}
QSlider::handle:horizontal:hover {
    background: #38BDF8;
}
QMenu {
    background-color: #222229;
    color: #F4F4F8;
    border: 1px solid #2E2E38;
    border-radius: 6px;
    padding: 4px;
}
QMenu::item {
    padding: 7px 14px;
    border-radius: 4px;
}
QMenu::item:selected {
    background-color: #2A2A32;
}
QMenu::separator {
    height: 1px;
    background: #2E2E38;
    margin: 4px 6px;
}
QCheckBox {
    spacing: 8px;
    color: #F4F4F8;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #4B5563;
    background-color: #141419;
}
QCheckBox::indicator:checked {
    background-color: #38BDF8;
    border-color: #38BDF8;
}
QGroupBox {
    background-color: #1E1E24;
    border: 1px solid #2E2E38;
    border-radius: 10px;
    margin-top: 12px;
    padding: 14px 12px 12px 12px;
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 14px;
    padding: 0 6px;
    color: #38BDF8;
}
"""


def make_font(pt: float, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont()
    font.setFamilies(FONT_FAMILIES)
    font.setPointSizeF(pt)
    font.setWeight(weight)
    return font


_SVGS: dict[str, str] = {
    "logo": """<svg viewBox="0 0 24 24" fill="none">
      <rect x="2" y="2" width="20" height="20" rx="6" fill="#0078D4"/>
      <circle cx="12" cy="12" r="5.5" fill="#38BDF8"/>
      <circle cx="12" cy="12" r="2.3" fill="#121216"/>
    </svg>""",
    "menu": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round">
      <path d="M4 7h16M4 12h16M4 17h16"/>
    </svg>""",
    "library": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <rect x="3" y="4" width="7" height="7" rx="1.5"/><rect x="14" y="4" width="7" height="7" rx="1.5"/>
      <rect x="3" y="14" width="7" height="6" rx="1.5"/><rect x="14" y="14" width="7" height="6" rx="1.5"/>
    </svg>""",
    "plus-square": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <rect x="3" y="3" width="18" height="18" rx="3"/><path d="M12 8v8M8 12h8"/>
    </svg>""",
    "monitor": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <rect x="2" y="4" width="20" height="13" rx="2"/><path d="M8 21h8M12 17v4"/>
    </svg>""",
    "settings": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <circle cx="12" cy="12" r="3"/>
      <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>
    </svg>""",
    "info": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <circle cx="12" cy="12" r="9"/><path d="M12 16v-4M12 8h.01"/>
    </svg>""",
    "x": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.9" stroke-linecap="round">
      <path d="M18 6L6 18M6 6l12 12"/>
    </svg>""",
    "upload": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>
    </svg>""",
    "play": """<svg viewBox="0 0 24 24" fill="CURRENT">
      <path d="M7 5v14l11-7z"/>
    </svg>""",
    "pause": """<svg viewBox="0 0 24 24" fill="CURRENT">
      <rect x="6.5" y="5" width="4" height="14" rx="1"/><rect x="13.5" y="5" width="4" height="14" rx="1"/>
    </svg>""",
    "volume-2": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <path d="M11 5L6 9H2v6h4l5 4V5z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 6a8.5 8.5 0 0 1 0 12"/>
    </svg>""",
    "volume-x": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <path d="M11 5L6 9H2v6h4l5 4V5z"/><path d="M22 9l-6 6M16 9l6 6"/>
    </svg>""",
    "sliders-h": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round">
      <path d="M4 6h16M4 12h16M4 18h16"/><circle cx="9" cy="6" r="2" fill="#18181D"/><circle cx="15" cy="12" r="2" fill="#18181D"/><circle cx="10" cy="18" r="2" fill="#18181D"/>
    </svg>""",
    "more-vertical": """<svg viewBox="0 0 24 24" fill="CURRENT">
      <circle cx="12" cy="5.5" r="1.75"/><circle cx="12" cy="12" r="1.75"/><circle cx="12" cy="18.5" r="1.75"/>
    </svg>""",
    "trash-2": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>
    </svg>""",
    "search": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.7" stroke-linecap="round">
      <circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>
    </svg>""",
    "folder-open": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>
    </svg>""",
    "link": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/>
      <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>
    </svg>""",
    "file-plus": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><path d="M12 18v-6M9 15h6"/>
    </svg>""",
    "rotate-ccw": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <polyline points="1 4 1 10 7 10"/><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/>
    </svg>""",
    "check": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
      <polyline points="20 6 9 17 4 12"/>
    </svg>""",
    "download": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>
    </svg>""",
    "film": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <rect x="2" y="4" width="20" height="16" rx="2"/><path d="M7 4v16M17 4v16M2 9h5M2 15h5M17 9h5M17 15h5"/>
    </svg>""",
    "globe": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <circle cx="12" cy="12" r="9"/><path d="M3.6 9h16.8M3.6 15h16.8M12 3a14 14 0 0 0 0 18M12 3a14 14 0 0 1 0 18"/>
    </svg>""",
    "cpu": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/>
      <path d="M9 1v3M15 1v3M9 20v3M15 20v3M20 9h3M20 14h3M1 9h3M1 14h3"/>
    </svg>""",
    "image": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="M21 15l-4.5-4.5L9 18"/>
    </svg>""",
    "activity": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>
    </svg>""",
    "home": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <path d="M3 10.5L12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1v-9.5z"/>
    </svg>""",
    "compass": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <circle cx="12" cy="12" r="9"/><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/>
    </svg>""",
    "heart": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/>
    </svg>""",
    "clock": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15.5 14"/>
    </svg>""",
    "sparkles": """<svg viewBox="0 0 24 24" fill="none" stroke="CURRENT" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <path d="M12 3l1.6 4.2L18 9l-4.4 1.8L12 15l-1.6-4.2L6 9l4.4-1.8z"/>
      <path d="M19 15l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z"/>
    </svg>""",
}


class SvgIconCache:
    """DPR-aware QSvgRenderer pixmap cache."""

    _cache: dict[tuple[str, str, int, float], QPixmap] = {}

    @classmethod
    def pixmap(cls, name: str, color: str = "#9A9AA6", size: int = 18, dpr: float | None = None) -> QPixmap:
        if dpr is None:
            screen = QGuiApplication.primaryScreen()
            dpr = float(screen.devicePixelRatio()) if screen else 1.0
        dpr_key = round(max(1.0, dpr), 2)
        key = (name, color, size, dpr_key)
        cached = cls._cache.get(key)
        if cached is not None:
            return cached

        raw = _SVGS.get(name, _SVGS["info"]).replace("CURRENT", color)
        renderer = QSvgRenderer(QByteArray(raw.encode("utf-8")))
        px_size = max(1, int(round(size * dpr_key)))
        pm = QPixmap(px_size, px_size)
        pm.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pm)
        renderer.render(painter)
        painter.end()
        pm.setDevicePixelRatio(dpr_key)
        cls._cache[key] = pm
        return pm

    @classmethod
    def icon(cls, name: str, color: str = "#9A9AA6", size: int = 18) -> QIcon:
        return QIcon(cls.pixmap(name, color=color, size=size))
