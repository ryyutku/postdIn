# src/grader/vlm.py

from __future__ import annotations

import gc
import json
import re
from pathlib import Path
from typing import Any

from config.settings import settings

ALLOWED_FLAGS = {"nsfw", "gore", "politics", "brand_conflict"}
FORMATS = {"trend_riding", "news_jacking", "hot_take", "meme", "unknown"}

SYSTEM_PROMPT = """You are a media analyst for a B2B LinkedIn content pipeline.
You do NOT describe images in isolation. You judge whether an image supports the
specific claim of a Reddit/X post, because a human will later turn that post into
a LinkedIn piece.

Return ONLY a JSON object with these keys:
- media_summary: 1-2 standalone sentences. A writer who never sees the image
  must understand it from this string alone.
- relevance_score: float 0..1, how well the media supports the post's claim.
- safety_flags: list drawn from ["nsfw","gore","politics","brand_conflict"].
- suggested_format: one of ["trend_riding","news_jacking","hot_take","meme","unknown"].
No markdown fences, no commentary."""


def build_prompt(title: str, body: str, ocr_text: str, extra: str = "") -> str:
    return (
        f"POST TITLE: {title}\n"
        f"POST BODY: {body[:1500]}\n"
        f"OCR TEXT IN IMAGE: {ocr_text[:1500] or '(none)'}\n"
        f"{extra}\n"
        "Judge the attached image against this post. Return the JSON object."
    )


def parse_json_block(text: str) -> dict[str, Any] | None:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    blob = text[start : end + 1]
    try:
        return json.loads(blob)
    except json.JSONDecodeError:
        try:
            return json.loads(re.sub(r",\s*([}\]])", r"\1", blob))
        except json.JSONDecodeError:
            return None


def coerce_assessment(payload: dict[str, Any]) -> dict[str, Any]:
    score = payload.get("relevance_score", 0.0)
    try:
        score = max(0.0, min(1.0, float(score)))
    except (TypeError, ValueError):
        score = 0.0

    flags = [
        f for f in (payload.get("safety_flags") or []) if isinstance(f, str) and f in ALLOWED_FLAGS
    ]
    fmt = payload.get("suggested_format", "unknown")
    if fmt not in FORMATS:
        fmt = "unknown"

    return {
        "media_summary": str(payload.get("media_summary") or "").strip(),
        "relevance_score": score,
        "safety_flags": flags,
        "suggested_format": fmt,
    }


class QwenVLClient:
    """Qwen2.5-VL-7B-Instruct, optional 4-bit. Load/unload is explicit."""

    def __init__(self) -> None:
        self.model = None
        self.processor = None
        self._loaded = False

    @property
    def loaded(self) -> bool:
        return self._loaded

    def load(self) -> None:
        if self._loaded:
            return
        import torch
        from transformers import AutoProcessor, Qwen2_5_VLForConditionalGeneration

        kwargs: dict[str, Any] = {
            "device_map": "auto",
            "torch_dtype": torch.bfloat16,
        }
        if settings.vlm_load_in_4bit:
            from transformers import BitsAndBytesConfig

            kwargs["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_compute_dtype=torch.bfloat16,
                bnb_4bit_use_double_quant=True,
            )

        self.model = Qwen2_5_VLForConditionalGeneration.from_pretrained(
            settings.vlm_model_id, **kwargs
        )
        self.processor = AutoProcessor.from_pretrained(
            settings.vlm_model_id, max_pixels=settings.vlm_max_pixels
        )
        self.model.eval()
        self._loaded = True

    def unload(self) -> None:
        if not self._loaded:
            return
        import torch

        self.model = None
        self.processor = None
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        self._loaded = False

    def describe(self, image_path: Path, prompt: str) -> str:
        """Blocking. Call via asyncio.to_thread()."""
        if not self._loaded:
            raise RuntimeError("VLM not loaded")

        import torch
        from qwen_vl_utils import process_vision_info

        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "image", "image": str(image_path)},
                    {"type": "text", "text": f"{SYSTEM_PROMPT}\n\n{prompt}"},
                ],
            }
        ]
        text = self.processor.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True
        )
        images, videos = process_vision_info(messages)
        inputs = self.processor(
            text=[text], images=images, videos=videos, return_tensors="pt"
        ).to(self.model.device)

        with torch.inference_mode():
            generated = self.model.generate(
                **inputs, max_new_tokens=settings.vlm_max_new_tokens, do_sample=False
            )
        trimmed = [out[len(inp):] for inp, out in zip(inputs.input_ids, generated)]
        return self.processor.batch_decode(
            trimmed, skip_special_tokens=True, clean_up_tokenization_spaces=True
        )[0]