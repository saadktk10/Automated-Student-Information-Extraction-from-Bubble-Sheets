"""Stage 6a, OMR: find the ID bubble grid on the flat page and decode the roll number.

Only identification bubbles are read. Answer (MCQ) blocks are found too, but rejected because they do
not fit the ID pattern: exactly `expected_rows` rows (digits 0 to 9 from top to bottom) with equal
spacing. MCQ answers are never decoded (rule 8).

Steps (MASTER_PROMPT section 6.5):
1. Find round shapes at several darkness levels and merge them, so both faint outlines on dark
   photos and crisp outlines on clean scans are found.
2. Join neighbouring circles into blocks and keep the blocks that form a regular grid of exactly
   `expected_rows` rows, with equal row and column spacing. If several do, take the one nearest a
   roll-number label. (`run.read_roll` then requires a roll label near the chosen grid.)
3. Fit the full grid from the circles found, so missing circles (and whole missing lines between
   found ones) are filled in. The column count comes
   from the image.
4. Score each bubble: 1 - mean darkness-normalised value inside a circle smaller than its outline.
   Every bubble has a digit printed inside, and blur makes those digits look darker, so the grid's
   median score (an empty bubble on this sheet) is subtracted before the rules are applied.
5. Decode each column from its sorted scores. Any blank or double column makes the roll number
   ambiguous, with null value; the raw reading keeps `?` in that place.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import cv2
import numpy as np
from rapidfuzz import fuzz

from bubblesheet.config import FieldsCfg, OmrCfg
from bubblesheet.ocr.base import Word


@dataclass(frozen=True)
class Circle:
    x: float
    y: float
    r: float


@dataclass
class Grid:
    xs: np.ndarray  # column centres, left to right
    ys: np.ndarray  # row centres, top to bottom (row i is digit i)
    radius: float
    found: int  # circles actually detected inside the grid (the rest were filled in by the fit)
    pad: float = 1.5  # box margin, in bubble radii (config omr.box_pad)

    @property
    def box(self) -> tuple[int, int, int, int]:
        pad = self.pad * self.radius
        return (
            int(self.xs[0] - pad),
            int(self.ys[0] - pad),
            int(np.ceil(self.xs[-1] + pad)),
            int(np.ceil(self.ys[-1] + pad)),
        )


@dataclass
class OmrResult:
    raw: str  # one character per column: a digit, or ? for a blank or double column
    scores: np.ndarray  # rows x columns fill scores, minus the empty-bubble level (grid median)
    baseline: float  # the grid median that was subtracted
    confidence: float  # smallest gap between a column's top two scores, 0..1
    issues: list[str] = field(default_factory=list)  # one plain sentence per problem column

    @property
    def complete(self) -> bool:
        return "?" not in self.raw


class GridNotFound(Exception):
    """A roll number grid was expected but no block of bubbles fits the ID pattern."""


# ---------- 1. circles ----------


def find_circles(norm: np.ndarray, cfg: OmrCfg) -> list[Circle]:
    """Round shapes of bubble size, merged across darkness levels (one circle per bubble)."""
    width = norm.shape[1]
    r_min, r_max = cfg.radius_min * width, cfg.radius_max * width
    found: list[Circle] = []
    for level in cfg.dark_levels:
        # Earlier levels' circles, as arrays: shapes from one level never overlap each other, so a new
        # shape is only compared with what earlier levels found.
        known = np.array([[c.x, c.y, c.r] for c in found]).reshape(-1, 3)
        mask = (norm < level).astype(np.uint8) * 255
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            (x, y), r = cv2.minEnclosingCircle(contour)
            if not r_min <= r <= r_max:
                continue
            bx, by, bw, bh = cv2.boundingRect(contour)
            if max(bw, bh) / max(1, min(bw, bh)) > cfg.circle_aspect_max:
                continue
            if cv2.contourArea(contour) / (np.pi * r * r) < cfg.circle_fill_min:
                continue
            if len(known):
                near = np.hypot(known[:, 0] - x, known[:, 1] - y) <= 0.5 * np.minimum(known[:, 2], r)
                if near.any():
                    continue
            found.append(Circle(float(x), float(y), float(r)))
    return found


# ---------- 2. blocks and grids ----------


def blocks(circles: Sequence[Circle], cfg: OmrCfg) -> list[list[Circle]]:
    """Groups of circles joined through neighbours closer than `link_factor` radii."""
    if not circles:
        return []
    pts = np.array([[c.x, c.y] for c in circles])
    radius = float(np.median([c.r for c in circles]))
    dist = np.hypot(*(pts[:, None, :] - pts[None, :, :]).transpose(2, 0, 1))
    linked = dist <= cfg.link_factor * radius
    seen = np.zeros(len(circles), bool)
    groups = []
    for start in range(len(circles)):
        if seen[start]:
            continue
        stack, members = [start], []
        seen[start] = True
        while stack:
            i = stack.pop()
            members.append(i)
            for j in np.flatnonzero(linked[i] & ~seen):
                seen[j] = True
                stack.append(j)
        groups.append([circles[i] for i in members])
    return groups


def _lines(values: np.ndarray, gap: float) -> list[float]:
    """Centres of clusters of 1-D positions, split where neighbours are more than `gap` apart."""
    ordered = np.sort(values)
    clusters, current = [], [ordered[0]]
    for v in ordered[1:]:
        if v - current[-1] > gap:
            clusters.append(float(np.mean(current)))
            current = []
        current.append(v)
    clusters.append(float(np.mean(current)))
    return clusters


def _even(centres: list[float], pitch: float, tolerance: float) -> np.ndarray | None:
    """Evenly spaced positions covering `centres`, filling any gaps. None if not regular."""
    first, last = centres[0], centres[-1]
    count = int(round((last - first) / pitch)) + 1
    if count < 2:
        return None
    step = (last - first) / (count - 1)
    grid = first + step * np.arange(count)
    for c in centres:
        if np.min(np.abs(grid - c)) > tolerance * step:
            return None  # a line that does not sit on the even spacing: not a regular grid
    return grid


def fit_grid(group: Sequence[Circle], cfg: OmrCfg) -> Grid | None:
    """A regular rows x columns grid through the circles of one block, or None if they do not form one."""
    if len(group) < cfg.min_found_share * cfg.expected_rows * 2:
        return None
    radius = float(np.median([c.r for c in group]))
    xs_found = np.array([c.x for c in group])
    ys_found = np.array([c.y for c in group])
    cols = _lines(xs_found, radius)
    rows = _lines(ys_found, radius)
    if len(cols) < 2 or len(rows) < 2:
        return None
    col_pitch = float(np.median(np.diff(cols)))
    row_pitch = float(np.median(np.diff(rows)))
    xs = _even(cols, col_pitch, cfg.spacing_tolerance)
    ys = _even(rows, row_pitch, cfg.spacing_tolerance)
    if xs is None or ys is None:
        return None
    if abs(row_pitch - col_pitch) / max(row_pitch, col_pitch) > cfg.pitch_ratio_tolerance:
        return None  # an ID grid is square-spaced; answer blocks usually are not
    return Grid(xs, ys, radius, len(group), cfg.box_pad)


def _label_targets(fields: FieldsCfg, min_len: int) -> set[str]:
    words = set()
    for spec in fields.fields.values():
        if spec.source != "omr":
            continue
        for label in spec.labels:
            for word in "".join(ch if ch.isalnum() else " " for ch in label.lower()).split():
                if len(word) >= min_len:
                    words.add(word)
    return words


def label_distance(grid: Grid, words: Sequence[Word], targets: set[str], similarity: float) -> float:
    """Distance from the grid to the nearest OCR word that matches a roll-number label word."""
    x0, y0, x1, y1 = grid.box
    best = np.inf
    for w in words:
        token = "".join(ch for ch in w.text.lower() if ch.isalnum())
        if not token or not any(fuzz.ratio(token, t) >= similarity for t in targets):
            continue
        cx, cy = (w.box[0] + w.box[2]) / 2, (w.box[1] + w.box[3]) / 2
        dx = max(x0 - cx, 0, cx - x1)
        dy = max(y0 - cy, 0, cy - y1)
        best = min(best, float(np.hypot(dx, dy)))
    return best


def find_id_grid(
    norm: np.ndarray,
    words: Sequence[Word],
    fields: FieldsCfg,
    cfg: OmrCfg,
    circles: list[Circle] | None = None,
) -> Grid:
    """The ID grid on a flat page. Raises `GridNotFound` when no block fits the ID pattern."""
    candidates = []
    for group in blocks(find_circles(norm, cfg) if circles is None else circles, cfg):
        grid = fit_grid(group, cfg)
        if grid is None or len(grid.ys) != cfg.expected_rows:
            continue  # answer blocks have more rows (and 4 options per row): never an ID grid
        filled = grid.found / (len(grid.xs) * len(grid.ys))
        if filled < cfg.min_found_share:
            continue
        candidates.append(grid)
    if not candidates:
        raise GridNotFound(f"No evenly spaced block of bubbles with {cfg.expected_rows} rows was found.")
    if len(candidates) == 1:
        return candidates[0]
    targets = _label_targets(fields, cfg.label_word_min_len)
    reach = cfg.label_max_distance * norm.shape[0]
    near = [(label_distance(g, words, targets, cfg.label_similarity), i) for i, g in enumerate(candidates)]
    near = [(d, i) for d, i in near if d <= reach]
    if not near:
        raise GridNotFound("Several blocks of bubbles look like an ID grid and none is next to a roll label.")
    return candidates[min(near)[1]]


# ---------- 3 and 4. scores and decoding ----------


def fill_scores(norm: np.ndarray, grid: Grid, cfg: OmrCfg) -> np.ndarray:
    """rows x columns: 1 - mean value inside a circle smaller than the outline (0 white, 1 black)."""
    inner = max(1, int(round(cfg.inner_radius * grid.radius)))
    yy, xx = np.mgrid[-inner : inner + 1, -inner : inner + 1]
    disc = (xx**2 + yy**2) <= inner**2
    h, w = norm.shape
    scores = np.zeros((len(grid.ys), len(grid.xs)))
    for r, y in enumerate(grid.ys):
        for c, x in enumerate(grid.xs):
            cy, cx = int(round(y)), int(round(x))
            y0, y1, x0, x1 = cy - inner, cy + inner + 1, cx - inner, cx + inner + 1
            if y0 < 0 or x0 < 0 or y1 > h or x1 > w:
                continue
            scores[r, c] = 1.0 - float(norm[y0:y1, x0:x1][disc].mean())
    return scores


def decode(raw_scores: np.ndarray, cfg: OmrCfg) -> OmrResult:
    """Read one digit per column. Blank or double columns give `?` and a sentence for the reviewer."""
    baseline = float(np.median(raw_scores))
    scores = raw_scores - baseline
    chars, gaps, issues = [], [], []
    for c in range(scores.shape[1]):
        column = scores[:, c]
        order = np.argsort(column)[::-1]
        top, second = column[order[0]], column[order[1]]
        if top < cfg.filled_min:
            chars.append("?")
            issues.append(f"Roll number column {c + 1} has no filled bubble.")
        elif second >= cfg.second_mark_max:
            chars.append("?")
            marked = sorted(int(d) for d in order[:2])
            issues.append(f"Roll number column {c + 1} has two filled bubbles ({marked[0]} and {marked[1]}).")
        else:
            chars.append(str(int(order[0])))
        # Confidence: the gap between the top two, but also how far the second stays below the
        # double-mark line, so a column with a faint second mark is not reported as certain.
        clear_of_double = (cfg.second_mark_max - second) / cfg.second_mark_max
        gaps.append(float(np.clip(min(top - second, clear_of_double), 0, 1)))
    return OmrResult("".join(chars), scores, baseline, min(gaps) if gaps else 0.0, issues)
