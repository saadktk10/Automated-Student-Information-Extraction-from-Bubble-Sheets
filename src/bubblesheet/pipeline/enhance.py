"""Stage 4, enhance: versions of the flat page made for reading.

`for_omr` divides the page by its own local paper brightness, so a pixel's value says how dark it
is compared with the paper around it (1 is paper, 0 is black). Shadows and dark photos then look
like clean scans, which is what the bubble fill score needs. `for_ocr` comes in Phase 5.
"""

from __future__ import annotations

import cv2
import numpy as np

from bubblesheet.config import OmrCfg


def to_gray(image: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image


def for_omr(flat: np.ndarray, cfg: OmrCfg) -> np.ndarray:
    """Float image: gray divided by local paper brightness, clipped to 0..1."""
    gray = to_gray(flat)
    k = max(3, int(cfg.paper_kernel * gray.shape[1]) | 1)
    paper = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    return np.clip(gray.astype(np.float32) / np.maximum(paper.astype(np.float32), 1.0), 0.0, 1.0)
