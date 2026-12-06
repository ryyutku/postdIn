# scripts/run_grader_once.py

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from config.settings import settings  # noqa: E402
from grader.media_grader import MediaGrader  # noqa: E402
from models.enums import CandidateStatus  # noqa: E402
from storage.database import Database  # noqa: E402
from storage.repository import Repository  # noqa: E402


async def main(args: argparse.Namespace) -> None:
    db = Database(settings.db_path)
    await db.connect()
    repo = Repository(db)
    grader = MediaGrader(repo)

    run_id = await repo.start_grading_run(model_used=settings.vlm_model_id)

    media_count = usable_count = 0
    try:
        candidates = await repo.get_candidates_by_status(
            CandidateStatus.EXTRACTED, with_media_only=True
        )
        candidates = candidates[: args.limit]

        for candidate in candidates:
            assessments = await grader.grade(candidate)
            media_count += len(assessments)
            usable_count += sum(1 for a in assessments if a.usable)
            print(
                f"{candidate.candidate_id}: {len(assessments)} media, "
                f"{sum(1 for a in assessments if a.usable)} usable"
            )
    finally:
        grader.close()
        await repo.finish_grading_run(run_id, media_count, usable_count)
        await db.close()

    print(f"\nGraded {media_count} media items, {usable_count} usable.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=20)
    asyncio.run(main(parser.parse_args()))