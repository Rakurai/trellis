"""Thin Typer front end over `trellis.operations`."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

import typer

from trellis import operations
from trellis.errors import TrellisError
from trellis.models import CheckResult, RunRecord, RunStatus

app = typer.Typer(no_args_is_help=True, add_completion=False)

TargetArg = Annotated[Path, typer.Argument(help="Experiment target (a git repository).")]


@contextmanager
def _operator_errors() -> Iterator[None]:
    """Show a TrellisError as one line on stderr with a non-zero exit, without a traceback."""
    try:
        yield
    except TrellisError as exc:
        typer.echo(f"trellis: {exc}", err=True)
        raise typer.Exit(code=1) from exc


def _summary(status: RunStatus) -> str:
    lines = [f"run {status.run_id}: {status.state}"]
    if status.halt_code is not None:
        lines.append(f"halt code: {status.halt_code}")
    if status.halt_class is not None:
        lines.append(f"halt class: {status.halt_class}")
    if status.reason is not None:
        lines.append(f"reason: {status.reason}")
    if status.halt_message is not None:
        lines.append(f"halt message: {status.halt_message}")
    lines.append(f"original branch: {status.original_branch}")
    if status.run_branch is not None:
        lines.append(f"run branch: {status.run_branch}")
    if status.progress is not None:
        lines.append(f"phase: {status.progress.phase}")
        lines.append(f"message: {status.progress.message}")
    if status.skipped_records:
        lines.append(f"skipped unreadable records: {', '.join(status.skipped_records)}")
    return "\n".join(lines)


def _echo_recovery(record: RunRecord) -> None:
    """Tell the operator what the launch cleared or skipped on the way."""
    if record.cleared_lock is not None:
        holder = record.cleared_lock.run_id
        named = f"run {holder}" if holder is not None else "no run"
        typer.echo(f"cleared stale lock held by {named}")
    if record.skipped_records:
        typer.echo(f"skipped unreadable records: {', '.join(record.skipped_records)}")


@app.command()
def start(target: TargetArg) -> None:
    """Start a detached run on TARGET and return once its record exists."""
    with _operator_errors():
        record = operations.start_run(target)
    _echo_recovery(record)
    typer.echo(f"started run {record.run_id}")


@app.command()
def restart(target: TargetArg) -> None:
    """Start a new run on TARGET after its latest run halted or was stopped."""
    with _operator_errors():
        record = operations.restart_run(target)
    _echo_recovery(record)
    typer.echo(f"restarted run {record.previous_run_id} as run {record.run_id}")


@app.command()
def status(
    target: TargetArg,
    as_json: Annotated[bool, typer.Option("--json", help="Emit the RunStatus model.")] = False,
) -> None:
    """Show the state and latest progress of TARGET's run."""
    with _operator_errors():
        report = operations.get_status(target)
    if report is None:
        typer.echo(f"no runs recorded for {target}")
    elif as_json:
        typer.echo(report.model_dump_json(indent=2))
    else:
        typer.echo(_summary(report))


@app.command()
def stop(target: TargetArg) -> None:
    """Stop TARGET's run and restore the target."""
    with _operator_errors():
        report = operations.stop_run(target)
    typer.echo(f"run {report.run_id}: {report.state}")
    if report.state != "stopped":
        typer.echo("the run had already ended; it was left as it was")


@app.command()
def follow(
    target: TargetArg,
    as_json: Annotated[bool, typer.Option("--json", help="Emit one ProgressEvent per line.")] = False,
) -> None:
    """Print TARGET's run progress as it arrives; exit when the run ends."""
    try:
        with _operator_errors():
            for event in operations.follow_run(target):
                typer.echo(
                    event.model_dump_json() if as_json else f"{event.phase}: {event.message}"
                )
            if not as_json:
                report = operations.get_status(target)
                if report is not None:
                    if report.halt_message is not None:
                        typer.echo(f"halt message: {report.halt_message}")
                    typer.echo(f"run {report.run_id}: {report.state}")
    except KeyboardInterrupt:
        raise typer.Exit(code=0) from None


@app.command()
def check(
    as_json: Annotated[bool, typer.Option("--json", help="Emit the report as JSON.")] = False,
    timeout: Annotated[
        float, typer.Option("--timeout", help="Seconds allowed per request.")
    ] = operations.CHECK_TIMEOUT_SECONDS,
) -> None:
    """Check ComfyUI and both endpoint tiers; exit non-zero when any fails."""
    report = operations.check_resources(timeout)
    if as_json:
        typer.echo(report.model_dump_json())
    else:
        for result in report.results:
            typer.echo(_check_line(result))
    if not report.ok:
        raise typer.Exit(code=1)


def _check_line(result: CheckResult) -> str:
    if result.status == "ok":
        return f"{result.resource}: ok"
    details = [d for d in (result.reason, result.http_status_class, result.variable) if d]
    return f"{result.resource}: failed ({', '.join(details)})"
