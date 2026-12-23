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
