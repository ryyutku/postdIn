# src/models/media.py

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from .enums import DownloadStatus, MediaKind


class MediaRef(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # Internal: populated by the repository when the row is inserted.
    media_id: str | None = None

    kind: MediaKind
    source_url: str
    local_path: str = ""
    width: int | None = None
    height: int | None = None
    duration_seconds: float | None = None
    is_primary: bool = False
    download_status: DownloadStatus = DownloadStatus.OK