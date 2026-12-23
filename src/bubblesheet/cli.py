"""Command line interface. Commands are added phase by phase.

Phase 1 has `evaluate`, which scores a stand-in pipeline until the real one exists.
"""

from __future__ import annotations

from enum import StrEnum

import typer

from bubblesheet import __version__

app = typer.Typer(help="Extract student details from bubble sheets.", no_args_is_help=True)


class PipelineChoice(StrEnum):
    nothing = "nothing"
    oracle = "oracle"


@app.command()
def version() -> None:
    """Print the pipeline version."""
    typer.echo(__version__)


@app.command()
def evaluate(
    split: str = typer.Option("dev", help="dev, or test for the one final run"),
    final: bool = typer.Option(False, "--final", help="Final test run. Needs the user's approval file"),
    pipeline: PipelineChoice = typer.Option(
        PipelineChoice.nothing, help="Stand-in pipeline until the real one exists (Phase 1)"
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
        else:
            run = dummy.nothing
        out_dir, summary = run_eval(split, run, pipeline.value, cfg, final=final)
    except (ConfigError, LabelError, NotApproved) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from None

    head = summary["headline"]
    typer.echo(f"Pipeline '{pipeline.value}' on {split}: {head['sheets']} sheets")
    for key in (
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
