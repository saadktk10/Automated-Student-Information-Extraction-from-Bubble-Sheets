"""Command line interface. Commands are added phase by phase.

`evaluate` scores the real pipeline (`full`, built up phase by phase) or a stand-in that checks the
evaluator itself (`nothing`, `oracle`).
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

import typer

from bubblesheet import __version__

app = typer.Typer(help="Extract student details from bubble sheets.", no_args_is_help=True)


class PipelineChoice(StrEnum):
    full = "full"
    nothing = "nothing"
    oracle = "oracle"


@app.command()
def version() -> None:
    """Print the pipeline version."""
    typer.echo(__version__)


@app.command()
def extract(
    image: Path = typer.Argument(..., help="A JPG, PNG, TIFF or PDF of one or more sheets"),
    json_out: Path | None = typer.Option(None, "--json", help="Write the record(s) as JSON"),
    annotate_out: Path | None = typer.Option(None, "--annotate", help="Write the annotated page as PNG"),
    debug: bool = typer.Option(False, "--debug", help="Save every stage's image under outputs/debug/"),
) -> None:
    """Read one sheet (or every page of a PDF) and print what was found."""
    import json

    import cv2

    from bubblesheet.config import REPO_ROOT, ConfigError
    from bubblesheet.service import ExtractionService

    try:
        service = ExtractionService()
    except ConfigError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from None
    debug_dir = REPO_ROOT / service.cfg.settings.storage.root / "debug" if debug else None
    outputs = service.process_image(image, debug_dir=debug_dir)

    for i, output in enumerate(outputs):
        record = output.record
        page = f" page {record.source.page_number}" if len(outputs) > 1 else ""
        typer.echo(f"Sheet {record.sheet_id}{page}: {record.status.value.replace('_', ' ')}")
        for name, result in record.fields.items():
            shown = result.value if result.value is not None else f"none ({result.status.value})"
            typer.echo(f"  {name}: {shown}")
        for reason in record.review_reasons:
            typer.echo(f"  - {reason}")
        if annotate_out is not None and "annotated" not in output.images:
            typer.echo("  No annotated image: the page could not be processed.")
        if annotate_out is not None and "annotated" in output.images:
            target = annotate_out if i == 0 else annotate_out.with_stem(f"{annotate_out.stem}_p{i + 1}")
            cv2.imwrite(str(target), output.images["annotated"])
            typer.echo(f"  Annotated image: {target}")
        if debug_dir is not None:
            typer.echo(f"  Debug images: {debug_dir / record.sheet_id}")
    if json_out is not None:
        payload = [json.loads(o.record.model_dump_json()) for o in outputs]
        json_out.write_text(
            json.dumps(payload[0] if len(payload) == 1 else payload, indent=2), encoding="utf-8"
        )
        typer.echo(f"JSON: {json_out}")
    if any(o.record.status.value == "failed" for o in outputs):
        raise typer.Exit(2)


@app.command()
def batch(
    folder: Path = typer.Argument(..., help="A folder of JPG, PNG, TIFF or PDF sheets"),
    workers: int = typer.Option(1, help="Worker processes. Each loads its own OCR models (memory)"),
    resume: bool = typer.Option(
        False, "--resume", help="Skip files already done with this version and config"
    ),
) -> None:
    """Process every sheet in a folder and store the records. A bad file never stops the batch."""
    from bubblesheet.service import DUPLICATE_FILE, ExtractionService

    service = ExtractionService()

    def progress(done: int, total: int, name: str) -> None:
        typer.echo(f"  {done}/{total} done")

    result = service.process_batch(folder, workers=workers, resume=resume, on_progress=progress)
    c = result.counts
    typer.echo(
        f"Batch {result.run_id}: {c['total']} sheets, {c['needs_review']} need review, {c['failed']} failed, "
        f"{c['total'] - c['needs_review'] - c['failed']} do not."
    )
    if result.skipped:
        typer.echo(f"Skipped {len(result.skipped)} files already done (--resume).")
    for name, first in result.duplicates:
        typer.echo(f"{name}: the same file as {first}. {DUPLICATE_FILE}")
    for name in result.timed_out:
        typer.echo(f"{name}: took too long and was stopped (recorded as failed).")


@app.command("review-list")
def review_list() -> None:
    """List the sheets that need review, with the reasons."""
    from bubblesheet.service import ExtractionService

    queue = ExtractionService().list_review_queue()
    if not queue:
        typer.echo("Nothing to review.")
    for row in queue:
        typer.echo(f"{row['sheet_id']}  {row['filename']}")
        for reason in row["review_reasons"]:
            typer.echo(f"  - {reason}")


@app.command("export")
def export_records(
    fmt: str = typer.Option(..., "--format", help="csv, json or xlsx"),
    out: Path = typer.Option(..., "--out", help="File to write"),
) -> None:
    """Export every stored record (final values, status and reasons)."""
    from bubblesheet.service import ExtractionService

    try:
        path = ExtractionService().export(fmt, out)
    except ValueError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from None
    typer.echo(f"Wrote {path}")


NOT_REACHED = "Exported files and backups are not changed: delete those separately if needed."


@app.command()
def delete(
    sheet_id: str = typer.Argument(None, help="The sheet id to delete"),
    roll: str = typer.Option(None, "--roll", help="Delete every sheet with this roll number instead"),
    yes: bool = typer.Option(False, "--yes", help="Do not ask for confirmation"),
) -> None:
    """Delete a sheet (or one student's sheets) with its crops and image copies."""
    from bubblesheet.service import ExtractionService

    if not sheet_id and not roll:
        typer.echo("Give a sheet id, or --roll ROLL_NUMBER.", err=True)
        raise typer.Exit(1)
    service = ExtractionService()
    ids = service.find_student(roll) if roll else [sheet_id]
    found = [(i, service.get_record(i)) for i in ids]
    found = [(i, r) for i, r in found if r is not None]
    if not found:
        typer.echo(
            "No stored sheet matches. Sheets whose roll number could not be read at all can be found "
            "by name in the app's Records page."
        )
        raise typer.Exit(1)
    for i, record in found:
        typer.echo(f"  {i}  page {record.source.page_number} of {record.source.filename}")
    if not yes and not typer.confirm(f"Delete these {len(found)} sheet(s) permanently?"):
        raise typer.Exit(1)
    gone = [i for i, _ in found if service.delete_sheet(i)]
    typer.echo(f"Deleted {len(gone)} sheet(s). {NOT_REACHED}")


@app.command()
def purge(
    days: int = typer.Option(None, help="Override storage.retention_days from the config"),
    yes: bool = typer.Option(False, "--yes", help="Do not ask for confirmation"),
) -> None:
    """Delete sheets processed longer ago than the retention period."""
    from bubblesheet.service import ExtractionService

    service = ExtractionService()
    period = days if days is not None else service.cfg.settings.storage.retention_days
    if period is None:
        typer.echo("No retention period set (storage.retention_days is null): nothing deleted.")
        return
    if period < 1:
        typer.echo("The retention period must be at least one day.", err=True)
        raise typer.Exit(1)
    if not yes and not typer.confirm(f"Delete every sheet processed more than {period} days ago?"):
        raise typer.Exit(1)
    gone = service.purge(period)
    typer.echo(f"Deleted {len(gone)} sheet(s) older than {period} days. {NOT_REACHED}")


@app.command()
def stats() -> None:
    """Review rate, failures, common reasons and time per sheet over all stored sheets."""
    from bubblesheet.service import ExtractionService

    numbers = ExtractionService().stats()
    if not numbers["total"]:
        typer.echo("No sheets stored yet.")
        return
    total = numbers["total"]
    typer.echo(
        f"{total} sheets: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in numbers["statuses"].items())
    )
    if numbers["time_ms"]:
        typer.echo(f"Time per sheet: median {numbers['time_ms']['median'] / 1000:.1f} s")
    typer.echo("Most common review reasons:")
    for reason, count in numbers["top_reasons"]:
        typer.echo(f"  {count:4d}  {reason}")


@app.command("export-corrections")
def export_corrections(out: Path = typer.Option(..., "--out", help="CSV file to write")) -> None:
    """Every human correction beside the machine's reading: a labelled set for later improvement."""
    from bubblesheet.service import ExtractionService

    typer.echo(f"Wrote {ExtractionService().export_corrections(out)}")


@app.command()
def evaluate(
    split: str = typer.Option("dev", help="dev, or test for the one final run"),
    final: bool = typer.Option(False, "--final", help="Final test run. Needs the user's approval file"),
    pipeline: PipelineChoice = typer.Option(
        PipelineChoice.full, help="full: the real pipeline. nothing or oracle: checks of the evaluator"
    ),
) -> None:
    """Score a pipeline on a labelled split and write outputs/eval/<run>/."""
    from bubblesheet.config import ConfigError, load_config
    from bubblesheet.evaluation import dummy
    from bubblesheet.evaluation.evaluate import LabelError, NotApproved
    from bubblesheet.evaluation.evaluate import evaluate as run_eval

    try:
        cfg = load_config()
        if pipeline is PipelineChoice.oracle:
            if split != "dev":
                raise NotApproved("The oracle pipeline reads labels, so it only runs on the dev split.")
            run = dummy.make_oracle(cfg)
        elif pipeline is PipelineChoice.nothing:
            run = dummy.nothing
        else:
            from bubblesheet.pipeline.run import Engines
            from bubblesheet.pipeline.run import run as run_pipeline

            engines = Engines(cfg)
            engines.preload()  # time per sheet excludes model loading (MASTER_PROMPT section 7)

            def run(path):
                return run_pipeline(path, cfg, engines)[0].record

        out_dir, summary = run_eval(split, run, pipeline.value, cfg, final=final)
    except (ConfigError, LabelError, NotApproved) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from None

    head = summary["headline"]
    typer.echo(f"Pipeline '{pipeline.value}' on {split}: {head['sheets']} sheets")
    for key in (
        "pages_upright",
        "roll_single_mark",
        "correct_refusal",
        "complete_record",
        "silent_error_of_all",
        "review_rate",
    ):
        typer.echo(f"  {key}: {head[key]}")
    typer.echo(f"Full results: {out_dir / 'summary.md'}")


if __name__ == "__main__":
    app()
