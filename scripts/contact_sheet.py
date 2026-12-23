"""Phase 2 check: flatten every dev page and put them side by side in one image.

Each tile shows the flat, upright page with its name, method, rotation and corner error (the largest
distance, in original-image pixels, between where our matrix and the label's matrix put the page
corners). Writes `outputs/phase2/contact_sheet.png` and `outputs/phase2/corner_errors.md`.

Run: uv run python scripts/contact_sheet.py
"""

from __future__ import annotations

import json
import time

import cv2
import numpy as np

from bubblesheet.config import REPO_ROOT, load_config
from bubblesheet.evaluation.metrics import corner_error
from bubblesheet.pipeline.run import Engines, run

DEV = REPO_ROOT / "data" / "dev"
OUT = REPO_ROOT / "outputs" / "phase2"
TILE_W, TILE_H, CAPTION = 300, 424, 46
COLUMNS = 6


def tile(flat: np.ndarray | None, lines: list[str], ok: bool) -> np.ndarray:
    img = np.full((TILE_H + CAPTION, TILE_W, 3), 255, np.uint8)
    if flat is not None:
        img[:TILE_H] = cv2.resize(flat, (TILE_W, TILE_H), interpolation=cv2.INTER_AREA)
    colour = (40, 140, 40) if ok else (30, 30, 200)
    cv2.rectangle(img, (0, 0), (TILE_W - 1, TILE_H + CAPTION - 1), colour, 3)
    for i, text in enumerate(lines):
        cv2.putText(
            img, text, (8, TILE_H + 18 + 20 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA
        )
    return img


def main() -> None:
    cfg = load_config()
    page = cfg.settings.page
    limit = cfg.settings.evaluation.corner_error_max_px
    engines = Engines(cfg)
    OUT.mkdir(parents=True, exist_ok=True)
    meta = {}
    with (DEV / "splits.csv").open(encoding="utf-8") as fh:
        header = fh.readline().strip().split(",")
        for line in fh:
            row = dict(zip(header, line.strip().split(","), strict=True))
            meta[row["sheet_id"]] = row

    tiles, rows = [], []
    for label_path in sorted((DEV / "labels").glob("*.json")):
        label = json.loads(label_path.read_text(encoding="utf-8"))
        name = label["sheet_id"]
        start = time.perf_counter()
        output = run(DEV / label["file"], cfg, engines)[0]
        seconds = time.perf_counter() - start
        rect = output.record.rectification
        error = None
        if rect.flat_to_image is not None:
            error = corner_error(
                rect.flat_to_image, label["clean_to_image_homography"], page.width, page.height
            )
        ok = error is not None and error <= limit
        capture = meta[name]["capture"]
        caption = [
            f"{name}  {capture}",
            f"{rect.method or 'FAILED'}, rot {rect.rotation_deg}, err {error:.2f}px"
            if error is not None
            else "FAILED",
        ]
        tiles.append(tile(output.images.get("flat"), caption, ok))
        rows.append((name, capture, rect.method or "failed", rect.rotation_deg, error, ok, seconds))
        print(f"{name}: {caption[1]}")

    while len(tiles) % COLUMNS:
        tiles.append(np.full_like(tiles[0], 255))
    grid = np.vstack([np.hstack(tiles[i : i + COLUMNS]) for i in range(0, len(tiles), COLUMNS)])
    cv2.imwrite(str(OUT / "contact_sheet.png"), grid)

    passed = sum(r[5] for r in rows)
    errors = [r[4] for r in rows if r[4] is not None]
    lines = [
        "# Phase 2: corner error on dev",
        "",
        f"Pages flat and upright (every page corner within {limit:g} px of the label): {passed}/{len(rows)}.",
        f"Corner error: median {np.median(errors):.2f} px, max {max(errors):.2f} px.",
        "",
        "| Sheet | Capture | Method | Rotation | Corner error (px) | Within limit | Time (s) |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, capture, method, rot, error, ok, seconds in rows:
        err = "n/a" if error is None else f"{error:.2f}"
        lines.append(
            f"| {name} | {capture} | {method} | {rot} | {err} | {'yes' if ok else 'NO'} | {seconds:.1f} |"
        )
    (OUT / "corner_errors.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{passed}/{len(rows)} within {limit:g} px. Wrote {OUT / 'contact_sheet.png'}")


if __name__ == "__main__":
    main()
