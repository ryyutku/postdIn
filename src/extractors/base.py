# src/extractors/base.py

from __future__ import annotations

import asyncio
import hashlib
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import aiohttp

from config.settings import settings
from models.candidate import TrendCandidate
from models.enums import DownloadStatus, MediaKind, Source
from models.media import MediaRef

# ── dedup ────────────────────────────────────────────────────────────────────
_DROP_QUERY_PREFIXES = ("utm_",)
_DROP_QUERY_EXACT = {"ref", "ref_src", "ref_url", "source"}


def normalize_url(url: str) -> str:
    p = urlsplit(url.strip())
    kept = [
        (k, v)
        for k, v in parse_qsl(p.query, keep_blank_values=True)
        if not k.startswith(_DROP_QUERY_PREFIXES) and k not in _DROP_QUERY_EXACT
    ]
    path = p.path.rstrip("/") or "/"
    rebuilt = urlunsplit((p.scheme, p.netloc, path, urlencode(kept), ""))
    return rebuilt.lower()


def normalize_title(title: str) -> str:
    return " ".join(title.lower().split())[:80]


def compute_dedup_hash(url: str, title: str) -> str:
    payload = f"{normalize_url(url)}|{normalize_title(title)}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


# ── media ────────────────────────────────────────────────────────────────────
@dataclass
class MediaSpec:
    kind: MediaKind
    url: str
    duration_hint: float | None = None
    width: int | None = None
    height: int | None = None


def _media_path(source: Source, candidate_id: str, idx: int, kind: MediaKind, url: str) -> Path:
    ext = Path(urlsplit(url).path).suffix.lower()
    if not ext or len(ext) > 5:
        ext = ".mp4" if kind == MediaKind.VIDEO else ".jpg"
    folder = settings.media_root / source.value
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{candidate_id}_{idx:02d}_{kind.value}{ext}"


async def _probe_duration(cmd_target: str, timeout: float = 25.0) -> float | None:
    """ffprobe duration of a URL or local path. Returns None on any failure."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            cmd_target,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        return float(stdout.decode().strip())
    except Exception:
        return None


async def probe_remote_duration(url: str) -> float | None:
    return await _probe_duration(url)


async def probe_local_duration(path: Path) -> float | None:
    return await _probe_duration(str(path))


def image_dimensions(path: Path) -> tuple[int | None, int | None]:
    try:
        from PIL import Image

        with Image.open(path) as im:
            return im.width, im.height
    except Exception:
        return None, None


async def download_file(
    session: aiohttp.ClientSession, url: str, dest: Path
) -> bool:
    if dest.exists() and dest.stat().st_size > 0:
        return True
    tmp = dest.with_suffix(dest.suffix + ".part")
    max_bytes = settings.max_download_mb * 1024 * 1024
    written = 0
    try:
        async with session.get(url, timeout=settings.http_timeout_seconds) as r:
            if r.status != 200:
                return False
            with tmp.open("wb") as fh:
                async for chunk in r.content.iter_chunked(64 * 1024):
                    written += len(chunk)
                    if written > max_bytes:
                        raise ValueError(f"download exceeded {settings.max_download_mb}MB")
                    fh.write(chunk)
        tmp.replace(dest)
        return True
    except Exception:
        tmp.unlink(missing_ok=True)
        dest.unlink(missing_ok=True)
        return False


async def materialize_media(
    session: aiohttp.ClientSession,
    source: Source,
    candidate_id: str,
    specs: list[MediaSpec],
) -> list[MediaRef]:
    """Download specs, apply the 120s video cutoff, probe dimensions/duration."""
    refs: list[MediaRef] = []

    for idx, spec in enumerate(specs):
        duration = spec.duration_hint

        # Video cutoff BEFORE download where possible
        if spec.kind == MediaKind.VIDEO:
            if duration is None:
                duration = await probe_remote_duration(spec.url)
            if duration is not None and duration > settings.max_video_seconds:
                refs.append(
                    MediaRef(
                        kind=spec.kind,
                        source_url=spec.url,
                        duration_seconds=duration,
                        download_status=DownloadStatus.SKIPPED,
                    )
                )
                continue

        dest = _media_path(source, candidate_id, idx, spec.kind, spec.url)
        ok = await download_file(session, spec.url, dest)
        if not ok:
            refs.append(
                MediaRef(
                    kind=spec.kind,
                    source_url=spec.url,
                    duration_seconds=duration,
                    download_status=DownloadStatus.FAILED,
                )
            )
            continue

        if spec.kind == MediaKind.VIDEO and duration is None:
            duration = await probe_local_duration(dest)
            if duration is not None and duration > settings.max_video_seconds:
                dest.unlink(missing_ok=True)
                refs.append(
                    MediaRef(
                        kind=spec.kind,
                        source_url=spec.url,
                        duration_seconds=duration,
                        download_status=DownloadStatus.SKIPPED,
                    )
                )
                continue

        width, height = spec.width, spec.height
        if spec.kind == MediaKind.IMAGE and (width is None or height is None):
            width, height = image_dimensions(dest)

        refs.append(
            MediaRef(
                kind=spec.kind,
                source_url=spec.url,
                local_path=str(dest),
                width=width,
                height=height,
                duration_seconds=duration,
                download_status=DownloadStatus.OK,
            )
        )

    if refs:
        for r in refs:
            r.is_primary = False
        primary = next((r for r in refs if r.download_status == DownloadStatus.OK), refs[0])
        primary.is_primary = True

    return refs


# ── base extractor ───────────────────────────────────────────────────────────
class BaseExtractor(ABC):
    source: Source

    def __init__(self, repo, dry_run: bool = False):
        self.repo = repo
        self.dry_run = dry_run

    @abstractmethod
    async def fetch_candidates(self, since: datetime) -> list[TrendCandidate]:
        ...

    @staticmethod
    def velocity(score: float, created_at: datetime) -> float:
        hours = max(
            (datetime.now(timezone.utc) - created_at).total_seconds() / 3600.0, 0.1
        )
        return float(score) / hours

    @staticmethod
    def match_keywords(text: str, keywords: list[str]) -> list[str]:
        if not keywords:
            return []
        low = text.lower()
        return [k for k in keywords if k.lower() in low]