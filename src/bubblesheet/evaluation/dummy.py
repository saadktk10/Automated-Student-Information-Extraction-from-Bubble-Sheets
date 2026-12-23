"""Stand-in pipelines that check the evaluator itself, before any real stage exists.

- `nothing`: reads nothing and marks every sheet as failed. Every score should be at its worst.
- `oracle`: copies the dev labels and behaves the way a perfect system should (null plus review on a
  blank or double-marked roll column). Every score should be at its best.

The oracle only reads dev labels. It is a test tool for the evaluator, never part of the product.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from PIL import Image

from bubblesheet import __version__
from bubblesheet.config import AppConfig
from bubblesheet.evaluation import metrics as m
from bubblesheet.evaluation.evaluate import DATA_ROOT, truths_from_label
from bubblesheet.models import FieldResult, FieldStatus, RecordStatus, Rectification, SheetRecord, Source


def _source(path: Path) -> tuple[str, Source]:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    with Image.open(path) as img:
        width, height = img.size
    return digest[:12], Source(filename=path.name, sha256=digest, width=width, height=height)


def nothing(path: Path) -> SheetRecord:
    sheet_id, source = _source(path)
    return SheetRecord(
        sheet_id=sheet_id,
        source=source,
        pipeline_version=f"{__version__}+nothing",
        status=RecordStatus.FAILED,
        review_reasons=["The dummy pipeline reads nothing: no stages are built yet."],
    )


def make_oracle(cfg: AppConfig, labels_dir: Path = DATA_ROOT / "dev" / "labels"):
    """A pipeline that answers from the dev labels."""
    labels = {}
    for label_path in labels_dir.glob("*.json"):
        label = json.loads(label_path.read_text(encoding="utf-8"))
        labels[Path(label["file"]).name] = label

    def oracle(path: Path) -> SheetRecord:
        label = labels[path.name]
        sheet_id, source = _source(path)
        boxes = label.get("field_boxes_clean", {})
        fields: dict[str, FieldResult] = {}
        reasons: list[str] = []
        for name, truth in truths_from_label(label, cfg.fields).items():
            box = tuple(boxes[name]["box"]) if name in boxes else None
            spec = cfg.fields.fields[name]
            if truth.kind is m.TruthKind.VALUE:
                value = truth.value
                if spec.date_format:
                    value = m.to_iso_date(truth.value, spec.date_format)
                fields[name] = FieldResult(
                    value=value,
                    raw=truth.value,
                    status=FieldStatus.OK,
                    confidence=1.0,
                    method="oracle",
                    box=box,
                )
            elif truth.kind is m.TruthKind.REFUSE:
                fields[name] = FieldResult(
                    raw=label["omr"]["decoded"], status=FieldStatus.AMBIGUOUS, method="oracle", box=box
                )
                reasons.append("A roll number column is blank or has two marks.")
            elif truth.kind is m.TruthKind.EMPTY:
                fields[name] = FieldResult(status=FieldStatus.EMPTY, method="oracle", box=box)
                reasons.append(f"The {name.replace('_', ' ')} box is empty.")
            else:
                fields[name] = FieldResult(status=FieldStatus.ABSENT, method="oracle")
        return SheetRecord(
            sheet_id=sheet_id,
            source=source,
            pipeline_version=f"{__version__}+oracle",
            status=RecordStatus.REVIEW_REQUIRED if reasons else RecordStatus.REVIEW_NOT_REQUIRED,
            review_reasons=reasons,
            # The labelled boxes are on the clean page, which is the flat page, so the label's
            # homography is exactly the flat-to-image matrix.
            rectification=Rectification(
                method="oracle", confidence=1.0, flat_to_image=label["clean_to_image_homography"]
            ),
            fields=fields,
        )

    return oracle
