"""Small synthetic sheets drawn in code, for fast tests. No real or dataset images."""

from __future__ import annotations

import cv2
import numpy as np

from bubblesheet.config import PageCfg


def blank_form(page: PageCfg, markers: bool = True) -> np.ndarray:
    """A white flat page with the four corner squares, a few printed lines and some filled circles."""
    img = np.full((page.height, page.width, 3), 255, np.uint8)
    m, s = page.marker.margin, page.marker.size
    if markers:
        for x, y in [
            (m, m),
            (page.width - m - s, m),
            (m, page.height - m - s),
            (page.width - m - s, page.height - m - s),
        ]:
            cv2.rectangle(img, (x, y), (x + s - 1, y + s - 1), (0, 0, 0), thickness=cv2.FILLED)
    cv2.putText(img, "Test College", (150, 160), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (0, 0, 0), 3)
    for i in range(8):
        y = 260 + 70 * i
        cv2.putText(img, "Label", (150, y), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 2)
        cv2.rectangle(img, (420, y - 35), (1000, y + 15), (0, 0, 0), 2)
    for row in range(12):  # filled bubbles: solid and dark, but round and smaller than a marker
        for col in range(4):
            centre = (200 + 60 * col, 900 + 45 * row)
            cv2.circle(img, centre, 14, (0, 0, 0), thickness=cv2.FILLED if (row + col) % 3 == 0 else 2)
    return img


def place(flat: np.ndarray, matrix: np.ndarray, size: tuple[int, int], background: int = 120) -> np.ndarray:
    """Warp a flat page into a larger "photo" of `size` (width, height) on a grey table."""
    return cv2.warpPerspective(
        flat,
        matrix,
        size,
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(background, background, background),
    )


def photo_matrix(
    page: PageCfg, angle_deg: float, scale: float, centre: tuple[float, float], tilt: float = 0.0
):
    """A matrix that shrinks, rotates and moves the page, with a little perspective."""
    a = np.radians(angle_deg)
    to_origin = np.array([[1, 0, -page.width / 2], [0, 1, -page.height / 2], [0, 0, 1]], float)
    rotate = np.array(
        [[np.cos(a) * scale, -np.sin(a) * scale, 0], [np.sin(a) * scale, np.cos(a) * scale, 0], [0, 0, 1]]
    )
    perspective = np.array([[1, 0, 0], [0, 1, 0], [tilt, 0, 1]], float)
    to_centre = np.array([[1, 0, centre[0]], [0, 1, centre[1]], [0, 0, 1]], float)
    return to_centre @ perspective @ rotate @ to_origin
