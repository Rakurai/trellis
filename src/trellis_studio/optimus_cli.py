"""The one reader of a project's recorded runs: the installed Optimus read commands, run read-only.

    clo runs -d PROJECT -o json
    clo history --run RUN -d PROJECT -o json
    clo show EXPERIMENT --run RUN -d PROJECT -o json

`clo` is resolved on `PATH`. Each call is bounded in time and output, runs in the caller's thread (the project store
moves it off the event loop) and reports a failure as a `StudioError` that names no path. Nothing else of the
producer's, no run branch and no commit message, is read: what the commands state is the record. Exit status 1 is the
CLI's answer for an absent run or experiment; any other failure, or output that does not fit the models below, is an
unreadable project.
"""

import subprocess
import threading
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.git_support import git_environment

COMMAND = "clo"
TIMEOUT_SECONDS = 60.0
MAX_OUTPUT_BYTES = 16 * 1024 * 1024
"""The largest answer read from one command. `show` carries a whole diff, so this is well above any ordinary one."""
_ABSENT = 1

Number = Annotated[float, Field(strict=True, allow_inf_nan=False)]
Commit = Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]


class _Stated(BaseModel):
    model_config = ConfigDict(extra="ignore")


class CliBaseline(_Stated):
    commit_sha: Commit
    primary_metric: str | None = None
    primary_score: Number | None = None
    metrics: dict[str, Number] = {}
    evidence_ref: str | None = None


class CliRun(_Stated):
    run_id: str
    ref: str
    baseline: CliBaseline | None = None


class CliRecord(_Stated):
    """One experiment of `clo history`. A hypothesis, lesson or abandon reason the record lacks is absent or empty."""

    experiment_id: str
    outcome: str
    commit_sha: Commit
    eligible: bool | None = None
    hypothesis: str | None = None
    lesson: str | None = None
    metrics_before: dict[str, Number] = {}
    metrics_after: dict[str, Number] = {}
    measured_parent: str | None = None
    output_subpath: str | None = None
    constraints: dict[str, str] = {}
    evidence_ref: str | None = None
    abandon_reason: str | None = None


class CliShown(_Stated):
    """What `clo show` adds to the record: the paths and Git patch from the measured parent. Both are absent when the
    parent is unresolved, and an empty change has no patch. `commit_sha` and `measured_parent` identify the record the
    answer is about, so a caller can tell an answer for another commit."""

    commit_sha: Commit | None = None
    measured_parent: str | None = None
    changed_paths: list[str] | None = None
    diff: str | None = None


class DiffTooLarge(Exception):
    """`clo show` answered with more than the bound allows, so its diff is not read."""


def _unreadable() -> StudioError:
    return StudioError(ErrorKind.NOT_A_TRELLIS_PROJECT, "The repository's runs cannot be read.")


def _call(project: Path, *arguments: str) -> bytes | None:
    """The command's stdout, or None when it exits 1. Raises `DiffTooLarge` past the output bound."""
    command = [COMMAND, *arguments, "-d", str(project), "-o", "json"]
    try:
        process = subprocess.Popen(
            command, env=git_environment(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
        )
    except OSError as error:
        raise _unreadable() from error
    assert process.stdout is not None
    timer = threading.Timer(TIMEOUT_SECONDS, process.kill)
    timer.start()
    try:
        output = process.stdout.read(MAX_OUTPUT_BYTES + 1)
        if len(output) > MAX_OUTPUT_BYTES:
            process.kill()
            process.wait()
            raise DiffTooLarge
        status = process.wait()
    finally:
        timer.cancel()
        process.stdout.close()
    if status == _ABSENT:
        return None
    if status != 0:
        raise _unreadable()
    return output


def _parse[T](adapter: TypeAdapter[T], output: bytes) -> T:
    try:
        return adapter.validate_json(output)
    except ValidationError as error:
        raise _unreadable() from error


_RUNS = TypeAdapter(list[CliRun])
_HISTORY = TypeAdapter(list[CliRecord])
_SHOWN = TypeAdapter(CliShown)


def read_runs(project: Path) -> list[CliRun]:
    try:
        output = _call(project, "runs")
    except DiffTooLarge as error:
        raise _unreadable() from error
    if output is None:
        raise _unreadable()
    return _parse(_RUNS, output)


def read_history(project: Path, run_id: str) -> list[CliRecord] | None:
    """The run's experiments, oldest first, or None when the CLI has no such run."""
    if run_id.startswith("-"):
        return None
    try:
        output = _call(project, "history", "--run", run_id)
    except DiffTooLarge as error:
        raise _unreadable() from error
    return None if output is None else _parse(_HISTORY, output)


def read_shown(project: Path, run_id: str, experiment_id: str) -> CliShown | DiffTooLarge:
    """`show`'s paths and patch for one experiment, or `DiffTooLarge` when the answer is past the bound."""
    if run_id.startswith("-") or experiment_id.startswith("-"):
        raise _unreadable()
    try:
        output = _call(project, "show", experiment_id, "--run", run_id)
    except DiffTooLarge as error:
        return error
    if output is None:
        raise _unreadable()
    return _parse(_SHOWN, output)
