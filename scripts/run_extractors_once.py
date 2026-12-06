# scripts/run_extractors_once.py

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from config.settings import settings  # noqa: E402
from extractors.reddit_extractor import RedditExtractor  # noqa: E402
from extractors.twitter_extractor import TwitterExtractor  # noqa: E402
from storage.database import Database  # noqa: E402
from storage.repository import Repository  # noqa: E402


async def main(args: argparse.Namespace) -> None:
    since = datetime.now(timezone.utc) - timedelta(hours=args.since_hours)

    repo = None
    db = None
    if not args.dry_run:
        db = Database(settings.db_path)
        await db.connect()
        repo = Repository(db)

    try:
        extractors = []
        if args.source in ("reddit", "all"):
            extractors.append(RedditExtractor(repo, dry_run=args.dry_run))
        if args.source in ("twitter", "all"):
            extractors.append(TwitterExtractor(repo, dry_run=args.dry_run))

        for extractor in extractors:
            candidates = await extractor.fetch_candidates(since)
            print(f"[{extractor.source.value}] new candidates: {len(candidates)}")
            for c in candidates[:5]:
                print(
                    f"  {c.candidate_id}  score={c.score:.0f}  "
                    f"media={len(c.media)}  {c.title[:60]}"
                )
    finally:
        if db is not None:
            await db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", choices=["reddit", "twitter", "all"], default="all")
    parser.add_argument("--since-hours", type=float, default=24)
    parser.add_argument("--dry-run", action="store_true")
    asyncio.run(main(parser.parse_args()))