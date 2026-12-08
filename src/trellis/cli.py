"""Thin Typer front end over `trellis.operations`."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

app = typer.Typer(no_args_is_help=True, add_completion=False)

TargetArg = Annotated[Path, typer.Argument(help="Experiment target (a git repository).")]


@app.command()
def start(target: TargetArg) -> None:
    """Start a detached run on TARGET and return once its record exists."""
    raise NotImplementedError


@app.command()
def status(
    target: TargetArg,
    as_json: Annotated[bool, typer.Option("--json", help="Emit the RunStatus model.")] = False,
) -> None:
    """Show the state and latest progress of TARGET's run."""
    raise NotImplementedError


@app.command()
def stop(target: TargetArg) -> None:
    """Stop TARGET's run and restore the target."""
    raise NotImplementedError
