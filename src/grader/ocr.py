# src/grader/ocr.py

from __future__ import annotations

from pathlib import Path


class OCREngine:
    """PaddleOCR first, pytesseract fallback. Lazy-initialized, CPU-only."""

    def __init__(self) -> None:
        self._backend: str | None = None
        self._paddle = None

    def _init(self) -> None:
        try:
            from paddleocr import PaddleOCR  # type: ignore

            self._paddle = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
            self._backend = "paddle"
            return
        except Exception:
            pass
        try:
            import pytesseract  # noqa: F401

            self._backend = "tesseract"
        except Exception:
            self._backend = "none"

    def extract(self, image_path: Path) -> str:
        if self._backend is None:
            self._init()

        if self._backend == "paddle":
            try:
                result = self._paddle.ocr(str(image_path), cls=True)
                lines: list[str] = []
                if result and isinstance(result, list):
                    page = result[0] if isinstance(result[0], list) else result
                    for entry in page or []:
                        try:
                            lines.append(entry[1][0])
                        except Exception:
                            continue
                return "\n".join(lines).strip()
            except Exception:
                # PaddleOCR 3.x result shape differs; fall through to tesseract.
                self._backend = "tesseract"

        if self._backend == "tesseract":
            try:
                import pytesseract
                from PIL import Image

                return pytesseract.image_to_string(Image.open(image_path)).strip()
            except Exception:
                return ""

        return ""