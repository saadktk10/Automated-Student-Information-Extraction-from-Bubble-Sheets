"""Tesseract through pytesseract. Runs locally; nothing leaves the machine.

`read_page` finds words on a page (orientation, labels). `recognise` reads one field crop as a
single line, limited to the characters its kind of field may contain (`ocr.charset`).
"""

from __future__ import annotations

import os
import shutil

import numpy as np
import pytesseract

from bubblesheet.config import OcrCfg
from bubblesheet.ocr.base import Word


def field_config(allowed: str | None) -> str:
    """Tesseract options for one line of a field, limited to `allowed` characters.

    No quotes in the option: on Windows pytesseract splits options without removing quotes, so a
    quoted whitelist reached Tesseract as an unknown setting and was ignored. A space cannot be given
    unquoted, and a whitelist without it makes Tesseract join words, so a set that needs the space
    (names) gets no limit from Tesseract."""
    config = "--psm 7"
    if allowed and " " not in allowed:
        config += " -c tessedit_char_whitelist=" + allowed
    return config


class TesseractEngine:
    name = "tesseract"

    def __init__(self, cfg: OcrCfg) -> None:
        self.charset = cfg.charset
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
        """One line of text and the mean word confidence (0 to 1)."""
        data = pytesseract.image_to_data(
            crop, config=field_config(self.charset.get(hint)), output_type=pytesseract.Output.DICT
        )
        words = [(t.strip(), float(c)) for t, c in zip(data["text"], data["conf"], strict=True) if t.strip()]
        if not words:
            return "", 0.0
        return " ".join(t for t, _ in words), float(np.mean([max(c, 0) for _, c in words])) / 100
