"""Qt wallpaper window supporting Video, GIF, Image, Local HTML/WebGL, and Web URLs."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QRect, QUrl
from PySide6.QtGui import QColor, QMovie, QPainter, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QGraphicsBlurEffect, QLabel, QSizePolicy, QVBoxLayout, QWidget

from aurawall.models import (
    ScalingMode,
    VisualFilterSettings,
    WallpaperItem,
    WallpaperType,
    normalize_wallpaper_url,
)

logger = logging.getLogger(__name__)

try:
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
    from PySide6.QtWebEngineWidgets import QWebEngineView

    HAS_WEBENGINE = True
except ImportError:
    QWebEnginePage = None  # type: ignore[assignment]
    HAS_WEBENGINE = False


class _CoverMediaWidget(QWidget):
    """Paints a QPixmap or QMovie frame with configurable ScalingMode and brightness tint."""

    def __init__(self, scaling: ScalingMode = ScalingMode.FILL, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self._pixmap: QPixmap | None = None
        self._movie: QMovie | None = None
        self._scaling = scaling
        self._brightness = 100

    def set_pixmap(self, pixmap: QPixmap) -> None:
        self._pixmap = pixmap
        self.update()

    def set_movie(self, movie: QMovie) -> None:
        self._movie = movie
        movie.frameChanged.connect(lambda _frame: self.update())

    def set_scaling(self, scaling: ScalingMode) -> None:
        self._scaling = scaling
        self.update()

    def set_brightness(self, brightness: int) -> None:
        self._brightness = max(20, min(200, brightness))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        pm = self._movie.currentPixmap() if self._movie is not None else self._pixmap
        if pm is None or pm.isNull():
            return

        widget_size = self.size()
        if self._scaling == ScalingMode.STRETCH:
            target = QRect(0, 0, widget_size.width(), widget_size.height())
        else:
            aspect = (
                Qt.AspectRatioMode.KeepAspectRatio
                if self._scaling == ScalingMode.FIT
                else Qt.AspectRatioMode.KeepAspectRatioByExpanding
            )
            scaled = pm.size().scaled(widget_size, aspect)
            x = (widget_size.width() - scaled.width()) // 2
            y = (widget_size.height() - scaled.height()) // 2
            target = QRect(x, y, scaled.width(), scaled.height())

        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawPixmap(target, pm)

        if self._brightness < 100:
            alpha = int((100 - self._brightness) / 100.0 * 220)
            painter.fillRect(self.rect(), QColor(0, 0, 0, max(0, min(220, alpha))))
        elif self._brightness > 100:
            alpha = int((self._brightness - 100) / 100.0 * 140)
            painter.fillRect(self.rect(), QColor(255, 255, 255, max(0, min(140, alpha))))


class WallpaperWindow(QWidget):
    """Frameless window that renders a live wallpaper with Lively compatibility."""

    def __init__(
        self,
        item: WallpaperItem,
        volume: int = 0,
        speed: float = 1.0,
        scaling: ScalingMode = ScalingMode.FILL,
        filters: VisualFilterSettings | None = None,
        initial_properties: dict[str, Any] | None = None,
        mouse_interaction: bool = False,
    ) -> None:
        super().__init__()
        self.item = item
        self._volume = volume
        self._speed = speed
        self._scaling = scaling
        self._filters = filters or VisualFilterSettings()
        self._initial_properties = dict(initial_properties or {})
        self._mouse_interaction = mouse_interaction
        self._paused = False
        self._web_loaded = False

        self._player: QMediaPlayer | None = None
        self._audio: QAudioOutput | None = None
        self._video_widget: QVideoWidget | None = None
        self._movie: QMovie | None = None
        self._cover_widget: _CoverMediaWidget | None = None
        self._webview = None

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setStyleSheet("background-color: #000000;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._layout = layout

        self._init_renderer()
        self.set_visual_filters(self._filters)

    def _show_error_label(self, message: str) -> None:
        label = QLabel(message, self)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setWordWrap(True)
        label.setStyleSheet("color: #ff8a9b; background-color: #0f111a; font-size: 15px; padding: 24px;")
        self._layout.addWidget(label)

    @staticmethod
    def _qt_aspect_mode(scaling: ScalingMode) -> Qt.AspectRatioMode:
        if scaling == ScalingMode.FIT:
            return Qt.AspectRatioMode.KeepAspectRatio
        if scaling == ScalingMode.STRETCH:
            return Qt.AspectRatioMode.IgnoreAspectRatio
        return Qt.AspectRatioMode.KeepAspectRatioByExpanding

    def _init_renderer(self) -> None:
        wtype = self.item.wallpaper_type
        path = Path(self.item.path)

        if wtype == WallpaperType.VIDEO:
            self._video_widget = QVideoWidget(self)
            self._video_widget.setAspectRatioMode(self._qt_aspect_mode(self._scaling))
            self._layout.addWidget(self._video_widget)

            self._audio = QAudioOutput(self)
            self._audio.setVolume(max(0.0, min(1.0, self._volume / 100.0)))

            self._player = QMediaPlayer(self)
            self._player.setAudioOutput(self._audio)
            self._player.setVideoOutput(self._video_widget)
            self._player.setLoops(QMediaPlayer.Loops.Infinite)
            self._player.setPlaybackRate(self._speed)
            self._player.errorOccurred.connect(self._on_media_error)
            self._player.mediaStatusChanged.connect(self._on_media_status_changed)
            self._player.setSource(QUrl.fromLocalFile(str(path)))
            self._player.play()

        elif wtype == WallpaperType.GIF:
            self._cover_widget = _CoverMediaWidget(scaling=self._scaling, parent=self)
            self._layout.addWidget(self._cover_widget)

            self._movie = QMovie(str(path), parent=self)
            self._movie.setCacheMode(QMovie.CacheMode.CacheAll)
            self._movie.setSpeed(int(self._speed * 100))
            self._cover_widget.set_movie(self._movie)
            self._movie.start()

        elif wtype == WallpaperType.IMAGE:
            pm = QPixmap(str(path))
            if pm.isNull():
                self._show_error_label(f"Could not load image: {path.name}")
            else:
                self._cover_widget = _CoverMediaWidget(scaling=self._scaling, parent=self)
                self._cover_widget.set_pixmap(pm)
                self._layout.addWidget(self._cover_widget)

        elif wtype in (WallpaperType.WEB, WallpaperType.URL):
            if HAS_WEBENGINE:
                self._webview = QWebEngineView(self)
                self._webview.setAttribute(
                    Qt.WidgetAttribute.WA_TransparentForMouseEvents,
                    not self._mouse_interaction,
                )
                settings = self._webview.settings()
                is_local = wtype == WallpaperType.WEB
                settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, is_local)
                settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
                settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
                settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, False)
                settings.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
                settings.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
                settings.setAttribute(QWebEngineSettings.WebAttribute.Accelerated2dCanvasEnabled, True)
                settings.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
                settings.setAttribute(QWebEngineSettings.WebAttribute.ShowScrollBars, False)
                self._webview.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
                self._webview.page().setAudioMuted(self._volume == 0)
                self._webview.loadFinished.connect(self._on_web_load_finished)
                self._layout.addWidget(self._webview)

                if wtype == WallpaperType.URL:
                    target_url = QUrl(normalize_wallpaper_url(self.item.path))
                else:
                    target_url = QUrl.fromLocalFile(str(path.resolve()))
                self._webview.load(target_url)
            else:
                self._show_error_label(
                    "QtWebEngine is not installed.\nInstall PySide6-Addons / python3-pyside6.qtwebenginewidgets."
                )

        else:
            self._show_error_label(f"Unsupported wallpaper: {path.name}")

    def _on_web_load_finished(self, ok: bool) -> None:
        self._web_loaded = True
        if not ok or self._webview is None:
            return
        self._apply_web_filters()
        for name, val in self._initial_properties.items():
            self.send_property(name, val)

    def _apply_web_filters(self) -> None:
        if self._webview is None or not self._web_loaded:
            return
        css = json.dumps(self._filters.to_css_filter())
        js = f"if (document.documentElement) {{ document.documentElement.style.filter = {css}; }}"
        self._webview.page().runJavaScript(js)

    def _on_media_error(self, _error, error_string: str) -> None:
        logger.error("Media playback error for %s: %s", self.item.path, error_string)
        if self._video_widget is not None:
            self._video_widget.hide()
        self._show_error_label(f"Video playback error:\n{error_string}")

    def _on_media_status_changed(self, status) -> None:
        if self._paused and self._player is not None:
            if status in (
                QMediaPlayer.MediaStatus.LoadedMedia,
                QMediaPlayer.MediaStatus.BufferedMedia,
            ):
                self._player.pause()

    def set_volume(self, volume: int) -> None:
        self._volume = max(0, min(100, volume))
        if self._audio is not None:
            self._audio.setVolume(self._volume / 100.0)
        if self._webview is not None:
            self._webview.page().setAudioMuted(self._paused or self._volume == 0)

    def set_speed(self, speed: float) -> None:
        self._speed = max(0.25, min(3.0, speed))
        if self._player is not None:
            self._player.setPlaybackRate(self._speed)
        if self._movie is not None:
            self._movie.setSpeed(int(self._speed * 100))

    def set_scaling(self, scaling: ScalingMode) -> None:
        self._scaling = scaling
        if self._video_widget is not None:
            self._video_widget.setAspectRatioMode(self._qt_aspect_mode(scaling))
        if self._cover_widget is not None:
            self._cover_widget.set_scaling(scaling)

    def set_visual_filters(self, filters: VisualFilterSettings) -> None:
        self._filters = filters
        if self._webview is not None:
            self._apply_web_filters()
            return

        if self._cover_widget is not None:
            self._cover_widget.set_brightness(filters.brightness)
        target_widget = self._cover_widget or self._video_widget
        if target_widget is not None:
            if filters.blur > 0:
                effect = QGraphicsBlurEffect(target_widget)
                effect.setBlurRadius(float(filters.blur))
                target_widget.setGraphicsEffect(effect)
            else:
                target_widget.setGraphicsEffect(None)

    def set_mouse_interaction(self, enabled: bool) -> None:
        self._mouse_interaction = enabled
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not enabled)
        if self._webview is not None:
            self._webview.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not enabled)

    def send_property(self, name: str, value: Any) -> None:
        self._initial_properties[name] = value
        if self._webview is None or not self._web_loaded:
            return
        name_js = json.dumps(name)
        val_js = json.dumps(value)
        js = f"if (typeof livelyPropertyListener === 'function') {{ livelyPropertyListener({name_js}, {val_js}); }}"
        self._webview.page().runJavaScript(js)

    def send_audio_spectrum(self, bins: list[float]) -> None:
        if self._webview is None or not self._web_loaded or self._paused:
            return
        bins_js = json.dumps(bins)
        js = f"if (typeof livelyAudioListener === 'function') {{ livelyAudioListener({bins_js}); }}"
        self._webview.page().runJavaScript(js)

    def send_system_info(self, info_payload: dict[str, Any]) -> None:
        if self._webview is None or not self._web_loaded or self._paused:
            return
        payload_str = json.dumps(json.dumps(info_payload))
        js = f"if (typeof livelySystemInformation === 'function') {{ livelySystemInformation({payload_str}); }}"
        self._webview.page().runJavaScript(js)

    def is_web_wallpaper(self) -> bool:
        return self._webview is not None

    def set_paused(self, paused: bool) -> None:
        if self._paused == paused:
            return
        self._paused = paused
        if self._player is not None:
            if paused:
                self._player.pause()
            else:
                self._player.play()
        if self._movie is not None:
            self._movie.setPaused(paused)
        if self._webview is not None:
            page = self._webview.page()
            page.setAudioMuted(paused or self._volume == 0)
            js = "window.__aurawallPaused = true;" if paused else "window.__aurawallPaused = false;"
            page.runJavaScript(js)
            if QWebEnginePage is not None and hasattr(QWebEnginePage, "LifecycleState") and hasattr(page, "setLifecycleState"):
                state = (
                    QWebEnginePage.LifecycleState.Frozen
                    if paused
                    else QWebEnginePage.LifecycleState.Active
                )
                page.setLifecycleState(state)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._player is not None:
            self._player.stop()
            self._player.setSource(QUrl())
        if self._movie is not None:
            self._movie.stop()
        if self._webview is not None:
            self._webview.setUrl(QUrl("about:blank"))
            self._webview.deleteLater()
            self._webview = None
        super().closeEvent(event)
