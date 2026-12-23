"""Phase 6: choose a confidence threshold per field from a dev evaluation (docs/EVALUATION.md).

Run the evaluation with no thresholds set, then this script. For each field and each candidate
threshold it counts, among readings that passed their format check (`ok`):
- wrong readings that would stay `ok` (silent if nothing else flags the sheet), and
- right readings that would be sent to review.
It picks the lowest round threshold with the fewest wrong readings left, and writes a table.

Run: uv run python scripts/choose_thresholds.py outputs/eval/<run>/per_sheet.csv
"""

from __future__ import annotations

import csv
import sys
from collections import defaultdict
from pathlib import Path

from bubblesheet.config import REPO_ROOT

CANDIDATES = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]


def main(path: str) -> None:
    rows = [r for r in csv.DictReader(Path(path).open(encoding="utf-8")) if r["status"] == "ok"]
    by_field = defaultdict(list)
    for r in rows:
        if r["field"] != "roll_number":
            by_field[r["field"]].append((float(r["confidence"] or 0), r["outcome"] == "correct"))
    lines = [
        "# Confidence thresholds chosen on dev",
        "",
        f"From `{path}`.",
        "Readings that passed their format check: right ones sent to review / wrong ones left.",
        "",
        "| Field | " + " | ".join(f"{t:.1f}" for t in CANDIDATES) + " | Chosen |",
        "|---|" + "---|" * (len(CANDIDATES) + 1),
    ]
    chosen = {}
    for field, items in sorted(by_field.items()):
        cells, best = [], None
        for t in CANDIDATES:
            sent = sum(1 for c, ok in items if ok and c < t)
            left = sum(1 for c, ok in items if not ok and c >= t)
            cells.append(f"{sent}/{left}")
            if best is None or left < best[1]:
                best = (t, left)
        chosen[field] = best[0]
        lines.append(f"| {field} | " + " | ".join(cells) + f" | {best[0]:.1f} |")
    text = "\n".join(lines) + "\n"
    out = REPO_ROOT / "outputs" / "phase6"
    out.mkdir(parents=True, exist_ok=True)
    (out / "thresholds.md").write_text(text, encoding="utf-8")
    print(text)
    print("min_confidence:", {f: t for f, t in chosen.items() if t > 0})


if __name__ == "__main__":
    main(sys.argv[1])
