# src/extractors/reddit_extractor.py

from __future__ import annotations

from datetime import datetime, timezone

import aiohttp

from config.settings import load_yaml, settings
from models.candidate import TrendCandidate
from models.enums import MediaKind, Source
from scrapers.reddit.arctic_scraper import ArcticScraper

from .base import (
    BaseExtractor,
    MediaSpec,
    compute_dedup_hash,
    materialize_media,
)


class RedditExtractor(BaseExtractor):
    source = Source.REDDIT

    def __init__(self, repo, dry_run: bool = False):
        super().__init__(repo, dry_run)
        self.scraper = ArcticScraper(settings.reddit_output_dir)
        self.sources = load_yaml(settings.reddit_sources_file).get("sources", [])

    async def fetch_candidates(self, since: datetime) -> list[TrendCandidate]:
        new_candidates: list[TrendCandidate] = []

        async with aiohttp.ClientSession() as session:
            for src in self.sources:
                subreddit = src["subreddit"]
                run_id = None
                if not self.dry_run:
                    run_id = await self.repo.start_extraction_run(
                        "reddit", f"r/{subreddit}"
                    )

                found = new = 0
                try:
                    raw_posts = await self.scraper.fetch_subreddit(
                        session,
                        subreddit=subreddit,
                        since=since,
                        limit=int(src.get("limit", 50)),
                    )
                    raw_posts = self._rank(raw_posts, src.get("sort", "hot"))
                    found = len(raw_posts)

                    for item in raw_posts:
                        built = self._transform(item, src)
                        if built is None:
                            continue
                        candidate, specs = built

                        if self.dry_run:
                            new_candidates.append(candidate)
                            new += 1
                            continue

                        inserted = await self.repo.insert_candidate(candidate)
                        if not inserted:
                            continue
                        candidate.media = await materialize_media(
                            session, self.source, candidate.candidate_id, specs
                        )
                        await self.repo.insert_media(candidate.candidate_id, candidate.media)
                        new_candidates.append(candidate)
                        new += 1

                except Exception as exc:
                    if run_id:
                        await self.repo.finish_extraction_run(
                            run_id, found, new, errors=repr(exc)
                        )
                    raise
                else:
                    if run_id:
                        await self.repo.finish_extraction_run(run_id, found, new)

        return new_candidates

    @staticmethod
    def _rank(posts: list[dict], sort: str) -> list[dict]:
        if sort == "new":
            return sorted(posts, key=lambda p: p.get("created_utc") or 0, reverse=True)
        # "hot" and "top" both fall back to score ranking (arctic-shift has no hot)
        return sorted(posts, key=lambda p: p.get("score") or 0, reverse=True)

    def _transform(
        self, item: dict, src: dict
    ) -> tuple[TrendCandidate, list[MediaSpec]] | None:
        if item.get("submissionType") not in (None, "post"):
            return None
        if not item.get("id") or not item.get("created_utc"):
            return None

        score = float(item.get("score") or 0)
        comments = int(item.get("num_comments") or 0)
        if score < float(src.get("min_score", 0)):
            return None
        if comments < int(src.get("min_comments", 0)):
            return None

        title = item.get("title") or ""
        body = item.get("selftext") or ""
        matched = self.match_keywords(f"{title}\n{body}", src.get("keywords") or [])
        if src.get("keywords") and not matched:
            return None

        created_at = datetime.fromtimestamp(
            float(item["created_utc"]), tz=timezone.utc
        )
        permalink = item.get("permalink") or ""
        url = (
            permalink
            if permalink.startswith("http")
            else f"https://www.reddit.com{permalink}"
        )
        if not permalink:
            url = item.get("url") or ""

        candidate = TrendCandidate(
            candidate_id=f"reddit_{item['id']}",
            source=self.source,
            source_ref=f"r/{item.get('subreddit') or src['subreddit']}",
            title=title,
            body=body,
            url=url,
            created_at=created_at,
            score=score,
            comments=comments,
            velocity=self.velocity(score, created_at),
            keywords_matched=matched,
            dedup_hash=compute_dedup_hash(url, title),
            raw=item,
        )
        return candidate, _reddit_media_specs(item)


def _reddit_media_specs(raw: dict) -> list[MediaSpec]:
    specs: list[MediaSpec] = []

    if raw.get("is_video"):
        media = raw.get("media") or raw.get("secure_media") or {}
        rv = media.get("reddit_video") or {}
        fallback = rv.get("fallback_url")
        if fallback:
            specs.append(
                MediaSpec(
                    kind=MediaKind.VIDEO,
                    url=fallback.replace("&amp;", "&"),
                    duration_hint=rv.get("duration"),
                )
            )
        return specs

    if raw.get("is_gallery") and raw.get("media_metadata"):
        metas = raw["media_metadata"]
        order = (raw.get("gallery_data") or {}).get("items") or []
        entries = (
            [(gi.get("media_id"), metas.get(gi.get("media_id")) or {}) for gi in order]
            if order
            else list(metas.items())
        )
        for _, meta in entries:
            s = meta.get("s") or {}
            src = s.get("mp4") or s.get("gif") or s.get("u")
            if src:
                specs.append(
                    MediaSpec(
                        kind=MediaKind.IMAGE,
                        url=src.replace("&amp;", "&"),
                        width=s.get("x"),
                        height=s.get("y"),
                    )
                )
        return specs

    if raw.get("post_hint") == "image" and raw.get("url"):
        width = height = None
        preview = (raw.get("preview") or {}).get("images") or []
        if preview:
            source = preview[0].get("source") or {}
            width, height = source.get("width"), source.get("height")
        specs.append(
            MediaSpec(
                kind=MediaKind.IMAGE,
                url=raw["url"].replace("&amp;", "&"),
                width=width,
                height=height,
            )
        )
        return specs

    preview = (raw.get("preview") or {}).get("images") or []
    if preview:
        src = (preview[0].get("source") or {}).get("url")
        if src:
            specs.append(
                MediaSpec(kind=MediaKind.IMAGE, url=src.replace("&amp;", "&"))
            )

    return specs