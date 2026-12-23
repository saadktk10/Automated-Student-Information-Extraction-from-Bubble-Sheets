"""Collect every mistake from an evaluation run into `failures/`, so each can be looked at.

`failures.csv` lists one row per wrong field. When the record has a crop for that field, the crop is
copied next to it. Annotated sheet images are added once the annotate stage exists (Phase 4).
"""

from __future__ import annotations

import csv
import shutil
from pathlib import Path
from typing import TYPE_CHECKING

from bubblesheet.config import REPO_ROOT
from bubblesheet.evaluation import metrics as m

if TYPE_CHECKING:
    from bubblesheet.evaluation.evaluate import SheetEval


def is_failure(truth: m.FieldTruth, outcome: m.Outcome) -> bool:
    """Everything except a correct reading, and except refusing where refusing is the right answer."""
    if outcome is m.Outcome.CORRECT:
        return False
    return not (truth.kind is m.TruthKind.REFUSE and outcome is m.Outcome.REFUSED)


def write_failures(evals: list[SheetEval], folder: Path, crops_root: Path = REPO_ROOT / "outputs") -> int:
    """Write `failures.csv` (and crops when present). Returns the number of failures."""
    folder.mkdir(parents=True, exist_ok=True)
    total = 0
    with (folder / "failures.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            ["sheet", "field", "outcome", "truth_kind", "truth", "status", "value", "raw", "crop"]
        )
        for ev in evals:
            for name, truth in ev.sheet.truths.items():
                outcome = ev.outcomes[name]
                if not is_failure(truth, outcome):
                    continue
                total += 1
                result = ev.record.fields.get(name)
                crop_copy = ""
                if result is not None and result.crop_path:
                    source = crops_root / result.crop_path
                    if source.is_file():
                        crop_copy = f"{ev.sheet.name}_{name}{source.suffix}"
                        shutil.copyfile(source, folder / crop_copy)
                writer.writerow(
                    [
                        ev.sheet.name,
                        name,
                        outcome.value,
                        truth.kind.value,
                        truth.value or "",
                        result.status.value if result else "",
                        (result.value if result else None) or "",
                        (result.raw if result else None) or "",
                        crop_copy,
                    ]
                )
    return total
