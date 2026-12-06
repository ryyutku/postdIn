# src/grader/media_grader.py

from __future__ import annotations

from datetime import datetime, timezone

from models.assessment import MediaAssessment
from models.candidate import TrendCandidate
from models.enums import CandidateStatus, MediaKind

from .image_grader import ImageGrader
from .model_manager import ModelManager
from .ocr import OCREngine
from .video_grader import VideoGrader


class MediaGrader:
    def __init__(self, repo):
        self.repo = repo
        self.manager = ModelManager()
        self.ocr = OCREngine()
        self.image_grader = ImageGrader(self.manager, self.ocr)
        self.video_grader = VideoGrader(self.manager, self.image_grader, repo)

    async def grade(self, candidate: TrendCandidate) -> list[MediaAssessment]:
        if not candidate.media:
            await self.repo.update_status(
                candidate.candidate_id, CandidateStatus.GRADED, reason="no_media"
            )
            return []

        assessments: list[MediaAssessment] = []
        for ref in candidate.media:
            if ref.kind == MediaKind.VIDEO:
                assessment = await self.video_grader.grade(candidate, ref)
            else:
                assessment = await self.image_grader.grade(candidate, ref)

            assessments.append(assessment)
            await self.repo.insert_assessment(assessment)

        usable = [a for a in assessments if a.usable]
        if len(usable) == len(assessments):
            status, reason = CandidateStatus.GRADED, "all_media_usable"
        elif not usable:
            status, reason = CandidateStatus.FILTERED_OUT, "no_usable_media"
        else:
            status, reason = CandidateStatus.GRADED, "partial_media_usable"

        await self.repo.update_status(candidate.candidate_id, status, reason=reason)
        return assessments

    def close(self) -> None:
        self.manager.unload_all()