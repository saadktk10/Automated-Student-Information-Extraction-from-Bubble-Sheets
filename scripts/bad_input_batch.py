"""Phase 8 done-when: a batch of all dev sheets plus a corrupt file, a non-sheet photo, a duplicate
and a blank page finishes, and each bad input gets a clear result.

Builds outputs/phase8/bad_inputs/, processes it through the real batch path (worker process with the
per-sheet time limit) into a separate store, outputs/phase8/store/, and writes
outputs/phase8/bad_input_batch.md.

Run: uv run python scripts/bad_input_batch.py
"""

from __future__ import annotations

import shutil
import time

import cv2
import numpy as np

from bubblesheet.config import REPO_ROOT, load_config
from bubblesheet.service import ExtractionService

OUT = REPO_ROOT / "outputs" / "phase8"
DEV = REPO_ROOT / "data" / "dev" / "images"
BAD = {
    "corrupt_file.jpg": "corrupt file",
    "holiday_photo.jpg": "photo that is not a sheet",
    "sheet_A_01_copy.jpg": "duplicate of sheet_A_01.jpg",
    "blank_page.png": "blank page",
}


def build_inputs() -> None:
    folder = OUT / "bad_inputs"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    for image in sorted(DEV.glob("*.jpg")):
        shutil.copyfile(image, folder / image.name)
    (folder / "corrupt_file.jpg").write_bytes(b"\xff\xd8\xff\xe0" + bytes(range(256)) * 20)
    rng = np.random.default_rng(7)
    photo = np.zeros((1500, 2000, 3), np.uint8)
    photo[:] = np.linspace(40, 200, 2000, dtype=np.uint8)[None, :, None]
    for _ in range(25):
        centre = (int(rng.integers(0, 2000)), int(rng.integers(0, 1500)))
        colour = tuple(int(c) for c in rng.integers(0, 255, 3))
        cv2.circle(photo, centre, int(rng.integers(30, 250)), colour, -1)
    cv2.imwrite(str(folder / "holiday_photo.jpg"), cv2.GaussianBlur(photo, (9, 9), 0))
    shutil.copyfile(DEV / "sheet_A_01.jpg", folder / "sheet_A_01_copy.jpg")
    cv2.imwrite(str(folder / "blank_page.png"), np.full((1754, 1240, 3), 255, np.uint8))


def main() -> None:
    build_inputs()
    store = OUT / "store"
    shutil.rmtree(store, ignore_errors=True)
    service = ExtractionService(load_config(), root=store)
    start = time.perf_counter()
    result = service.process_batch(
        OUT / "bad_inputs", on_progress=lambda d, t, n: print(f"  {d}/{t}", flush=True)
    )
    minutes = (time.perf_counter() - start) / 60
    records = {r["filename"]: r for r in service.list_records()}
    lines = [
        "# Phase 8: bad-input batch",
        "",
        f"Inputs: the 24 dev sheets plus {len(BAD)} bad inputs. Batch {result.run_id}, "
        f"{minutes:.1f} minutes, per-sheet time limit {service.sheet_timeout} s.",
        f"Counts: {result.counts}. Duplicates: {result.duplicates}. Timed out: {result.timed_out}.",
        "",
        "| Input | What it is | Result | Reason given |",
        "|---|---|---|---|",
    ]
    for name, what in BAD.items():
        duplicate = next((first for dup, first in result.duplicates if dup == name), None)
        if duplicate:
            note = f"The same file as {duplicate}; one record is kept."
            lines.append(f"| {name} | {what} | not processed again | {note} |")
            continue
        row = records.get(name)
        status = row["status"] if row else "missing"
        reasons = "; ".join(row["review_reasons"]) if row else ""
        lines.append(f"| {name} | {what} | {status} | {reasons} |")
    dev_rows = [r for n, r in records.items() if n.startswith("sheet_") and n.endswith(".jpg")]
    lines += [
        "",
        f"Dev sheets stored: {len(dev_rows)}/24; failed: {sum(r['status'] == 'failed' for r in dev_rows)}.",
        "",
    ]
    text = "\n".join(lines)
    (OUT / "bad_input_batch.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
