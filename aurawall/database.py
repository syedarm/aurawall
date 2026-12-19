"""SQLite library database, metadata extraction, favorites, collections, and scheduler storage."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time
from typing import Any

from aurawall.config import get_config_dir
from aurawall.models import ScheduleRule, WallpaperItem, WallpaperType


def get_db_path() -> Path:
    d = get_config_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d / "nova_library.db"


def extract_media_metadata(path: Path, wtype: WallpaperType) -> dict[str, Any]:
    """Extract real resolution, file size, FPS, SHA-256, and dominant hex color."""
    meta: dict[str, Any] = {
        "resolution": "",
        "file_size": 0,
        "fps": 0.0,
        "dominant_color": "",
        "file_hash": "",
    }
    if wtype == WallpaperType.URL or not path.exists() or not path.is_file():
        return meta

    try:
        meta["file_size"] = path.stat().st_size
        h = hashlib.sha256()
        with open(path, "rb") as f:
            chunk = f.read(262144)
            h.update(chunk)
        meta["file_hash"] = h.hexdigest()[:16]
    except OSError:
        pass

    if wtype in (WallpaperType.IMAGE, WallpaperType.GIF):
        try:
            from PySide6.QtGui import QImage, QImageReader

            reader = QImageReader(str(path))
            sz = reader.size()
            if sz.isValid():
                meta["resolution"] = f"{sz.width()}x{sz.height()}"
            reader.setScaledSize(sz.scaled(16, 16, __import__("PySide6.QtCore").QtCore.Qt.AspectRatioMode.IgnoreAspectRatio) if sz.isValid() else sz)
            img = reader.read()
            if not img.isNull():
                r_tot = g_tot = b_tot = cnt = 0
                for y in range(img.height()):
                    for x in range(img.width()):
                        c = img.pixelColor(x, y)
                        r_tot += c.red()
                        g_tot += c.green()
                        b_tot += c.blue()
                        cnt += 1
                if cnt > 0:
                    meta["dominant_color"] = f"#{r_tot // cnt:02X}{g_tot // cnt:02X}{b_tot // cnt:02X}"
        except Exception:
            pass

    elif wtype == WallpaperType.VIDEO:
        ffprobe = shutil.which("ffprobe")
        if ffprobe:
            try:
                out = subprocess.check_output(
                    [
                        ffprobe,
                        "-v",
                        "quiet",
                        "-print_format",
                        "json",
                        "-show_streams",
                        str(path),
                    ],
                    text=True,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                )
                data = json.loads(out)
                for stream in data.get("streams", []):
                    if stream.get("codec_type") == "video":
                        w = stream.get("width", 0)
                        h = stream.get("height", 0)
                        if w and h:
                            meta["resolution"] = f"{w}x{h}"
                        fps_str = str(stream.get("r_frame_rate", "0/1"))
                        if "/" in fps_str:
                            num, den = fps_str.split("/", 1)
                            if float(den) > 0:
                                meta["fps"] = round(float(num) / float(den), 2)
                        break
            except Exception:
                pass

    return meta


class LibraryDatabase:
    """SQLite backend for NOVA Wallpaper library, favorites, collections, recents, and schedules."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or get_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS wallpapers (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    path TEXT NOT NULL,
                    wallpaper_type TEXT NOT NULL,
                    author TEXT DEFAULT 'Local',
                    description TEXT DEFAULT '',
                    thumbnail TEXT DEFAULT '',
                    builtin INTEGER DEFAULT 0,
                    tags_json TEXT DEFAULT '[]',
                    resolution TEXT DEFAULT '',
                    file_size INTEGER DEFAULT 0,
                    fps REAL DEFAULT 0.0,
                    dominant_color TEXT DEFAULT '',
                    file_hash TEXT DEFAULT '',
                    source_provider TEXT DEFAULT 'local',
                    license_name TEXT DEFAULT '',
                    added_at REAL NOT NULL,
                    last_used_at REAL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS favorites (
                    wallpaper_id TEXT PRIMARY KEY,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS collections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS collection_items (
                    collection_id INTEGER NOT NULL,
                    wallpaper_id TEXT NOT NULL,
                    PRIMARY KEY (collection_id, wallpaper_id)
                );
                CREATE TABLE IF NOT EXISTS schedules (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    wallpaper_id TEXT NOT NULL,
                    start_time TEXT DEFAULT '08:00',
                    day_phase TEXT DEFAULT 'day',
                    interval_minutes INTEGER DEFAULT 30,
                    enabled INTEGER DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS downloads (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    url TEXT NOT NULL,
                    dest_path TEXT NOT NULL,
                    status TEXT NOT NULL,
                    progress INTEGER DEFAULT 0,
                    license_name TEXT DEFAULT '',
                    author TEXT DEFAULT '',
                    created_at REAL NOT NULL
                );
                """
            )
            # Seed default smart/user collections once
            now = time.time()
            for default_col in ("Cyberpunk & Neon", "Nature & Landscapes", "Minimal & 3D"):
                conn.execute(
                    "INSERT OR IGNORE INTO collections (name, created_at) VALUES (?, ?)",
                    (default_col, now),
                )

    def sync_items(self, items: list[WallpaperItem]) -> None:
        now = time.time()
        with self._connect() as conn:
            for it in items:
                conn.execute(
                    """
                    INSERT INTO wallpapers (
                        id, title, path, wallpaper_type, author, description, thumbnail,
                        builtin, tags_json, resolution, file_size, fps, dominant_color,
                        source_provider, license_name, added_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        title=excluded.title,
                        path=excluded.path,
                        wallpaper_type=excluded.wallpaper_type,
                        author=excluded.author,
                        description=excluded.description,
                        thumbnail=CASE WHEN excluded.thumbnail != '' THEN excluded.thumbnail ELSE wallpapers.thumbnail END,
                        tags_json=CASE WHEN excluded.tags_json != '[]' THEN excluded.tags_json ELSE wallpapers.tags_json END,
                        resolution=CASE WHEN excluded.resolution != '' THEN excluded.resolution ELSE wallpapers.resolution END,
                        file_size=CASE WHEN excluded.file_size > 0 THEN excluded.file_size ELSE wallpapers.file_size END,
                        fps=CASE WHEN excluded.fps > 0 THEN excluded.fps ELSE wallpapers.fps END,
                        dominant_color=CASE WHEN excluded.dominant_color != '' THEN excluded.dominant_color ELSE wallpapers.dominant_color END
                    """,
                    (
                        it.id,
                        it.title,
                        it.path,
                        it.wallpaper_type.value,
                        it.author,
                        it.description,
                        it.thumbnail,
                        1 if it.builtin else 0,
                        json.dumps(it.tags),
                        it.resolution,
                        it.file_size,
                        it.fps,
                        it.dominant_color,
                        it.source_provider,
                        it.license_name,
                        now,
                    ),
                )

    def get_metadata_map(self) -> dict[str, dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, resolution, file_size, fps, dominant_color, file_hash, tags_json, last_used_at, source_provider, license_name FROM wallpapers"
            ).fetchall()
        out: dict[str, dict[str, Any]] = {}
        for r in rows:
            out[r["id"]] = {
                "resolution": r["resolution"],
                "file_size": r["file_size"],
                "fps": r["fps"],
                "dominant_color": r["dominant_color"],
                "file_hash": r["file_hash"],
                "tags": json.loads(r["tags_json"] or "[]"),
                "last_used_at": r["last_used_at"],
                "source_provider": r["source_provider"],
                "license_name": r["license_name"],
            }
        return out

    def update_file_metadata(self, wallpaper_id: str, meta: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE wallpapers
                SET resolution = ?, file_size = ?, fps = ?, dominant_color = ?, file_hash = ?
                WHERE id = ?
                """,
                (
                    meta.get("resolution", ""),
                    int(meta.get("file_size", 0)),
                    float(meta.get("fps", 0.0)),
                    meta.get("dominant_color", ""),
                    meta.get("file_hash", ""),
                    wallpaper_id,
                ),
            )

    def mark_used(self, wallpaper_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE wallpapers SET last_used_at = ? WHERE id = ?",
                (time.time(), wallpaper_id),
            )

    def recent_ids(self, limit: int = 12) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id FROM wallpapers WHERE last_used_at > 0 ORDER BY last_used_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [r["id"] for r in rows]

    # --- Favorites ---
    def is_favorite(self, wallpaper_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT 1 FROM favorites WHERE wallpaper_id = ?", (wallpaper_id,)).fetchone()
        return row is not None

    def set_favorite(self, wallpaper_id: str, fav: bool) -> None:
        with self._connect() as conn:
            if fav:
                conn.execute(
                    "INSERT OR REPLACE INTO favorites (wallpaper_id, created_at) VALUES (?, ?)",
                    (wallpaper_id, time.time()),
                )
            else:
                conn.execute("DELETE FROM favorites WHERE wallpaper_id = ?", (wallpaper_id,))

    def favorite_ids(self) -> set[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT wallpaper_id FROM favorites").fetchall()
        return {r["wallpaper_id"] for r in rows}

    # --- Collections ---
    def list_collections(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.id, c.name, COUNT(ci.wallpaper_id) AS cnt
                FROM collections c
                LEFT JOIN collection_items ci ON c.id = ci.collection_id
                GROUP BY c.id
                ORDER BY c.name
                """
            ).fetchall()
        return [{"id": r["id"], "name": r["name"], "count": r["cnt"]} for r in rows]

    def create_collection(self, name: str) -> int:
        clean = name.strip()
        if not clean:
            return -1
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO collections (name, created_at) VALUES (?, ?)",
                (clean, time.time()),
            )
            row = conn.execute("SELECT id FROM collections WHERE name = ?", (clean,)).fetchone()
        return int(row["id"]) if row else -1

    def add_to_collection(self, collection_id: int, wallpaper_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO collection_items (collection_id, wallpaper_id) VALUES (?, ?)",
                (collection_id, wallpaper_id),
            )

    def collection_wallpaper_ids(self, collection_id: int) -> set[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT wallpaper_id FROM collection_items WHERE collection_id = ?",
                (collection_id,),
            ).fetchall()
        return {r["wallpaper_id"] for r in rows}

    # --- Broken / Duplicate Diagnostics ---
    def find_duplicates(self) -> list[list[str]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT file_hash, id FROM wallpapers WHERE file_hash != '' AND builtin = 0"
            ).fetchall()
        groups: dict[str, list[str]] = {}
        for r in rows:
            groups.setdefault(r["file_hash"], []).append(r["id"])
        return [ids for ids in groups.values() if len(ids) > 1]

    def find_broken_items(self) -> list[dict[str, str]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, title, path, wallpaper_type FROM wallpapers WHERE wallpaper_type != 'url'"
            ).fetchall()
        broken = []
        for r in rows:
            if not Path(r["path"]).exists():
                broken.append({"id": r["id"], "title": r["title"], "path": r["path"]})
        return broken

    # --- Schedules ---
    def list_schedules(self) -> list[ScheduleRule]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM schedules ORDER BY start_time").fetchall()
        return [
            ScheduleRule(
                id=r["id"],
                name=r["name"],
                mode=r["mode"],
                wallpaper_id=r["wallpaper_id"],
                start_time=r["start_time"],
                day_phase=r["day_phase"],
                interval_minutes=r["interval_minutes"],
                enabled=bool(r["enabled"]),
            )
            for r in rows
        ]

    def save_schedule(self, rule: ScheduleRule) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO schedules (id, name, mode, wallpaper_id, start_time, day_phase, interval_minutes, enabled)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rule.id,
                    rule.name,
                    rule.mode,
                    rule.wallpaper_id,
                    rule.start_time,
                    rule.day_phase,
                    rule.interval_minutes,
                    1 if rule.enabled else 0,
                ),
            )

    def delete_schedule(self, rule_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM schedules WHERE id = ?", (rule_id,))

    # --- Downloads History ---
    def upsert_download(self, record: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO downloads (id, title, provider, url, dest_path, status, progress, license_name, author, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record["id"],
                    record["title"],
                    record["provider"],
                    record["url"],
                    record["dest_path"],
                    record["status"],
                    int(record.get("progress", 0)),
                    record.get("license_name", ""),
                    record.get("author", ""),
                    float(record.get("created_at", time.time())),
                ),
            )

    def list_downloads(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM downloads ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]
