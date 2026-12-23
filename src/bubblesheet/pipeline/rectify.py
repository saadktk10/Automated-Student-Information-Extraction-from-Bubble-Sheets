"""Stage 3, rectify: turn a scan or photo into a flat, straight 1240 x 1754 page.

Methods, tried in order (MASTER_PROMPT section 6.2):
1. Corner markers. Find four dark, solid, square shapes, take the corner of each that points to the
   page centre (the inner corner stays visible even when the image border clips the square), and map
   them to where those corners sit on the printed form.
2. Page outline. The largest four-sided shape that is lighter than its surroundings.
3. Deskew only. Straighten using long printed lines.
4. Fail clearly with `PageNotFound`. Never continue with a bad warp.

Which way is up is decided afterwards by `make_upright`, because the markers look the same at 0 and
180 degrees.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import cv2
import numpy as np
from rapidfuzz import fuzz

from bubblesheet.config import FieldsCfg, OrientationCfg, PageCfg, RectifyCfg
from bubblesheet.ocr.base import Word
from bubblesheet.pipeline.errors import EngineError, PageNotFound

__all__ = ["EngineError", "PageNotFound", "Rectified", "make_upright", "rectify"]

RETAKE = "Retake the photo or scan with the whole sheet and all four corner squares visible."


@dataclass
class Rectified:
    flat: np.ndarray  # BGR, page.height x page.width
    flat_to_image: np.ndarray  # 3 x 3: flat-page point -> original-image point
    method: str  # markers, outline or deskew
    confidence: float
    rotation_deg: int = 0
    issues: list[str] = field(default_factory=list)  # sentences for the reviewer
    words: list[Word] = field(default_factory=list)  # OCR words of the upright flat page, flat-page boxes


# ---------- shared helpers ----------


def to_gray(image: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image


def dark_mask(gray: np.ndarray, cfg: RectifyCfg) -> np.ndarray:
    """Ink and other dark marks, measured against the local background so shadows do not count.

    A grey closing removes every dark shape smaller than the kernel, leaving the paper (or table)
    brightness. Dividing by it evens out light falloff before thresholding.
    """
    k = max(3, int(cfg.background_kernel * max(gray.shape)) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
    background = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, kernel).astype(np.float32)
    ratio = gray.astype(np.float32) / np.maximum(background, 1.0)
    return (ratio < cfg.dark_ratio).astype(np.uint8) * 255


def order_clockwise(points: np.ndarray) -> np.ndarray:
    """Four points in clockwise order (image y points down), starting nearest the top left."""
    centre = points.mean(axis=0)
    angles = np.arctan2(points[:, 1] - centre[1], points[:, 0] - centre[0])
    ordered = points[np.argsort(angles)]
    start = int(np.argmin(ordered.sum(axis=1)))
    return np.roll(ordered, -start, axis=0)


def quad_shape(quad: np.ndarray) -> tuple[float, float]:
    """(mean width / mean height, area) of a clockwise quadrilateral starting top left."""
    tl, tr, br, bl = quad
    width = (np.linalg.norm(tr - tl) + np.linalg.norm(br - bl)) / 2
    height = (np.linalg.norm(bl - tl) + np.linalg.norm(br - tr)) / 2
    area = abs(cv2.contourArea(quad.astype(np.float32)))
    return float(width / max(height, 1e-6)), float(area)


def portrait_order(quad: np.ndarray) -> np.ndarray:
    """Start the corners so the long sides run top to bottom. A sheet turned 90 degrees becomes
    portrait here, upside down or not; `make_upright` settles which."""
    return np.roll(quad, -1, axis=0) if is_landscape(quad) else quad


def is_landscape(quad: np.ndarray) -> bool:
    return quad_shape(quad)[0] > 1


def is_convex(quad: np.ndarray) -> bool:
    return bool(cv2.isContourConvex(quad.astype(np.float32).reshape(-1, 1, 2)))


def warp(image: np.ndarray, image_quad: np.ndarray, flat_quad: Sequence, page: PageCfg) -> tuple:
    """Warp so that `image_quad` lands on `flat_quad`. Returns (flat image, flat_to_image matrix)."""
    to_flat = cv2.getPerspectiveTransform(image_quad.astype(np.float32), np.float32(flat_quad))
    flat = cv2.warpPerspective(
        image, to_flat, (page.width, page.height), flags=cv2.INTER_LINEAR, borderValue=(255, 255, 255)
    )
    return flat, np.linalg.inv(to_flat)


# ---------- 1. corner markers ----------


@dataclass
class Marker:
    contour: np.ndarray  # N x 2
    centre: np.ndarray
    area: float
    squareness: float  # 1 for a perfect square, lower for clipped or odd shapes
    clipped: bool


def find_marker_candidates(gray: np.ndarray, cfg: RectifyCfg) -> list[Marker]:
    """Dark, solid, roughly square shapes of a plausible size."""
    h, w = gray.shape
    min_side = cfg.marker_min_side * max(h, w)
    mask = dark_mask(gray, cfg)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    image_area = h * w
    found = []
    for contour in contours:
        outline_area = cv2.contourArea(contour)
        if not cfg.marker_area_min * image_area <= outline_area <= cfg.marker_area_max * image_area:
            continue
        (cx, cy), (rw, rh), _ = cv2.minAreaRect(contour)
        if min(rw, rh) < min_side:
            continue
        x, y, bw, bh = cv2.boundingRect(contour)
        # Count the dark pixels, so a hollow box (whose outline encloses a large area) is not "solid"
        inside = np.zeros((bh, bw), np.uint8)
        cv2.drawContours(inside, [contour - [x, y]], -1, 255, thickness=cv2.FILLED)
        area = float(cv2.countNonZero(cv2.bitwise_and(inside, mask[y : y + bh, x : x + bw])))
        fill = area / (rw * rh)
        aspect = max(rw, rh) / min(rw, rh)
        clipped = x <= 1 or y <= 1 or x + bw >= w - 1 or y + bh >= h - 1
        if fill < (cfg.marker_fill_min_clipped if clipped else cfg.marker_fill_min):
            continue
        if aspect > cfg.marker_aspect_max and not clipped:
            continue
        points = contour.reshape(-1, 2).astype(np.float64)
        found.append(Marker(points, np.array([cx, cy]), area, fill / aspect, clipped))
    # Markers are the biggest solid squares on the sheet (filled bubbles are about a quarter of their
    # area, and in blurry photos can look nearly as square). Clipping makes a marker smaller, so
    # clipped shapes are ranked in a list of their own.
    whole = sorted((mk for mk in found if not mk.clipped), key=lambda mk: mk.area, reverse=True)
    clipped = sorted((mk for mk in found if mk.clipped), key=lambda mk: mk.area, reverse=True)
    return whole[: cfg.max_candidates] + clipped[: cfg.max_candidates]


def inner_corner(marker: Marker, towards: np.ndarray) -> np.ndarray:
    """The point of the marker nearest the page centre: its inner corner, even when clipped."""
    distances = np.linalg.norm(marker.contour - towards, axis=1)
    return marker.contour[int(np.argmin(distances))]


def refine_corner(gray: np.ndarray, point: np.ndarray, cfg: RectifyCfg) -> np.ndarray:
    """Sub-pixel corner position near `point`. Kept only if it stays close to where it started."""
    longer = max(gray.shape)
    half = max(2, round(cfg.corner_window * longer))
    pts = np.float32([point]).reshape(-1, 1, 2)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.01)
    cv2.cornerSubPix(gray, pts, (half, half), (-1, -1), criteria)
    refined = pts.reshape(2).astype(np.float64)
    return refined if np.linalg.norm(refined - point) <= cfg.corner_max_shift * longer else point


def sizes_agree(group: Sequence[Marker], spread: float) -> bool:
    """Unclipped markers are about the same size, and a clipped one is not bigger than a whole one."""
    whole = [mk.area for mk in group if not mk.clipped]
    if not whole:
        return True
    ref = float(np.median(whole))
    if any(abs(a - ref) > spread * ref for a in whole):
        return False
    return all(mk.area <= (1 + spread) * ref for mk in group if mk.clipped)


def best_marker_quad(markers: list[Marker], gray_shape: tuple, page: PageCfg, cfg: RectifyCfg):
    """Choose the four markers that best form the printed page: similar sizes, convex, fewest
    clipped by the image border, then closest to the form's shape. Larger area breaks ties.

    Returns (inner corners in clockwise order, shape error) or None.
    """
    inner = np.float64(page.marker_inner_corners())
    design_ratio = (inner[1, 0] - inner[0, 0]) / (inner[3, 1] - inner[0, 1])
    image_area = gray_shape[0] * gray_shape[1]
    best = None
    for group in itertools.combinations(markers, 4):
        if not sizes_agree(group, cfg.marker_size_spread):
            continue
        centre = np.mean([mk.centre for mk in group], axis=0)
        corners = order_clockwise(np.array([inner_corner(mk, centre) for mk in group]))
        if not is_convex(corners):
            continue
        ratio, area = quad_shape(portrait_order(corners))
        if area < cfg.min_page_area * image_area:
            continue
        error = abs(ratio - design_ratio) / design_ratio
        if error > cfg.side_ratio_tolerance:
            continue
        # Prefer whole squares: a shape cut by the image border may be a dark patch of table.
        score = (sum(mk.clipped for mk in group), round(error, 2), -area)
        if best is None or score < best[2]:
            best = (corners, error, score)
    if best is None:
        return None
    return best[0], best[1]


def by_markers(image: np.ndarray, page: PageCfg, cfg: RectifyCfg) -> Rectified | None:
    gray = to_gray(image)
    markers = find_marker_candidates(gray, cfg)
    if len(markers) < 4:
        return None
    found = best_marker_quad(markers, gray.shape, page, cfg)
    if found is None:
        return None
    corners, shape_error = found
    corners = np.array([refine_corner(gray, c, cfg) for c in corners])
    turned = 90 if is_landscape(corners) else 0
    flat, flat_to_image = warp(image, portrait_order(corners), page.marker_inner_corners(), page)
    confidence = float(np.clip(1 - shape_error / cfg.side_ratio_tolerance, 0, 1))
    return Rectified(flat, flat_to_image, "markers", confidence, rotation_deg=turned)


# ---------- 2. page outline ----------


def lighter_than_surroundings(gray: np.ndarray, quad: np.ndarray, cfg: RectifyCfg) -> bool:
    """The median inside the quad is clearly above a band just outside it."""
    inside = np.zeros(gray.shape, np.uint8)
    cv2.fillConvexPoly(inside, quad.astype(np.int32), 255)
    band = max(3, int(cfg.outline_band * max(gray.shape)))
    grown = cv2.dilate(inside, np.ones((band, band), np.uint8))
    ring = cv2.subtract(grown, inside)
    if cv2.countNonZero(ring) == 0:
        return False
    difference = float(np.median(gray[inside > 0])) - float(np.median(gray[ring > 0]))
    return difference >= cfg.outline_contrast_min


def by_outline(image: np.ndarray, page: PageCfg, cfg: RectifyCfg) -> Rectified | None:
    """The largest bright four-sided shape that does not simply follow the image border."""
    gray = cv2.GaussianBlur(to_gray(image), (5, 5), 0)
    h, w = gray.shape
    _, bright = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    close = max(3, int(cfg.outline_close * max(h, w)))
    bright = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, np.ones((close, close), np.uint8))
    contours, _ = cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:3]:
        area = cv2.contourArea(contour)
        if area < cfg.min_page_area * h * w or area > cfg.outline_max_area * h * w:
            continue
        tolerance = cfg.outline_simplify * cv2.arcLength(contour, True)
        approx = cv2.approxPolyDP(contour, tolerance, True).reshape(-1, 2)
        if len(approx) != 4:
            continue
        quad = order_clockwise(approx.astype(np.float64))
        if not is_convex(quad):
            continue
        ratio, quad_area = quad_shape(portrait_order(quad))
        if area / quad_area < cfg.outline_fill_min:
            continue  # a ragged bright blob, not a sheet of paper
        if not lighter_than_surroundings(gray, quad, cfg):
            continue
        design_ratio = page.width / page.height
        error = abs(ratio - design_ratio) / design_ratio
        if error > cfg.side_ratio_tolerance:
            continue
        page_corners = [(0, 0), (page.width - 1, 0), (page.width - 1, page.height - 1), (0, page.height - 1)]
        flat, flat_to_image = warp(image, portrait_order(quad), page_corners, page)
        confidence = cfg.outline_confidence * float(np.clip(1 - error / cfg.side_ratio_tolerance, 0, 1))
        return Rectified(
            flat,
            flat_to_image,
            "outline",
            confidence,
            rotation_deg=90 if is_landscape(quad) else 0,
            issues=["The corner squares were not found, so the page edge was used instead."],
        )
    return None


# ---------- 3. deskew only ----------


def skew_angle(gray: np.ndarray, cfg: RectifyCfg) -> float | None:
    """Median angle, in degrees, of long nearly horizontal lines. None when there are too few."""
    w = gray.shape[1]
    edges = cv2.Canny(gray, *cfg.deskew_canny)
    lines = cv2.HoughLinesP(
        edges,
        1,
        np.pi / 720,
        threshold=max(1, int(cfg.deskew_votes * w)),
        minLineLength=cfg.deskew_min_line * w,
        maxLineGap=cfg.deskew_max_gap * w,
    )
    if lines is None:
        return None
    angles = []
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        angle = np.degrees(np.arctan2(y2 - y1, x2 - x1))
        angle = (angle + 90) % 180 - 90
        if abs(angle) <= cfg.deskew_max_deg:
            angles.append(angle)
    return float(np.median(angles)) if len(angles) >= cfg.deskew_min_lines else None


def by_deskew(image: np.ndarray, page: PageCfg, cfg: RectifyCfg) -> Rectified | None:
    """Only for an image that is itself page-shaped, such as a scan: straighten it and scale it by
    one factor in both directions. Anything else would stretch the page, so it is refused."""
    gray = to_gray(image)
    h, w = gray.shape
    design_ratio = page.width / page.height
    if abs(w / h - design_ratio) / design_ratio > cfg.side_ratio_tolerance:
        return None
    angle = skew_angle(gray, cfg)
    if angle is None:
        return None
    rotate = np.vstack([cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0), [0, 0, 1]])
    s = page.width / w
    centre = np.array([[s, 0, 0], [0, s, (page.height - s * h) / 2], [0, 0, 1]])
    to_flat = centre @ rotate
    flat = cv2.warpPerspective(image, to_flat, (page.width, page.height), borderValue=(255, 255, 255))
    return Rectified(
        flat,
        np.linalg.inv(to_flat),
        "deskew",
        cfg.deskew_confidence,
        issues=["Neither the corner squares nor the page edge were found; the page was only straightened."],
    )


def rectify(image: np.ndarray, page: PageCfg, cfg: RectifyCfg) -> Rectified:
    """Try markers, then outline, then deskew. Raise `PageNotFound` when none works."""
    for method in (by_markers, by_outline, by_deskew):
        result = method(image, page, cfg)
        if result is not None:
            return result
    raise PageNotFound(f"The page could not be found in the image. {RETAKE}")


# ---------- orientation ----------


def rotate_180(rect: Rectified, page: PageCfg) -> Rectified:
    """The same page turned upside down, with the matrix updated to match."""
    turn = np.array([[-1, 0, page.width - 1], [0, -1, page.height - 1], [0, 0, 1]], dtype=np.float64)
    return Rectified(
        cv2.rotate(rect.flat, cv2.ROTATE_180),
        rect.flat_to_image @ turn,
        rect.method,
        rect.confidence,
        (rect.rotation_deg + 180) % 360,
        list(rect.issues),
    )


def label_words(fields: FieldsCfg, min_len: int) -> set[str]:
    """Words from the configured labels that are long enough to be telling."""
    words = set()
    for spec in fields.fields.values():
        for label in spec.labels:
            for word in "".join(c if c.isalnum() else " " for c in label.lower()).split():
                if len(word) >= min_len:
                    words.add(word)
    return words


def count_label_words(ocr_words: Sequence[str], targets: set[str], similarity: float) -> int:
    """How many different label words appear among the OCR words."""
    tokens = {
        t for w in ocr_words for t in "".join(c if c.isalnum() else " " for c in w.lower()).split() if t
    }
    return sum(1 for target in targets if any(fuzz.ratio(target, t) >= similarity for t in tokens))


def _resize_width(image: np.ndarray, width: int) -> np.ndarray:
    scale = width / image.shape[1]
    return image if scale >= 1 else cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)


def make_upright(
    rect: Rectified,
    read_words: Callable[[np.ndarray], list[Word]],
    fields: FieldsCfg,
    page: PageCfg,
    cfg: OrientationCfg,
) -> tuple[Rectified, dict[int, int]]:
    """Keep the rotation (as is, or turned 180) that shows the most label words. Returns it with the
    counts, keyed 0 and 180.

    If the two are close at reduced size, count again at full size. If they are still close, or
    too few label words show at all, add a sentence for the reviewer. If OCR fails, keep the page as
    it is and say so.
    """
    targets = label_words(fields, cfg.word_min_len)
    candidates = {0: rect, 180: rotate_180(rect, page)}

    words_at: dict[int, list[Word]] = {}

    def counts_at(width: int | None) -> dict[int, int]:
        counts = {}
        for deg, c in candidates.items():
            image = c.flat if width is None else _resize_width(c.flat, width)
            scale = c.flat.shape[1] / image.shape[1]
            words = [
                Word(w.text, w.confidence, tuple(int(round(v * scale)) for v in w.box))
                for w in read_words(image)
            ]
            words_at[deg] = words  # boxes in flat-page pixels, kept for later stages
            counts[deg] = count_label_words([w.text for w in words], targets, cfg.word_similarity)
        return counts

    try:
        counts = counts_at(cfg.work_width)
        if abs(counts[0] - counts[180]) < cfg.margin:
            counts = counts_at(None)
    except EngineError:
        rect.issues.append("Which way up the page is could not be checked, because text reading failed.")
        return rect, {}
    best = max(counts, key=lambda deg: (counts[deg], deg == 0))
    chosen = candidates[best]
    chosen.words = words_at[best]
    other = counts[180 - best]
    if abs(counts[best] - other) < cfg.margin:
        chosen.issues.append("It is not clear which way up the page is; check that it is not upside down.")
    elif counts[best] < cfg.min_words:
        chosen.issues.append("Few printed labels were recognised, so the page may be upside down or unclear.")
    return chosen, counts
