"""Qt wallpaper window supporting Video, GIF, Image, Local HTML/WebGL, and Web URLs."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
import subprocess
from typing import Any

from PySide6.QtCore import QObject, QRect, QRunnable, QThreadPool, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QMovie, QPainter, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QGraphicsBlurEffect, QLabel, QSizePolicy, QVBoxLayout, QWidget

from aurawall.config import get_media_cache_dir, resolve_ffmpeg_exe
from aurawall.models import (
    ScalingMode,
    VisualFilterSettings,
    WallpaperItem,
    WallpaperType,
    normalize_wallpaper_url,
)

logger = logging.getLogger(__name__)


def get_transcode_cache_path(path: Path, ext: str = ".mp4") -> Path:
    """Return deterministic cache path (.webm for fast AV1+Opus remux, .mp4 for H.264/AAC)."""
    try:
        st = path.stat()
        key_raw = f"{path.resolve()}|{st.st_size}|{st.st_mtime_ns}"
    except OSError:
        key_raw = str(path)
    digest = hashlib.sha256(key_raw.encode("utf-8", errors="ignore")).hexdigest()[:16]
    cache_dir = get_media_cache_dir("transcoded")
    return cache_dir / f"{digest}{ext}"


class _TranscodeSignals(QObject):
    finished = Signal(str)
    failed = Signal(str)


class _VideoTranscodeTask(QRunnable):
    def __init__(
        self,
        ffmpeg_exe: str,
        src: Path,
        dst_mp4: Path,
        dst_webm: Path | None = None,
        fast_av1_webm: bool = False,
    ) -> None:
        super().__init__()
        self.ffmpeg_exe = ffmpeg_exe
        self.src = src
        self.dst = dst_mp4
        self.dst_webm = dst_webm
        self.fast_av1_webm = fast_av1_webm
        self.signals = _TranscodeSignals()

    def run(self) -> None:
        flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0

        # Fast path for 4K/long AV1 videos: copy AV1 video stream untouched (~2s) + transcode audio to Opus
        if self.fast_av1_webm and self.dst_webm is not None:
            tmp_w = self.dst_webm.with_suffix(".tmp.webm")
            try:
                cmd_webm = [
                    self.ffmpeg_exe, "-y", "-i", str(self.src),
                    "-map", "0:v:0", "-map", "0:a:0?",
                    "-c:v", "copy", "-c:a", "libopus", "-b:a", "128k",
                    str(tmp_w),
                ]
                res_w = subprocess.run(
                    cmd_webm, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                    text=True, timeout=60, creationflags=flags,
                )
                if res_w.returncode == 0 and tmp_w.exists() and tmp_w.stat().st_size > 1024:
                    tmp_w.replace(self.dst_webm)
                    self.signals.finished.emit(str(self.dst_webm))
                    return
            except Exception:
                pass
            finally:
                if tmp_w.exists():
                    tmp_w.unlink(missing_ok=True)

        # Fallback: full H.264/AAC compatibility encode (capped at 1080p width for older GPUs)
        tmp = self.dst.with_suffix(".tmp.mp4")
        try:
            cmd = [
                self.ffmpeg_exe, "-y", "-i", str(self.src),
                "-map", "0:v:0", "-map", "0:a:0?",
                "-vf", "scale='min(1920,iw)':-2",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                "-movflags", "+faststart", str(tmp),
            ]
            res = subprocess.run(
                cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                text=True, timeout=300, creationflags=flags,
            )
            if res.returncode == 0 and tmp.exists() and tmp.stat().st_size > 1024:
                tmp.replace(self.dst)
                self.signals.finished.emit(str(self.dst))
            else:
                if tmp.exists():
                    tmp.unlink(missing_ok=True)
                err = (res.stderr or "ffmpeg failed").strip().splitlines()[-1:] or ["ffmpeg failed"]
                self.signals.failed.emit(err[0])
        except Exception as exc:
            if tmp.exists():
                tmp.unlink(missing_ok=True)
            self.signals.failed.emit(str(exc))


def detect_video_codec_hint(path: Path) -> str:
    """Sniff container headers (head + tail moov atom) for AV1 / HEVC / VP9 / H.264 hints."""
    try:
        size = path.stat().st_size
        with path.open("rb") as fh:
            head = fh.read(262_144)
            tail = b""
            if size > 262_144:
                fh.seek(max(0, size - 131_072))
                tail = fh.read(131_072)
        blob = head + tail
        if b"av01" in blob or b"A_AV1" in blob:
            return "av1"
        if b"hev1" in blob or b"hvc1" in blob or b"HEVC" in blob:
            return "hevc"
        if b"vp09" in blob or b"V_VP9" in blob:
            return "vp9"
        if b"avc1" in blob or b"avc3" in blob or b"V_MPEG4/ISO/AVC" in blob:
            return "h264"
    except OSError:
        pass
    return ""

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

    layer_sync_requested = Signal()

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
        self._web_video_mode = False
        self._tried_web_video_fallback = False
        self._tried_transcode = False
        self._closed = False

        self._safe_insets: dict[str, int] = {"top": 0, "right": 0, "bottom": 0, "left": 0}
        self._player: QMediaPlayer | None = None
        self._audio: QAudioOutput | None = None
        self._video_widget: QVideoWidget | None = None
        self._movie: QMovie | None = None
        self._cover_widget: _CoverMediaWidget | None = None
        self._webview = None
        self._status_label: QLabel | None = None
        self._transcode_task: _VideoTranscodeTask | None = None

        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not mouse_interaction)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setStyleSheet("background-color: #000000;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._layout = layout

        self._init_renderer()
        self.set_visual_filters(self._filters)

    def _show_error_label(self, message: str, is_info: bool = False) -> None:
        self._clear_status_label()
        label = QLabel(message, self)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setWordWrap(True)
        color = "#38BDF8" if is_info else "#ff8a9b"
        label.setStyleSheet(f"color: {color}; background-color: #0f111a; font-size: 15px; padding: 24px;")
        self._status_label = label
        self._layout.addWidget(label)

    def _clear_status_label(self) -> None:
        if self._status_label is not None:
            self._layout.removeWidget(self._status_label)
            self._status_label.deleteLater()
            self._status_label = None

    @staticmethod
    def _qt_aspect_mode(scaling: ScalingMode) -> Qt.AspectRatioMode:
        if scaling == ScalingMode.FIT:
            return Qt.AspectRatioMode.KeepAspectRatio
        if scaling == ScalingMode.STRETCH:
            return Qt.AspectRatioMode.IgnoreAspectRatio
        return Qt.AspectRatioMode.KeepAspectRatioByExpanding

    @staticmethod
    def _css_object_fit(scaling: ScalingMode) -> str:
        if scaling == ScalingMode.FIT:
            return "contain"
        if scaling == ScalingMode.STRETCH:
            return "fill"
        return "cover"

    def _create_configured_webview(self, is_local: bool):
        view = QWebEngineView(self)
        view.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        view.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        view.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents,
            not self._mouse_interaction,
        )
        settings = view.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, is_local)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.Accelerated2dCanvasEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.ShowScrollBars, False)
        view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        view.page().setAudioMuted(self._paused or self._volume == 0)
        return view

    def _apply_qt_audio_state(self) -> None:
        if self._audio is None:
            return
        muted = self._paused or self._volume == 0
        try:
            dev = QMediaDevices.defaultAudioOutput()
            if not dev.isNull():
                self._audio.setDevice(dev)
        except Exception:
            pass
        self._audio.setMuted(muted)
        self._audio.setVolume(max(0.0, min(1.0, self._volume / 100.0)))

    def _start_qt_video_player(self, path: Path) -> None:
        self._clear_status_label()
        self._video_widget = QVideoWidget(self)
        self._video_widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._video_widget.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents,
            not self._mouse_interaction,
        )
        self._video_widget.setAspectRatioMode(self._qt_aspect_mode(self._scaling))
        self._layout.addWidget(self._video_widget)

        try:
            default_dev = QMediaDevices.defaultAudioOutput()
            self._audio = QAudioOutput(default_dev, self) if not default_dev.isNull() else QAudioOutput(self)
        except Exception:
            self._audio = QAudioOutput(self)
        self._apply_qt_audio_state()

        self._player = QMediaPlayer(self)
        self._player.setAudioOutput(self._audio)
        self._player.setVideoOutput(self._video_widget)
        self._player.setLoops(QMediaPlayer.Loops.Infinite)
        self._player.setPlaybackRate(self._speed)
        self._player.errorOccurred.connect(self._on_media_error)
        self._player.mediaStatusChanged.connect(self._on_media_status_changed)
        self._player.setSource(QUrl.fromLocalFile(str(path)))
        if not self._paused:
            self._player.play()

    def _start_ffmpeg_transcode(self, src: Path, dst_mp4: Path, fast_av1_webm: bool = False) -> bool:
        ffmpeg_exe = resolve_ffmpeg_exe()
        if not ffmpeg_exe or self._tried_transcode:
            return False
        self._tried_transcode = True
        self._show_error_label(
            f"Preparing {src.name} for smooth desktop playback & audio...",
            is_info=True,
        )
        dst_webm = get_transcode_cache_path(src, ext=".webm") if fast_av1_webm else None
        task = _VideoTranscodeTask(ffmpeg_exe, src, dst_mp4, dst_webm=dst_webm, fast_av1_webm=fast_av1_webm)
        task.setAutoDelete(False)
        task.signals.finished.connect(self._on_transcode_finished)
        task.signals.failed.connect(self._on_transcode_failed)
        self._transcode_task = task
        QThreadPool.globalInstance().start(task)
        return True

    def _on_transcode_finished(self, cached_path_str: str) -> None:
        self._transcode_task = None
        if self._closed:
            return
        cached_path = Path(cached_path_str)
        logger.info("Prepared compatible video cache ready: %s", cached_path_str)
        if cached_path.suffix.lower() == ".webm" and HAS_WEBENGINE:
            self._tried_web_video_fallback = True
            self._start_web_video_player(cached_path)
            self.layer_sync_requested.emit()
            return
        self._start_qt_video_player(cached_path)
        self.layer_sync_requested.emit()

    def _on_transcode_failed(self, err: str) -> None:
        self._transcode_task = None
        if self._closed:
            return
        path = Path(self.item.path)
        logger.warning("FFmpeg transcode failed for %s: %s", path.name, err)
        if HAS_WEBENGINE and not self._tried_web_video_fallback:
            self._tried_web_video_fallback = True
            self._start_web_video_player(path)
            return
        self._show_error_label(f"Video playback error for {path.name}:\n{err}")

    def _start_web_video_player(self, path: Path) -> None:
        """Render WebM/VP9/AV1 video via Chromium HTML5 <video> stage."""
        if not HAS_WEBENGINE:
            self._show_error_label(
                f"Cannot decode video codec in {path.name}: QtWebEngine is not installed."
            )
            return

        self._clear_status_label()
        self._web_video_mode = True
        self._web_loaded = False
        self._webview = self._create_configured_webview(is_local=True)
        self._webview.titleChanged.connect(self._on_web_video_title_changed)
        self._webview.loadFinished.connect(self._on_web_load_finished)
        self._layout.addWidget(self._webview)

        video_url = json.dumps(QUrl.fromLocalFile(str(path.resolve())).toString())
        obj_fit = self._css_object_fit(self._scaling)
        vol = max(0.0, min(1.0, self._volume / 100.0))
        muted_js = "true" if (self._paused or self._volume == 0) else "false"
        rate = max(0.25, min(3.0, self._speed))
        html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>
html, body {{ margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden; background: #000; }}
video {{ width: 100vw; height: 100vh; object-fit: {obj_fit}; display: block; }}
</style></head><body>
<video id="nova-video" autoplay loop playsinline></video>
<script>
const v = document.getElementById('nova-video');
v.src = {video_url};
v.volume = {vol:.3f};
v.muted = {muted_js};
v.playbackRate = {rate:.3f};
v.addEventListener('error', () => {{
  const code = v.error ? v.error.code : 0;
  document.title = '__NOVA_VIDEO_ERR__:' + code;
}});
if (!{("true" if self._paused else "false")}) {{
  v.play().catch(() => {{
    v.muted = true;
    v.play().catch(() => {{}});
  }});
}} else {{
  v.pause();
}}
</script></body></html>"""
        base_url = QUrl.fromLocalFile(str(path.parent.resolve()) + "/")
        self._webview.setHtml(html, base_url)

    def _on_web_video_title_changed(self, title: str) -> None:
        if not title.startswith("__NOVA_VIDEO_ERR__:"):
            return
        path = Path(self.item.path)
        if self._webview is not None:
            self._webview.hide()
        self._web_video_mode = False
        if self._start_ffmpeg_transcode(path, get_transcode_cache_path(path)):
            return
        codec = detect_video_codec_hint(path) or "unknown"
        self._show_error_label(
            f"Video playback error for {path.name}:\nCodec '{codec}' could not be decoded and ffmpeg is unavailable."
        )

    def _init_renderer(self) -> None:
        wtype = self.item.wallpaper_type
        path = Path(self.item.path)

        if wtype == WallpaperType.VIDEO:
            cached_webm = get_transcode_cache_path(path, ext=".webm")
            if cached_webm.exists() and cached_webm.stat().st_size > 1024 and HAS_WEBENGINE:
                self._tried_transcode = True
                self._tried_web_video_fallback = True
                self._start_web_video_player(cached_webm)
                return

            cached = get_transcode_cache_path(path, ext=".mp4")
            if cached.exists() and cached.stat().st_size > 1024:
                self._tried_transcode = True
                self._start_qt_video_player(cached)
                return

            codec_hint = detect_video_codec_hint(path)
            needs_transcode = codec_hint in {"av1", "hevc"} or path.suffix.lower() in {
                ".avi", ".flv", ".ts", ".3gp", ".mpg", ".mpeg"
            }
            if needs_transcode:
                fast_av1 = codec_hint == "av1" and HAS_WEBENGINE
                if self._start_ffmpeg_transcode(path, cached, fast_av1_webm=fast_av1):
                    return
                if codec_hint == "av1" and HAS_WEBENGINE and path.suffix.lower() in {".mp4", ".m4v", ".webm"}:
                    self._tried_web_video_fallback = True
                    self._start_web_video_player(path)
                    return

            self._start_qt_video_player(path)

        elif wtype == WallpaperType.GIF:
            self._cover_widget = _CoverMediaWidget(scaling=self._scaling, parent=self)
            self._cover_widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self._cover_widget.setAttribute(
                Qt.WidgetAttribute.WA_TransparentForMouseEvents,
                not self._mouse_interaction,
            )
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
                self._cover_widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                self._cover_widget.setAttribute(
                    Qt.WidgetAttribute.WA_TransparentForMouseEvents,
                    not self._mouse_interaction,
                )
                self._cover_widget.set_pixmap(pm)
                self._layout.addWidget(self._cover_widget)

        elif wtype in (WallpaperType.WEB, WallpaperType.URL):
            if HAS_WEBENGINE:
                is_local = wtype == WallpaperType.WEB
                self._webview = self._create_configured_webview(is_local=is_local)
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
        self._webview.page().setAudioMuted(self._paused or self._volume == 0)
        self._apply_web_filters()
        self._apply_safe_insets_js()
        if not self._web_video_mode:
            for name, val in self._initial_properties.items():
                self.send_property(name, val)
        self.layer_sync_requested.emit()

    def _apply_web_filters(self) -> None:
        if self._webview is None or not self._web_loaded:
            return
        css = json.dumps(self._filters.to_css_filter())
        js = f"if (document.documentElement) {{ document.documentElement.style.filter = {css}; }}"
        self._webview.page().runJavaScript(js)

    def _on_media_error(self, _error, error_string: str) -> None:
        logger.warning("QMediaPlayer error for %s: %s", self.item.path, error_string)
        path = Path(self.item.path)
        if self._player is not None:
            self._player.stop()
            self._player.setSource(QUrl())
        if self._video_widget is not None:
            self._video_widget.hide()

        if self._start_ffmpeg_transcode(path, get_transcode_cache_path(path)):
            return

        if (
            HAS_WEBENGINE
            and not self._tried_web_video_fallback
            and path.suffix.lower() in {".mp4", ".m4v", ".webm", ".mkv", ".mov", ".ogv"}
        ):
            self._tried_web_video_fallback = True
            logger.info("Falling back to WebEngine HTML5 <video> decoder for %s.", path.name)
            self._start_web_video_player(path)
            return

        codec_hint = detect_video_codec_hint(path)
        extra = f"\nDetected codec hint: {codec_hint.upper()}." if codec_hint else ""
        self._show_error_label(f"Video playback error:\n{error_string}{extra}")

    def _on_media_status_changed(self, status) -> None:
        if self._paused and self._player is not None:
            if status in (
                QMediaPlayer.MediaStatus.LoadedMedia,
                QMediaPlayer.MediaStatus.BufferedMedia,
            ):
                self._player.pause()

    def set_volume(self, volume: int) -> None:
        self._volume = max(0, min(100, volume))
        self._apply_qt_audio_state()
        if self._webview is not None:
            self._webview.page().setAudioMuted(self._paused or self._volume == 0)
            if self._web_video_mode and self._web_loaded:
                vol = self._volume / 100.0
                muted_js = "true" if (self._paused or self._volume == 0) else "false"
                self._webview.page().runJavaScript(
                    f"(() => {{ const v = document.getElementById('nova-video'); if (v) {{ v.volume = {vol:.3f}; v.muted = {muted_js}; }} }})()"
                )

    def set_speed(self, speed: float) -> None:
        self._speed = max(0.25, min(3.0, speed))
        if self._player is not None:
            self._player.setPlaybackRate(self._speed)
        if self._movie is not None:
            self._movie.setSpeed(int(self._speed * 100))
        if self._web_video_mode and self._webview is not None and self._web_loaded:
            self._webview.page().runJavaScript(
                f"(() => {{ const v = document.getElementById('nova-video'); if (v) v.playbackRate = {self._speed:.3f}; }})()"
            )

    def set_scaling(self, scaling: ScalingMode) -> None:
        self._scaling = scaling
        if self._video_widget is not None:
            self._video_widget.setAspectRatioMode(self._qt_aspect_mode(scaling))
        if self._cover_widget is not None:
            self._cover_widget.set_scaling(scaling)
        if self._web_video_mode and self._webview is not None and self._web_loaded:
            fit = json.dumps(self._css_object_fit(scaling))
            self._webview.page().runJavaScript(
                f"(() => {{ const v = document.getElementById('nova-video'); if (v) v.style.objectFit = {fit}; }})()"
            )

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

    def set_safe_insets(self, insets: dict[str, int]) -> None:
        self._safe_insets = {
            "top": max(0, int(insets.get("top", 0))),
            "right": max(0, int(insets.get("right", 0))),
            "bottom": max(0, int(insets.get("bottom", 0))),
            "left": max(0, int(insets.get("left", 0))),
        }
        self._apply_safe_insets_js()

    def _apply_safe_insets_js(self) -> None:
        if self._webview is None or not self._web_loaded or self._web_video_mode:
            return
        insets_js = json.dumps(self._safe_insets)
        js = (
            f"(() => {{ const s = {insets_js}; const r = document.documentElement;"
            " if (r) { r.style.setProperty('--safe-top', s.top + 'px');"
            " r.style.setProperty('--safe-right', s.right + 'px');"
            " r.style.setProperty('--safe-bottom', s.bottom + 'px');"
            " r.style.setProperty('--safe-left', s.left + 'px'); }"
            " if (typeof window.novaSetSafeInsets === 'function') window.novaSetSafeInsets(s); }})()"
        )
        self._webview.page().runJavaScript(js)

    def set_mouse_interaction(self, enabled: bool) -> None:
        self._mouse_interaction = enabled
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not enabled)
        if self._webview is not None:
            self._webview.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not enabled)
        if self._video_widget is not None:
            self._video_widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not enabled)
        if self._cover_widget is not None:
            self._cover_widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not enabled)

    def send_property(self, name: str, value: Any) -> None:
        self._initial_properties[name] = value
        if self._webview is None or not self._web_loaded or self._web_video_mode:
            return
        name_js = json.dumps(name)
        val_js = json.dumps(value)
        js = f"if (typeof livelyPropertyListener === 'function') {{ livelyPropertyListener({name_js}, {val_js}); }}"
        self._webview.page().runJavaScript(js)

    def send_audio_spectrum(self, bins: list[float]) -> None:
        if self._webview is None or not self._web_loaded or self._paused or self._web_video_mode:
            return
        bins_js = json.dumps(bins)
        js = f"if (typeof livelyAudioListener === 'function') {{ livelyAudioListener({bins_js}); }}"
        self._webview.page().runJavaScript(js)

    def send_system_info(self, info_payload: dict[str, Any]) -> None:
        if self._webview is None or not self._web_loaded or self._paused or self._web_video_mode:
            return
        payload_str = json.dumps(json.dumps(info_payload))
        js = f"if (typeof livelySystemInformation === 'function') {{ livelySystemInformation({payload_str}); }}"
        self._webview.page().runJavaScript(js)

    def send_nova_telemetry(self, telemetry_payload: dict[str, Any]) -> None:
        if self._webview is None or not self._web_loaded or self._paused or self._web_video_mode:
            return
        payload_js = json.dumps(telemetry_payload)
        js = f"if (typeof novaTelemetryUpdate === 'function') {{ novaTelemetryUpdate({payload_js}); }}"
        self._webview.page().runJavaScript(js)

    def is_web_wallpaper(self) -> bool:
        return self._webview is not None and not self._web_video_mode

    def set_paused(self, paused: bool) -> None:
        if self._paused == paused:
            return
        self._paused = paused
        self._apply_qt_audio_state()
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
            if self._web_video_mode and self._web_loaded:
                action = "pause()" if paused else "play().catch(() => {})"
                page.runJavaScript(
                    f"(() => {{ const v = document.getElementById('nova-video'); if (v) v.{action}; }})()"
                )
            else:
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
        self._closed = True
        self._transcode_task = None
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
