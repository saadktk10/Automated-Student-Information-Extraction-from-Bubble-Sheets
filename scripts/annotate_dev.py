"""Phase 4 check: an annotated flat page for every dev sheet, showing each found label and value box.

Writes outputs/phase4/annotated/<sheet>.png and outputs/phase4/annotated/three_layouts.png
(the top half of one sheet per layout, side by side).

Run: uv run python scripts/annotate_dev.py
"""

from __future__ import annotations

import json

import cv2
import numpy as np

from bubblesheet.config import REPO_ROOT, load_config
from bubblesheet.pipeline.run import Engines, run

DEV = REPO_ROOT / "data" / "dev"
OUT = REPO_ROOT / "outputs" / "phase4" / "annotated"
PREVIEW = ["sheet_A_03", "sheet_B_04", "sheet_C_07"]


def main() -> None:
    cfg = load_config()
    engines = Engines(cfg)
    OUT.mkdir(parents=True, exist_ok=True)
    tops = []
    for label_path in sorted((DEV / "labels").glob("*.json")):
        label = json.loads(label_path.read_text(encoding="utf-8"))
        name = label["sheet_id"]
        output = run(DEV / label["file"], cfg, engines)[0]
        image = output.images.get("annotated")
        if image is None:
            print(f"{name}: failed, no annotated image")
            continue
        cv2.imwrite(str(OUT / f"{name}.png"), image)
        found = sum(1 for r in output.record.fields.values() if r.box is not None)
        print(f"{name}: {found} fields with a box")
        if name in PREVIEW:
            top = image[: image.shape[0] // 2]
            tops.append(cv2.resize(top, None, fx=0.6, fy=0.6, interpolation=cv2.INTER_AREA))
    if tops:
        gap = np.full((tops[0].shape[0], 12, 3), 255, np.uint8)
        row = tops[0]
        for top in tops[1:]:
            row = np.hstack([row, gap, top])
        cv2.imwrite(str(OUT / "three_layouts.png"), row)
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
