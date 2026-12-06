# src/extractors/twitter_extractor.py

from __future__ import annotations

from datetime import datetime, timezone

import aiohttp

from config.settings import load_yaml, settings
from models.candidate import TrendCandidate
from models.enums import MediaKind, Source
from scrapers.twitter.scweet_scraper import ScweetScraper, _parse_ts

from .base import BaseExtractor, MediaSpec, compute_dedup_hash, materialize_media


class TwitterExtractor(BaseExtractor):
    source = Source.TWITTER

    def __init__(self, repo, dry_run: bool = False):
        super().__init__(repo, dry_run)
        self.scraper = ScweetScraper(
            settings.twitter_output_dir,
            auth_token=settings.x_auth_token,
            cookies_file=settings.x_cookies_file,
            state_db=settings.x_state_db,
        )
        cfg = load_yaml(settings.twitter_sources_file)
        self.keywords = cfg.get("keywords", []) or []
        self.accounts = cfg.get("accounts", []) or []

    async def fetch_candidates(self, since: datetime) -> list[TrendCandidate]:
        new_candidates: list[TrendCandidate] = []
        until = datetime.now(timezone.utc)

        async with aiohttp.ClientSession() as session:
            for spec in self.keywords:
                await self._ingest(
                    session,
                    new_candidates,
                    label=f"kw:{spec['query']}",
                    fetch=lambda s=spec: self.scraper.search(
                        s["query"], since, until, limit=int(s.get("limit", 50))
                    ),
                    transform=lambda t, s=spec: self._transform(t, s["query"]),
                    min_likes=float(spec.get("min_likes", 0)),
                )

            for spec in self.accounts:
                handle = spec["handle"]
                await self._ingest(
                    session,
                    new_candidates,
                    label=f"@{handle}",
                    fetch=lambda s=spec: self.scraper.profile_tweets(
                        s["handle"], since, limit=int(s.get("limit", 50))
                    ),
                    transform=lambda t, h=handle: self._transform(t, h),
                    min_likes=float(spec.get("min_likes", 0)),
                )

        return new_candidates

    async def _ingest(
        self, session, out: list[TrendCandidate], label: str, fetch, transform, min_likes: float
    ) -> None:
        run_id = None
        if not self.dry_run:
            run_id = await self.repo.start_extraction_run("twitter", label)

        found = new = 0
        try:
            raw = await fetch()
            found = len(raw)

            for item in raw:
                candidate = transform(item)
                if candidate is None:
                    continue
                if candidate.score < min_likes:
                    continue

                if self.dry_run:
                    out.append(candidate)
                    new += 1
                    continue

                if not await self.repo.insert_candidate(candidate):
                    continue

                specs = _twitter_media_specs(candidate.raw)
                candidate.media = await materialize_media(
                    session, self.source, candidate.candidate_id, specs
                )
                await self.repo.insert_media(candidate.candidate_id, candidate.media)
                out.append(candidate)
                new += 1

        except Exception as exc:
            if run_id:
                await self.repo.finish_extraction_run(run_id, found, new, errors=repr(exc))
            raise
        else:
            if run_id:
                await self.repo.finish_extraction_run(run_id, found, new)

    def _transform(self, tweet: dict, source_ref: str) -> TrendCandidate | None:
        if tweet.get("is_retweet"):
            return None
        if tweet.get("lang") not in (None, "en"):
            return None
        tweet_id = tweet.get("tweet_id")
        if not tweet_id:
            return None

        created_at = _parse_ts(tweet.get("timestamp"))
        if created_at.year < 2000:
            return None

        text = tweet.get("text") or ""
        user = tweet.get("user") or {}
        handle = user.get("screen_name") or ""
        title = (text.strip().split("\n")[0] or "(no text)")[:120]
        url = tweet.get("tweet_url") or f"https://x.com/{handle}/status/{tweet_id}"

        likes = float(tweet.get("likes") or 0)
        retweets = float(tweet.get("retweets") or 0)
        score = likes + retweets

        matched = self.match_keywords(
            text, [w for w in source_ref.replace("kw:", "").split() if len(w) > 2]
        )

        return TrendCandidate(
            candidate_id=f"x_{tweet_id}",
            source=self.source,
            source_ref=source_ref if source_ref.startswith("kw:") else f"@{handle}",
            title=title,
            body=text,
            url=url,
            created_at=created_at,
            score=score,
            comments=int(tweet.get("comments") or 0),
            velocity=self.velocity(score, created_at),
            keywords_matched=matched,
            dedup_hash=compute_dedup_hash(url, title),
            raw=tweet,
        )


def _orig_image(url: str) -> str:
    if "pbs.twimg.com" in url and "name=" not in url:
        return url + ("&" if "?" in url else "?") + "name=orig"
    return url


def _twitter_media_specs(raw: dict) -> list[MediaSpec]:
    media = raw.get("media") or {}
    specs: list[MediaSpec] = []
    for url in media.get("image_links") or []:
        specs.append(MediaSpec(kind=MediaKind.IMAGE, url=_orig_image(url)))
    for url in media.get("video_links") or []:
        specs.append(MediaSpec(kind=MediaKind.VIDEO, url=url))
    return specs