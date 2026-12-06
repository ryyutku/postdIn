# src/models/enums.py

from enum import Enum


class Source(str, Enum):
    REDDIT = "reddit"
    TWITTER = "twitter"


class MediaKind(str, Enum):
    IMAGE = "image"
    VIDEO = "video"
    GALLERY = "gallery"


class DownloadStatus(str, Enum):
    OK = "ok"
    FAILED = "failed"
    SKIPPED = "skipped"


class CandidateStatus(str, Enum):
    EXTRACTED = "extracted"
    GRADED = "graded"
    FILTERED_OUT = "filtered_out"
    QUEUED = "queued"
    SELECTED = "selected"
    DRAFTING = "drafting"
    DRAFTED = "drafted"
    APPROVED = "approved"
    REJECTED = "rejected"
    SCHEDULED = "scheduled"
    POSTED = "posted"
    ARCHIVED = "archived"


class FormatHint(str, Enum):
    TREND_RIDING = "trend_riding"
    NEWS_JACKING = "news_jacking"
    HOT_TAKE = "hot_take"
    MEME = "meme"
    UNKNOWN = "unknown"