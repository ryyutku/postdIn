# src/storage/repository.py

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from models.assessment import MediaAssessment
from models.candidate import TrendCandidate
from models.enums import CandidateStatus, DownloadStatus, FormatHint, MediaKind, Source
from models.media import MediaRef

from .database import Database


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Repository:
    def __init__(self, db: Database):
        self.db = db

    @property
    def conn(self):
        assert self.db.conn is not None, "Database not connected"
        return self.db.conn

    # ── candidates ────────────────────────────────────────────────────────
    async def insert_candidate(self, c: TrendCandidate) -> bool:
        cur = await self.conn.execute(
            """
            INSERT OR IGNORE INTO candidates
              (candidate_id, source, source_ref, title, body, url, created_at,
               score, comments, velocity, keywords_matched, format_hint,
               dedup_hash, raw, status, extracted_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                c.candidate_id,
                c.source.value,
                c.source_ref,
                c.title,
                c.body,
                c.url,
                c.created_at.isoformat(),
                float(c.score),
                int(c.comments),
                float(c.velocity),
                json.dumps(c.keywords_matched),
                c.format_hint.value,
                c.dedup_hash,
                json.dumps(c.raw, default=str),
                c.status.value,
                _utcnow().isoformat(),
            ),
        )
        await self.conn.commit()
        if cur.rowcount == 0:
            return False
        await self.add_status_history(c.candidate_id, None, c.status, "extracted")
        return True

    async def get_candidate(self, candidate_id: str) -> TrendCandidate | None:
        cur = await self.conn.execute(
            "SELECT * FROM candidates WHERE candidate_id = ?", (candidate_id,)
        )
        row = await cur.fetchone()
        if row is None:
            return None
        return await self._row_to_candidate(row)

    async def get_candidates_by_status(
        self, status: CandidateStatus, with_media_only: bool = False
    ) -> list[TrendCandidate]:
        cur = await self.conn.execute(
            "SELECT * FROM candidates WHERE status = ? ORDER BY created_at DESC",
            (status.value,),
        )
        rows = await cur.fetchall()
        out = [await self._row_to_candidate(r) for r in rows]
        if with_media_only:
            out = [c for c in out if c.media]
        return out

    async def _row_to_candidate(self, row) -> TrendCandidate:
        cur = await self.conn.execute(
            "SELECT * FROM candidate_media WHERE candidate_id = ? ORDER BY created_at, rowid",
            (row["candidate_id"],),
        )
        media_rows = await cur.fetchall()
        media = [
            MediaRef(
                media_id=m["media_id"],
                kind=MediaKind(m["kind"]),
                source_url=m["source_url"],
                local_path=m["local_path"],
                width=m["width"],
                height=m["height"],
                duration_seconds=m["duration_seconds"],
                is_primary=bool(m["is_primary"]),
                download_status=DownloadStatus(m["download_status"]),
            )
            for m in media_rows
        ]
        return TrendCandidate(
            candidate_id=row["candidate_id"],
            source=Source(row["source"]),
            source_ref=row["source_ref"],
            title=row["title"],
            body=row["body"],
            url=row["url"],
            created_at=datetime.fromisoformat(row["created_at"]),
            score=row["score"],
            comments=row["comments"],
            velocity=row["velocity"],
            keywords_matched=json.loads(row["keywords_matched"] or "[]"),
            format_hint=FormatHint(row["format_hint"]),
            dedup_hash=row["dedup_hash"],
            raw=json.loads(row["raw"] or "{}"),
            status=CandidateStatus(row["status"]),
            media=media,
        )

    # ── media ─────────────────────────────────────────────────────────────
    async def insert_media(self, candidate_id: str, refs: list[MediaRef]) -> None:
        now = _utcnow().isoformat()
        for ref in refs:
            if ref.media_id is None:
                ref.media_id = uuid.uuid4().hex
            await self.conn.execute(
                """
                INSERT INTO candidate_media
                  (media_id, candidate_id, kind, source_url, local_path, width,
                   height, duration_seconds, is_primary, download_status, created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    ref.media_id,
                    candidate_id,
                    ref.kind.value,
                    ref.source_url,
                    ref.local_path,
                    ref.width,
                    ref.height,
                    ref.duration_seconds,
                    int(ref.is_primary),
                    ref.download_status.value,
                    now,
                ),
            )
        await self.conn.commit()

    # ── assessments / transcripts ────────────────────────────────────────
    async def insert_assessment(self, a: MediaAssessment) -> None:
        await self.conn.execute(
            """
            INSERT INTO media_assessments
              (assessment_id, media_id, usable, reason, media_summary,
               extracted_text, relevance_score, safety_flags, suggested_format,
               duration_seconds, frames_analyzed, model_used, assessed_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                a.assessment_id,
                a.media_id,
                int(a.usable),
                a.reason,
                a.media_summary,
                a.extracted_text,
                float(a.relevance_score),
                json.dumps(a.safety_flags),
                a.suggested_format.value,
                a.duration_seconds,
                int(a.frames_analyzed),
                a.model_used,
                a.assessed_at.isoformat(),
            ),
        )
        await self.conn.commit()

    async def upsert_transcript(
        self, media_id: str, transcript: str, language: str | None
    ) -> None:
        await self.conn.execute(
            """
            INSERT INTO media_transcripts (media_id, transcript, language, created_at)
            VALUES (?,?,?,?)
            ON CONFLICT(media_id) DO UPDATE SET
              transcript = excluded.transcript,
              language   = excluded.language
            """,
            (media_id, transcript, language, _utcnow().isoformat()),
        )
        await self.conn.commit()

    # ── status ────────────────────────────────────────────────────────────
    async def update_status(
        self, candidate_id: str, to_status: CandidateStatus, reason: str = ""
    ) -> None:
        cur = await self.conn.execute(
            "SELECT status FROM candidates WHERE candidate_id = ?", (candidate_id,)
        )
        row = await cur.fetchone()
        if row is None:
            raise KeyError(candidate_id)
        from_status = row["status"]
        await self.conn.execute(
            "UPDATE candidates SET status = ? WHERE candidate_id = ?",
            (to_status.value, candidate_id),
        )
        await self.add_status_history(
            candidate_id, CandidateStatus(from_status), to_status, reason
        )
        await self.conn.commit()

    async def add_status_history(
        self,
        candidate_id: str,
        from_status: CandidateStatus | None,
        to_status: CandidateStatus,
        reason: str = "",
    ) -> None:
        await self.conn.execute(
            """
            INSERT INTO status_history
              (candidate_id, from_status, to_status, changed_at, reason)
            VALUES (?,?,?,?,?)
            """,
            (
                candidate_id,
                from_status.value if from_status else None,
                to_status.value,
                _utcnow().isoformat(),
                reason,
            ),
        )
        await self.conn.commit()

    # ── runs ──────────────────────────────────────────────────────────────
    async def start_extraction_run(self, source: str, ref: str) -> str:
        run_id = uuid.uuid4().hex
        await self.conn.execute(
            """
            INSERT INTO extraction_runs
              (run_id, source, query_or_source_ref, started_at, found, new, errors)
            VALUES (?,?,?,?,0,0,'')
            """,
            (run_id, source, ref, _utcnow().isoformat()),
        )
        await self.conn.commit()
        return run_id

    async def finish_extraction_run(
        self, run_id: str, found: int, new: int, errors: str = ""
    ) -> None:
        await self.conn.execute(
            """
            UPDATE extraction_runs
               SET finished_at = ?, found = ?, new = ?, errors = ?
             WHERE run_id = ?
            """,
            (_utcnow().isoformat(), found, new, errors[:4000], run_id),
        )
        await self.conn.commit()

    async def start_grading_run(self, model_used: str) -> str:
        run_id = uuid.uuid4().hex
        await self.conn.execute(
            """
            INSERT INTO grading_runs
              (run_id, model_used, media_count, usable_count, started_at)
            VALUES (?,?,0,0,?)
            """,
            (run_id, model_used, _utcnow().isoformat()),
        )
        await self.conn.commit()
        return run_id

    async def finish_grading_run(
        self, run_id: str, media_count: int, usable_count: int
    ) -> None:
        await self.conn.execute(
            """
            UPDATE grading_runs
               SET finished_at = ?, media_count = ?, usable_count = ?
             WHERE run_id = ?
            """,
            (_utcnow().isoformat(), media_count, usable_count, run_id),
        )
        await self.conn.commit()