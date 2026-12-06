# src/models/candidate.py

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .enums import CandidateStatus, FormatHint, Source
from .media import MediaRef


class TrendCandidate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    candidate_id: str
    source: Source
    source_ref: str
    title: str
    body: str = ""
    url: str
    created_at: datetime
    score: float = 0.0
    comments: int = 0
    velocity: float = 0.0
    media: list[MediaRef] = Field(default_factory=list)
    keywords_matched: list[str] = Field(default_factory=list)
    format_hint: FormatHint = FormatHint.UNKNOWN
    dedup_hash: str
    raw: dict = Field(default_factory=dict)
    status: CandidateStatus = CandidateStatus.EXTRACTED

    @field_validator("created_at")
    @classmethod
    def _tz_aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("created_at must be timezone-aware (UTC)")
        return v.astimezone(timezone.utc)

    @model_validator(mode="after")
    def _one_primary(self) -> "TrendCandidate":
        if self.media:
            primaries = [m for m in self.media if m.is_primary]
            if len(primaries) != 1:
                for m in self.media:
                    m.is_primary = False
                self.media[0].is_primary = True
        return self