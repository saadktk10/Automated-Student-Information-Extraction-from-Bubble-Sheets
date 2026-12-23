"""ExtractionService: the only entry point for the CLI and the app (rule 20).

Phase 3 has `process_image`. Storage, batches, review and export are added in Phase 6, behind the
same class, so the interfaces do not change.
"""

from __future__ import annotations

import csv
from pathlib import Path

import cv2
import numpy as np

from bubblesheet.config import AppConfig, load_config
from bubblesheet.pipeline.run import Engines, PipelineOutput, run


class ExtractionService:
    def __init__(self, cfg: AppConfig | None = None) -> None:
        self.cfg = cfg or load_config()
        self.engines = Engines(self.cfg)  # OCR models load once, on first use

    def process_image(self, path: str | Path, debug_dir: str | Path | None = None) -> list[PipelineOutput]:
        """Run the pipeline on one file (several pages for a PDF). With `debug_dir`, save the image
        from every stage and the ID bubble score table under `<debug_dir>/<sheet_id>/`."""
        outputs = run(path, self.cfg, self.engines)
        if debug_dir is not None:
            for output in outputs:
                save_debug(output, Path(debug_dir))
        return outputs


def save_debug(output: PipelineOutput, root: Path) -> Path:
    folder = root / output.record.sheet_id
    folder.mkdir(parents=True, exist_ok=True)
    for name, image in output.images.items():
        cv2.imwrite(str(folder / f"{name}.png"), image)
    scores = output.debug.get("omr_scores")
    if isinstance(scores, np.ndarray):
        with (folder / "omr_scores.csv").open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow([f"empty-bubble level subtracted: {output.debug.get('omr_baseline', 0):.3f}"])
            writer.writerow(["digit"] + [f"col{c + 1}" for c in range(scores.shape[1])])
            for digit, row in enumerate(scores):
                writer.writerow([digit] + [f"{v:.3f}" for v in row])
    (folder / "record.json").write_text(output.record.model_dump_json(indent=2), encoding="utf-8")
    return folder
