# src/grader/video_grader.py

from __future__ import annotations

import asyncio
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

from config.settings import settings
from models.assessment import MediaAssessment
from models.candidate import TrendCandidate
from models.enums import DownloadStatus, FormatHint, MediaKind
from models.media import MediaRef

from .image_grader import ImageGrader
from .model_manager import ModelManager


class VideoGrader:
    def __init__(self, manager: ModelManager, image_grader: ImageGrader, repo):
        self.manager = manager
        self.image_grader = image_grader
        self.repo = repo

    async def grade(self, candidate: TrendCandidate, ref: MediaRef) -> MediaAssessment:
        if ref.download_status != DownloadStatus.OK or not ref.local_path:
            return MediaAssessment(
                media_id=ref.media_id or "",
                usable=False,
                reason=f"download_{ref.download_status.value}",
                duration_seconds=ref.duration_seconds,
                model_used="none",
            )

        path = Path(ref.local_path)
        duration = ref.duration_seconds or await _ffprobe_duration(path)

        if duration is None:
            return MediaAssessment(
                media_id=ref.media_id or "",
                usable=False,
                reason="duration_unknown",
                model_used="none",
            )
        if duration > settings.max_video_seconds:
            return MediaAssessment(
                media_id=ref.media_id or "",
                usable=False,
                reason="too_long",
                duration_seconds=duration,
                model_used="none",
            )

        # 1) Transcribe (Whisper resident alone)
        whisper = self.manager.ensure_whisper()
        try:
            transcript, language = await asyncio.to_thread(whisper.transcribe, path)
        except Exception as exc:
            transcript, language = "", None
            transcript_error = f"transcribe_error:{type(exc).__name__}"
        else:
            transcript_error = ""

        if transcript and ref.media_id:
            await self.repo.upsert_transcript(ref.media_id, transcript, language)

        self.manager.whisper.unload()

        # 2) Keyframes
        frames = await asyncio.to_thread(_extract_frames, path, duration)
        if not frames:
            return MediaAssessment(
                media_id=ref.media_id or "",
                usable=False,
                reason="frame_extraction_failed",
                duration_seconds=duration,
                model_used="none",
            )

        # 3) Grade each frame (VLM resident alone)
        digest = transcript[:300].strip()
        results = []
        for frame in frames:
            ocr_text = await asyncio.to_thread(self.image_grader.ocr.extract, frame)
            results.append(
                await self.image_grader.assess_frame(
                    candidate,
                    frame,
                    ocr_text,
                    extra=f"VIDEO TRANSCRIPT (excerpt): {digest or '(silent)'}",
                )
            )

        for frame in frames:
            frame.unlink(missing_ok=True)

        usable_votes = sum(1 for r in results if r["usable"])
        relevance = sum(r["relevance_score"] for r in results) / len(results)
        formats = Counter(r["suggested_format"] for r in results)
        suggested = formats.most_common(1)[0][0]
        if isinstance(suggested, str):
            suggested = FormatHint(suggested)

        summaries = [r["media_summary"] for r in results if r["media_summary"]]
        summary = " | ".join(dict.fromkeys(summaries))[:800]
        if digest:
            summary = f"{summary} Transcript: {digest}".strip()

        flags = sorted({f for r in results for f in r["safety_flags"]})
        usable = usable_votes >= max(1, len(results) // 2 + len(results) % 2)
        reason = "ok" if usable else (transcript_error or "low_relevance")

        return MediaAssessment(
            media_id=ref.media_id or "",
            usable=usable,
            reason=reason,
            media_summary=summary,
            extracted_text=transcript,
            relevance_score=relevance,
            safety_flags=flags,
            suggested_format=suggested,
            duration_seconds=duration,
            frames_analyzed=len(results),
            model_used="Qwen2.5-VL-7B-Instruct + faster-whisper",
        )


async def _ffprobe_duration(path: Path) -> float | None:
    try:
        proc = await asyncio.create_subprocess_exec(
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        stdout, _ = await proc.communicate()
        return float(stdout.decode().strip())
    except Exception:
        return None


def _extract_frames(path: Path, duration: float) -> list[Path]:
    timestamps = [0.1, duration / 2, max(duration - 0.2, 0.0)]
    out: list[Path] = []
    tmpdir = Path(tempfile.mkdtemp(prefix="vg_"))
    for i, ts in enumerate(timestamps):
        frame = tmpdir / f"frame_{i}.jpg"
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-ss", f"{ts:.3f}", "-i", str(path),
                 "-frames:v", "1", "-q:v", "2", str(frame)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=30,
            )
            if frame.exists() and frame.stat().st_size > 0:
                out.append(frame)
        except Exception:
            continue
    return out