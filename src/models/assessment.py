# src/models/assessment.py

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field

from .enums import FormatHint


class MediaAssessment(BaseModel):
    model_config = ConfigDict(extra="ignore")

    assessment_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    media_id: str
    usable: bool
    reason: str
    media_summary: str = ""
    extracted_text: str = ""
    relevance_score: float = 0.0
    safety_flags: list[str] = Field(default_factory=list)
    suggested_format: FormatHint = FormatHint.UNKNOWN
    duration_seconds: float | None = None
    frames_analyzed: int = 0
    model_used: str = ""
    assessed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
