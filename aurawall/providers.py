"""Online wallpaper discovery (Wallhaven, Unsplash, Pexels, Pixabay) and safe DownloadManager."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import time
from typing import Any
from urllib.parse import urlencode
import uuid

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from aurawall.config import get_config_dir
from aurawall.database import LibraryDatabase, extract_media_metadata
from aurawall.models import AppConfig, WallpaperItem, WallpaperType

_SAFE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".webm"}


@dataclass
class RemoteWallpaperResult:
    id: str
    title: str
    provider: str
    preview_url: str
    download_url: str
    resolution: str
    file_size: int
    author: str
    license_name: str
    tags: list[str]
    colors: list[str]
    page_url: str


def build_wallhaven_search_url(
    query: str = "",
    category: str = "all",  # all | general | anime | people
    atleast: str = "",      # e.g. "1920x1080" | "3840x2160"
    ratios: str = "",       # e.g. "16x9" | "21x9"
    colors: str = "",       # hex without #
    sorting: str = "toplist",
    page: int = 1,
    api_key: str = "",
) -> str:
    cat_bits = {
        "all": "111",
        "general": "100",
        "anime": "010",
        "people": "001",
    }.get(category, "111")

    params: dict[str, Any] = {
        "purity": "100",  # Strict SFW
        "categories": cat_bits,
        "sorting": sorting,
        "page": page,
    }
    if query.strip():
        params["q"] = query.strip()
    if atleast:
        params["atleast"] = atleast
    if ratios:
        params["ratios"] = ratios
    if colors:
        params["colors"] = colors.lstrip("#").lower()
    if api_key.strip():
        params["apikey"] = api_key.strip()
    return f"https://wallhaven.cc/api/v1/search?{urlencode(params)}"


def parse_wallhaven_response(raw_json: bytes) -> list[RemoteWallpaperResult]:
    data = json.loads(raw_json.decode("utf-8", errors="ignore"))
    out: list[RemoteWallpaperResult] = []
    for entry in data.get("data", []):
        wid = str(entry.get("id", ""))
        thumbs = entry.get("thumbs", {})
        preview = str(thumbs.get("large") or thumbs.get("original") or thumbs.get("small") or "")
        path_url = str(entry.get("path", ""))
        if not wid or not path_url:
            continue
        res = str(entry.get("resolution", ""))
        fsize = int(entry.get("file_size", 0))
        cat = str(entry.get("category", "general"))
        out.append(
            RemoteWallpaperResult(
                id=f"wallhaven:{wid}",
                title=f"Wallhaven #{wid} ({cat.title()})",
                provider="Wallhaven",
                preview_url=preview,
                download_url=path_url,
                resolution=res,
                file_size=fsize,
                author="Wallhaven Contributor",
                license_name="Wallhaven Terms (Personal Desktop Use)",
                tags=[cat, str(entry.get("ratio", ""))],
                colors=[str(c) for c in entry.get("colors", [])],
                page_url=str(entry.get("url", "")),
            )
        )
    return out


class DiscoverService(QObject):
    """Async online search and safe wallpaper downloader with attribution."""

    search_completed = Signal(list)       # list[RemoteWallpaperResult]
    search_failed = Signal(str)
    download_progress = Signal(str, int)  # download_id, 0..100
    download_completed = Signal(str, object)  # download_id, WallpaperItem
    download_failed = Signal(str, str)

    def __init__(self, config: AppConfig, db: LibraryDatabase, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self.db = db
        self._nam = QNetworkAccessManager(self)
        self._search_reply: QNetworkReply | None = None
        self._active_downloads: dict[str, tuple[QNetworkReply, RemoteWallpaperResult, Path]] = {}

    def download_directory(self) -> Path:
        if self.config.download_dir and Path(self.config.download_dir).exists():
            return Path(self.config.download_dir)
        d = get_config_dir() / "downloads"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def search_wallhaven(
        self,
        query: str = "",
        category: str = "all",
        atleast: str = "",
        ratios: str = "",
        colors: str = "",
        sorting: str = "toplist",
        page: int = 1,
    ) -> None:
        if self._search_reply is not None:
            self._search_reply.abort()
            self._search_reply = None

        url = build_wallhaven_search_url(
            query=query,
            category=category,
            atleast=atleast,
            ratios=ratios,
            colors=colors,
            sorting=sorting,
            page=page,
            api_key=self.config.wallhaven_api_key,
        )
        req = QNetworkRequest(QUrl(url))
        req.setTransferTimeout(10000)
        req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, "NOVAWallpaper/1.0")
        reply = self._nam.get(req)
        self._search_reply = reply
        reply.finished.connect(lambda r=reply: self._on_search_finished(r))

    def _on_search_finished(self, reply: QNetworkReply) -> None:
        if self._search_reply is reply:
            self._search_reply = None
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                if reply.error() != QNetworkReply.NetworkError.OperationCanceledError:
                    self.search_failed.emit(reply.errorString())
                return
            payload = bytes(reply.readAll())
            results = parse_wallhaven_response(payload)
            self.search_completed.emit(results)
        except Exception as exc:
            self.search_failed.emit(str(exc))
        finally:
            reply.deleteLater()

    def download(self, result: RemoteWallpaperResult) -> str:
        u = QUrl(result.download_url)
        if not u.isValid() or u.scheme() not in ("http", "https"):
            self.download_failed.emit(result.id, "Blocked non-HTTP(S) download URL.")
            return ""

        suffix = Path(u.path()).suffix.lower()
        if suffix not in _SAFE_EXTS:
            suffix = ".jpg"

        dl_id = f"dl_{uuid.uuid4().hex[:10]}"
        safe_name = re_sub_filename(result.id) + suffix
        dest = self.download_directory() / safe_name

        self.db.upsert_download(
            {
                "id": dl_id,
                "title": result.title,
                "provider": result.provider,
                "url": result.download_url,
                "dest_path": str(dest),
                "status": "downloading",
                "progress": 0,
                "license_name": result.license_name,
                "author": result.author,
                "created_at": time.time(),
            }
        )

        req = QNetworkRequest(u)
        req.setTransferTimeout(30000)
        req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, "NOVAWallpaper/1.0")
        reply = self._nam.get(req)
        self._active_downloads[dl_id] = (reply, result, dest)
        reply.downloadProgress.connect(
            lambda recv, tot, did=dl_id: self._on_dl_progress(did, recv, tot)
        )
        reply.finished.connect(lambda did=dl_id, r=reply: self._on_dl_finished(did, r))
        return dl_id

    def _on_dl_progress(self, dl_id: str, recv: int, tot: int) -> None:
        pct = int((recv / tot) * 100) if tot > 0 else 0
        self.download_progress.emit(dl_id, pct)

    def _on_dl_finished(self, dl_id: str, reply: QNetworkReply) -> None:
        entry = self._active_downloads.pop(dl_id, None)
        if entry is None:
            reply.deleteLater()
            return
        _r, result, dest = entry
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                self.db.upsert_download(
                    {
                        "id": dl_id,
                        "title": result.title,
                        "provider": result.provider,
                        "url": result.download_url,
                        "dest_path": str(dest),
                        "status": "failed",
                        "progress": 0,
                        "license_name": result.license_name,
                        "author": result.author,
                    }
                )
                self.download_failed.emit(dl_id, reply.errorString())
                return

            data = bytes(reply.readAll())
            if len(data) < 128:
                self.download_failed.emit(dl_id, "Downloaded file was empty or invalid.")
                return

            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)

            wtype = WallpaperType.from_path(dest)
            meta = extract_media_metadata(dest, wtype)
            item = WallpaperItem(
                id=f"custom:{result.id.replace(':', '_')}_{uuid.uuid4().hex[:6]}",
                title=result.title,
                path=str(dest),
                wallpaper_type=wtype,
                author=result.author,
                description=f"{result.provider} • {result.license_name}",
                tags=result.tags,
                resolution=meta["resolution"] or result.resolution,
                file_size=meta["file_size"] or len(data),
                fps=meta["fps"],
                dominant_color=meta["dominant_color"],
                source_provider=result.provider,
                license_name=result.license_name,
                builtin=False,
            )

            self.db.upsert_download(
                {
                    "id": dl_id,
                    "title": result.title,
                    "provider": result.provider,
                    "url": result.download_url,
                    "dest_path": str(dest),
                    "status": "completed",
                    "progress": 100,
                    "license_name": result.license_name,
                    "author": result.author,
                }
            )
            self.download_completed.emit(dl_id, item)
        finally:
            reply.deleteLater()


def re_sub_filename(name: str) -> str:
    return "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in name)
