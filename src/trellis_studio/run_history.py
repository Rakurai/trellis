"""Reading an Optimus target's recorded runs and experiments, read-only, on explicit refs and commit ids.

A run is the branch `clo/experiments/<run id>`. An experiment is a commit reachable from that branch whose message
states `CLO-Run` (that run), `CLO-Experiment` and `CLO-Outcome`. The lines sit before a fenced block, so Git's trailer
parser does not see them; they are read from the whole message. This module only runs read-only plumbing, never checks
out, never touches `HEAD`, the index or the working tree, and never picks a run for the caller. It is reached only
through the project-store boundary.

A run's baseline is told apart from its experiments by what the producer wrote. A measured baseline states
`CLO-Baseline: measured` and this run, and no experiment, outcome or output-directory line; its media sit in the
run's `baseline` directory. The older producer's run start is a commit with the exact subject `clo: start run <run>`
and no `CLO-` line: it measured nothing and has no image. A subject without the marker is never read as a baseline.
"""

import hashlib
import math
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

from pydantic import BaseModel, Field

from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.git_support import git_command, git_environment
from trellis_studio.retained_image import (
    AvailableImage,
    ExperimentImage,
    ImageUnavailableReason,
    OutputSlot,
    OutputStatus,
    RecordedLocation,
    read_image,
    read_outputs,
    unavailable,
)

RUN_BRANCH_PREFIX = "clo/experiments/"
_REFS = f"refs/heads/{RUN_BRANCH_PREFIX}"
_COMMIT = re.compile(r"[0-9a-f]{40}")
_FIELD = re.compile(
    r"^(CLO-Run|CLO-Experiment|CLO-Outcome|CLO-Output-Dir|CLO-Baseline|CLO-Primary-Metric|CLO-Primary-After"
    r"|CLO-Abandoned):[ \t]*(\S.*?)[ \t]*$",
    re.MULTILINE,
)
_IDENTITY_FIELDS = ("CLO-Run", "CLO-Experiment", "CLO-Outcome", "CLO-Output-Dir")
_NUMBER = re.compile(r"-?\d+(\.\d+)?([eE][-+]?\d+)?")
_REASON = re.compile(r"[a-z][a-z0-9_]{0,63}")
UNRECOGNIZED_REASON = "unrecognized"
BASELINE_DIRECTORY = "baseline"
MEASURED_MARKER = "measured"
_RECORD_END = "\x1e"
_FIELD_SEPARATOR = "\x1f"


class ExperimentEntry(BaseModel):
    commit: str
    experiment: str
    outcome: str


class MeasuredBaseline(BaseModel):
    status: Literal["measured"] = "measured"
    commit: str
    primary_metric: str | None
    primary_value: float | None
    """None when the record states `N/A` or no usable number: an absence, never zero."""


class UnmeasuredStart(BaseModel):
    status: Literal["unmeasured_start"] = "unmeasured_start"
    commit: str


class BaselineNotRecorded(BaseModel):
    status: Literal["not_recorded"] = "not_recorded"


RunBaseline = Annotated[MeasuredBaseline | UnmeasuredStart | BaselineNotRecorded, Field(discriminator="status")]


class RunView(BaseModel):
    id: str
    branch: str
    baseline: RunBaseline
    experiments: list[ExperimentEntry]


class RunList(BaseModel):
    runs: list[RunView]


class RunReference(BaseModel):
    id: str
    branch: str


class ExperimentOutput(BaseModel):
    """One output slot of the record's manifest: the producer's identity, its status label as stated, and its own
    image. Nothing else the producer wrote about the slot is carried."""

    replica: int
    node: str
    index: int
    result: OutputStatus
    image: ExperimentImage


class Abandonment(BaseModel):
    reason: str
    """The record's `CLO-Abandoned` token, or `unrecognized` when the line is not a plain token. Free text never
    passes through."""


class ExperimentView(BaseModel):
    run: RunReference
    commit: str
    experiment: str
    outcome: str
    abandonment: Abandonment | None
    """Why the record was abandoned. Separate from `image`: an abandoned record with no media still has both."""
    image: ExperimentImage
    """The image of a record with one output slot. A record with several has no single image, so it is unavailable
    and each slot's own image is in `outputs`."""
    outputs: list[ExperimentOutput]


class BaselineView(BaseModel):
    """A run's measured baseline in the shape of an experiment, with the same image and output-slot unions."""

    run: RunReference
    commit: str
    primary_metric: str | None
    primary_value: float | None
    image: ExperimentImage
    outputs: list[ExperimentOutput]


@dataclass(frozen=True)
class _Run:
    name: str
    branch: str

    @property
    def id(self) -> str:
        return "r" + hashlib.sha256(self.name.encode()).hexdigest()[:24]


def _git(project: Path, *args: str) -> bytes:
    command = git_command(project, *args)
    command.insert(1, "--no-optional-locks")
    result = subprocess.run(command, env=git_environment(), capture_output=True)
    if result.returncode != 0:
        raise StudioError(ErrorKind.NOT_A_TRELLIS_PROJECT, "The repository's runs cannot be read.")
    return result.stdout


def _runs(project: Path) -> list[_Run]:
    listing = _git(project, "for-each-ref", "--format=%(refname)", _REFS).decode(errors="replace")
    return sorted(
        (_Run(ref.removeprefix(_REFS), ref.removeprefix("refs/heads/")) for ref in listing.splitlines() if ref),
        key=lambda run: run.branch,
    )


@dataclass(frozen=True)
class _Record:
    entry: ExperimentEntry
    location: RecordedLocation
    abandonment: Abandonment | None


@dataclass(frozen=True)
class _Baseline:
    commit: str
    primary_metric: str | None
    primary_value: float | None


@dataclass(frozen=True)
class _History:
    """What one pinned tip of a run's branch records: its measured baseline or unmeasured start, and its
    experiments oldest first."""

    baseline: _Baseline | None
    start: str | None
    records: list[_Record]


def _number(text: str | None) -> float | None:
    """The finite number a trailer states, or None for `N/A`, a missing line or anything else."""
    if text is None or _NUMBER.fullmatch(text) is None:
        return None
    value = float(text)
    return value if math.isfinite(value) else None


def _abandonment(stated: dict[str, list[str]]) -> Abandonment | None:
    if stated.get("CLO-Outcome", [""])[0] != "abandoned":
        return None
    reasons = set(stated.get("CLO-Abandoned", []))
    reason = next(iter(reasons)) if len(reasons) == 1 else UNRECOGNIZED_REASON
    return Abandonment(reason=reason if _REASON.fullmatch(reason) else UNRECOGNIZED_REASON)


def _history(project: Path, run: _Run) -> _History:
    """The run's baseline and experiments, reachable from one pinned tip of its branch and stating this run.

    The branch is resolved to a commit once and the log read from that commit, so the listing and each record's
    message come from the same state even if the branch moves meanwhile.
    """
    tip = _git(project, "rev-parse", "--verify", f"refs/heads/{run.branch}^{{commit}}").decode().strip()
    format_ = f"--format=%H{_FIELD_SEPARATOR}%B{_RECORD_END}"
    log = _git(project, "log", "--reverse", format_, tip, "--").decode(errors="replace")
    found: list[_Record] = []
    baseline: _Baseline | None = None
    start: str | None = None
    for record in log.split(_RECORD_END):
        commit, _, message = record.strip("\n").partition(_FIELD_SEPARATOR)
        if not _COMMIT.fullmatch(commit):
            continue
        stated: dict[str, list[str]] = {}
        for key, value in _FIELD.findall(message):
            stated.setdefault(key, []).append(value)
        if not stated and message.strip() == f"clo: start run {run.name}":
            start = start or commit
            continue
        # Prose can repeat a line that looks like a trailer; a record whose identity lines disagree with
        # themselves attributes nothing.
        ambiguous = any(len(set(stated.get(key, []))) > 1 for key in _IDENTITY_FIELDS)
        if stated.get("CLO-Run", [""])[0] != run.name:
            continue
        if "CLO-Experiment" in stated and "CLO-Outcome" in stated:
            experiment = stated["CLO-Experiment"][0]
            location = RecordedLocation(
                run=run.name,
                experiment=experiment,
                output_dir=stated["CLO-Output-Dir"][0] if "CLO-Output-Dir" in stated else None,
                ambiguous=ambiguous,
            )
            entry = ExperimentEntry(commit=commit, experiment=experiment, outcome=stated["CLO-Outcome"][0])
            found.append(_Record(entry, location, _abandonment(stated)))
        elif (
            baseline is None
            and set(stated.get("CLO-Baseline", [])) == {MEASURED_MARKER}
            and not any(key in stated for key in ("CLO-Experiment", "CLO-Outcome", "CLO-Output-Dir"))
            and len(set(stated["CLO-Run"])) == 1
        ):
            metrics, values = set(stated.get("CLO-Primary-Metric", [])), set(stated.get("CLO-Primary-After", []))
            baseline = _Baseline(
                commit,
                next(iter(metrics)) if len(metrics) == 1 else None,
                _number(next(iter(values))) if len(values) == 1 else None,
            )
    return _History(baseline, start, found)


def _experiments(project: Path, run: _Run) -> list[ExperimentEntry]:
    return [record.entry for record in _history(project, run).records]


def _baseline_view(history: _History) -> MeasuredBaseline | UnmeasuredStart | BaselineNotRecorded:
    if history.baseline is not None:
        return MeasuredBaseline(
            commit=history.baseline.commit,
            primary_metric=history.baseline.primary_metric,
            primary_value=history.baseline.primary_value,
        )
    if history.start is not None:
        return UnmeasuredStart(commit=history.start)
    return BaselineNotRecorded()


def _is_recorded(history: _History) -> bool:
    """A run with a measured baseline or an experiment is history; an unmeasured start alone is not."""
    return history.baseline is not None or bool(history.records)


def has_recorded_run(project: Path) -> bool:
    return any(_is_recorded(_history(project, run)) for run in _runs(project))


def list_runs(project: Path) -> RunList:
    listed: list[RunView] = []
    for run in _runs(project):
        history = _history(project, run)
        if _is_recorded(history):
            listed.append(
                RunView(
                    id=run.id,
                    branch=run.branch,
                    baseline=_baseline_view(history),
                    experiments=[record.entry for record in history.records],
                )
            )
    return RunList(runs=listed)


def _run(project: Path, run_id: str) -> _Run:
    run = next((run for run in _runs(project) if run.id == run_id), None)
    if run is None:
        raise StudioError(ErrorKind.RUN_NOT_FOUND, "There is no run with that identifier.")
    return run


def _find(project: Path, run_id: str, commit: str) -> tuple[_Run, _Record]:
    run = _run(project, run_id)
    record = next((record for record in _history(project, run).records if record.entry.commit == commit), None)
    if record is None:
        raise StudioError(ErrorKind.EXPERIMENT_NOT_FOUND, "That run records no experiment with that commit.")
    return run, record


def _image_url(run: _Run, commit: str) -> str:
    return f"/api/project/runs/{run.id}/experiments/{commit}/image"


def _output_url(run: _Run, commit: str, slot: OutputSlot) -> str:
    node = quote(slot.node, safe="")
    return f"/api/project/runs/{run.id}/experiments/{commit}/outputs/{slot.replica}/{node}/{slot.index}/image"


def _baseline_image_url(run: _Run) -> str:
    return f"/api/project/runs/{run.id}/baseline/image"


def _baseline_output_url(run: _Run, slot: OutputSlot) -> str:
    node = quote(slot.node, safe="")
    return f"/api/project/runs/{run.id}/baseline/outputs/{slot.replica}/{node}/{slot.index}/image"


def _shown(content: bytes | ImageUnavailableReason, url: str) -> ExperimentImage:
    return unavailable(content) if isinstance(content, ImageUnavailableReason) else AvailableImage(url=url)


def _shown_outputs(
    slots: list[OutputSlot] | ImageUnavailableReason, image_url: str, output_url: Callable[[OutputSlot], str]
) -> tuple[ExperimentImage, list[ExperimentOutput]]:
    """The single image and the per-slot outputs of a record's verified slots."""
    if isinstance(slots, ImageUnavailableReason):
        return unavailable(slots), []
    if len(slots) == 1:
        image = _shown(slots[0].content, image_url)
    else:
        image = unavailable(ImageUnavailableReason.UNSUPPORTED_LAYOUT)
    # A record with one slot shows that slot under its single-image link, so `outputs[0].image` is `image`.
    outputs = [
        ExperimentOutput(
            replica=slot.replica,
            node=slot.node,
            index=slot.index,
            result=slot.status,
            image=image if len(slots) == 1 else _shown(slot.content, output_url(slot)),
        )
        for slot in slots
    ]
    return image, outputs


def _verified(slots: list[OutputSlot] | ImageUnavailableReason, replica: int, node: str, index: int) -> bytes:
    """The bytes of the one slot that verifies under this key, or output_not_found. A corrupt neighbor that reports
    the same replica, node and index never hides a slot that verifies, because only an owned identity verifies and
    an owned identity is stated once per replica; a key only unverifiable slots share answers not found, and no
    other slot's bytes ever stand in."""
    verified = (
        []
        if isinstance(slots, ImageUnavailableReason)
        else [
            slot.content
            for slot in slots
            if (slot.replica, slot.node, slot.index) == (replica, node, index) and isinstance(slot.content, bytes)
        ]
    )
    if len(verified) != 1:
        raise StudioError(ErrorKind.OUTPUT_NOT_FOUND, "That record has no such output to show.")
    return verified[0]


def read_experiment(project: Path, run_id: str, commit: str) -> ExperimentView:
    run, record = _find(project, run_id, commit)
    image, outputs = _shown_outputs(
        read_outputs(project, record.location),
        _image_url(run, commit),
        lambda slot: _output_url(run, commit, slot),
    )
    return ExperimentView(
        run=RunReference(id=run.id, branch=run.branch),
        commit=record.entry.commit,
        experiment=record.entry.experiment,
        outcome=record.entry.outcome,
        abandonment=record.abandonment,
        image=image,
        outputs=outputs,
    )


def read_experiment_image(project: Path, run_id: str, commit: str) -> bytes:
    """The PNG bytes of a one-slot experiment, or output_not_found when it has no single verified image."""
    _, record = _find(project, run_id, commit)
    content = read_image(project, record.location)
    if isinstance(content, ImageUnavailableReason):
        raise StudioError(ErrorKind.OUTPUT_NOT_FOUND, "That experiment has no image to show.")
    return content


def read_experiment_output(project: Path, run_id: str, commit: str, replica: int, node: str, index: int) -> bytes:
    """The PNG bytes of one output slot, verified again now, or output_not_found."""
    _, record = _find(project, run_id, commit)
    return _verified(read_outputs(project, record.location), replica, node, index)


def _measured(project: Path, run_id: str) -> tuple[_Run, _Baseline, RecordedLocation]:
    """The run and its measured baseline with the one location its media may be read from: the run's `baseline`
    directory, claimed under the identity `baseline`. A run without a measured baseline has none."""
    run = _run(project, run_id)
    baseline = _history(project, run).baseline
    if baseline is None:
        raise StudioError(ErrorKind.BASELINE_NOT_FOUND, "That run records no measured baseline.")
    location = RecordedLocation(
        run=run.name,
        experiment=BASELINE_DIRECTORY,
        output_dir=f"{run.name}/{BASELINE_DIRECTORY}",
        ambiguous=False,
    )
    return run, baseline, location


def read_baseline(project: Path, run_id: str) -> BaselineView:
    run, baseline, location = _measured(project, run_id)
    image, outputs = _shown_outputs(
        read_outputs(project, location), _baseline_image_url(run), lambda slot: _baseline_output_url(run, slot)
    )
    return BaselineView(
        run=RunReference(id=run.id, branch=run.branch),
        commit=baseline.commit,
        primary_metric=baseline.primary_metric,
        primary_value=baseline.primary_value,
        image=image,
        outputs=outputs,
    )


def read_baseline_image(project: Path, run_id: str) -> bytes:
    """The PNG bytes of a one-slot baseline, or output_not_found when it has no single verified image."""
    _, _, location = _measured(project, run_id)
    content = read_image(project, location)
    if isinstance(content, ImageUnavailableReason):
        raise StudioError(ErrorKind.OUTPUT_NOT_FOUND, "That baseline has no image to show.")
    return content


def read_baseline_output(project: Path, run_id: str, replica: int, node: str, index: int) -> bytes:
    """The PNG bytes of one baseline output slot, verified again now, or output_not_found."""
    _, _, location = _measured(project, run_id)
    return _verified(read_outputs(project, location), replica, node, index)
