"""Run the pipeline stages on one file: image in, record (and pictures for the reviewer) out.

Built so far (Phase 2): intake -> quality -> rectify -> upright. Field location and reading come in
Phases 3 to 5, so records carry no fields yet and always ask for review.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from bubblesheet import __version__
from bubblesheet.config import AppConfig
from bubblesheet.models import Quality, RecordStatus, Rectification, SheetRecord, Source
from bubblesheet.pipeline import intake, quality, rectify
from bubblesheet.pipeline.errors import EngineError, PipelineError

NOT_BUILT = "Fields are not read yet: this version stops after making the page flat and upright."


class Engines:
    """OCR engines, each loaded on first use and then kept for the whole process."""

    def __init__(self, cfg: AppConfig) -> None:
        self._cfg = cfg
        self._tesseract = None

    @property
    def tesseract(self):
        if self._tesseract is None:
            from bubblesheet.ocr.tesseract_engine import TesseractEngine

            self._tesseract = TesseractEngine(self._cfg.settings.ocr)
        return self._tesseract

    def page_words(self, image: np.ndarray) -> list[str]:
        try:
            return [w.text for w in self.tesseract.read_page(image)]
        except (RuntimeError, OSError) as exc:  # pytesseract.TesseractError is a RuntimeError
            raise EngineError(f"Tesseract failed: {type(exc).__name__}") from exc


@dataclass
class PipelineOutput:
    record: SheetRecord
    images: dict[str, np.ndarray] = field(default_factory=dict)  # "flat": the upright flat page


def _failed(source: Source, sheet_id: str, message: str, timings: dict[str, float]) -> SheetRecord:
    return SheetRecord(
        sheet_id=sheet_id,
        source=source,
        pipeline_version=__version__,
        status=RecordStatus.FAILED,
        review_reasons=[message],
        timings_ms=timings,
    )


def _process_page(page: intake.LoadedPage, cfg: AppConfig, engines: Engines) -> PipelineOutput:
    s = cfg.settings
    h, w = page.image.shape[:2]
    source = Source(
        filename=page.filename, sha256=page.sha256, width=w, height=h, page_number=page.page_number
    )
    timings: dict[str, float] = {}
    start = time.perf_counter()

    def lap(stage: str) -> None:
        nonlocal start
        now = time.perf_counter()
        timings[stage] = round((now - start) * 1000, 1)
        start = now

    qual: Quality = quality.assess(page.image, s.quality)
    lap("quality")
    try:
        rect = rectify.rectify(page.image, s.page, s.rectify)
        lap("rectify")
        rect, _ = rectify.make_upright(rect, engines.page_words, cfg.fields, s.page, s.orientation)
        lap("orientation")
    except PipelineError as exc:
        timings["total"] = round(sum(timings.values()), 1)
        record = _failed(source, page.sheet_id, str(exc), timings)
        return PipelineOutput(record.model_copy(update={"quality": qual}))

    timings["total"] = round(sum(timings.values()), 1)
    record = SheetRecord(
        sheet_id=page.sheet_id,
        source=source,
        pipeline_version=__version__,
        status=RecordStatus.REVIEW_REQUIRED,
        review_reasons=[*rect.issues, *qual.warnings, NOT_BUILT],
        quality=qual,
        rectification=Rectification(
            method=rect.method,
            rotation_deg=rect.rotation_deg,
            confidence=round(rect.confidence, 3),
            flat_to_image=rect.flat_to_image.tolist(),
        ),
        timings_ms=timings,
    )
    return PipelineOutput(record, {"flat": rect.flat})


def run(path: str | Path, cfg: AppConfig, engines: Engines) -> list[PipelineOutput]:
    """Process every page in a file. A file that cannot be read gives one failed record, traceable by
    the hash of its bytes (docs/DESIGN.md section 8)."""
    path = Path(path)
    try:
        pages = intake.load(path, cfg.settings.intake)
    except PipelineError as exc:
        if path.is_file():
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            sheet_id = digest[:12]
        else:  # nothing was read: no image hash to record
            digest = "0" * 64
            sheet_id = hashlib.sha256(str(path).encode()).hexdigest()[:12]
        source = Source(filename=path.name, sha256=digest, width=0, height=0)
        return [PipelineOutput(_failed(source, sheet_id, str(exc), {}))]
    return [_process_page(page, cfg, engines) for page in pages]
