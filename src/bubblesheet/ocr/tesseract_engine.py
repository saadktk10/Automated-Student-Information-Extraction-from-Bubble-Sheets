"""Tesseract through pytesseract. Runs locally; nothing leaves the machine.

Phase 2 uses `read_page` for the quick orientation check. `recognise` for single fields, with
character limits per hint, is added in Phase 5.
"""

from __future__ import annotations

import os
import shutil

import numpy as np
import pytesseract

from bubblesheet.config import OcrCfg
from bubblesheet.ocr.base import Word


class TesseractEngine:
    name = "tesseract"

    def __init__(self, cfg: OcrCfg) -> None:
        cmd = os.environ.get("TESSERACT_CMD") or cfg.tesseract_cmd
        if cmd and os.path.isfile(cmd):
            pytesseract.pytesseract.tesseract_cmd = cmd
        elif not shutil.which("tesseract"):
            raise RuntimeError(
                "Tesseract is not installed or not found. Install it, or set TESSERACT_CMD to tesseract.exe."
            )

    def read_page(self, image: np.ndarray, psm: int = 11) -> list[Word]:
        """Words with boxes. psm 11: sparse text anywhere (orientation). psm 6: one block of text
        (the stacked text lines of the locate stage)."""
        data = pytesseract.image_to_data(image, config=f"--psm {psm}", output_type=pytesseract.Output.DICT)
        words = []
        for text, conf, x, y, w, h in zip(
            data["text"], data["conf"], data["left"], data["top"], data["width"], data["height"], strict=True
        ):
            text = text.strip()
            if text and float(conf) >= 0:
                words.append(Word(text, float(conf) / 100, (x, y, x + w, y + h)))
        return words

    def recognise(self, crop: np.ndarray, hint: str) -> tuple[str, float]:
        raise NotImplementedError("Field reading with Tesseract is built in Phase 5.")
