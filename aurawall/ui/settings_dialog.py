"""Settings dialog for Lively-compatible display layouts, visual filters, and rules."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from aurawall.config import save_config, set_autostart
from aurawall.models import (
    AppConfig,
    MonitorLayout,
    ScalingMode,
    VisualFilterSettings,
)
from aurawall.renderer.manager import WallpaperManager


class SettingsDialog(QDialog):
    """Configures Monitor Layout, Scaling, Visual Filters, Performance Rules, and Startup."""

    def __init__(
        self,
        manager: WallpaperManager,
        config: AppConfig,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.manager = manager
        self.config = config
        self.setWindowTitle("AuraWall Settings")
        self.resize(520, 480)
        if parent is not None:
            self.setStyleSheet(parent.styleSheet())

        root = QVBoxLayout(self)
        tabs = QTabWidget(self)
        tabs.addTab(self._build_display_tab(), "Display & Layout")
        tabs.addTab(self._build_filters_tab(), "Picture Filters")
        tabs.addTab(self._build_rules_tab(), "Performance & System")
        root.addWidget(tabs, stretch=1)

        close_row = QHBoxLayout()
        close_row.addStretch(1)
        btn_done = QPushButton("Done")
        btn_done.setObjectName("PrimaryButton")
        btn_done.clicked.connect(self.accept)
        close_row.addWidget(btn_done)
        root.addLayout(close_row)

    def _build_display_tab(self) -> QWidget:
        tab = QWidget()
        form = QFormLayout(tab)
        form.setSpacing(14)

        layout_combo = QComboBox()
        layout_combo.addItem("Per Display (Independent)", MonitorLayout.PER_DISPLAY.value)
        layout_combo.addItem("Duplicate (Same on All)", MonitorLayout.DUPLICATE.value)
        layout_combo.addItem("Span Across All Monitors", MonitorLayout.SPAN.value)
        idx = layout_combo.findData(self.config.monitor_layout)
        layout_combo.setCurrentIndex(max(0, idx))
        layout_combo.currentIndexChanged.connect(
            lambda: self.manager.set_monitor_layout(MonitorLayout(layout_combo.currentData()))
        )
        form.addRow("Monitor Layout:", layout_combo)

        scale_combo = QComboBox()
        scale_combo.addItem("Fill (Cover Crop)", ScalingMode.FILL.value)
        scale_combo.addItem("Fit (Contain)", ScalingMode.FIT.value)
        scale_combo.addItem("Stretch", ScalingMode.STRETCH.value)
        sidx = scale_combo.findData(self.config.scaling_mode)
        scale_combo.setCurrentIndex(max(0, sidx))
        scale_combo.currentIndexChanged.connect(
            lambda: self.manager.set_scaling_mode(ScalingMode(scale_combo.currentData()))
        )
        form.addRow("Video / Image Scaling:", scale_combo)

        chk_mouse = QCheckBox("Enable Desktop Mouse Interaction (for interactive WebGL/HTML)")
        chk_mouse.setChecked(self.config.mouse_interaction)
        chk_mouse.toggled.connect(self.manager.set_mouse_interaction)
        form.addRow("", chk_mouse)

        return tab

    def _build_filters_tab(self) -> QWidget:
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        form = QFormLayout()
        form.setSpacing(12)

        filters = self.config.get_filters()
        self._filter_sliders: dict[str, tuple[QSlider, QLabel, int]] = {}

        specs = [
            ("brightness", "Brightness (%)", 20, 200, 100, filters.brightness),
            ("contrast", "Contrast (%)", 20, 200, 100, filters.contrast),
            ("saturation", "Saturation (%)", 0, 200, 100, filters.saturation),
            ("hue", "Hue Rotate (deg)", 0, 360, 0, filters.hue),
            ("blur", "Blur (px)", 0, 30, 0, filters.blur),
        ]

        for attr, title, mn, mx, default_v, cur_v in specs:
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(mn, mx)
            slider.setValue(cur_v)
            lbl = QLabel(str(cur_v))
            lbl.setFixedWidth(38)
            lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            def on_change(val: int, a=attr, l=lbl) -> None:
                l.setText(str(val))
                cur = self.config.get_filters()
                setattr(cur, a, val)
                self.manager.set_visual_filters(cur)

            slider.valueChanged.connect(on_change)
            row = QWidget()
            hl = QHBoxLayout(row)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.addWidget(slider, stretch=1)
            hl.addWidget(lbl)
            form.addRow(title, row)
            self._filter_sliders[attr] = (slider, lbl, default_v)

        vbox.addLayout(form)

        btn_reset = QPushButton("Reset Picture Adjustments")
        btn_reset.clicked.connect(self._reset_filters)
        vbox.addWidget(btn_reset, alignment=Qt.AlignmentFlag.AlignLeft)
        vbox.addStretch(1)
        return tab

    def _reset_filters(self) -> None:
        defaults = VisualFilterSettings()
        for attr, (slider, lbl, default_v) in self._filter_sliders.items():
            slider.blockSignals(True)
            slider.setValue(default_v)
            lbl.setText(str(default_v))
            slider.blockSignals(False)
        self.manager.set_visual_filters(defaults)

    def _build_rules_tab(self) -> QWidget:
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        vbox.setSpacing(12)

        perf_group = QGroupBox("Auto-Pause Rules")
        p_layout = QVBoxLayout(perf_group)

        rules = [
            ("pause_on_fullscreen", "Pause when a fullscreen application or game is active"),
            ("pause_on_maximized", "Pause when any window is maximized"),
            ("pause_on_battery", "Pause automatically when running on battery power"),
            ("pause_on_remote", "Pause during Remote Desktop / SSH X11 sessions"),
        ]
        for attr, text in rules:
            chk = QCheckBox(text)
            chk.setChecked(bool(getattr(self.config, attr)))
            chk.toggled.connect(lambda val, a=attr: self.manager.set_rule(a, val))
            p_layout.addWidget(chk)
        vbox.addWidget(perf_group)

        hooks_group = QGroupBox("Interactive Hooks & Startup")
        h_layout = QVBoxLayout(hooks_group)

        chk_audio = QCheckBox("Enable Audio-Reactive Visualizer Hook (livelyAudioListener)")
        chk_audio.setChecked(self.config.enable_audio_reactive)
        chk_audio.toggled.connect(lambda v: self.manager.set_rule("enable_audio_reactive", v))
        h_layout.addWidget(chk_audio)

        chk_sys = QCheckBox("Enable Live System Metrics Hook (livelySystemInformation)")
        chk_sys.setChecked(self.config.enable_system_stats)
        chk_sys.toggled.connect(lambda v: self.manager.set_rule("enable_system_stats", v))
        h_layout.addWidget(chk_sys)

        chk_min = QCheckBox("Start minimized to system tray")
        chk_min.setChecked(self.config.start_minimized)
        chk_min.toggled.connect(lambda v: self.manager.set_rule("start_minimized", v))
        h_layout.addWidget(chk_min)

        chk_auto = QCheckBox("Launch AuraWall automatically on OS login")
        chk_auto.setChecked(self.config.autostart)

        def on_autostart(enabled: bool) -> None:
            if set_autostart(enabled):
                self.config.autostart = enabled
                save_config(self.config)
            else:
                chk_auto.blockSignals(True)
                chk_auto.setChecked(self.config.autostart)
                chk_auto.blockSignals(False)
                QMessageBox.warning(self, "Autostart", "Could not update OS login startup setting.")

        chk_auto.toggled.connect(on_autostart)
        h_layout.addWidget(chk_auto)

        vbox.addWidget(hooks_group)
        vbox.addStretch(1)
        return tab
