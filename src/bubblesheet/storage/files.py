"""Files kept per sheet under `<storage root>/sheets/<sheet_id>/`: a copy of the original, the
annotated flat page and one crop per field for the reviewer. Originals are copied, never changed
(rule 4). Deleting a sheet removes its folder.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import cv2
import numpy as np

from bubblesheet.models import SheetRecord


class FileStore:
    def __init__(self, root: str | Path, crop_margin: float = 0.15) -> None:
        self.root = Path(root)
        self.crop_margin = crop_margin  # share of the box height shown around a field crop

    def folder(self, sheet_id: str) -> Path:
        """The folder of one sheet. Only a real sheet id (12 lowercase hex characters) is accepted,
        and the folder must sit directly inside `sheets/`: a typed id like `../..` or a full path can
        never point at another folder (found in the Phase 8 review)."""
        if not isinstance(sheet_id, str) or not re.fullmatch(r"[0-9a-f]{12}", sheet_id):
            raise ValueError("Not a sheet id: expected 12 lowercase hexadecimal characters.")
        base = (self.root / "sheets").resolve()
        folder = (base / sheet_id).resolve()
        if folder.parent != base:
            raise ValueError("A sheet folder must be inside the storage folder.")
        return folder

    def relative(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def save(self, record: SheetRecord, original: Path, images: dict[str, np.ndarray]) -> SheetRecord:
        """Store the files and return the record with each field's `crop_path` filled in."""
        folder = self.folder(record.sheet_id)
        (folder / "crops").mkdir(parents=True, exist_ok=True)
        if original.is_file():
            target = folder / f"original{original.suffix.lower()}"
            if not target.exists():
                shutil.copyfile(original, target)
        if "annotated" in images:
            cv2.imwrite(str(folder / "annotated.png"), images["annotated"])
        flat = images.get("flat")
        fields = {}
        for name, result in record.fields.items():
            if flat is None or result.box is None:
                fields[name] = result
                continue
            x0, y0, x1, y1 = result.box
            pad = int(self.crop_margin * (y1 - y0))
            h, w = flat.shape[:2]
            crop = flat[max(0, y0 - pad) : min(h, y1 + pad), max(0, x0 - pad) : min(w, x1 + pad)]
            path = folder / "crops" / f"{name}.png"
            cv2.imwrite(str(path), crop)
            fields[name] = result.model_copy(update={"crop_path": self.relative(path)})
        return record.model_copy(update={"fields": fields})

    def path(self, relative: str | None) -> Path | None:
        if not relative:
            return None
        full = (self.root / relative).resolve()
        if self.root.resolve() not in full.parents:
            return None  # never follow a stored path outside the storage folder
        return full if full.is_file() else None

    def original(self, sheet_id: str) -> Path | None:
        return next(iter(sorted(self.folder(sheet_id).glob("original.*"))), None)

    def annotated(self, sheet_id: str) -> Path | None:
        path = self.folder(sheet_id) / "annotated.png"
        return path if path.is_file() else None

    def delete(self, sheet_id: str) -> None:
        shutil.rmtree(self.folder(sheet_id), ignore_errors=True)
