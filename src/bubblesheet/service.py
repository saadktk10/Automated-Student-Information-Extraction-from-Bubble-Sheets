"""ExtractionService: the only entry point for the CLI and the app (rule 20).

It runs the pipeline, stores records with their files, keeps the review queue and the audit trail,
and exports. The pipeline itself never touches storage (rule 21); a FastAPI layer could be added on
top of this class later without changing the pipeline (docs/API.md).
"""

from __future__ import annotations

import csv
import logging
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from bubblesheet import __version__
from bubblesheet.config import REPO_ROOT, AppConfig, load_config
from bubblesheet.models import FieldResult, FieldStatus, RecordStatus, SheetRecord
from bubblesheet.pipeline import validate
from bubblesheet.pipeline.run import Engines, PipelineOutput, failed_output, run
from bubblesheet.storage import export as exporter
from bubblesheet.storage.db import Database
from bubblesheet.storage.files import FileStore

log = logging.getLogger(__name__)

SUPPORTED = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".pdf"}
DUPLICATE_ROLL = "Another sheet in this batch has the same roll number."


@dataclass
class BatchResult:
    run_id: str
    processed: list[str] = field(default_factory=list)  # sheet ids
    skipped: list[str] = field(default_factory=list)  # file names already done (resume)
    counts: dict[str, int] = field(default_factory=dict)


_WORKER_STATE = None  # (config, engines) of a batch worker process, loaded once per process


def _worker_run(args):
    """Run in a worker process: its own config and engines; returns outputs to the main process,
    which alone writes to SQLite (DESIGN section 7)."""
    path, config_dir = args
    global _WORKER_STATE
    state = _WORKER_STATE
    if state is None:
        cfg = load_config(config_dir)
        state = (cfg, Engines(cfg))
        _WORKER_STATE = state
    cfg, engines = state
    try:
        return run(path, cfg, engines)
    except Exception as exc:  # one bad file must never stop the batch
        log.exception("A sheet could not be processed in a worker")  # stack trace to the log only
        return [failed_output(path, f"The sheet could not be processed ({type(exc).__name__}).")]


class ExtractionService:
    def __init__(self, cfg: AppConfig | None = None, root: str | Path | None = None, engines=None) -> None:
        self.cfg = cfg or load_config()
        storage = self.cfg.settings.storage
        self.root = Path(root) if root is not None else REPO_ROOT / storage.root
        self.engines = engines or Engines(self.cfg)  # OCR models load once, on first use
        self.db = Database(self.root / storage.database)
        self.files = FileStore(self.root, storage.crop_margin)

    @property
    def field_names(self) -> list[str]:
        return self.cfg.fields.output_fields

    # ---------- processing ----------

    def _store(
        self, outputs: list[PipelineOutput], original: Path, run_id: str | None
    ) -> list[PipelineOutput]:
        for output in outputs:
            output.record = self.files.save(output.record, original, output.images)
            self.db.save(output.record, run_id)
        return outputs

    def process_image(
        self,
        path: str | Path,
        run_id: str | None = None,
        debug_dir: str | Path | None = None,
        store: bool = True,
    ) -> list[PipelineOutput]:
        """Run the pipeline on one file (several pages for a PDF) and store the records. With
        `debug_dir`, also save the image from every stage and the bubble score table."""
        path = Path(path)
        try:
            outputs = run(path, self.cfg, self.engines)
        except Exception as exc:  # unexpected: record it as failed rather than lose the file
            log.exception("A sheet could not be processed")  # stack trace to the log only
            outputs = [failed_output(path, f"The sheet could not be processed ({type(exc).__name__}).")]
        if debug_dir is not None:
            for output in outputs:
                save_debug(output, Path(debug_dir))
        return self._store(outputs, path, run_id) if store else outputs

    def _sheet_id_of(self, path: Path) -> str:
        import hashlib

        data = path.read_bytes()
        if data.startswith(b"%PDF-"):
            return hashlib.sha256(data + b":page:1").hexdigest()[:12]
        return hashlib.sha256(data).hexdigest()[:12]

    def process_batch(
        self,
        folder: str | Path,
        workers: int = 1,
        resume: bool = False,
        on_progress: Callable[[int, int, str], None] | None = None,
    ) -> BatchResult:
        """Process every supported file in a folder. One bad file never stops the batch. With
        `resume`, files already stored by this pipeline version and config are skipped. Sheets that
        share a roll number are all flagged afterwards."""
        folder = Path(folder)
        paths = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED)
        run_id = self.db.start_run(self.cfg.config_hash, __version__)
        result = BatchResult(run_id)
        todo, skipped_ids = [], []
        for path in paths:
            sheet_id = self._sheet_id_of(path) if resume else None
            if resume and self.db.is_done(sheet_id, __version__, self.cfg.config_hash):
                result.skipped.append(path.name)
                skipped_ids.append(sheet_id)
            else:
                todo.append(path)
        total = len(todo)
        if workers > 1 and total > 1:
            from concurrent.futures import ProcessPoolExecutor
            from concurrent.futures.process import BrokenProcessPool

            done = 0
            try:
                with ProcessPoolExecutor(max_workers=workers) as pool:
                    for path, outputs in zip(
                        todo,
                        pool.map(_worker_run, [(p, str(self.cfg.config_dir)) for p in todo]),
                        strict=False,
                    ):
                        self._store(outputs, path, run_id)
                        result.processed += [o.record.sheet_id for o in outputs]
                        done += 1
                        if on_progress:
                            on_progress(done, total, path.name)
            except BrokenProcessPool:  # a worker died (for example out of memory): record the rest as failed
                log.exception("A batch worker process stopped")
                message = "The sheet could not be processed because a worker process stopped. Run it again."
                for path in todo[done:]:
                    outputs = self._store([failed_output(path, message)], path, run_id)
                    result.processed += [o.record.sheet_id for o in outputs]
        else:
            for done, path in enumerate(todo, start=1):
                outputs = self.process_image(path, run_id=run_id)
                result.processed += [o.record.sheet_id for o in outputs]
                if on_progress:
                    on_progress(done, total, path.name)
        self.flag_duplicate_rolls([*self.db.sheets_in_run(run_id), *skipped_ids])
        result.counts = self.db.finish_run(run_id)
        return result

    def flag_duplicate_rolls(self, sheet_ids: list[str]) -> list[str]:
        """Flag every sheet whose roll number appears on another sheet of the same batch."""
        omr_name = next((n for n, s in self.cfg.fields.fields.items() if s.source == "omr"), None)
        if omr_name is None or not sheet_ids:
            return []
        by_roll: dict[str, list[str]] = defaultdict(list)
        for sheet_id, value in self.db.final_values(omr_name, sheet_ids).items():
            by_roll[value].append(sheet_id)
        flagged = [s for ids in by_roll.values() if len(ids) > 1 for s in ids]
        for sheet_id in flagged:
            self.db.flag(sheet_id, DUPLICATE_ROLL)
        return flagged

    # ---------- reading ----------

    def get_record(self, sheet_id: str) -> SheetRecord | None:
        return self.db.get(sheet_id)

    def list_records(self, status: str | None = None, search: str | None = None) -> list[dict]:
        return self.db.list(status, search)

    def list_review_queue(self) -> list[dict]:
        return self.db.list(RecordStatus.REVIEW_REQUIRED.value)

    def corrections(self, sheet_id: str) -> list[dict]:
        return self.db.corrections(sheet_id)

    # ---------- review ----------

    def _checked(
        self, field_name: str, value: str | None, status: FieldStatus
    ) -> tuple[str | None, list[str]]:
        """The value as it will be saved (trimmed, look-alikes fixed where the format allows, dates as
        ISO) and the reasons it fails its format, if any. A date may be typed as on the sheet or in
        the ISO form the app shows."""
        spec = self.cfg.fields.fields.get(field_name)
        if spec is None or status is not FieldStatus.OK or not value:
            return value, []
        if spec.date_format:
            try:
                value = datetime.strptime(value, "%Y-%m-%d").strftime(spec.date_format)
            except ValueError:
                pass  # not ISO: check it as typed
        checked, reasons = validate.check_value(
            field_name,
            FieldResult(status=FieldStatus.OK, value=value, raw=value, confidence=1.0),
            spec,
            self.cfg,
        )
        if checked.status is FieldStatus.OK:
            return checked.value, []
        return value, reasons

    def check_correction(self, field_name: str, value: str | None, status: FieldStatus) -> list[str]:
        """The same format checks the machine's readings get. Returns reasons a value looks wrong."""
        return self._checked(field_name, value.strip() if isinstance(value, str) else value, status)[1]

    def apply_correction(
        self,
        sheet_id: str,
        field_name: str,
        value: str | None,
        status: FieldStatus,
        user: str,
        reason: str | None = None,
        confirm: bool = False,
    ) -> list[str]:
        """Save a person's fix, in its checked form. If the value fails its format check, nothing is
        saved and the reasons are returned, unless `confirm` is set (real forms contain odd values);
        then it is saved as typed."""
        value = value.strip() if isinstance(value, str) else value
        value, problems = self._checked(field_name, value, status)
        if problems and not confirm:
            return problems
        self.db.correct(
            sheet_id, field_name, value if status is FieldStatus.OK else None, status, user, reason
        )
        return []

    def finish_review(self, sheet_id: str, user: str) -> None:
        self.db.finish_review(sheet_id, user)

    # ---------- export and deletion ----------

    def export(self, fmt: str, path: str | Path, statuses: list[str] | None = None) -> Path:
        records = [self.db.get(r["sheet_id"]) for r in self.db.list()]
        if statuses:
            records = [r for r in records if r.status.value in statuses]
        return exporter.export(records, self.field_names, fmt, path)

    def delete_sheet(self, sheet_id: str) -> bool:
        """Remove the rows, crops, annotated image and stored copy of the original."""
        self.files.delete(sheet_id)
        return self.db.delete(sheet_id)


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
