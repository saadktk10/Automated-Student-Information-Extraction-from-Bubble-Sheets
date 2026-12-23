"""Pictures for people: the flat page with what the system read drawn on it.

Colours always come with words (docs/UI.md): green for read, amber for "needs review".
`draw_roll` draws the ID grid (Phase 3); `draw_fields` the label and value box of every field (Phase 4).
"""

from __future__ import annotations

import cv2
import numpy as np

from bubblesheet.models import FieldResult, FieldStatus
from bubblesheet.pipeline.locate import Located
from bubblesheet.pipeline.omr import Grid, OmrResult

GREEN = (40, 150, 40)
AMBER = (0, 150, 230)
GREY = (150, 150, 150)


def _text(img: np.ndarray, text: str, origin: tuple[int, int], colour: tuple[int, int, int]) -> None:
    x, y = origin
    (w, h), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
    cv2.rectangle(img, (x - 3, y - h - 5), (x + w + 3, y + base + 2), (255, 255, 255), cv2.FILLED)
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, colour, 2, cv2.LINE_AA)


def draw_roll(flat: np.ndarray, grid: Grid | None, result: OmrResult | None, cfg_filled: float) -> np.ndarray:
    """The flat page with the ID grid: each bubble's outline, marks counted as filled circled, and
    any column that needs review boxed in amber, with a sentence at the top of the grid."""
    img = flat.copy()
    if grid is None or result is None:
        _text(img, "Roll number: bubbles not found - needs review", (20, 30), AMBER)
        return img
    r = int(round(grid.radius))
    for c, x in enumerate(grid.xs):
        bad = result.raw[c] == "?"
        for row, y in enumerate(grid.ys):
            centre = (int(round(x)), int(round(y)))
            if result.scores[row, c] >= cfg_filled:
                cv2.circle(img, centre, r + 3, AMBER if bad else GREEN, 3)
            else:
                cv2.circle(img, centre, r, GREY, 1)
        if bad:
            top_left = (int(x - 1.4 * r), int(grid.ys[0] - 1.4 * r))
            bottom_right = (int(x + 1.4 * r), int(grid.ys[-1] + 1.4 * r))
            cv2.rectangle(img, top_left, bottom_right, AMBER, 2)
    x0, y0, x1, _ = grid.box
    cv2.rectangle(img, (x0, y0), (x1, grid.box[3]), AMBER if not result.complete else GREEN, 2)
    if result.complete:
        _text(img, f"Roll number: {result.raw}", (x0, max(20, y0 - 10)), GREEN)
    else:
        _text(img, f"Roll number: needs review ({result.raw})", (x0, max(20, y0 - 10)), AMBER)
    return img


def draw_fields(flat: np.ndarray, fields: dict[str, FieldResult], located: Located) -> np.ndarray:
    """Each found field: its label underlined in grey, its value box in the status colour, and the
    field name with the status in words."""
    img = flat.copy()
    for name, result in fields.items():
        where = located.fields.get(name)
        if where is None or result.box is None:
            continue
        lx0, _, lx1, ly1 = where.label.box
        cv2.line(img, (lx0, ly1 + 2), (lx1, ly1 + 2), GREY, 2)
        colour = GREEN if result.status is FieldStatus.OK else AMBER
        x0, y0, x1, y1 = result.box
        cv2.rectangle(img, (x0, y0), (x1, y1), colour, 2)
        status = "read" if result.status is FieldStatus.OK else "not read yet"
        if where.doubtful:
            status += ", check placement"
        label = f"{name.replace('_', ' ')}: {status}"
        # Above the box's right end, so it never covers the writing
        (tw, _), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.4, 1)
        cv2.putText(
            img, label, (max(x0, x1 - tw - 2), y0 - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.4, colour, 1, cv2.LINE_AA
        )
    return img
