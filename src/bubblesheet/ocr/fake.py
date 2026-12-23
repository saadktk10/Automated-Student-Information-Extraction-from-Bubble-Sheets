"""A fake OCR engine for tests: returns set answers without loading any model."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from bubblesheet.ocr.base import Word


class FakeEngine:
    def __init__(
        self, name: str = "fake", answer: Callable[[np.ndarray, str], tuple[str, float]] | None = None
    ):
        self.name = name
        self.calls: list[str] = []
        self._answer = answer or (lambda crop, hint: ("", 0.0))

    def recognise(self, crop: np.ndarray, hint: str) -> tuple[str, float]:
        self.calls.append(hint)
        return self._answer(crop, hint)

    def read_page(self, image: np.ndarray) -> list[Word]:
        return []
