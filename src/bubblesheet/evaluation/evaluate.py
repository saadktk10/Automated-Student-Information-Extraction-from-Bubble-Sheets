"""Run a pipeline over a labelled split and score it.

One run writes `outputs/eval/<timestamp>-<split>/` with `summary.json`, `summary.md`, `per_sheet.csv`
and `failures/`. Definitions are in `MASTER_PROMPT.md` section 7 and `docs/EVALUATION.md`.

The evaluator calls the pipeline directly and never touches the real database.
"""

from __future__ import annotations

import csv
import ctypes
import json
import os
import platform
import subprocess
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from bubblesheet import __version__
from bubblesheet.config import REPO_ROOT, AppConfig, FieldsCfg, Hint
from bubblesheet.evaluation import metrics as m
from bubblesheet.evaluation.failures import write_failures
from bubblesheet.models import SheetRecord

Pipeline = Callable[[Path], SheetRecord]

DATA_ROOT = REPO_ROOT / "data"
APPROVAL_FILE = REPO_ROOT / ".final_eval_approved"
LOCKED_DIR_NAME = "test_" + "locked"  # the final test split; opened only with the user's approval


class LabelError(Exception):
    """A label file contradicts itself or the field config."""


class NotApproved(Exception):
    """The final test run was asked for without the user's approval file."""


# ---------- loading labels ----------


@dataclass
class LabelledSheet:
    name: str  # label id such as sheet_A_01 (the record's sheet_id is a hash instead)
    image_path: Path
    layout: str
    capture: str
    writing: str
    omr_condition: str
    expected_review: bool
    single_marks: bool  # every ID column has exactly one mark
    truths: dict[str, m.FieldTruth]
    boxes_clean: dict[str, tuple[float, float, float, float]]
    clean_to_image: list[list[float]]


def omr_field_name(fields_cfg: FieldsCfg) -> str | None:
    names = [n for n, spec in fields_cfg.fields.items() if spec.source == "omr"]
    return names[0] if names else None


def truths_from_label(label: dict[str, Any], fields_cfg: FieldsCfg) -> dict[str, m.FieldTruth]:
    """What each record field should say for this sheet. Values stay strings, so leading zeros survive."""
    ground = label["ground_truth"]
    boxes = label.get("field_boxes_clean", {})
    empty = set(label.get("empty_fields", []))
    modes = label.get("field_modes", {})
    columns = label.get("omr", {}).get("column_marks", [])
    single = all(len(col) == 1 for col in columns)
    omr_name = omr_field_name(fields_cfg)
    sheet = label.get("sheet_id", "?")

    truths: dict[str, m.FieldTruth] = {}
    for name in fields_cfg.output_fields:
        value = ground.get(name)
        if value is not None and not isinstance(value, str):
            raise LabelError(f"{sheet}: {name} must be a string in the label, got {type(value).__name__}")
        mode = modes.get(name)
        if value is not None:
            if name in empty:
                raise LabelError(f"{sheet}: {name} has a value but is listed in empty_fields")
            kind = m.TruthKind.REFUSE if (name == omr_name and not single) else m.TruthKind.VALUE
            truths[name] = m.FieldTruth(kind, value, mode)
        elif name in empty:
            truths[name] = m.FieldTruth(m.TruthKind.EMPTY, None, mode)
        elif name not in boxes:
            truths[name] = m.FieldTruth(m.TruthKind.ABSENT, None, mode)
        else:
            raise LabelError(f"{sheet}: {name} is null and has a box, but is not listed in empty_fields")
    return truths


def split_dir(split: str, *, final: bool, data_root: Path = DATA_ROOT) -> Path:
    if split == "dev":
        return data_root / "dev"
    if split == "test":
        if not final:
            raise NotApproved("The test split is only scored in the final run: use --final (Phase 7).")
        if not APPROVAL_FILE.exists():
            raise NotApproved(
                "The final test run needs the user's approval. The user creates `.final_eval_approved`."
            )
        return data_root / LOCKED_DIR_NAME
    raise ValueError(f"unknown split {split!r}: use dev or test")


def load_split(folder: Path, fields_cfg: FieldsCfg) -> list[LabelledSheet]:
    with (folder / "splits.csv").open(newline="", encoding="utf-8") as fh:
        meta = {row["sheet_id"]: row for row in csv.DictReader(fh)}  # csv keeps every cell a string
    sheets = []
    for label_path in sorted((folder / "labels").glob("*.json")):
        label = json.loads(label_path.read_text(encoding="utf-8"))
        name = label["sheet_id"]
        row = meta.get(name)
        if row is None:
            raise LabelError(f"{name}: missing from splits.csv")
        columns = label.get("omr", {}).get("column_marks", [])
        sheets.append(
            LabelledSheet(
                name=name,
                image_path=folder / label["file"],
                layout=row["layout"],
                capture=row["capture"],
                writing=row["writing"],
                omr_condition=row["omr_condition"],
                expected_review=bool(label["expected_review"]),
                single_marks=all(len(col) == 1 for col in columns),
                truths=truths_from_label(label, fields_cfg),
                boxes_clean={k: tuple(v["box"]) for k, v in label.get("field_boxes_clean", {}).items()},
                clean_to_image=label["clean_to_image_homography"],
            )
        )
    if not sheets:
        raise LabelError(f"no labels found in {folder / 'labels'}")
    return sheets


# ---------- scoring one sheet ----------


@dataclass
class SheetEval:
    sheet: LabelledSheet
    record: SheetRecord
    time_ms: float
    outcomes: dict[str, m.Outcome] = field(default_factory=dict)
    # field -> (IoU, coverage) in the original image, or None when the system gave no usable box
    detection: dict[str, tuple[float, float] | None] = field(default_factory=dict)
    corner_error_px: float | None = None  # None when the system gave no flat-to-image matrix

    @property
    def silently_wrong(self) -> bool:
        return not self.record.needs_review and any(
            m.is_wrong_value(self.sheet.truths[name], outcome) for name, outcome in self.outcomes.items()
        )

    @property
    def complete(self) -> bool:
        return all(o is m.Outcome.CORRECT for o in self.outcomes.values())


def score_sheet(sheet: LabelledSheet, record: SheetRecord, time_ms: float, cfg: AppConfig) -> SheetEval:
    ev = SheetEval(sheet, record, time_ms)
    if record.rectification.flat_to_image is not None:
        page = cfg.settings.page
        ev.corner_error_px = m.corner_error(
            record.rectification.flat_to_image, sheet.clean_to_image, page.width, page.height
        )
    for name, truth in sheet.truths.items():
        result = record.fields.get(name)
        ev.outcomes[name] = m.score_field(truth, result, cfg.fields.fields[name])
        if truth.kind is m.TruthKind.ABSENT or name not in sheet.boxes_clean:
            continue
        if result is None or result.box is None:
            ev.detection[name] = None
            continue
        truth_quad = m.map_quad(sheet.boxes_clean[name], sheet.clean_to_image)
        # Both boxes are on the flat (clean) page, so both go through the label's homography
        # (MASTER_PROMPT section 7). This scores where the system looked, apart from rectify errors.
        found_quad = m.map_quad(result.box, sheet.clean_to_image)
        ev.detection[name] = m.quad_overlap(truth_quad, found_quad)
    return ev


# ---------- summarising ----------


def _cer_pairs(evals: Iterable[SheetEval], cfg: AppConfig, *, raw: bool, keep) -> list[tuple[str, str]]:
    pairs = []
    for ev in evals:
        for name, truth in ev.sheet.truths.items():
            if truth.value is None or not keep(name, truth):
                continue
            spec = cfg.fields.fields[name]
            result = ev.record.fields.get(name)
            if raw:
                text = (result.raw if result else None) or ""
                is_words = spec.hint in (Hint.NAME, Hint.TEXT)
                pairs.append(
                    (
                        m.collapse(truth.value) if is_words else truth.value,
                        m.collapse(text) if is_words else text,
                    )
                )
            else:
                text = (result.value if result else None) or ""
                reading = m.comparable(text, spec, is_truth=False) if text else ""
                pairs.append((m.comparable(truth.value, spec, is_truth=True), reading))
    return pairs


def headline(evals: list[SheetEval], cfg: AppConfig) -> dict[str, Any]:
    """The main numbers for any group of sheets."""
    ecfg = cfg.settings.evaluation
    iou_min = ecfg.iou_min
    cover_min = cfg.settings.evaluation.cover_min
    omr_name = omr_field_name(cfg.fields)
    ocr_fields = {n for n, s in cfg.fields.fields.items() if s.source == "ocr"}
    single = [ev for ev in evals if ev.sheet.single_marks]
    refusal = [ev for ev in evals if not ev.sheet.single_marks]
    not_flagged = [ev for ev in evals if not ev.record.needs_review]
    not_dark = [ev for ev in evals if ev.sheet.capture != ecfg.review_exempt_capture]
    detections = [d for ev in evals for d in ev.detection.values()]

    def roll_correct(ev: SheetEval) -> bool:
        return omr_name is not None and ev.outcomes.get(omr_name) is m.Outcome.CORRECT

    def refused(ev: SheetEval) -> bool:
        return (
            omr_name is not None and ev.outcomes.get(omr_name) is m.Outcome.REFUSED and ev.record.needs_review
        )

    def name_acc(name: str) -> m.Count:
        return m.count(
            ev.outcomes[name] is m.Outcome.CORRECT
            for ev in evals
            if name in ev.sheet.truths and ev.sheet.truths[name].kind is m.TruthKind.VALUE
        )

    def by_mode(mode: str):
        return lambda name, truth: name in ocr_fields and truth.mode == mode

    def agree(group: list[SheetEval]) -> m.Count:
        return m.count(ev.sheet.expected_review == ev.record.needs_review for ev in group)

    return {
        "sheets": len(evals),
        "pages_upright": m.count(
            ev.corner_error_px is not None and ev.corner_error_px <= ecfg.corner_error_max_px for ev in evals
        ),
        "roll_all_sheets": m.count(roll_correct(ev) for ev in evals),
        "roll_single_mark": m.count(roll_correct(ev) for ev in single),
        "correct_refusal": m.count(refused(ev) for ev in refusal),
        "student_name": name_acc("student_name"),
        "father_name": name_acc("father_name"),
        "field_detection": m.count(d is not None and d[0] >= iou_min for d in detections),
        "field_fully_covered": m.count(d is not None and d[1] >= cover_min for d in detections),
        "complete_record": m.count(ev.complete for ev in evals),
        "silent_error_of_unflagged": m.count(ev.silently_wrong for ev in not_flagged),
        "silent_error_of_all": m.count(ev.silently_wrong for ev in evals),
        "review_rate": m.count(ev.record.needs_review for ev in evals),
        "review_agreement": agree(evals),
        "review_agreement_without_photo_dark": agree(not_dark),
        "cer_printed": m.cer(_cer_pairs(evals, cfg, raw=False, keep=by_mode(ecfg.printed_mode))),
        "cer_handwritten": m.cer(_cer_pairs(evals, cfg, raw=False, keep=by_mode(ecfg.handwritten_mode))),
        "cer_all_fields": m.cer(_cer_pairs(evals, cfg, raw=False, keep=lambda n, t: True)),
    }


def summarise(evals: list[SheetEval], cfg: AppConfig) -> dict[str, Any]:
    fields = cfg.fields.output_fields
    per_field = {}
    for name in fields:
        outcomes = [ev.outcomes[name] for ev in evals if name in ev.outcomes]
        per_field[name] = {
            "correct": m.count(o is m.Outcome.CORRECT for o in outcomes),
            "outcomes": {o.value: outcomes.count(o) for o in m.Outcome if o in outcomes},
            "cer": m.cer(_cer_pairs(evals, cfg, raw=False, keep=lambda n, t, f=name: n == f)),
            "cer_raw": m.cer(_cer_pairs(evals, cfg, raw=True, keep=lambda n, t, f=name: n == f)),
        }
    breakdown = {}
    for key in ("layout", "capture", "writing"):
        groups: dict[str, list[SheetEval]] = {}
        for ev in evals:
            groups.setdefault(getattr(ev.sheet, key), []).append(ev)
        breakdown[key] = {group: headline(items, cfg) for group, items in sorted(groups.items())}
    return {
        "headline": headline(evals, cfg),
        "per_field": per_field,
        "breakdown": breakdown,
        "time_per_sheet_ms": m.timing_stats([ev.time_ms for ev in evals]),
        "corner_error_px": {
            ev.sheet.name: None if ev.corner_error_px is None else round(ev.corner_error_px, 2)
            for ev in evals
        },
    }


# ---------- writing a run ----------


def _jsonable(obj: Any) -> Any:
    if isinstance(obj, m.Count):
        return obj.as_dict()
    if isinstance(obj, m.Cer):
        return {"edits": obj.edits, "chars": obj.chars, "rate": obj.rate}
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_jsonable(v) for v in obj]
    return obj


def _git_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "describe", "--always", "--dirty"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _ram_gb() -> float | None:
    if sys.platform != "win32":
        try:
            return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1e9
        except (ValueError, OSError, AttributeError):
            return None

    class _Mem(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
            (n, ctypes.c_ulonglong)
            for n in ("total", "avail", "pagefile", "availpage", "virtual", "availvirtual", "ext")
        ]

    mem = _Mem()
    mem.dwLength = ctypes.sizeof(_Mem)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
        return None
    return mem.total / 1e9


def hardware() -> dict[str, Any]:
    ram = _ram_gb()
    return {
        "platform": platform.platform(),
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
        "ram_gb": round(ram, 1) if ram else None,
        "python": platform.python_version(),
    }


def _fmt_cer(c: m.Cer) -> str:
    return "not applicable" if c.rate is None else f"{100 * c.rate:.1f}% ({c.edits}/{c.chars} chars)"


def _fmt(value: Any) -> str:
    if isinstance(value, m.Cer):
        return _fmt_cer(value)
    return str(value)


_HEADLINE_NAMES = {
    "pages_upright": "Pages flat and upright (corner error within limit)",
    "roll_all_sheets": "Roll number exact, all sheets (a)",
    "roll_single_mark": "Roll number exact, one mark per column (b)",
    "correct_refusal": "Correct refusal, blank or double marks",
    "student_name": "Student name exact",
    "father_name": "Father name exact",
    "field_detection": "Field detection (IoU at or above threshold)",
    "field_fully_covered": "Value area fully covered",
    "complete_record": "Complete record correct",
    "silent_error_of_unflagged": "Silent errors, of sheets marked review not required",
    "silent_error_of_all": "Silent errors, of all sheets",
    "review_rate": "Review rate",
    "review_agreement": "Agrees with expected_review",
    "review_agreement_without_photo_dark": "Agrees with expected_review, without dark photos",
    "cer_printed": "CER printed text",
    "cer_handwritten": "CER handwritten text",
    "cer_all_fields": "CER all fields",
}


def summary_markdown(summary: dict[str, Any], meta: dict[str, Any]) -> str:
    head = summary["headline"]
    lines = [
        f"# Evaluation: {meta['split']} split, pipeline `{meta['pipeline']}`",
        "",
        f"Run `{meta['run']}`, commit `{meta['git_commit']}`, config `{meta['config_hash']}`, "
        f"{head['sheets']} sheets.",
        "",
        "Roll number on blank or double-marked sheets: `null` plus review is the right answer. It counts "
        "under correct refusal, and as not correct in (a) and in complete-record accuracy. In CER, a "
        "refused roll number costs all its characters, so refusing cannot improve CER.",
        "",
        "| Metric | Result |",
        "|---|---|",
    ]
    lines += [f"| {label} | {_fmt(head[key])} |" for key, label in _HEADLINE_NAMES.items()]
    t = summary["time_per_sheet_ms"]
    if t["n"]:
        times = f"{t['mean']:.0f} / {t['median']:.0f} / {t['p95']:.0f} ms"
        lines.append(f"| Time per sheet (mean / median / p95) | {times} |")

    lines += [
        "",
        "## Per field",
        "",
        "| Field | Correct | CER (final) | CER (raw) | Outcomes |",
        "|---|---|---|---|---|",
    ]
    for name, row in summary["per_field"].items():
        outcomes = ", ".join(f"{k} {v}" for k, v in row["outcomes"].items())
        cers = f"{_fmt_cer(row['cer'])} | {_fmt_cer(row['cer_raw'])}"
        lines.append(f"| {name} | {row['correct']} | {cers} | {outcomes} |")

    short = [
        "pages_upright",
        "roll_single_mark",
        "correct_refusal",
        "field_detection",
        "complete_record",
        "silent_error_of_all",
        "review_rate",
        "cer_printed",
        "cer_handwritten",
    ]
    for key, groups in summary["breakdown"].items():
        lines += [
            "",
            f"## By {key}",
            "",
            "| Group | " + " | ".join(_HEADLINE_NAMES[s] for s in short) + " |",
            "|---" * (len(short) + 1) + "|",
        ]
        for group, head_g in groups.items():
            lines.append(f"| {group} | " + " | ".join(_fmt(head_g[s]) for s in short) + " |")
    hw = meta["hardware"]
    lines += [
        "",
        f"Hardware: {hw['processor'] or 'unknown CPU'}, {hw['cpu_count']} threads, "
        f"{hw['ram_gb']} GB RAM, {hw['platform']}. Times exclude model loading.",
        "",
    ]
    return "\n".join(lines)


def write_per_sheet(evals: list[SheetEval], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "sheet",
                "layout",
                "capture",
                "writing",
                "field",
                "mode",
                "truth_kind",
                "truth",
                "status",
                "value",
                "raw",
                "outcome",
                "iou",
                "coverage",
                "record_status",
                "corner_error_px",
                "confidence",
                "alternatives",
            ]
        )
        for ev in evals:
            for name, truth in ev.sheet.truths.items():
                result = ev.record.fields.get(name)
                det = ev.detection.get(name)
                writer.writerow(
                    [
                        ev.sheet.name,
                        ev.sheet.layout,
                        ev.sheet.capture,
                        ev.sheet.writing,
                        name,
                        truth.mode or "",
                        truth.kind.value,
                        truth.value or "",
                        result.status.value if result else "",
                        (result.value if result else None) or "",
                        (result.raw if result else None) or "",
                        ev.outcomes[name].value,
                        f"{det[0]:.3f}" if det else "",
                        f"{det[1]:.3f}" if det else "",
                        ev.record.status.value,
                        "" if ev.corner_error_px is None else f"{ev.corner_error_px:.2f}",
                        f"{result.confidence:.3f}" if result else "",
                        "; ".join(result.alternatives) if result else "",
                    ]
                )


def evaluate(
    split: str,
    pipeline: Pipeline,
    pipeline_name: str,
    cfg: AppConfig,
    *,
    final: bool = False,
    data_root: Path = DATA_ROOT,
    out_root: Path | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Score `pipeline` on a split and write the run folder. Returns the folder and the summary."""
    folder = split_dir(split, final=final, data_root=data_root)
    sheets = load_split(folder, cfg.fields)
    evals = []
    for sheet in sheets:
        start = time.perf_counter()
        record = pipeline(sheet.image_path)
        elapsed = (time.perf_counter() - start) * 1000
        evals.append(score_sheet(sheet, record, elapsed, cfg))

    summary = summarise(evals, cfg)
    run = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{split}"
    out_dir = (out_root or REPO_ROOT / cfg.settings.evaluation.output_dir) / run
    out_dir.mkdir(parents=True, exist_ok=True)
    meta = {
        "run": run,
        "split": split,
        "pipeline": pipeline_name,
        "pipeline_version": __version__,
        "config_hash": cfg.config_hash,
        "git_commit": _git_commit(),
        "hardware": hardware(),
    }
    (out_dir / "summary.json").write_text(
        json.dumps({"meta": meta, **_jsonable(summary)}, indent=2), encoding="utf-8"
    )
    (out_dir / "summary.md").write_text(summary_markdown(summary, meta), encoding="utf-8")
    write_per_sheet(evals, out_dir / "per_sheet.csv")
    write_failures(evals, out_dir / "failures")
    return out_dir, summary
