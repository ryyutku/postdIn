# src/scrapers/twitter/scweet_scraper.py

from __future__ import annotations

import inspect
import json
from datetime import datetime, timezone
from pathlib import Path

from Scweet import Scweet


def _filter_kwargs(fn, kwargs: dict) -> dict:
    """Drop kwargs the installed Scweet version doesn't accept."""
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return kwargs
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
        return kwargs
    return {k: v for k, v in kwargs.items() if k in sig.parameters}


class ScweetScraper:
    """Unstable layer. Returns raw tweet records + dumps JSON."""

    def __init__(
        self,
        output_dir: Path,
        auth_token: str | None = None,
        cookies_file: str | None = None,
        state_db: Path | None = None,
    ):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        kwargs: dict = {}
        if auth_token:
            kwargs["auth_token"] = auth_token
        elif cookies_file:
            kwargs["cookies_file"] = cookies_file
        if state_db:
            kwargs["db_path"] = str(state_db)

        self.client = Scweet(**kwargs)

    async def search(
        self,
        query: str,
        since: datetime,
        until: datetime,
        limit: int = 100,
        lang: str = "en",
    ) -> list[dict]:
        kwargs = {
            "since": since.astimezone(timezone.utc).strftime("%Y-%m-%d"),
            "until": until.astimezone(timezone.utc).strftime("%Y-%m-%d"),
            "limit": limit,
            "lang": lang,
            "tweet_type": "originals_only",
            "display_type": "Latest",
            "max_empty_pages": 2,
        }
        tweets = await self.client.asearch(query, **_filter_kwargs(self.client.asearch, kwargs))
        self._dump(tweets, f"kw_{query}")
        return tweets

    async def profile_tweets(
        self,
        handle: str,
        since: datetime,
        limit: int = 50,
    ) -> list[dict]:
        kwargs = {"limit": limit, "max_empty_pages": 2}
        tweets = await self.client.aget_profile_tweets(
            [handle], **_filter_kwargs(self.client.aget_profile_tweets, kwargs)
        )
        # Profile timelines are filtered client-side — not every version accepts since.
        cutoff = since.astimezone(timezone.utc)
        tweets = [t for t in tweets if _parse_ts(t.get("timestamp")) >= cutoff]
        self._dump(tweets, f"user_{handle}")
        return tweets

    def _dump(self, payload: list[dict], tag: str) -> None:
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in tag)[:60]
        path = self.output_dir / f"{ts}_twitter_{safe}.json"
        path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


def _parse_ts(value: str | None) -> datetime:
    """Scweet timestamps look like 'Wed Aug 19 23:59:45 +0000 2026'."""
    if not value:
        return datetime.min.replace(tzinfo=timezone.utc)
    try:
        return datetime.strptime(value, "%a %b %d %H:%M:%S %z %Y").astimezone(
            timezone.utc
        )
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)