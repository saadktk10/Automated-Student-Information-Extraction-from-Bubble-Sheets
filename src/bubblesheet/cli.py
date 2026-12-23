"""Command line interface. Phase 0 placeholder: commands are added phase by phase."""

import typer

from bubblesheet import __version__

app = typer.Typer(help="Extract student details from bubble sheets.", no_args_is_help=True)


@app.command()
def version() -> None:
    """Print the pipeline version."""
    typer.echo(__version__)


if __name__ == "__main__":
    app()
