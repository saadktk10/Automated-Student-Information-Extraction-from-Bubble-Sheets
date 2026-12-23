"""Stage 6b, recognise: read the text in each value region.

1. `prepare`: cut the region from the darkness-normalised page, erase ruled lines (a leftover box
   border or underline looks like writing), measure the ink, trim to the writing, add a white margin
   and enlarge small text. Practically no ink means `empty`: OCR on a blank box tends to invent text.
2. `read`: the engine chosen for this kind of field reads the crop. A second engine can read it too;
   when the two agree the confidence goes up, and when they disagree both readings are kept.

Engine confidence scores are not probabilities and do not compare across engines (MASTER_PROMPT 6.6).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from bubblesheet.config import RecogniseCfg

Box = tuple[int, int, int, int]


@dataclass
class Prepared:
    image: np.ndarray | None  # gray uint8 ready for OCR, or None when empty
    ink: float  # share of the region's pixels that are ink, after ruled lines are erased
    empty: bool
    ink_box: Box | None  # where the writing is, on the flat page


@dataclass
class Reading:
    text: str
    confidence: float
    engine: str
    alternatives: list[str] = field(default_factory=list)  # other engines' different readings
    agreed: bool | None = None  # None when only one engine read it


def erase_rules(ink: np.ndarray, cfg: RecogniseCfg) -> np.ndarray:
    """Ink without ruled lines: long horizontal or vertical runs at the crop's edge (box borders,
    cell edges, underlines), or horizontal runs spanning most of it. A tall "1" or a dash inside the
    crop is writing and stays."""
    h, w = ink.shape
    edge = cfg.rule_edge * h
    rules = np.zeros_like(ink)
    for kernel, vertical in (
        ((max(3, int(cfg.rule_min_w * w)), 1), False),
        ((1, max(3, int(cfg.rule_min_h * h))), True),
    ):
        runs = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, kernel))
        count, labels, stats, _ = cv2.connectedComponentsWithStats(runs)
        for i in range(1, count):
            x, y, rw, rh, _ = stats[i]
            if vertical:
                at_edge = x <= edge or x + rw >= w - edge
                spans = False
            else:
                at_edge = y <= edge or y + rh >= h - edge
                spans = rw >= cfg.rule_span * w
            if at_edge or spans:
                rules[labels == i] = 255
    rules = cv2.dilate(rules, np.ones((cfg.rule_grow, cfg.rule_grow), np.uint8))
    return cv2.subtract(ink, rules)


def prepare(norm: np.ndarray, box: Box, cfg: RecogniseCfg) -> Prepared:
    """A clean crop of one value region. `norm` is the darkness-normalised page (0 black, 1 paper)."""
    x0, y0, x1, y1 = (int(v) for v in box)
    h, w = norm.shape
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
    if x1 - x0 < 3 or y1 - y0 < 3:
        return Prepared(None, 0.0, True, None)
    region = (norm[y0:y1, x0:x1] * 255).astype(np.uint8)
    ink = (region < cfg.ink_level * 255).astype(np.uint8) * 255
    ink = erase_rules(ink, cfg)
    # Drop specks of noise by size, not by thickness: a one-pixel pen stroke is writing
    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    small = np.flatnonzero(stats[:, cv2.CC_STAT_AREA] < cfg.speck_max) if count > 1 else []
    ink[np.isin(labels, [i for i in small if i != 0])] = 0
    share = float(np.count_nonzero(ink)) / ink.size
    if cfg.ink_empty_max is not None and share <= cfg.ink_empty_max:
        return Prepared(None, share, True, None)
    ys, xs = np.nonzero(ink)
    if len(xs) == 0:
        return Prepared(None, share, True, None)
    ix0, iy0, ix1, iy1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    # Keep the page's gray levels (OCR does better on gray than on black and white), but blank out
    # everything that is not near the writing, including the erased rules.
    keep = cv2.dilate(ink, np.ones((cfg.keep_grow, cfg.keep_grow), np.uint8)) > 0
    clean = np.where(keep, region, 255).astype(np.uint8)[iy0:iy1, ix0:ix1]
    scale = cfg.text_height / max(1, iy1 - iy0)
    if scale > 1:
        clean = cv2.resize(clean, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    pad = max(2, int(cfg.margin * clean.shape[0]))
    clean = cv2.copyMakeBorder(clean, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255)
    return Prepared(clean, share, False, (x0 + ix0, y0 + iy0, x0 + ix1, y0 + iy1))


def tidy(text: str) -> str:
    """Trim and collapse spaces. Nothing else: names are never corrected (rule 6)."""
    return " ".join(text.split())


def read(crop: np.ndarray, hint: str, primary, second=None, agree_bonus: float = 0.0) -> Reading:
    """Read with the primary engine; with a second engine, compare (ignoring case and spaces).
    Agreement adds `agree_bonus` to the confidence. A second engine that reads nothing, or reads
    something else, is a disagreement."""
    text, conf = primary.recognise(crop, hint)
    reading = Reading(tidy(text), float(conf), primary.name)
    if second is None:
        return reading
    other, _ = second.recognise(crop, hint)
    other = tidy(other)
    same = reading.text.casefold().replace(" ", "") == other.casefold().replace(" ", "")
    reading.agreed = same and bool(reading.text)
    if reading.agreed:
        reading.confidence = min(1.0, reading.confidence + agree_bonus)
    elif other:
        reading.alternatives.append(other)
    return reading
