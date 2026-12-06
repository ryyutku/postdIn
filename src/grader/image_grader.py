# src/grader/image_grader.py

from __future__ import annotations

import asyncio
from pathlib import Path

from models.assessment import MediaAssessment
from models.candidate import TrendCandidate
from models.enums import DownloadStatus, FormatHint, MediaKind
from models.media import MediaRef

from .model_manager import ModelManager
from .ocr import OCREngine
from .vlm import build_prompt, coerce_assessment, parse_json_block

_STOPWORDS = {"the", "and", "for", "with", "that", "this", "from", "are", "was"}


class ImageGrader:
    def __init__(self, manager: ModelManager, ocr: OCREngine):
        self.manager = manager
        self.ocr = ocr

    async def grade(self, candidate: TrendCandidate, ref: MediaRef) -> MediaAssessment:
        if ref.download_status != DownloadStatus.OK or not ref.local_path:
            return self._fail(
                ref, reason=f"download_{ref.download_status.value}",
                duration=ref.duration_seconds,
            )

        path = Path(ref.local_path)
        text = await asyncio.to_thread(self.ocr.extract, path)
        signal = self._text_signal(text, candidate)

        # Diagnose-able logging
        print(f"    [grade] {ref.media_id[:10]}  ocr_chars={len(text)}  signal={signal:.2f}")

        # CHANGED: only skip VLM if OCR produced text but it's unrelated,
        # AND the image would need text to be usable (e.g., screenshot-only).
        # Otherwise always give the VLM a shot.
        if 10 <= len(text) and signal < 0.05:
            return self._fail(
                ref, reason="ocr_text_unrelated",
                extracted_text=text, duration=ref.duration_seconds,
            )

        result = await self.assess_frame(candidate, path, text)
        return MediaAssessment(
            media_id=ref.media_id or "",
            usable=result["usable"],
            reason=result["reason"],
            media_summary=result["media_summary"],
            extracted_text=text,
            relevance_score=result["relevance_score"],
            safety_flags=result["safety_flags"],
            suggested_format=result["suggested_format"],
            duration_seconds=ref.duration_seconds,
            frames_analyzed=1,
            model_used="Qwen2.5-VL-7B-Instruct",
        )

    async def assess_frame(
        self, candidate: TrendCandidate, path: Path, ocr_text: str, extra: str = ""
    ) -> dict:
        vlm = self.manager.ensure_vlm()
        prompt = build_prompt(candidate.title, candidate.body, ocr_text, extra=extra)

        try:
            raw = await asyncio.to_thread(vlm.describe, path, prompt)
        except Exception as exc:
            print(f"    [VLM ERROR] {type(exc).__name__}: {exc}")
            return {
                "usable": False,
                "reason": f"vlm_error:{type(exc).__name__}",
                "media_summary": "",
                "relevance_score": 0.0,
                "safety_flags": [],
                "suggested_format": FormatHint.UNKNOWN,
            }

        payload = parse_json_block(raw)
        if payload is None:
            return {
                "usable": False,
                "reason": "vlm_parse_failed",
                "media_summary": raw[:300],
                "relevance_score": 0.0,
                "safety_flags": [],
                "suggested_format": FormatHint.UNKNOWN,
            }

        parsed = coerce_assessment(payload)
        usable = bool(parsed["media_summary"]) and parsed["relevance_score"] >= 0.35
        return {
            "usable": usable,
            "reason": "ok" if usable else "low_relevance",
            **parsed,
            "suggested_format": FormatHint(parsed["suggested_format"]),
        }

    @staticmethod
    def _text_signal(ocr_text: str, candidate: TrendCandidate) -> float:
        if not ocr_text:
            return 0.0
        ocr_tokens = {t for t in ocr_text.lower().split() if len(t) > 3 and t not in _STOPWORDS}
        if not ocr_tokens:
            return 0.0
        context = f"{candidate.title} {candidate.body} {' '.join(candidate.keywords_matched)}"
        ctx_tokens = {t for t in context.lower().split() if len(t) > 3 and t not in _STOPWORDS}
        if not ctx_tokens:
            return 0.0
        return len(ocr_tokens & ctx_tokens) / len(ctx_tokens)

    @staticmethod
    def _fail(
        ref: MediaRef,
        reason: str,
        extracted_text: str = "",
        duration: float | None = None,
    ) -> MediaAssessment:
        return MediaAssessment(
            media_id=ref.media_id or "",
            usable=False,
            reason=reason,
            extracted_text=extracted_text,
            duration_seconds=duration,
            frames_analyzed=0,
            model_used="none",
        )