# src/reddit_extractor/arctic_hot_smallmodel.py
"""
Success
"""
import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import aiohttp

BASE = "https://arctic-shift.photon-reddit.com/api"
SUBREDDIT = "SmallModel"
LOOKBACK_DAYS = 7          # archive lag means "today" doesn't exist; widen the window
LIMIT = 100                # API max is 100 (or "auto" for 100-1000, server-dependent)
OUTPUT = Path("data/arctic_hot_smallmodel.json")

HEADERS = {"User-Agent": "python:linkedin-topic-bot:v1.0"}


def extract_image_urls(p: dict) -> list[str]:
    """Full-resolution image URLs from an archived Reddit post dict."""
    urls: list[str] = []

    # 1. Direct image post: `url` IS the i.redd.it full-res image
    if p.get("post_hint") == "image" and p.get("url"):
        urls.append(p["url"])

    # 2. Gallery post: media_metadata[*].s.u holds the source URL
    if p.get("is_gallery") and p.get("media_metadata"):
        for media in p["media_metadata"].values():
            src = (media.get("s") or {}).get("u")
            if src:
                urls.append(src.replace("&amp;", "&"))

    # 3. Fallback: preview.images[0].source.url (present on most media posts)
    if not urls and isinstance(p.get("preview"), dict):
        for img in p["preview"].get("images", []):
            src = (img.get("source") or {}).get("url")
            if src:
                urls.append(src.replace("&amp;", "&"))
                break

    return [u for u in urls if u and u.startswith("http")]


async def main() -> None:
    after = (datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)).strftime("%Y-%m-%d")

    params = {
        "subreddit": SUBREDDIT,
        "sort": "desc",        # newest first (created_utc)
        "after": after,
        "limit": LIMIT,
    }

    async with aiohttp.ClientSession(headers=HEADERS) as session:
        async with session.get(f"{BASE}/posts/search", params=params, timeout=60) as r:
            print(f"HTTP {r.status}")
            r.raise_for_status()
            payload = await r.json()

    posts = payload.get("data", [])
    print(f"Fetched {len(posts)} raw posts (after {after})")

    # Approximate "hot": rank the window by score
    posts.sort(key=lambda p: p.get("score") or 0, reverse=True)

    results = []
    for p in posts:
        created = datetime.fromtimestamp(
            p.get("created_utc", 0), tz=timezone.utc
        ).isoformat()

        results.append({
            "id": p.get("id"),
            "title": p.get("title"),
            "author": p.get("author"),
            "description": p.get("selftext") or "",   # "" for image-only posts
            "score": p.get("score"),
            "num_comments": p.get("num_comments"),
            "created_utc": created,
            "permalink": "https://www.reddit.com" + (p.get("permalink") or ""),
            "post_hint": p.get("post_hint"),
            "is_gallery": bool(p.get("is_gallery")),
            "image_urls": extract_image_urls(p),
        })

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(results, indent=2))

    print("\nTop by score:")
    for r in results[:10]:
        title = (r["title"] or "")[:70]
        print(f"  [{r['score']:>5}] {title}  images={len(r['image_urls'])}")

    print(f"\nSaved {len(results)} posts -> {OUTPUT}")


if __name__ == "__main__":
    asyncio.run(main())