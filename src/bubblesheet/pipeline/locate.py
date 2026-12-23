"""Stage 5, locate: find each field's value region on the flat page from its printed label.

No pixel positions: fields are found from label words (config/fields.yaml), ruled lines and boxes.
Adding a layout means adding synonyms, not code (MASTER_PROMPT section 6.4).

Steps:
1. Layout: ink, ruled lines (long horizontal and vertical runs), closed boxes and cells, underlines,
   and text lines. Bubble blocks are masked, and text inside them is ignored.
2. Read text lines: every line is cropped, enlarged and stacked into one tall image, which one
   OCR call reads. Tesseract's own page layout analysis dropped whole blocks of labels; stacked lines
   leave it nothing to guess. Words are mapped back to the flat page.
3. Match labels: runs of consecutive words on a line against each synonym (lower case, punctuation
   removed, RapidFuzz ratio). Longer, more specific synonyms win overlaps, so `Subject Code` never
   becomes `Subject`, and `Candidate Signature` (ignored) never becomes `Candidate`.
4. Value region for each label, in order: the cell that holds the label (value below it), a box to
   its right, an underline to its right, the space to its right. Labels to ignore (the signature)
   reserve their cell first.
5. One-to-one assignment over the page: each field and each region is used once. A box, cell or
   underline beats free space; then the more specific synonym; then the label score. Free space,
   or a second strong match with its own box, marks the field doubtful.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import cv2
import numpy as np
from rapidfuzz import fuzz

from bubblesheet.config import FieldsCfg, LocateCfg
from bubblesheet.ocr.base import Word
from bubblesheet.pipeline import omr

Box = tuple[int, int, int, int]
IGNORE = "_ignore"


@dataclass
class Layout:
    page: np.ndarray  # gray, darkness-normalised (0..255), bubble blocks painted white
    boxes: list[Box]  # closed rectangles: value boxes (layout A) and cells (layout B)
    underlines: list[Box]  # horizontal rules that are not box edges (layout C)
    text_lines: list[Box]  # where text sits, outside bubble blocks
    bubble_areas: list[Box]  # bounding boxes of bubble blocks (ID grid and answer blocks)


@dataclass
class LabelHit:
    field: str  # field name, or IGNORE
    synonym: str
    text: str  # as printed (OCR), for display
    box: Box
    score: float  # RapidFuzz ratio, 0..100
    words: int  # words in the synonym (specificity)


@dataclass
class FieldLocation:
    label: LabelHit
    value_box: Box
    kind: str  # cell, box, underline or right (free space: no box or line was found)
    score: float
    # True when the placement should not be trusted: free space after the label, or another strong
    # match for the same field with a box or line of its own. Such a field is never read as ok.
    doubtful: bool = False


@dataclass
class Located:
    fields: dict[str, FieldLocation] = field(default_factory=dict)
    weak: dict[str, LabelHit] = field(default_factory=dict)  # labels matched only weakly
    hits: list[LabelHit] = field(default_factory=list)
    words: list[Word] = field(default_factory=list)


def normalise(text: str) -> str:
    """Lower case, every run of punctuation or spaces becomes one space."""
    return " ".join("".join(ch if ch.isalnum() else " " for ch in text.lower()).split())


# ---------- 1. layout ----------


def _rect_area(b: Box) -> int:
    return max(0, b[2] - b[0]) * max(0, b[3] - b[1])


def _inside(inner: Box, outer: Box, slack: int = 0) -> bool:
    return (
        inner[0] >= outer[0] - slack
        and inner[1] >= outer[1] - slack
        and inner[2] <= outer[2] + slack
        and inner[3] <= outer[3] + slack
    )


def page_layout(norm: np.ndarray, circles: Sequence[omr.Circle], cfg: LocateCfg, omr_cfg) -> Layout:
    """Lines, boxes, underlines and text lines of a flat page. `norm` is `enhance.for_omr` output."""
    h, w = norm.shape
    page = (norm * 255).astype(np.uint8)
    bubble_areas = []
    for block in omr.blocks(circles, omr_cfg):
        if len(block) < cfg.bubble_block_min:
            continue  # a lone round letter such as O or D is not a bubble
        r = max(c.r for c in block)
        pad = cfg.mask_pad * w
        for c in block:
            cv2.circle(page, (int(c.x), int(c.y)), int(c.r * cfg.mask_scale + pad), 255, cv2.FILLED)
        xs, ys = [c.x for c in block], [c.y for c in block]
        m, left = cfg.bubble_area_margin * r, cfg.bubble_area_left * r
        bubble_areas.append((int(min(xs) - left), int(min(ys) - m), int(max(xs) + m), int(max(ys) + m)))

    ink = (page < cfg.ink_level * 255).astype(np.uint8) * 255
    horiz = cv2.morphologyEx(
        ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (int(cfg.h_line_min * w), 1))
    )
    vert = cv2.morphologyEx(
        ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, int(cfg.v_line_min * h)))
    )
    rules = cv2.dilate(horiz | vert, np.ones((3, 3), np.uint8))

    # Closed boxes: white regions fully surrounded by rules
    n, _, stats, _ = cv2.connectedComponentsWithStats(cv2.bitwise_not(rules), connectivity=4)
    boxes = []
    for x, y, bw, bh, area in stats[1:]:
        if x <= 0 or y <= 0 or x + bw >= w or y + bh >= h:
            continue
        if bw < cfg.box_min_w * w or bh < cfg.box_min_h * h or bh > cfg.box_max_h * h:
            continue
        if area < cfg.box_fill_min * bw * bh:
            continue
        boxes.append((int(x), int(y), int(x + bw), int(y + bh)))

    # Underlines: horizontal rules that are not the top or bottom edge of a box
    contours, _ = cv2.findContours(horiz, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    underlines = []
    edge = max(3, int(cfg.edge_slack * h))
    for contour in contours:
        x, y, bw, bh = cv2.boundingRect(contour)
        seg = (x, y, x + bw, y + bh)
        cy = y + bh / 2
        on_box = any(
            (abs(cy - b[1]) <= edge or abs(cy - b[3]) <= edge) and x < b[2] and x + bw > b[0] for b in boxes
        )
        if not on_box and bw < cfg.underline_max_w * w:
            underlines.append(seg)

    # Text lines: remaining ink joined sideways, outside bubble blocks
    text = cv2.subtract(ink, rules)
    joined = cv2.dilate(text, cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, int(cfg.word_join * w)), 3)))
    n, _, stats, _ = cv2.connectedComponentsWithStats(joined)
    text_lines = []
    for x, y, bw, bh, _ in stats[1:]:
        if not cfg.text_min_h * h <= bh <= cfg.text_max_h * h or bw < cfg.text_min_h * h:
            continue
        line = (int(x), int(y), int(x + bw), int(y + bh))
        if any(_inside(line, area) for area in bubble_areas):
            continue
        text_lines.append(line)
    page[rules > 0] = 255
    return Layout(page, boxes, underlines, text_lines, bubble_areas)


# ---------- 2. reading the text lines ----------


def read_lines(layout: Layout, read_sheet: Callable[[np.ndarray], list[Word]], cfg: LocateCfg) -> list[Word]:
    """OCR every text line in one call, with words mapped back to flat-page boxes."""
    if not layout.text_lines:
        return []
    scale, pad, gap = cfg.line_scale, cfg.line_pad, cfg.line_gap
    h, w = layout.page.shape
    placed = []  # (sheet y0, sheet y1, crop x0, crop y0)
    crops = []
    y = gap
    for x0, y0, x1, y1 in sorted(layout.text_lines, key=lambda b: (b[1], b[0])):
        cx0, cy0, cx1, cy1 = max(0, x0 - pad), max(0, y0 - pad), min(w, x1 + pad), min(h, y1 + pad)
        crop = cv2.resize(
            layout.page[cy0:cy1, cx0:cx1], None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC
        )
        crops.append((y, crop))
        placed.append((y, y + crop.shape[0], cx0, cy0))
        y += crop.shape[0] + gap
    width = max(c.shape[1] for _, c in crops) + 2 * gap
    sheet = np.full((y, width), 255, np.uint8)
    for top, crop in crops:
        sheet[top : top + crop.shape[0], gap : gap + crop.shape[1]] = crop

    words = []
    for word in read_sheet(sheet):
        cy = (word.box[1] + word.box[3]) / 2
        for top, bottom, cx0, cy0 in placed:
            if top <= cy < bottom:
                bx0, by0, bx1, by1 = word.box
                words.append(
                    Word(
                        word.text,
                        word.confidence,
                        (
                            int(cx0 + (bx0 - gap) / scale),
                            int(cy0 + (by0 - top) / scale),
                            int(cx0 + (bx1 - gap) / scale),
                            int(cy0 + (by1 - top) / scale),
                        ),
                    )
                )
                break
    return words


# ---------- 3. label matching ----------


def _same_line(a: Word, b: Word, share: float) -> bool:
    ah, bh = a.box[3] - a.box[1], b.box[3] - b.box[1]
    overlap = min(a.box[3], b.box[3]) - max(a.box[1], b.box[1])
    return overlap >= share * min(ah, bh)


def text_rows(words: Sequence[Word], max_gap: float, share: float) -> list[list[Word]]:
    """Words grouped into rows, left to right. Words on one line (by vertical overlap) are gathered
    first, whatever order they come in; a line is then split where the gap between neighbours is more
    than `max_gap` line heights, so labels in separate cells stay apart."""
    lines: list[list[Word]] = []
    for word in sorted(words, key=lambda wd: (wd.box[1] + wd.box[3]) / 2):
        for line in lines:
            if any(_same_line(other, word, share) for other in line):
                line.append(word)
                break
        else:
            lines.append([word])
    rows: list[list[Word]] = []
    for line in lines:
        line.sort(key=lambda wd: wd.box[0])
        row = [line[0]]
        for word in line[1:]:
            last = row[-1]
            if word.box[0] - last.box[2] > max_gap * (last.box[3] - last.box[1]):
                rows.append(row)
                row = []
            row.append(word)
        rows.append(row)
    return rows


def _synonyms(fields: FieldsCfg) -> list[tuple[str, str, str]]:
    """(field, synonym as printed, normalised) for every label, plus labels to ignore."""
    out = [(name, label, normalise(label)) for name, spec in fields.fields.items() for label in spec.labels]
    out += [(IGNORE, label, normalise(label)) for label in fields.ignore_labels]
    return [s for s in out if s[2]]


def split_label_value(words: Sequence[Word]) -> list[Word]:
    """An OCR word such as `Class:11th` holds a label and its value: split it at the colon, sharing
    the box in proportion to the characters."""
    out = []
    for word in words:
        head, sep, tail = word.text.partition(":")
        if not sep or not head.strip() or not tail.strip():
            out.append(word)
            continue
        x0, y0, x1, y1 = word.box
        cut = x0 + int((x1 - x0) * (len(head) + 1) / len(word.text))
        out.append(Word(head + ":", word.confidence, (x0, y0, cut, y1)))
        out.append(Word(tail, word.confidence, (cut, y0, x1, y1)))
    return out


def match_labels(
    words: Sequence[Word], fields: FieldsCfg, cfg: LocateCfg
) -> tuple[list[LabelHit], list[LabelHit]]:
    """Label hits (strong) and near misses (weak) among the OCR words."""
    words = split_label_value(words)
    synonyms = _synonyms(fields)
    longest = max(len(s[2].split()) for s in synonyms)
    candidates = []
    for row in text_rows(words, cfg.row_gap, cfg.same_line_overlap):
        tokens = [normalise(wd.text) for wd in row]
        for i in range(len(row)):
            for j in range(i + 1, min(len(row), i + longest + 1) + 1):
                phrase = " ".join(t for t in tokens[i:j] if t)
                if not phrase:
                    continue
                for name, label, norm in synonyms:
                    score = fuzz.ratio(phrase, norm)
                    if score >= cfg.weak_similarity:
                        box = (
                            min(wd.box[0] for wd in row[i:j]),
                            min(wd.box[1] for wd in row[i:j]),
                            max(wd.box[2] for wd in row[i:j]),
                            max(wd.box[3] for wd in row[i:j]),
                        )
                        text = " ".join(wd.text for wd in row[i:j])
                        candidates.append(
                            (LabelHit(name, label, text, box, score, len(norm.split())), id(row), i, j)
                        )
    # Specific first: more words, longer synonym, then better score. Overlapping words are taken once.
    candidates.sort(
        key=lambda c: (c[0].score >= cfg.label_similarity, c[0].words, len(c[0].synonym), c[0].score),
        reverse=True,
    )
    taken: dict[int, set[int]] = {}
    strong, weak = [], []
    for hit, row_id, i, j in candidates:
        used = taken.setdefault(row_id, set())
        if used & set(range(i, j)):
            continue
        used.update(range(i, j))
        (strong if hit.score >= cfg.label_similarity else weak).append(hit)
    return strong, weak


# ---------- 4 and 5. value regions and assignment ----------


def _v_overlap(a: Box, b: Box) -> float:
    return max(0, min(a[3], b[3]) - max(a[1], b[1])) / max(1, a[3] - a[1])


def candidate_regions(
    hit: LabelHit, layout: Layout, page_w: int, page_h: int, cfg: LocateCfg
) -> list[tuple[str, Box, float]]:
    """Possible value regions for one label, best first, as (kind, box, distance)."""
    lx0, ly0, lx1, ly1 = hit.box
    lh = ly1 - ly0
    inset = max(1, int(cfg.inset * page_w))
    out = []
    cx, cy = (lx0 + lx1) / 2, (ly0 + ly1) / 2
    for b in layout.boxes:  # the cell holding the label: the value sits below it
        if b[0] <= cx <= b[2] and b[1] <= cy <= b[3] and cy < b[1] + cfg.cell_label_share * (b[3] - b[1]):
            out.append(("cell", (b[0] + inset, ly1 + inset, b[2] - inset, b[3] - inset), 0.0))
    reach = cfg.right_reach * page_w
    right_boxes = [
        b
        for b in layout.boxes
        if b[0] >= lx1 - inset and b[0] - lx1 <= reach and _v_overlap(hit.box, b) >= cfg.region_overlap
    ]
    for b in sorted(right_boxes, key=lambda b: b[0]):
        out.append(("box", b, float(b[0] - lx1)))
    below = cfg.underline_below * lh
    lines = [
        u
        for u in layout.underlines
        if u[0] >= lx1 - inset and u[0] - lx1 <= reach and cy <= u[1] <= ly1 + below
    ]
    vh = int(cfg.underline_value_h * page_h)
    for u in sorted(lines, key=lambda u: u[0]):
        out.append(("underline", (u[0], u[3] - vh, u[2], u[3] + inset), float(u[0] - lx1)))
    if not out:
        x1 = min(
            [b[0] for b in layout.boxes if b[0] > lx1 and _v_overlap(hit.box, b) > 0]
            + [int(page_w * (1 - cfg.margin))]
        )
        half = int(cfg.underline_value_h * page_h / 2)
        out.append(("right", (lx1 + inset, int(cy) - half, x1, int(cy) + half), reach))
    return out


STRUCTURAL = ("cell", "box", "underline")


def find_fields(
    hits: Sequence[LabelHit], layout: Layout, fields: FieldsCfg, cfg: LocateCfg
) -> dict[str, FieldLocation]:
    """Best one-to-one assignment of labels to value regions over the whole page."""
    h, w = layout.page.shape
    used: list[Box] = []
    for hit in hits:  # labels to ignore (the signature) keep their own cell or box out of reach
        if hit.field == IGNORE:
            used += [box for kind, box, _ in candidate_regions(hit, layout, w, h, cfg) if kind in STRUCTURAL]

    options = []
    structural: dict[str, list[tuple[LabelHit, Box]]] = {}
    for hit in hits:
        if hit.field == IGNORE or fields.fields[hit.field].source == "omr":
            continue
        for kind, box, dist in candidate_regions(hit, layout, w, h, cfg):
            if kind in STRUCTURAL and not any(_iou(box, u) > cfg.region_iou_max for u in used):
                structural.setdefault(hit.field, []).append((hit, box))
            # free space last; then the more specific synonym; then the score; then nearer regions
            options.append(
                (
                    (kind == "right", -hit.words, -hit.score, kind != "cell" and kind != "box", dist),
                    hit,
                    kind,
                    box,
                )
            )
    options.sort(key=lambda o: o[0])

    chosen: dict[str, FieldLocation] = {}
    for _, hit, kind, box in options:
        if hit.field in chosen or any(_iou(box, u) > cfg.region_iou_max for u in used):
            continue
        if kind == "right" and structural.get(hit.field):
            continue  # free space never wins while a box, cell or underline was found for this field
        rivals = [
            b
            for other, b in structural.get(hit.field, [])
            if other is not hit and _iou(b, box) <= cfg.region_iou_max
        ]
        chosen[hit.field] = FieldLocation(hit, box, kind, hit.score, doubtful=kind == "right" or bool(rivals))
        used.append(box)
    return chosen


def _iou(a: Box, b: Box) -> float:
    inter = _rect_area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))
    union = _rect_area(a) + _rect_area(b) - inter
    return inter / union if union else 0.0


def locate(
    norm: np.ndarray,
    circles: Sequence[omr.Circle],
    read_sheet: Callable[[np.ndarray], list[Word]],
    fields: FieldsCfg,
    cfg: LocateCfg,
    omr_cfg,
) -> tuple[Located, Layout]:
    layout = page_layout(norm, circles, cfg, omr_cfg)
    words = read_lines(layout, read_sheet, cfg)
    strong, weak = match_labels(words, fields, cfg)
    located = Located(find_fields(strong, layout, fields, cfg), hits=strong, words=words)
    for hit in weak:
        if hit.field != IGNORE and hit.field not in located.fields:
            located.weak.setdefault(hit.field, hit)
    return located, layout
