"""The one interface every OCR engine offers (docs/DESIGN.md section 4)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass(frozen=True)
class Word:
    text: str
    confidence: float  # the engine's own score, 0 to 1. Not comparable across engines
    box: tuple[int, int, int, int]  # x0, y0, x1, y1 in the image that was read


class OcrEngine(Protocol):
    name: str

    def recognise(self, crop: np.ndarray, hint: str) -> tuple[str, float]: ...

    def read_page(self, image: np.ndarray) -> list[Word]: ...
