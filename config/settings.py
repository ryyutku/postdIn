# config/settings.py

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # X / Scweet
    x_auth_token: str | None = None
    x_cookies_file: str | None = None
    x_state_db: Path = PROJECT_ROOT / "scweet_state.db"

    # Paths
    db_path: Path = PROJECT_ROOT / "data/pipeline.db"
    media_root: Path = PROJECT_ROOT / "data/media"
    reddit_output_dir: Path = PROJECT_ROOT / "src/scrapers/reddit/output"
    twitter_output_dir: Path = PROJECT_ROOT / "src/scrapers/twitter/output"
    reddit_sources_file: Path = PROJECT_ROOT / "config/reddit_sources.yaml"
    twitter_sources_file: Path = PROJECT_ROOT / "config/twitter_sources.yaml"

    # Grader
    vlm_model_id: str = "Qwen/Qwen2.5-VL-7B-Instruct"
    vlm_load_in_4bit: bool = True
    vlm_max_pixels: int = 768 * 768
    vlm_max_new_tokens: int = 512
    whisper_model: str = "distil-large-v3"
    whisper_fallback_model: str = "medium"
    whisper_compute_type: str = "int8"
    whisper_device: str = "cuda"

    # Media
    max_video_seconds: float = 120.0
    max_download_mb: int = 200
    http_timeout_seconds: int = 60


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    s = Settings()
    for p in (
        s.db_path.parent,
        s.media_root,
        s.reddit_output_dir,
        s.twitter_output_dir,
    ):
        p.mkdir(parents=True, exist_ok=True)
    return s


settings = get_settings()


def load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}