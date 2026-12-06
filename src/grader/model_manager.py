# src/grader/model_manager.py

from __future__ import annotations

from .transcriber import WhisperTranscriber
from .vlm import QwenVLClient


class ModelManager:
    """Enforces the 8GB rule: Whisper and Qwen are never resident together."""

    def __init__(self) -> None:
        self.vlm = QwenVLClient()
        self.whisper = WhisperTranscriber()

    def ensure_vlm(self) -> QwenVLClient:
        if self.whisper.loaded:
            self.whisper.unload()
        self.vlm.load()
        return self.vlm

    def ensure_whisper(self) -> WhisperTranscriber:
        if self.vlm.loaded:
            self.vlm.unload()
        self.whisper.load()
        return self.whisper

    def unload_all(self) -> None:
        self.vlm.unload()
        self.whisper.unload()