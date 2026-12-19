"""Qt wallpaper window supporting Video, GIF, Image, and HTML5/WebGL."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt, QRect, QUrl
from PySide6.QtGui import QMovie, QPainter, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QLabel, QSizePolicy, QVBoxLayout, QWidget

from aurawall.models import WallpaperItem, WallpaperType

logger = logging.getLogger(__name__)

try:
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
    from PySide6.QtWebEngineWidgets import QWebEngineView

    HAS_WEBENGINE = True
except ImportError:
    QWebEnginePage = None  # type: ignore[assignment]
    HAS_WEBENGINE = False


class _CoverMediaWidget(QWidget):
    """Paints a QPixmap or QMovie frame scaled with KeepAspectRatioByExpanding (cover crop)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self._pixmap: QPixmap | None = None
        self._movie: QMovie | None = None

    def set_pixmap(self, pixmap: QPixmap) -> None:
        self._pixmap = pixmap
        self.update()

    def set_movie(self, movie: QMovie) -> None:
        self._movie = movie
        movie.frameChanged.connect(lambda _frame: self.update())

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        pm = self._movie.currentPixmap() if self._movie is not None else self._pixmap
        if pm is None or pm.isNull():
            return

        widget_size = self.size()
        scaled = pm.size().scaled(widget_size, Qt.AspectRatioMode.KeepAspectRatioByExpanding)
        x = (widget_size.width() - scaled.width()) // 2
        y = (widget_size.height() - scaled.height()) // 2
        target = QRect(x, y, scaled.width(), scaled.height())
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawPixmap(target, pm)


class WallpaperWindow(QWidget):
    """Frameless window that renders a single live wallpaper."""

    def __init__(self, item: WallpaperItem, volume: int = 0, speed: float = 1.0) -> None:
        super().__init__()
        self.item = item
        self._volume = volume
        self._speed = speed
        self._paused = False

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

    def _show_error_label(self, message: str) -> None:
        label = QLabel(message, self)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setWordWrap(True)
        label.setStyleSheet("color: #ff8a9b; background-color: #0f111a; font-size: 15px; padding: 24px;")
        self._layout.addWidget(label)

    def _init_renderer(self) -> None:
        path = Path(self.item.path)
        wtype = self.item.wallpaper_type

        if wtype == WallpaperType.VIDEO:
            self._video_widget = QVideoWidget(self)
            self._video_widget.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatioByExpanding)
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
            self._cover_widget = _CoverMediaWidget(self)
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
                self._cover_widget = _CoverMediaWidget(self)
                self._cover_widget.set_pixmap(pm)
                self._layout.addWidget(self._cover_widget)

        elif wtype == WallpaperType.WEB:
            if HAS_WEBENGINE:
                self._webview = QWebEngineView(self)
                self._webview.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                settings = self._webview.settings()
                settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
                settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
                settings.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
                settings.setAttribute(QWebEngineSettings.WebAttribute.Accelerated2dCanvasEnabled, True)
                settings.setAttribute(QWebEngineSettings.WebAttribute.ShowScrollBars, False)
                self._webview.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
                self._webview.page().setAudioMuted(self._volume == 0)
                self._layout.addWidget(self._webview)
                self._webview.load(QUrl.fromLocalFile(str(path.resolve())))
            else:
                self._show_error_label(
                    "QtWebEngine is not installed.\nInstall PySide6-Addons / python3-pyside6.qtwebenginewidgets."
                )

        else:
            self._show_error_label(f"Unsupported wallpaper: {path.name}")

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
