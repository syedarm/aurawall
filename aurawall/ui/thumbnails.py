"""Thread-safe 480x270 (16:9) thumbnail service emitting QImage across threads."""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
import random
import shutil
import subprocess

from PySide6.QtCore import QObject, QRunnable, QRect, QSize, Qt, QThreadPool, Signal, Slot
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QImage,
    QImageReader,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPixmapCache,
    QRadialGradient,
)

from aurawall.config import get_media_cache_dir, resolve_ffmpeg_exe
from aurawall.models import WallpaperItem, WallpaperType

THUMB_W = 480
THUMB_H = 270
RENDERER_VERSION = "v6"

# Cap in-memory QPixmapCache at 128 MB
QPixmapCache.setCacheLimit(131072)


def get_thumb_cache_dir() -> Path:
    return get_media_cache_dir("thumbs")


def _cache_key_for(item: WallpaperItem) -> str:
    mtime = 0
    if item.wallpaper_type != WallpaperType.URL:
        p = Path(item.path)
        if p.exists():
            try:
                mtime = p.stat().st_mtime_ns
            except OSError:
                pass
    digest = hashlib.sha256(f"{item.path}|{mtime}|{RENDERER_VERSION}".encode("utf-8", errors="ignore")).hexdigest()[:8]
    safe_id = item.id.replace(":", "_").replace("/", "_")
    return f"{safe_id}_{digest}"


def _crop_cover_image(img: QImage, w: int = THUMB_W, h: int = THUMB_H) -> QImage:
    if img.isNull():
        return img
    scaled = img.scaled(
        w,
        h,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    x = max(0, (scaled.width() - w) // 2)
    y = max(0, (scaled.height() - h) // 2)
    return scaled.copy(x, y, w, h)


def _mono_font(pt: int) -> QFont:
    f = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    f.setPointSize(pt)
    f.setWeight(QFont.Weight.Bold)
    return f


def _draw_matrix_thumb(p: QPainter) -> None:
    p.fillRect(0, 0, THUMB_W, THUMB_H, QColor("#040806"))
    rng = random.Random(42)
    p.setFont(_mono_font(12))
    glyphs = "0123456789ABCDEF#$@*+=XYZ"
    for x in range(10, THUMB_W, 18):
        drop_y = rng.randint(36, THUMB_H)
        for step in range(9):
            y = drop_y - step * 18
            if 0 <= y <= THUMB_H:
                alpha = max(28, 255 - step * 28)
                col = QColor("#B9FFD9" if step == 0 else "#00FF88")
                col.setAlpha(alpha)
                p.setPen(col)
                p.drawText(x, y, rng.choice(glyphs))


def _draw_system_hud_thumb(p: QPainter) -> None:
    rad = QRadialGradient(THUMB_W / 2, THUMB_H / 2, THUMB_W * 0.6)
    rad.setColorAt(0.0, QColor("#162038"))
    rad.setColorAt(1.0, QColor("#080B12"))
    p.fillRect(0, 0, THUMB_W, THUMB_H, rad)

    p.setFont(_mono_font(20))
    p.setPen(QColor("#F4F4F8"))
    p.drawText(QRect(0, 32, THUMB_W, 40), Qt.AlignmentFlag.AlignCenter, "12:48:09")

    for cx, col, span_deg in [(THUMB_W // 2 - 72, "#00F5D4", 220), (THUMB_W // 2 + 72, "#7B61FF", 265)]:
        cy = 128
        p.setPen(QPen(QColor(255, 255, 255, 30), 7))
        p.drawArc(cx - 32, cy - 32, 64, 64, 0, 360 * 16)
        p.setPen(QPen(QColor(col), 7))
        p.drawArc(cx - 32, cy - 32, 64, 64, 90 * 16, -span_deg * 16)

    rng = random.Random(19)
    for i in range(36):
        bh = rng.randint(14, 62)
        x = 38 + i * 11
        p.fillRect(x, THUMB_H - 18 - bh, 7, bh, QColor("#00F5D4" if i % 2 == 0 else "#7B61FF"))


def _draw_fluid_particles_thumb(p: QPainter) -> None:
    rad = QRadialGradient(THUMB_W * 0.45, THUMB_H * 0.5, THUMB_W * 0.7)
    rad.setColorAt(0.0, QColor("#131D34"))
    rad.setColorAt(1.0, QColor("#070A12"))
    p.fillRect(0, 0, THUMB_W, THUMB_H, rad)

    rng = random.Random(99)
    pts = [(rng.randint(24, THUMB_W - 24), rng.randint(24, THUMB_H - 24), i % 2 == 0) for i in range(34)]
    for i, (x1, y1, alt1) in enumerate(pts):
        for x2, y2, _ in pts[i + 1:]:
            if (x1 - x2) ** 2 + (y1 - y2) ** 2 < 7500:
                col = QColor("#38BDF8" if alt1 else "#A78BFA")
                col.setAlpha(75)
                p.setPen(QPen(col, 1.2))
                p.drawLine(x1, y1, x2, y2)
    p.setPen(Qt.PenStyle.NoPen)
    for x, y, alt in pts:
        p.setBrush(QColor("#38BDF8" if alt else "#A78BFA"))
        p.drawEllipse(QRect(x - 3, y - 3, 6, 6))


def _draw_neon_3d_thumb(p: QPainter) -> None:
    p.fillRect(0, 0, THUMB_W, THUMB_H, QColor("#070912"))
    for i, (r, col) in enumerate([(110, "#38BDF8"), (82, "#A78BFA"), (56, "#00F5D4"), (32, "#FF2A85")]):
        p.setPen(QPen(QColor(col), 2.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(THUMB_W // 2 - r, THUMB_H // 2 - r // 2 - i * 3, r * 2, r)


def _draw_cyberpunk_rain_thumb(p: QPainter) -> None:
    g = QLinearGradient(0, 0, 0, THUMB_H)
    g.setColorAt(0.0, QColor("#070412"))
    g.setColorAt(1.0, QColor("#190B2E"))
    p.fillRect(0, 0, THUMB_W, THUMB_H, g)
    rng = random.Random(12)
    for i in range(12):
        bh = rng.randint(60, 140)
        bx = 16 + i * 38
        p.fillRect(bx, THUMB_H - 45 - bh, 28, bh, QColor("#0E0B1A"))
        p.fillRect(bx + 5, THUMB_H - 35 - bh, 12, 4, QColor("#FF2A85" if i % 2 == 0 else "#00F5D4"))
    p.setPen(QPen(QColor(0, 245, 212, 130), 1))
    for _ in range(36):
        rx, ry = rng.randint(0, THUMB_W), rng.randint(0, THUMB_H)
        p.drawLine(rx, ry, rx - 3, ry + 14)


def _draw_nova_reactor_thumb(p: QPainter) -> None:
    g = QLinearGradient(0, 0, THUMB_W, THUMB_H)
    g.setColorAt(0.0, QColor("#020612"))
    g.setColorAt(0.5, QColor("#061326"))
    g.setColorAt(1.0, QColor("#0B203D"))
    p.fillRect(0, 0, THUMB_W, THUMB_H, g)

    cx, cy = THUMB_W // 2, THUMB_H // 2
    # Radial electric-blue & ice-white plasma halo
    halo = QRadialGradient(cx, cy, 136)
    halo.setColorAt(0.0, QColor(224, 242, 254, 235))
    halo.setColorAt(0.28, QColor(56, 189, 248, 195))
    halo.setColorAt(0.65, QColor(2, 132, 199, 95))
    halo.setColorAt(1.0, QColor(2, 6, 18, 0))
    p.fillRect(0, 0, THUMB_W, THUMB_H, halo)

    # Industrial containment chassis arc + gyro rings
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#1E293B"), 7.0))
    p.drawEllipse(cx - 108, cy - 108, 216, 216)
    p.setPen(QPen(QColor("#38BDF8"), 2.4))
    p.drawEllipse(cx - 90, cy - 42, 180, 84)
    p.setPen(QPen(QColor("#0284C7"), 2.2))
    p.drawEllipse(cx - 60, cy - 78, 120, 156)
    p.setPen(QPen(QColor(186, 230, 253, 175), 1.4))
    p.drawEllipse(cx - 114, cy - 114, 228, 228)

    # Fusion plasma nucleus
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#38BDF8"))
    p.drawEllipse(cx - 28, cy - 28, 56, 56)
    p.setBrush(QColor("#E0F2FE"))
    p.drawEllipse(cx - 14, cy - 14, 28, 28)

    # Side telemetry reservoir & GPU core bars
    p.setPen(QPen(QColor("#38BDF8"), 1.5))
    p.setBrush(QColor(14, 165, 233, 145))
    p.drawRoundedRect(46, 95, 22, 84, 5, 5)
    p.setBrush(QColor(125, 211, 252, 195))
    for i, bh in enumerate((38, 62, 50, 74)):
        p.drawRoundedRect(382 + i * 14, 178 - bh, 8, bh, 3, 3)

    # Corner holographic bracket accent
    p.setPen(QPen(QColor(56, 189, 248, 200), 2))
    p.drawLine(18, 18, 42, 18)
    p.drawLine(18, 18, 18, 42)
    p.drawLine(THUMB_W - 42, THUMB_H - 18, THUMB_W - 18, THUMB_H - 18)
    p.drawLine(THUMB_W - 18, THUMB_H - 42, THUMB_W - 18, THUMB_H - 18)


def _draw_mastery_thumb(p: QPainter, item: WallpaperItem) -> None:
    asset = Path(item.path).parent / "assets" / "mastery_base.jpg"
    if asset.exists():
        reader = QImageReader(str(asset))
        reader.setAutoTransform(True)
        bg = _crop_cover_image(reader.read())
        if not bg.isNull():
            p.drawImage(0, 0, bg)
            # Subtle green matrix scan tint at edges
            edge = QLinearGradient(0, 0, 0, THUMB_H)
            edge.setColorAt(0.0, QColor(0, 255, 102, 22))
            edge.setColorAt(0.85, QColor(0, 0, 0, 0))
            edge.setColorAt(1.0, QColor(2, 10, 4, 90))
            p.fillRect(0, 0, THUMB_W, THUMB_H, edge)
            return

    _draw_matrix_thumb(p)
    p.setPen(QColor("#39FF7A"))
    mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    mono.setPixelSize(18)
    mono.setWeight(QFont.Weight.Bold)
    p.setFont(mono)
    p.drawText(QRect(24, 24, THUMB_W - 48, THUMB_H - 48), Qt.AlignmentFlag.AlignCenter, "MASTERY // HACK THE LIMITS")


def _draw_phantom_thumb(p: QPainter, item: WallpaperItem) -> None:
    assets_dir = Path(item.path).parent / "assets"
    bg_path = assets_dir / "tactical_bg.jpg"
    bust_path = assets_dir / "phantom_bust.jpg"

    p.fillRect(0, 0, THUMB_W, THUMB_H, QColor("#06070B"))
    if bg_path.exists():
        r_bg = QImageReader(str(bg_path))
        r_bg.setAutoTransform(True)
        bg_img = _crop_cover_image(r_bg.read())
        if not bg_img.isNull():
            p.save()
            p.setOpacity(0.36)
            p.drawImage(0, 0, bg_img)
            p.restore()

    # Crimson + Kali Cyan dual threat aura
    crimson_glow = QRadialGradient(THUMB_W * 0.5, THUMB_H * 0.45, 170)
    crimson_glow.setColorAt(0.0, QColor(255, 42, 85, 165))
    crimson_glow.setColorAt(0.55, QColor(0, 245, 212, 65))
    crimson_glow.setColorAt(1.0, QColor(6, 7, 11, 0))
    p.fillRect(0, 0, THUMB_W, THUMB_H, crimson_glow)

    if bust_path.exists():
        r_bust = QImageReader(str(bust_path))
        r_bust.setAutoTransform(True)
        bust_img = r_bust.read()
        if not bust_img.isNull():
            side = 204
            scaled = bust_img.scaled(
                side, side, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation
            )
            bx = (THUMB_W - side) // 2
            by = (THUMB_H - side) // 2 - 10
            p.save()
            clip = QPainterPath()
            clip.addEllipse(bx + 10, by + 4, side - 20, side - 8)
            p.setClipPath(clip)
            p.drawImage(bx, by, scaled)
            p.fillRect(bx, by, side, side, QColor(255, 36, 80, 28))
            p.restore()

    # Tilted orbital radar & threat rings framing emblem cleanly
    cx, cy = THUMB_W // 2, THUMB_H // 2 - 10
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(255, 42, 85, 210), 2.0))
    p.drawEllipse(cx - 122, cy - 34, 244, 68)
    p.setPen(QPen(QColor(0, 245, 212, 175), 1.6))
    p.drawEllipse(cx - 94, cy - 90, 188, 180)

    # Bottom cyber command banner with valid fixed-width font (no tofu glyph boxes)
    fade = QLinearGradient(0, THUMB_H - 54, 0, THUMB_H)
    fade.setColorAt(0.0, QColor(6, 7, 11, 0))
    fade.setColorAt(1.0, QColor(6, 7, 11, 242))
    p.fillRect(0, THUMB_H - 54, THUMB_W, 54, fade)

    p.setPen(QColor("#FF3B66"))
    mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    mono.setPixelSize(14)
    mono.setWeight(QFont.Weight.Bold)
    p.setFont(mono)
    p.drawText(QRect(0, THUMB_H - 34, THUMB_W, 24), Qt.AlignmentFlag.AlignCenter, "PHANTOM BREACH  //  RED-TEAM OPS")


def _draw_generic_thumb(p: QPainter, item: WallpaperItem) -> None:
    palette_map = {
        WallpaperType.VIDEO: ("#171E30", "#2A1F42", "#38BDF8"),
        WallpaperType.GIF: ("#1A1B2E", "#381B38", "#FF79C6"),
        WallpaperType.WEB: ("#10202C", "#162C3B", "#00F5D4"),
        WallpaperType.URL: ("#141D33", "#1F2E4D", "#38BDF8"),
        WallpaperType.IMAGE: ("#1B2230", "#263345", "#A78BFA"),
    }
    c1, c2, accent = palette_map.get(item.wallpaper_type, ("#171B26", "#232938", "#38BDF8"))
    grad = QLinearGradient(0, 0, THUMB_W, THUMB_H)
    grad.setColorAt(0.0, QColor(c1))
    grad.setColorAt(1.0, QColor(c2))
    p.fillRect(0, 0, THUMB_W, THUMB_H, grad)

    glow = QRadialGradient(THUMB_W * 0.72, THUMB_H * 0.35, 160)
    ac = QColor(accent)
    ac.setAlpha(75)
    glow.setColorAt(0.0, ac)
    glow.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.fillRect(0, 0, THUMB_W, THUMB_H, glow)

    p.setPen(QPen(QColor(255, 255, 255, 24), 1))
    for i in range(0, THUMB_W, 40):
        p.drawLine(i, 0, i, THUMB_H)

    p.setPen(QColor(accent))
    p.setFont(QFont("sans-serif", 16, QFont.Weight.Bold))
    p.drawText(
        QRect(24, 24, THUMB_W - 48, THUMB_H - 48),
        Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
        item.title,
    )


def render_qimage_sync(item: WallpaperItem) -> QImage:
    """Pure CPU / offscreen QImage renderer (safe on worker threads)."""
    cache_file = get_thumb_cache_dir() / f"{_cache_key_for(item)}.png"
    if cache_file.exists():
        img = QImage(str(cache_file))
        if not img.isNull():
            return _crop_cover_image(img)

    if item.thumbnail and Path(item.thumbnail).exists():
        reader = QImageReader(item.thumbnail)
        reader.setAutoTransform(True)
        img = _crop_cover_image(reader.read())
        if not img.isNull():
            return img

    if item.wallpaper_type in (WallpaperType.IMAGE, WallpaperType.GIF) and Path(item.path).exists():
        reader = QImageReader(item.path)
        reader.setAutoTransform(True)
        sz = reader.size()
        if sz.isValid():
            scaled_sz = sz.scaled(QSize(THUMB_W, THUMB_H), Qt.AspectRatioMode.KeepAspectRatioByExpanding)
            reader.setScaledSize(scaled_sz)
        img = _crop_cover_image(reader.read())
        if not img.isNull():
            img.save(str(cache_file), "PNG")
            return img

    if item.wallpaper_type == WallpaperType.VIDEO and Path(item.path).exists():
        ffmpeg = resolve_ffmpeg_exe()
        if ffmpeg:
            try:
                subprocess.run(
                    [
                        ffmpeg,
                        "-y",
                        "-ss",
                        "00:00:02",
                        "-i",
                        item.path,
                        "-frames:v",
                        "1",
                        "-vf",
                        f"scale={THUMB_W}:{THUMB_H}:force_original_aspect_ratio=increase,crop={THUMB_W}:{THUMB_H}",
                        str(cache_file),
                    ],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=6,
                )
                if cache_file.exists():
                    img = QImage(str(cache_file))
                    if not img.isNull():
                        return img
            except (OSError, subprocess.SubprocessError):
                pass

    img = QImage(THUMB_W, THUMB_H, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    if item.id == "builtin:matrix_rain":
        _draw_matrix_thumb(painter)
    elif item.id == "builtin:system_hud":
        _draw_system_hud_thumb(painter)
    elif item.id == "builtin:fluid_particles":
        _draw_fluid_particles_thumb(painter)
    elif item.id == "builtin:neon_orbital_3d":
        _draw_neon_3d_thumb(painter)
    elif item.id == "builtin:cyberpunk_rain":
        _draw_cyberpunk_rain_thumb(painter)
    elif item.id == "builtin:nova_3d_reactor":
        _draw_nova_reactor_thumb(painter)
    elif item.id == "builtin:mastery_hacker":
        _draw_mastery_thumb(painter, item)
    elif item.id == "builtin:phantom_breach":
        _draw_phantom_thumb(painter, item)
    else:
        _draw_generic_thumb(painter, item)

    painter.end()
    img.save(str(cache_file), "PNG")
    return img


class _ThumbWorkerSignals(QObject):
    ready = Signal(str, str, QImage)  # item_id, cache_key, QImage


class _ThumbWorker(QRunnable):
    def __init__(self, item: WallpaperItem, cache_key: str) -> None:
        super().__init__()
        self.item = item
        self.cache_key = cache_key
        self.signals = _ThumbWorkerSignals()

    def run(self) -> None:
        img = render_qimage_sync(self.item)
        self.signals.ready.emit(self.item.id, self.cache_key, img)


class ThumbnailService(QObject):
    """GUI-thread service managing QPixmapCache + async QThreadPool QImage extraction."""

    thumbnail_ready = Signal(str, QPixmap)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = QThreadPool.globalInstance()
        self._in_flight: dict[str, _ThumbWorker] = {}

    def get_or_request(self, item: WallpaperItem) -> QPixmap | None:
        cache_key = _cache_key_for(item)
        pm = QPixmapCache.find(cache_key)
        if pm is not None and not pm.isNull():
            return pm

        # Built-in procedural thumbnails render in <5ms; generate synchronously for instant frame-0 display
        if item.builtin:
            img = render_qimage_sync(item)
            if not img.isNull():
                pm = QPixmap.fromImage(img)
                QPixmapCache.insert(cache_key, pm)
                return pm

        if item.id not in self._in_flight:
            worker = _ThumbWorker(item, cache_key)
            worker.setAutoDelete(False)
            self._in_flight[item.id] = worker
            worker.signals.ready.connect(self._on_qimage_ready, Qt.ConnectionType.QueuedConnection)
            self._pool.start(worker)
        return None

    @Slot(str, str, QImage)
    def _on_qimage_ready(self, item_id: str, cache_key: str, img: QImage) -> None:
        self._in_flight.pop(item_id, None)
        if img.isNull():
            return
        pm = QPixmap.fromImage(img)
        QPixmapCache.insert(cache_key, pm)
        self.thumbnail_ready.emit(item_id, pm)

    @staticmethod
    def disk_cache_size_bytes() -> int:
        d = get_thumb_cache_dir()
        return sum(f.stat().st_size for f in d.rglob("*") if f.is_file())

    @staticmethod
    def clear_cache() -> None:
        QPixmapCache.clear()
        d = get_thumb_cache_dir()
        for f in d.rglob("*"):
            if f.is_file():
                try:
                    f.unlink()
                except OSError:
                    pass
