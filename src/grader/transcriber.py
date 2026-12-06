# src/grader/transcriber.py

from __future__ import annotations

import gc
from pathlib import Path

from config.settings import settings


class WhisperTranscriber:
    def __init__(self) -> None:
        self.model = None
        self.model_name: str | None = None

    @property
    def loaded(self) -> bool:
        return self.model is not None

    def load(self) -> None:
        if self.model is not None:
            return
        from faster_whisper import WhisperModel

        try:
            self.model = WhisperModel(
                settings.whisper_model,
                device=settings.whisper_device,
                compute_type=settings.whisper_compute_type,
            )
            self.model_name = settings.whisper_model
        except Exception:
            # distil-large-v3 isn't available on every CTranslate2 build
            self.model = WhisperModel(
                settings.whisper_fallback_model,
                device=settings.whisper_device,
                compute_type=settings.whisper_compute_type,
            )
            self.model_name = settings.whisper_fallback_model

    def unload(self) -> None:
        if self.model is None:
            return
        import torch

        self.model = None
        self.model_name = None
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    def transcribe(self, path: Path) -> tuple[str, str | None]:
        if self.model is None:
            raise RuntimeError("Whisper not loaded")
        segments, info = self.model.transcribe(str(path), beam_size=1, vad_filter=True)
        text = " ".join(seg.text.strip() for seg in segments).strip()
        return text, getattr(info, "language", None)