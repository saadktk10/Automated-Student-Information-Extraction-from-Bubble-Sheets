"""ExtractionService: the only entry point for the CLI and the app (rule 20).

It runs the pipeline, stores records with their files, keeps the review queue and the audit trail,
and exports. The pipeline itself never touches storage (rule 21); a FastAPI layer could be added on
top of this class later without changing the pipeline (docs/API.md).
"""

from __future__ import annotations

import csv
import json
import logging
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import cv2
import numpy as np

from bubblesheet import __version__, logs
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
    duplicates: list[tuple[str, str]] = field(default_factory=list)  # (file, same file seen earlier)
    timed_out: list[str] = field(default_factory=list)  # file names stopped by the time limit
    counts: dict[str, int] = field(default_factory=dict)


_WORKER_STATE = None  # (config, runner, engines) of a batch worker process, loaded once per process
DEFAULT_RUNNER = "bubblesheet.pipeline.run:run"
TIMEOUT = "Processing this sheet took too long and was stopped. Check the image, then process it again."
DUPLICATE_FILE = "The same file appears more than once in this batch; one record is kept."
CRASHED = (
    "The process reading this sheet stopped unexpectedly (often too little memory). Process it again, "
    "with fewer workers if this repeats."
)


def _import(path: str):
    module, _, name = path.partition(":")
    import importlib

    return getattr(importlib.import_module(module), name)


def _worker_run(args):
    """Run in a worker process: its own config and engines, loaded once; returns outputs to the main
    process, which alone writes to SQLite (DESIGN section 7)."""
    path, config_dir, runner, root = args
    global _WORKER_STATE
    if _WORKER_STATE is None or _WORKER_STATE[1] != runner:
        logs.setup(root)
        cfg = load_config(config_dir)
        _WORKER_STATE = (cfg, runner, Engines(cfg))
    cfg, _, engines = _WORKER_STATE
    try:
        return _import(runner)(path, cfg, engines)
    except Exception as exc:  # one bad file must never stop the batch
        log.exception("worker stage error", extra={"stage": "pipeline"})
        return [failed_output(path, f"The sheet could not be processed ({type(exc).__name__}).")]


class ExtractionService:
    def __init__(self, cfg: AppConfig | None = None, root: str | Path | None = None, engines=None) -> None:
        self.cfg = cfg or load_config()
        storage = self.cfg.settings.storage
        self.root = Path(root) if root is not None else REPO_ROOT / storage.root
        self.engines = engines or Engines(self.cfg)  # OCR models load once, on first use
        self.db = Database(self.root / storage.database)
        self.files = FileStore(self.root, storage.crop_margin)
        self.sheet_timeout = self.cfg.settings.batch.sheet_timeout_s  # None: no limit, run in this process
        self.runner = DEFAULT_RUNNER  # what batch worker processes run (tests use a stand-in)
        self.log_path = logs.setup(self.root)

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
            r = output.record
            log.info(
                "sheet stored",
                extra={
                    "sheet_id": r.sheet_id,
                    "status": r.status.value,
                    "run_id": run_id,
                    "timings_ms": r.timings_ms,
                    "reasons": len(r.review_reasons),
                },
            )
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
        todo, skipped_ids, seen = [], [], {}
        for path in paths:
            sheet_id = self._sheet_id_of(path)
            if sheet_id in seen:  # the same bytes under another name: one record, a clear note
                result.duplicates.append((path.name, seen[sheet_id]))
                continue
            seen[sheet_id] = path.name
            if resume and self.db.is_done(sheet_id, __version__, self.cfg.config_hash):
                result.skipped.append(path.name)
                skipped_ids.append(sheet_id)
            else:
                todo.append(path)
        total = len(todo)
        if workers > 1 or self.sheet_timeout:
            self._run_pool(todo, workers, run_id, result, on_progress)
        else:
            for done, path in enumerate(todo, start=1):
                outputs = self.process_image(path, run_id=run_id)
                result.processed += [o.record.sheet_id for o in outputs]
                if on_progress:
                    on_progress(done, total, path.name)
        self.flag_duplicate_rolls([*self.db.sheets_in_run(run_id), *skipped_ids])
        result.counts = self.db.finish_run(run_id)
        return result

    def _run_pool(
        self, todo: list[Path], workers: int, run_id: str, result: BatchResult, on_progress
    ) -> None:
        """Process files in worker processes, so a sheet that takes longer than `sheet_timeout`
        seconds (counted while its result is awaited) can be stopped: the pool is ended, the sheet is
        recorded as failed, and the remaining files go to a fresh pool."""
        import multiprocessing as mp

        context = mp.get_context("spawn")
        pending, done, total = list(todo), 0, len(todo)
        while pending:
            pool = context.Pool(processes=max(1, workers))
            workers_at_start = {p.pid for p in pool._pool}  # a dead worker is replaced with a new pid
            jobs = [
                (
                    p,
                    pool.apply_async(
                        _worker_run, ((p, str(self.cfg.config_dir), self.runner, str(self.root)),)
                    ),
                )
                for p in pending
            ]
            pending = []
            stopped = False
            for index, (path, job) in enumerate(jobs):
                try:
                    outputs = job.get(timeout=self.sheet_timeout)
                except mp.TimeoutError:
                    crashed = {p.pid for p in pool._pool} != workers_at_start
                    sheet_id = self._sheet_id_of(path)
                    if crashed:  # multiprocessing.Pool never returns a dead worker's job: it only times out
                        log.warning("worker process died", extra={"stage": "batch", "sheet_id": sheet_id})
                        outputs = [failed_output(path, CRASHED)]
                    else:
                        log.warning(
                            "sheet timed out",
                            extra={"stage": "batch", "sheet_id": sheet_id, "seconds": self.sheet_timeout},
                        )
                        outputs = [failed_output(path, TIMEOUT)]
                        result.timed_out.append(path.name)
                    pending = [p for p, _ in jobs[index + 1 :]]
                    stopped = True
                except Exception as exc:  # the worker itself failed
                    log.exception("worker failed", extra={"stage": "batch"})
                    outputs = [
                        failed_output(path, f"The sheet could not be processed ({type(exc).__name__}).")
                    ]
                self._store(outputs, path, run_id)
                result.processed += [o.record.sheet_id for o in outputs]
                done += 1
                if on_progress:
                    on_progress(done, total, path.name)
                if stopped:
                    break
            if stopped:
                pool.terminate()
            else:
                pool.close()
            pool.join()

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
        """Remove the rows, crops, annotated image and stored copy of the original. Only a sheet that
        is in the database is touched; anything else returns False and deletes nothing."""
        try:
            self.files.folder(sheet_id)  # refuses anything that is not a sheet id
        except ValueError:
            return False
        if self.db.get(sheet_id) is None:
            return False
        self.files.delete(sheet_id)
        return self.db.delete(sheet_id)

    # ---------- privacy ----------

    def find_student(self, roll_number: str) -> list[str]:
        """Sheets of one student: the roll number as finally recorded, as the machine read it, or as a
        suggestion (for example from the handwritten number when a bubble column was blank)."""
        omr_name = next((n for n, s in self.cfg.fields.fields.items() if s.source == "omr"), None)
        return self.db.sheets_mentioning(omr_name, roll_number.strip()) if omr_name else []

    def delete_student(self, roll_number: str) -> list[str]:
        """Delete every sheet of one student (`find_student`), with crops and image copies.
        Exported files and backups are not reached: the caller must say so."""
        ids = self.find_student(roll_number)
        for sheet_id in ids:
            self.delete_sheet(sheet_id)
        log.info("student deleted", extra={"counts": {"sheets": len(ids)}})
        return ids

    def purge(self, days: int | None = None, now: datetime | None = None) -> list[str]:
        """Delete sheets processed more than `days` (default: `storage.retention_days`) ago."""
        days = self.cfg.settings.storage.retention_days if days is None else days
        if days is None:
            return []
        if days < 1:
            raise ValueError("The retention period must be at least one day.")
        now = now or datetime.now(UTC)
        cutoff = (now - timedelta(days=days)).isoformat()
        ids = self.db.processed_before(cutoff)
        for sheet_id in ids:
            self.delete_sheet(sheet_id)
        log.info("purge", extra={"counts": {"sheets": len(ids), "days": days}})
        return ids

    # ---------- monitoring and improvement ----------

    def stats(self) -> dict:
        """Counts for the monitoring page: statuses, review and failure rates, common reasons, time
        per sheet, and sheets per day. No field values."""
        rows = self.db.sheet_summaries()
        total = len(rows)
        statuses = Counter(r["status"] for r in rows)
        reasons = Counter(reason for r in rows for reason in r["review_reasons"])
        times = sorted(r["total_ms"] for r in rows if r["total_ms"])
        per_day = Counter(r["processed_at"][:10] for r in rows)
        return {
            "total": total,
            "statuses": dict(statuses),
            # needed review = still open + already reviewed; open_reviews is the current backlog
            "review_rate": ((statuses.get("review_required", 0) + statuses.get("reviewed", 0)) / total)
            if total
            else None,
            "open_reviews": statuses.get("review_required", 0),
            "failure_rate": (statuses.get("failed", 0) / total) if total else None,
            "top_reasons": reasons.most_common(10),
            "time_ms": {"median": times[len(times) // 2], "max": times[-1]} if times else None,
            "per_day": dict(sorted(per_day.items())),
        }

    def export_corrections(self, path: str | Path) -> Path:
        """Every human correction beside the machine's reading and the crop it came from: the
        labelled set for choosing thresholds or training a model later (MASTER_PROMPT Phase 8)."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        columns = [
            "sheet_id",
            "field",
            "machine_raw",
            "machine_value",
            "machine_status",
            "engine",
            "confidence",
            "corrected_value",
            "corrected_status",
            "corrected_by",
            "corrected_at",
            "crop_path",
        ]
        with path.open("w", newline="", encoding="utf-8-sig") as fh:
            writer = csv.writer(fh)
            writer.writerow(columns)
            for r in self.db.corrections_with_readings():
                crop = json.loads(r["details"]).get("crop_path") or ""
                row = [
                    r["sheet_id"],
                    r["field_name"],
                    r["machine_raw"],
                    r["machine_value"],
                    r["machine_status"],
                    r["method"],
                    r["confidence"],
                    r["new_value"],
                    r["new_status"],
                    r["corrected_by"],
                    r["corrected_at"],
                    crop,
                ]
                writer.writerow([exporter.protect(str(c)) if c is not None else "" for c in row])
        return path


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
