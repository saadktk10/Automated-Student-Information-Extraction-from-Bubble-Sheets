"""Stage 2, quality: measure blur, brightness and resolution, and warn in plain words.

Poor quality only adds a warning here. The sheet is rejected later only if the page cannot be found.
Images are resized to a fixed width first, so the numbers compare across scans and photos.
"""

from __future__ import annotations

import cv2
import numpy as np

from bubblesheet.config import QualityCfg
from bubblesheet.models import Quality


def assess(image: np.ndarray, cfg: QualityCfg) -> Quality:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    h, w = gray.shape
    scale = cfg.work_width / w
    shrink = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
    work = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=shrink)
    blur = float(cv2.Laplacian(work, cv2.CV_64F).var())
    # The paper is the brightest large area, so the 90th percentile tracks the light on the paper,
    # not the table around a photographed sheet.
    brightness = float(np.percentile(work, 90) / 255)
    mean = float(work.mean() / 255)

    warnings = []
    if cfg.blur_min is not None and blur < cfg.blur_min:
        warnings.append(
            "The image looks blurred. Hold the camera still, or rescan, if fields are hard to read."
        )
    if cfg.brightness_min is not None and brightness < cfg.brightness_min:
        warnings.append("The image is dark. Retake it in better light if fields are hard to read.")
    if mean > cfg.blank_mean_min:
        warnings.append("The image is almost white. Check that it is not blank or overexposed.")
    if min(h, w) < cfg.min_short_side:
        warnings.append(
            f"The image is small ({w} x {h} pixels). Scan at 150 DPI or more, or move the camera closer."
        )
    return Quality(blur=round(blur, 1), brightness=round(brightness, 3), warnings=warnings)
