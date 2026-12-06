# src/scrapers/reddit/arctic_scraper.py

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import aiohttp

BASE = "https://arctic-shift.photon-reddit.com/api"
HEADERS = {"User-Agent": "python:linkedin-agent:v0.1"}


class ArcticScraper:
    """Thin, unstable layer. Returns raw dicts + dumps JSON. No normalization."""

    def __init__(self, output_dir: Path, max_posts: int = 100):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.max_posts = max_posts

    async def fetch_subreddit(
        self,
        session: aiohttp.ClientSession,
        subreddit: str,
        since: datetime,
        limit: int = 100,
    ) -> list[dict]:
        posts: list[dict] = []
        seen: set[str] = set()
        before: str | None = None
        after = since.astimezone(timezone.utc).strftime("%Y-%m-%d")

        while len(posts) < limit:
            params = {
                "subreddit": subreddit,
                "sort": "desc",
                "limit": 100,
                "after": after,
            }
            if before:
                params["before"] = before

            async with session.get(
                f"{BASE}/posts/search", params=params, headers=HEADERS, timeout=60
            ) as r:
                r.raise_for_status()
                payload = await r.json()

            batch = payload.get("data", [])
            fresh = [p for p in batch if p.get("id") not in seen]
            if not fresh:
                break
            for p in fresh:
                seen.add(p["id"])
                posts.append(p)
            if len(batch) < 100 or len(posts) >= limit:
                break
            oldest = min(p["created_utc"] for p in batch)
            before = datetime.fromtimestamp(oldest, tz=timezone.utc).isoformat()

        posts = posts[:limit]
        self._dump(posts, f"{subreddit}_since_{after}")
        return posts

    def _dump(self, payload: list[dict], tag: str) -> None:
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = self.output_dir / f"{ts}_reddit_{tag}.json"
        path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")