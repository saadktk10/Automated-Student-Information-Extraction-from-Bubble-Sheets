"""Command line interface. Commands are added phase by phase.

`evaluate` scores the real pipeline (`full`, built up phase by phase) or a stand-in that checks the
evaluator itself (`nothing`, `oracle`).
"""

from __future__ import annotations

from enum import StrEnum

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
