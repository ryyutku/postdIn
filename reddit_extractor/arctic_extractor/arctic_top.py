# src/reddit_extractor/arctic_top.py
import asyncio
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import aiohttp

BASE = "https://arctic-shift.photon-reddit.com/api"
HEADERS = {"User-Agent": "python:linkedin-topic-bot:v1.0"}

_FALLBACK_EXT = {"img": ".jpg", "vid": ".mp4", "gif": ".gif", "aud": ".mp4"}


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────
def _clean_url(u: str) -> str:
    return u.replace("&amp;", "&") if u else u


def _audio_candidates(video_url: str) -> list[str]:
    """
    Return every plausible audio URL for a v.redd.it video, in try-order.

    Reddit has used several naming schemes:
      /{id}/DASH_720.mp4       -> /{id}/DASH_audio.mp4, /{id}/DASH_AUDIO_128.mp4 …
      /{id}/CMAF_720.mp4       -> /{id}/CMAF_AUDIO_128.mp4 …
      /vid/{id}/cmaf/720.mp4   -> /vid/{id}/cmaf/CMAF_AUDIO_128.mp4 …
    """
    # strip query string so candidate URLs stay clean
    base = video_url.split("?")[0]

    # Pattern A: /vid/{id}/{format}/{size}.mp4
    m = re.match(r"^(https?://[^/]+/vid/[^/]+/[^/]+/)", base)
    if m:
        p = m.group(1)
        return [
            f"{p}CMAF_AUDIO_128.mp4",
            f"{p}CMAF_AUDIO_64.mp4",
            f"{p}DASH_AUDIO_128.mp4",
            f"{p}DASH_AUDIO_64.mp4",
            f"{p}audio.mp4",
        ]

    # Pattern B: /{id}/DASH_720.mp4 or /{id}/CMAF_720.mp4
    m = re.match(r"^(.*?/)(?:DASH|CMAF)_", base, re.IGNORECASE)
    if m:
        p = m.group(1)
        return [
            f"{p}CMAF_AUDIO_128.mp4",
            f"{p}CMAF_AUDIO_64.mp4",
            f"{p}DASH_AUDIO_128.mp4",
            f"{p}DASH_AUDIO_64.mp4",
            f"{p}DASH_audio.mp4",
            f"{p}audio.mp4",
        ]

    return []


def _media_from_meta(meta: dict) -> dict | None:
    """Turn a media_metadata entry into {kind, url}. Prefer mp4 > gif > u."""
    s = meta.get("s") or {}
    if s.get("mp4"):
        return {"kind": "vid", "url": _clean_url(s["mp4"])}
    if s.get("gif"):
        return {"kind": "gif", "url": _clean_url(s["gif"])}
    if s.get("u"):
        return {"kind": "img", "url": _clean_url(s["u"])}
    return None


def extract_media_items(p: dict) -> list[dict]:
    """
    Returns media items in display order.
    Videos carry `audio_candidates` (list of URLs) instead of a single audio_url.
    """
    items: list[dict] = []

    # 1. Hosted video (v.redd.it)
    if p.get("is_video"):
        media = p.get("media") or p.get("secure_media") or {}
        rv = media.get("reddit_video") or {}
        video_url = rv.get("fallback_url")
        if video_url:
            video_url = _clean_url(video_url)
            items.append({
                "kind": "vid",
                "url": video_url,
                "audio_candidates": _audio_candidates(video_url),
            })
        return items

    # 2. Gallery
    if p.get("is_gallery") and p.get("media_metadata"):
        order = (p.get("gallery_data") or {}).get("items") or []
        if order:
            for gi in order:
                mid = gi.get("media_id")
                meta = p["media_metadata"].get(mid) or {}
                it = _media_from_meta(meta)
                if it:
                    items.append(it)
        else:
            for meta in p["media_metadata"].values():
                it = _media_from_meta(meta)
                if it:
                    items.append(it)
        return items

    # 3. Single image
    if p.get("post_hint") == "image" and p.get("url"):
        items.append({"kind": "img", "url": _clean_url(p["url"])})
        return items

    # 4. Preview fallback
    if isinstance(p.get("preview"), dict):
        for img in p["preview"].get("images", []):
            src = (img.get("source") or {}).get("url")
            if src:
                items.append({"kind": "img", "url": _clean_url(src)})
                break

    return items


# ─────────────────────────────────────────────────────────────────────────────
# Extractor
# ─────────────────────────────────────────────────────────────────────────────
class ArcticTopExtractor:
    WINDOWS = {"day": 1, "week": 7, "month": 30, "year": 365, "all": None}

    def __init__(
        self,
        subreddit: str = "SmallModel",
        window: str = "week",
        top_n: int = 10,
        max_posts: int = 100,
        image_dir: str = "data/images",
        download_media: bool = True,
    ):
        self.subreddit = subreddit
        self.window = window
        self.top_n = top_n
        self.max_posts = max_posts
        self.image_dir = Path(image_dir)
        self.download_media = download_media
        self.image_dir.mkdir(parents=True, exist_ok=True)

    # ── getters / setters ────────────────────────────────────────────────
    @property
    def subreddit(self) -> str:
        return self._subreddit

    @subreddit.setter
    def subreddit(self, value: str) -> None:
        if not value or value.startswith("r/"):
            raise ValueError("subreddit must be a bare name like 'SmallModel'")
        self._subreddit = value

    @property
    def window(self) -> str:
        return self._window

    @window.setter
    def window(self, value: str) -> None:
        if value not in self.WINDOWS:
            raise ValueError(f"window must be one of {list(self.WINDOWS)}")
        self._window = value

    @property
    def top_n(self) -> int:
        return self._top_n

    @top_n.setter
    def top_n(self, value: int) -> None:
        self._top_n = max(1, int(value))

    @property
    def max_posts(self) -> int:
        return self._max_posts

    @max_posts.setter
    def max_posts(self, value: int) -> None:
        self._max_posts = max(1, min(int(value), 5000))

    # ── fetch ────────────────────────────────────────────────────────────
    def _after_date(self) -> str | None:
        days = self.WINDOWS[self.window]
        if days is None:
            return None
        return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")

    async def _fetch_page(
        self, session: aiohttp.ClientSession, after: str | None, before: str | None
    ) -> list[dict]:
        params: dict[str, Any] = {
            "subreddit": self.subreddit,
            "sort": "desc",
            "limit": 100,
        }
        if after:
            params["after"] = after
        if before:
            params["before"] = before

        async with session.get(f"{BASE}/posts/search", params=params, timeout=60) as r:
            r.raise_for_status()
            payload = await r.json()
        return payload.get("data", [])

    async def fetch(self, session: aiohttp.ClientSession) -> list[dict]:
        after = self._after_date()
        posts: list[dict] = []
        seen: set[str] = set()
        before: str | None = None

        while len(posts) < self.max_posts:
            batch = await self._fetch_page(session, after, before)
            new = [p for p in batch if p.get("id") not in seen]
            if not new:
                break
            for p in new:
                seen.add(p["id"])
                posts.append(p)

            if len(batch) < 100 or len(posts) >= self.max_posts:
                break
            oldest = min(p["created_utc"] for p in batch)
            before = datetime.fromtimestamp(oldest, tz=timezone.utc).isoformat()

        posts.sort(key=lambda p: p.get("score") or 0, reverse=True)
        return posts[: self.top_n]

    # ── download primitives ───────────────────────────────────────────────
    def _filename(self, post_id: str, idx: int, kind: str, url: str) -> Path:
        ext = Path(url.split("?")[0]).suffix.lower()
        if not ext or len(ext) > 5 or not ext.isascii():
            ext = _FALLBACK_EXT[kind]
        return self.image_dir / f"{post_id}_{idx:02d}_{kind}{ext}"

    async def _download_url(
        self,
        session: aiohttp.ClientSession,
        url: str,
        post_id: str,
        idx: int,
        kind: str,
    ) -> str | None:
        """Download `url` to {post_id}_{idx}_{kind}.{ext}; return path or None."""
        out = self._filename(post_id, idx, kind, url)
        if out.exists() and out.stat().st_size > 0:
            return str(out)

        try:
            async with session.get(url, timeout=120) as r:
                if r.status != 200:
                    return None
                out.write_bytes(await r.read())
                return str(out)
        except Exception:
            return None

    async def _download_video_with_audio(
        self, session: aiohttp.ClientSession, item: dict, post_id: str, idx: int
    ) -> dict:
        """
        Download video, probe each audio candidate, download the first one that
        exists, merge, and verify the result has both streams.
        """
        item["local_path"] = await self._download_url(
            session, item["url"], post_id, idx, "vid"
        )
        item["audio_url_used"] = None
        item["merge_status"] = "not_attempted"

        if not item["local_path"]:
            item["merge_status"] = "video_download_failed"
            return item

        candidates = item.get("audio_candidates") or []
        if not candidates:
            item["merge_status"] = "no_audio_candidates_derived"
            return item

        # Probe each candidate; the first HTTP 200 wins.
        audio_path = None
        for cand in candidates:
            path = await self._download_url(session, cand, post_id, idx, "aud")
            if path:
                audio_path = path
                item["audio_url_used"] = cand
                break

        if not audio_path:
            item["merge_status"] = "all_audio_candidates_failed"
            print(f"  [no audio] {post_id}: tried {len(candidates)} candidate(s)")
            return item

        merged = await self._merge_audio_video(
            item["local_path"], audio_path, post_id
        )
        if merged:
            item["local_path"] = merged
            item["merge_status"] = "merged"
            # remove silent video + raw audio
            for tmp in (item["local_path"], audio_path):
                pass
            # NOTE: local_path now points at merged; delete the *old* silent file
            # and the raw audio separately:
            silent = self._filename(post_id, idx, "vid", item["url"])
            try:
                Path(silent).unlink(missing_ok=True)
            except Exception:
                pass
            try:
                Path(audio_path).unlink(missing_ok=True)
            except Exception:
                pass
        else:
            item["merge_status"] = "merge_failed"

        return item

    # ── merge ─────────────────────────────────────────────────────────────
    async def _merge_audio_video(
        self, video_path: str, audio_path: str, post_id: str
    ) -> str | None:
        """
        Remux video + audio with stream copy (no re-encode).
        Verify the output actually has both streams before returning it.
        """
        out = self.image_dir / f"{post_id}_00_vid_merged.mp4"

        cmd = [
            "ffmpeg", "-y",
            "-i", video_path,
            "-i", audio_path,
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c", "copy",                    # copy both streams, no re-encode
            "-movflags", "+faststart",
            str(out),
        ]

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError:
            print("  [merge error] ffmpeg not found on PATH")
            return None

        _, stderr = await proc.communicate()
        if proc.returncode != 0 or not out.exists():
            tail = stderr.decode(errors="replace").strip().splitlines()[-3:]
            print(f"  [merge failed] {' | '.join(tail)}")
            return None

        # Verify: does the output have BOTH video and audio streams?
        has_v, has_a = await self._probe_streams(out)
        if not (has_v and has_a):
            print(f"  [merge verify failed] video={has_v} audio={has_a} -> {out.name}")
            try:
                out.unlink(missing_ok=True)
            except Exception:
                pass
            return None

        print(f"  [merged ok] {out.name} (video={has_v} audio={has_a})")
        return str(out)

    async def _probe_streams(self, path: Path) -> tuple[bool, bool]:
        """Return (has_video, has_audio) using ffprobe."""
        try:
            proc = await asyncio.create_subprocess_exec(
                "ffprobe", "-v", "error",
                "-show_entries", "stream=codec_type",
                "-of", "csv=p=0",
                str(path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            stdout, _ = await proc.communicate()
            types = stdout.decode().strip().splitlines()
            return ("video" in types, "audio" in types)
        except Exception:
            return (False, False)

    # ── orchestration ─────────────────────────────────────────────────────
    async def download_all(
        self, session: aiohttp.ClientSession, posts: list[dict]
    ) -> list[dict]:
        if not self.download_media:
            return posts

        for post in posts:
            items = extract_media_items(post)
            post["media"] = []

            for i, item in enumerate(items):
                if item["kind"] == "vid":
                    item = await self._download_video_with_audio(
                        session, item, post["id"], i
                    )
                else:
                    item["local_path"] = await self._download_url(
                        session, item["url"], post["id"], i, item["kind"]
                    )
                post["media"].append(item)

            if post["media"]:
                summary = []
                for m in post["media"]:
                    if m["kind"] == "vid":
                        summary.append(f"vid({m.get('merge_status', '?')})")
                    else:
                        summary.append(m["kind"])
                print(f"  {post['id']}: {len(post['media'])} item(s) {summary}")

        return posts

    # ── public entry point ───────────────────────────────────────────────
    async def run(self) -> list[dict]:
        async with aiohttp.ClientSession(headers=HEADERS) as session:
            posts = await self.fetch(session)
            print(f"Window='{self.window}'  after={self._after_date()}  "
                  f"ranked {len(posts)} post(s)")
            posts = await self.download_all(session, posts)

        results = []
        for p in posts:
            results.append({
                "id": p.get("id"),
                "title": p.get("title"),
                "author": p.get("author"),
                "description": p.get("selftext") or "",
                "score": p.get("score"),
                "num_comments": p.get("num_comments"),
                "created_utc": datetime.fromtimestamp(
                    p.get("created_utc", 0), tz=timezone.utc
                ).isoformat(),
                "permalink": "https://www.reddit.com" + (p.get("permalink") or ""),
                "post_hint": p.get("post_hint"),
                "is_gallery": bool(p.get("is_gallery")),
                "is_video": bool(p.get("is_video")),
                "media": p.get("media", []),
            })
        return results


# ─────────────────────────────────────────────────────────────────────────────
async def main() -> None:
    extractor = ArcticTopExtractor(
        subreddit="SmallModel",
        window="week",
        top_n=10,
        max_posts=100,
        download_media=True,
    )
    posts = await extractor.run()

    out = Path("data/arctic_top_week.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(posts, indent=2))

    print("\nTop posts this week:")
    for p in posts:
        title = (p["title"] or "")[:60]
        kinds = [m["kind"] for m in p["media"]]
        print(f"  [{p['score']:>5}] {title}  media={kinds}")
    print(f"\nSaved -> {out}")


if __name__ == "__main__":
    asyncio.run(main())