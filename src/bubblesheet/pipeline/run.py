"""Run the pipeline stages on one file: image in, record (and pictures for the reviewer) out.

Built so far: intake -> quality -> rectify -> upright (Phase 2) -> ID bubbles (Phase 3) -> field
location (Phase 4). Text is read in Phase 5, so records always ask for review until then.
"""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from bubblesheet import __version__
from bubblesheet.config import AppConfig
from bubblesheet.models import (
    FieldResult,
    FieldStatus,
    Quality,
    RecordStatus,
    Rectification,
    SheetRecord,
    Source,
)
from bubblesheet.ocr.base import Word
from bubblesheet.pipeline import annotate, enhance, intake, locate, omr, quality, rectify
from bubblesheet.pipeline.errors import EngineError, PipelineError

NOT_BUILT = "Only the roll number is read so far; the other fields are found but not read yet."
NOT_READ = "Found on the page but not read yet: text reading is built in Phase 5."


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

    def page_words(self, image: np.ndarray) -> list[Word]:
        return self._read(image, 11)

    def block_words(self, image: np.ndarray) -> list[Word]:
        return self._read(image, 6)

    def _read(self, image: np.ndarray, psm: int) -> list[Word]:
        try:
            return self.tesseract.read_page(image, psm)
        except (RuntimeError, OSError) as exc:  # pytesseract.TesseractError is a RuntimeError
            raise EngineError(f"Tesseract failed: {type(exc).__name__}") from exc


@dataclass
class PipelineOutput:
    record: SheetRecord
    # "flat": upright flat page; "annotated": with what was read; "omr": darkness-normalised page
    images: dict[str, np.ndarray] = field(default_factory=dict)
    # extra tables for --debug, such as the ID bubble scores
    debug: dict[str, object] = field(default_factory=dict)


@dataclass
class RollReading:
    name: str
    field: FieldResult
    grid: omr.Grid | None
    result: omr.OmrResult | None
    reasons: list[str]


NO_LABEL = "No roll number label was found next to the bubbles, so they may not be the roll number."
SHADED = "Many roll number bubbles look shaded, so filled marks cannot be told apart. Check the sheet."


def _label_near(grid: omr.Grid, words: list[Word], flat, read_words, cfg: AppConfig) -> bool:
    """A roll label near the grid: first among the page words, else by reading the area around the
    grid again at full size (the quick page pass works on a shrunken page and can miss it)."""
    oc = cfg.settings.omr
    targets = omr._label_targets(cfg.fields, oc.label_word_min_len)
    reach = oc.label_max_distance * cfg.settings.page.height
    if omr.label_distance(grid, words, targets, oc.label_similarity) <= reach:
        return True
    if flat is None or read_words is None:
        return False
    x0, y0, x1, y1 = grid.box
    h, w = flat.shape[:2]
    cx0, cy0 = max(0, int(x0 - reach)), max(0, int(y0 - reach))
    cx1, cy1 = min(w, int(x1 + reach)), min(h, int(y1 + reach))
    try:
        found = read_words(flat[cy0:cy1, cx0:cx1])
    except EngineError:
        return False
    shifted = [
        Word(wd.text, wd.confidence, (wd.box[0] + cx0, wd.box[1] + cy0, wd.box[2] + cx0, wd.box[3] + cy0))
        for wd in found
    ]
    return omr.label_distance(grid, shifted, targets, oc.label_similarity) <= reach


def _text_field_names(cfg: AppConfig) -> list[str]:
    return [
        n for n, spec in cfg.fields.fields.items() if spec.source == "ocr" and spec.cross_check_of is None
    ]


def located_fields(located: locate.Located, cfg: AppConfig) -> tuple[dict[str, FieldResult], list[str]]:
    """Record entries (and review sentences) for the fields read by OCR, from where they were found.

    A field whose label is not found is `absent` only when the layout may lack it (`required: false`,
    or another field of its `exactly_one_of` group was found, which is checked before weak matches).
    Otherwise it is `unreadable`, so a missed label never hides as "this form has no such field".
    A doubtful placement gets a sentence for the reviewer. `confidence` stays 0 until text is read."""
    results: dict[str, FieldResult] = {}
    reasons: list[str] = []
    groups = cfg.fields.exactly_one_of
    for name in _text_field_names(cfg):
        spec = cfg.fields.fields[name]
        readable = name.replace("_", " ")
        if name in located.fields:
            where = located.fields[name]
            issues = [NOT_READ]
            if where.doubtful:
                doubt = (
                    f"Where the {readable} is written is unclear (its label matched in more than one "
                    "place, or no box or line was found); check it."
                )
                issues.append(doubt)
                reasons.append(doubt)
            results[name] = FieldResult(
                status=FieldStatus.UNREADABLE, method="locate", box=where.value_box, issues=issues
            )
            continue
        group = next((g for g in groups if name in g), None)
        partner_found = group is not None and any(other in located.fields for other in group if other != name)
        if partner_found or (group is None and not spec.required and name not in located.weak):
            results[name] = FieldResult(status=FieldStatus.ABSENT, method="locate")
            continue
        if name in located.weak:
            reason = f"The {readable} label was only partly recognised, so its value was not located."
        elif group:
            reason = f"None of the labels {', '.join(group).replace('_', ' ')} was found."
        else:
            reason = f"The {readable} label was not found on the page."
        results[name] = FieldResult(status=FieldStatus.UNREADABLE, method="locate", issues=[reason])
        if reason not in reasons:
            reasons.append(reason)
    return results, reasons


def read_roll(
    norm: np.ndarray,
    words: list[Word],
    cfg: AppConfig,
    flat: np.ndarray | None = None,
    read_words=None,
    circles: list[omr.Circle] | None = None,
) -> RollReading | None:
    """Decode the ID bubbles into the roll number field. None if no field is read from bubbles.

    The reading is only trusted (`ok`) when the grid is not shaded all over and a roll label sits
    next to it; otherwise it is kept in `raw` for the reviewer."""
    name = next((n for n, spec in cfg.fields.fields.items() if spec.source == "omr"), None)
    if name is None:
        return None
    spec, oc = cfg.fields.fields[name], cfg.settings.omr
    try:
        grid = omr.find_id_grid(norm, words, cfg.fields, oc, circles)
    except omr.GridNotFound:
        reason = "The roll number bubbles could not be found on the page."
        return RollReading(
            name,
            FieldResult(status=FieldStatus.UNREADABLE, method="omr", issues=[reason]),
            None,
            None,
            [reason],
        )
    result = omr.decode(omr.fill_scores(norm, grid, oc), oc)
    confidence = round(float(np.clip(result.confidence, 0, 1)), 3)
    common = dict(raw=result.raw, confidence=confidence, method="omr", box=grid.box)
    if result.baseline > oc.baseline_max:
        return RollReading(
            name,
            FieldResult(status=FieldStatus.UNREADABLE, issues=[SHADED], **common),
            grid,
            result,
            [SHADED],
        )
    if not _label_near(grid, words, flat, read_words, cfg):
        return RollReading(
            name,
            FieldResult(status=FieldStatus.UNREADABLE, issues=[NO_LABEL], **common),
            grid,
            result,
            [NO_LABEL],
        )
    if not result.complete:
        return RollReading(
            name,
            FieldResult(status=FieldStatus.AMBIGUOUS, issues=result.issues, **common),
            grid,
            result,
            list(result.issues),
        )
    if spec.pattern and not re.fullmatch(spec.pattern, result.raw):
        reason = (
            f"The roll number bubbles give {len(result.raw)} digits, which does not match the "
            "expected format."
        )
        return RollReading(
            name,
            FieldResult(status=FieldStatus.UNREADABLE, issues=[reason], **common),
            grid,
            result,
            [reason],
        )
    return RollReading(name, FieldResult(status=FieldStatus.OK, value=result.raw, **common), grid, result, [])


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

    norm = enhance.for_omr(rect.flat, s.omr)
    circles = omr.find_circles(norm, s.omr)
    roll = read_roll(norm, rect.words, cfg, rect.flat, engines.page_words, circles)
    lap("omr")
    try:
        located, layout = locate.locate(norm, circles, engines.block_words, cfg.fields, s.locate, s.omr)
        text_fields, locate_reasons = located_fields(located, cfg)
    except EngineError:
        located, layout = None, None
        failed = "Text reading failed, so the other fields were not located."
        text_fields = {
            n: FieldResult(status=FieldStatus.UNREADABLE, method="locate", issues=[failed])
            for n in _text_field_names(cfg)
        }
        locate_reasons = [failed]
    lap("locate")
    fields = {**({roll.name: roll.field} if roll else {}), **text_fields}
    images = {"flat": rect.flat, "omr": (norm * 255).astype(np.uint8)}
    debug: dict[str, object] = {}
    annotated = rect.flat
    if roll is not None:
        annotated = annotate.draw_roll(annotated, roll.grid, roll.result, s.omr.filled_min)
        if roll.result is not None:
            debug["omr_scores"] = roll.result.scores
            debug["omr_baseline"] = roll.result.baseline
    if located is not None:
        annotated = annotate.draw_fields(annotated, text_fields, located)
        images["locate"] = layout.page
        debug["located"] = located
    images["annotated"] = annotated

    timings["total"] = round(sum(timings.values()), 1)
    record = SheetRecord(
        sheet_id=page.sheet_id,
        source=source,
        pipeline_version=__version__,
        status=RecordStatus.REVIEW_REQUIRED,
        review_reasons=[
            *rect.issues,
            *qual.warnings,
            *(roll.reasons if roll else []),
            *locate_reasons,
            NOT_BUILT,
        ],
        quality=qual,
        rectification=Rectification(
            method=rect.method,
            rotation_deg=rect.rotation_deg,
            confidence=round(rect.confidence, 3),
            flat_to_image=rect.flat_to_image.tolist(),
        ),
        fields=fields,
        timings_ms=timings,
    )
    return PipelineOutput(record, images, debug)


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
