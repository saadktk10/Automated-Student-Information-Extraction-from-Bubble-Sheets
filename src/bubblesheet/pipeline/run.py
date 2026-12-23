"""Run the pipeline stages on one file: image in, record (and pictures for the reviewer) out.

Built so far: intake -> quality -> rectify -> upright (Phase 2) -> ID bubbles (Phase 3) -> field
location (Phase 4) -> text reading and the written-roll cross-check (Phase 5). Format checks come in
Phase 6, so records always ask for review until then.
"""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from bubblesheet import __version__
from bubblesheet.config import AppConfig, Hint
from bubblesheet.evaluation.metrics import to_iso_date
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
from bubblesheet.pipeline import annotate, enhance, intake, locate, omr, quality, recognise, rectify
from bubblesheet.pipeline.errors import EngineError, PipelineError

NOT_BUILT = "Values are read but not checked yet: format checks are built in Phase 6."
NOT_READ = "Found on the page but not read yet: text reading is built in Phase 5."


class Engines:
    """OCR engines, each loaded on first use and then kept for the whole process."""

    def __init__(self, cfg: AppConfig) -> None:
        self._cfg = cfg
        self._tesseract = None
        self._others: dict[str, object] = {}

    def preload(self) -> None:
        """Load every engine the config uses now, so timings of the first sheet exclude loading."""
        r = self._cfg.settings.recognise
        for name in {*r.engine_for.values(), *r.second_for.values(), "tesseract"}:
            self.get(name)

    def get(self, name: str):
        """An engine by name (easyocr, tesseract, trocr), loaded on first use."""
        if name == "tesseract":
            return self.tesseract
        if name not in self._others:
            if name == "easyocr":
                from bubblesheet.ocr.easyocr_engine import EasyOcrEngine as Engine
            elif name == "trocr":
                from bubblesheet.ocr.trocr_engine import TrOcrEngine as Engine
            else:
                raise ValueError(f"unknown OCR engine {name!r}")
            self._others[name] = Engine(self._cfg.settings.ocr)
        return self._others[name]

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


def read_text_fields(
    norm: np.ndarray, results: dict[str, FieldResult], located: locate.Located, cfg: AppConfig, engines
) -> list[str]:
    """Read every located text field in place of its "not read yet" entry. Returns review sentences."""
    s = cfg.settings.recognise
    reasons: list[str] = []
    for name, result in list(results.items()):
        where = located.fields.get(name)
        if where is None or result.box is None:
            continue
        spec = cfg.fields.fields[name]
        readable = name.replace("_", " ")
        prepared = recognise.prepare(norm, result.box, s)
        doubts = [i for i in result.issues if i != NOT_READ]
        if prepared.empty:
            reason = f"The {readable} box is empty."
            results[name] = FieldResult(
                status=FieldStatus.EMPTY, method="ink", box=result.box, issues=[reason, *doubts]
            )
            reasons.append(reason)
            continue
        try:
            primary = engines.get(s.engine_for[spec.hint])
            second_name = s.second_for.get(spec.hint)
            second = engines.get(second_name) if second_name else None
            reading = recognise.read(prepared.image, spec.hint.value, primary, second, s.agree_bonus)
        except (RuntimeError, OSError) as exc:
            reason = f"The {readable} could not be read ({type(exc).__name__} in the OCR engine)."
            results[name] = FieldResult(
                status=FieldStatus.UNREADABLE, method="ocr", box=result.box, issues=[reason]
            )
            reasons.append(reason)
            continue
        common = dict(
            raw=reading.text or None,
            method=reading.engine,
            box=result.box,
            confidence=round(float(np.clip(reading.confidence, 0, 1)), 3),
            alternatives=reading.alternatives,
        )
        if not reading.text:
            reason = f"The {readable} has writing that could not be read."
            results[name] = FieldResult(status=FieldStatus.UNREADABLE, issues=[reason], **common)
        elif doubts:  # where the value sits is unclear: keep the reading only as a suggestion
            results[name] = FieldResult(status=FieldStatus.UNREADABLE, issues=doubts, **common)
            continue  # the doubt sentence is already among the review reasons
        elif reading.agreed is False:
            reason = f"The two reading engines disagree on the {readable}; both readings are kept."
            results[name] = FieldResult(status=FieldStatus.AMBIGUOUS, issues=[reason], **common)
        elif spec.date_format:
            iso = to_iso_date(reading.text, spec.date_format)
            if iso is None:
                reason = f"The {readable} was read but is not a real date."
                results[name] = FieldResult(status=FieldStatus.UNREADABLE, issues=[reason], **common)
            else:
                results[name] = FieldResult(status=FieldStatus.OK, value=iso, **common)
                continue
        else:
            results[name] = FieldResult(status=FieldStatus.OK, value=reading.text, **common)
            continue
        reasons.append(reason)
    return reasons


WRITTEN_DIFFERS = "The handwritten roll number does not match the bubbles; check it."
WRITTEN_UNREAD = "The handwritten roll number could not be read, so it was not compared with the bubbles."
WRITTEN_SUGGESTION = (
    "The handwritten roll number is offered as a suggestion only; it was not used to "
    "fill the blank or double column."
)


def cross_check_roll(roll: RollReading, norm: np.ndarray, located, cfg: AppConfig, engines) -> list[str]:
    """Read the handwritten roll number (the write-in boxes above the grid, and layout B's written
    field) and compare it with the bubbles. It can only flag the bubbles or be offered as a
    suggestion: a missing bubble digit is never filled from it (rule 7)."""
    if roll is None or roll.grid is None or roll.result is None:
        return []
    s = cfg.settings.recognise
    grid, oc = roll.grid, cfg.settings.omr
    pitch = float(grid.ys[1] - grid.ys[0])
    pad = oc.box_pad * grid.radius
    band = (
        int(grid.xs[0] - pad),
        int(grid.ys[0] - s.writein_from * pitch),
        int(grid.xs[-1] + pad),
        int(grid.ys[0] - s.writein_to * pitch),
    )
    # Box separators sit inside the band, so every long run there is a rule (rule_edge covers all of it)
    boxes = s.model_copy(
        update={"rule_min_h": s.writein_rule_min_h, "rule_min_w": s.writein_rule_min_w, "rule_edge": 1.0}
    )
    regions = [(band, boxes)]
    if located is not None:
        where = next(
            (
                w
                for n, w in located.fields.items()
                if cfg.fields.fields[n].cross_check_of == roll.name and not w.doubtful
            ),
            None,
        )
        if where is not None:
            regions.append((where.value_box, s))
    try:
        engine = engines.get(s.engine_for[Hint.DIGITS])
    except (RuntimeError, OSError):
        return [WRITTEN_UNREAD]
    written = []
    failed = False
    for box, settings in regions:
        prepared = recognise.prepare(norm, box, settings)
        if prepared.empty:
            continue
        try:
            text, conf = engine.recognise(prepared.image, "digits")
        except (RuntimeError, OSError):
            failed = True
            continue
        digits = "".join(ch for ch in text if ch.isdigit())
        if conf >= s.writein_min_conf and len(digits) == len(roll.result.raw):
            written.append(digits)
    if not written:
        return [WRITTEN_UNREAD] if failed else []
    field_now = roll.field
    if field_now.status is FieldStatus.OK:
        different = sorted({d for d in written if d != field_now.value})
        if not different:
            return []
        roll.field = FieldResult(
            status=FieldStatus.AMBIGUOUS,
            raw=field_now.raw,
            method="omr",
            box=field_now.box,
            confidence=field_now.confidence,
            alternatives=different,
            issues=[*field_now.issues, WRITTEN_DIFFERS],
        )
        return [WRITTEN_DIFFERS]
    if not roll.result.complete:
        suggestions = sorted(set(written))
        roll.field = field_now.model_copy(
            update={"alternatives": suggestions, "issues": [*field_now.issues, WRITTEN_SUGGESTION]}
        )
        return [WRITTEN_SUGGESTION]
    return []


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
        locate_reasons += read_text_fields(norm, text_fields, located, cfg, engines)
    except EngineError:
        located, layout = None, None
        failed = "Text reading failed, so the other fields were not located."
        text_fields = {
            n: FieldResult(status=FieldStatus.UNREADABLE, method="locate", issues=[failed])
            for n in _text_field_names(cfg)
        }
        locate_reasons = [failed]
    lap("locate")
    cross_reasons = cross_check_roll(roll, norm, located, cfg, engines)
    lap("cross_check")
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
            *cross_reasons,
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
