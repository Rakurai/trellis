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
import json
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
    OutputEvidence,
    OutputSlot,
    OutputStatus,
    RecordedLocation,
    RecordedManifest,
    read_image,
    read_manifest,
    read_outputs,
    unavailable,
)
from trellis_studio.workflow_sources import (
    MAX_SOURCE_BYTES,
    SOURCE_PATHS,
    SourceMissing,
    SourceUnreadable,
    WorkflowChange,
    summarize_edits,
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
_PARENT = re.compile(r"^CLO-Measured-Parent:[ \t]*(\S.*?)[ \t]*$", re.MULTILINE)
_EVIDENCE = re.compile(r"^CLO-Evidence:[ \t]*(\S.*?)[ \t]*$", re.MULTILINE)
_CONSTRAINT_PREFIX = "CLO-Constraint:"
_CONSTRAINT_STATUSES = ("passed", "failed", "unverified")
_METRICS_BLOCK = re.compile(r"```clo-metrics\s*\n(.*?)\n```", re.DOTALL)
_EVIDENCE_LIMIT = 500
MAX_DIFF_BYTES = 1_048_576
"""The largest raw diff the comparison shows: 1 MiB, four times one workflow source's limit, so any pair of ordinary
sources fits. A larger diff is reported as `diff_too_large`, never clipped."""
_NUMBER = re.compile(r"-?\d+(\.\d+)?([eE][-+]?\d+)?")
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
    """One output slot of the record's manifest: the producer's identity, its status label as stated, its own image
    and the evidence the manifest records for it."""

    replica: int
    node: str
    index: int
    result: OutputStatus
    image: ExperimentImage
    evidence: OutputEvidence
    """What the manifest records for the slot, whether or not its image can be shown."""


class Abandonment(BaseModel):
    reason: str | None
    """The text of the record's `CLO-Abandoned` line exactly as stated, or None when the record states none. Lines
    that differ are all kept, one per line."""


class ExperimentView(BaseModel):
    run: RunReference
    commit: str
    experiment: str
    outcome: str
    abandonment: Abandonment | None
    """Why the record was abandoned. Separate from `image`: an abandoned record with no media still has both."""
    message: str
    """The record's full commit text as stored, with its hypothesis, change, lesson and any abandonment note."""
    manifest: RecordedManifest | None
    """What the record's manifest states about the whole result, or None when its output location is not readable."""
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


def _git_bounded(project: Path, limit: int, *args: str) -> bytes | None:
    """Git's output when it fits `limit` bytes, None when it does not. At most `limit + 1` bytes are ever buffered:
    Git is stopped as soon as the output passes the limit."""
    command = git_command(project, *args)
    command.insert(1, "--no-optional-locks")
    with subprocess.Popen(
        command, env=git_environment(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as process:
        assert process.stdout is not None
        output = process.stdout.read(limit + 1)
        if len(output) > limit:
            process.kill()
            return None
        if process.wait() != 0:
            raise StudioError(ErrorKind.NOT_A_TRELLIS_PROJECT, "The repository's runs cannot be read.")
    return output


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
    constraints: tuple[tuple[str, str], ...] = ()
    """The record's `CLO-Constraint` lines in recorded order, one entry per name, its last status."""
    parents: tuple[str, ...] = ()
    """Every `CLO-Measured-Parent` value the record states, valid or not."""
    evidence: str | None = None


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
    reasons = list(dict.fromkeys(stated.get("CLO-Abandoned", [])))
    return Abandonment(reason="\n".join(reasons) if reasons else None)


def _constraints(message: str) -> tuple[tuple[str, str], ...]:
    """The producer's reading of `CLO-Constraint: <name>=<status>`: a status outside the closed set reads as
    `unverified`, a line without a name is ignored, and a repeated name keeps its first position and last status."""
    found: dict[str, str] = {}
    for line in message.splitlines()[1:]:
        if not line.startswith(_CONSTRAINT_PREFIX):
            continue
        name, separator, status = line.removeprefix(_CONSTRAINT_PREFIX).strip().partition("=")
        name, status = name.strip(), status.strip()
        if separator and name:
            found[name] = status if status in _CONSTRAINT_STATUSES else "unverified"
    return tuple(found.items())


def _evidence(message: str) -> str | None:
    stated = set(_EVIDENCE.findall(message))
    return next(iter(stated))[:_EVIDENCE_LIMIT] if len(stated) == 1 else None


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
            found.append(
                _Record(
                    entry,
                    location,
                    _abandonment(stated),
                    _constraints(message),
                    tuple(_PARENT.findall(message)),
                    _evidence(message),
                )
            )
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
            evidence=slot.evidence,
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
        message=_message(project, record.entry.commit),
        manifest=read_manifest(project, record.location),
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


BaseKind = Literal["experiment", "baseline", "start"]
ConstraintStatus = Literal["passed", "failed", "unverified"]


class MeasuredParent(BaseModel):
    """The automatic base: named by a valid `CLO-Measured-Parent` trailer (`recorded`) or derived as the producer
    derives it (`derived`)."""

    status: Literal["measured_parent"] = "measured_parent"
    run: RunReference
    commit: str
    experiment: str | None
    kind: BaseKind
    basis: Literal["recorded", "derived"]


class SelectedBase(BaseModel):
    status: Literal["selected"] = "selected"
    run: RunReference
    commit: str
    experiment: str | None
    kind: BaseKind


class BaseUnavailable(BaseModel):
    status: Literal["unavailable"] = "unavailable"
    reason: Literal["no_measured_parent", "unresolved_parent"]


ComparisonBase = Annotated[MeasuredParent | SelectedBase | BaseUnavailable, Field(discriminator="status")]


class EditsAvailable(BaseModel):
    status: Literal["available"] = "available"
    changes: list[WorkflowChange]


class EditsUnavailable(BaseModel):
    status: Literal["unavailable"] = "unavailable"
    reason: Literal["base_missing", "source_missing", "source_unreadable"]


ComparisonEdits = Annotated[EditsAvailable | EditsUnavailable, Field(discriminator="status")]


class DiffAvailable(BaseModel):
    status: Literal["available"] = "available"
    text: str
    """Unified diff of `surfaces/` and `template.json`, at most `MAX_DIFF_BYTES`; empty when the two revisions state
    the same sources. A larger diff is `DiffUnavailable` with `diff_too_large`."""


class DiffUnavailable(BaseModel):
    status: Literal["unavailable"] = "unavailable"
    reason: Literal["base_missing", "diff_too_large"] = "base_missing"


ComparisonDiff = Annotated[DiffAvailable | DiffUnavailable, Field(discriminator="status")]


class MeasureTaken(BaseModel):
    status: Literal["measured"] = "measured"
    value: float


class MeasureUnavailable(BaseModel):
    status: Literal["unavailable"] = "unavailable"


MeasureSide = Annotated[MeasureTaken | MeasureUnavailable, Field(discriminator="status")]


class Measure(BaseModel):
    name: str
    selected: MeasureSide
    base: MeasureSide


class ConstraintCheck(BaseModel):
    name: str
    status: ConstraintStatus


class ComparedRecord(BaseModel):
    commit: str
    experiment: str


class ComparisonView(BaseModel):
    """One experiment against its comparison base, from the project's Git records alone. Nothing here is commit
    prose: no hypothesis, change or lesson text passes through."""

    selected: ComparedRecord
    base: ComparisonBase
    edits: ComparisonEdits
    diff: ComparisonDiff
    measures: list[Measure]
    checks: list[ConstraintCheck]
    evidence_ref: str | None


@dataclass(frozen=True)
class _Anchor:
    run: _Run
    commit: str
    experiment: str | None
    kind: BaseKind


_UNRESOLVED = BaseUnavailable(reason="unresolved_parent")
_NO_PARENT = BaseUnavailable(reason="no_measured_parent")


def _record_anchor(run: _Run, record: _Record) -> _Anchor:
    return _Anchor(run, record.entry.commit, record.entry.experiment, "experiment")


def _recorded_parent(run: _Run, history: _History, index: int, record: _Record) -> _Anchor | BaseUnavailable:
    """The base a record's `CLO-Measured-Parent` lines name. Exactly one distinct valid commit that is the run's
    measured baseline or an earlier experiment of the run resolves; anything else is unresolved."""
    named = {parent for parent in record.parents if _COMMIT.fullmatch(parent)}
    if len(named) != 1:
        return _UNRESOLVED
    commit = next(iter(named))
    if history.baseline is not None and history.baseline.commit == commit:
        return _Anchor(run, commit, None, "baseline")
    earlier = next((item for item in history.records[:index] if item.entry.commit == commit), None)
    if earlier is None or earlier.location.ambiguous:
        return _UNRESOLVED
    return _record_anchor(run, earlier)


def _derived_parent(run: _Run, history: _History, index: int) -> _Anchor | BaseUnavailable:
    """The producer's `derive_measured_parent`: the latest preceding success whose constraints all read `passed`,
    else the run's measured baseline. A preceding record whose identity lines disagree cannot be classed, so it
    leaves the parent unresolved instead of being skipped."""
    for earlier in reversed(history.records[:index]):
        if earlier.location.ambiguous:
            return _UNRESOLVED
        if earlier.entry.outcome == "success" and all(status == "passed" for _, status in earlier.constraints):
            return _record_anchor(run, earlier)
    if history.baseline is not None:
        return _Anchor(run, history.baseline.commit, None, "baseline")
    return _NO_PARENT


def _locate(histories: list[tuple[_Run, _History]], commit: str) -> _Anchor | None:
    """The recorded commit of any run in the project, as the kind of record it is."""
    for run, history in histories:
        if history.baseline is not None and history.baseline.commit == commit:
            return _Anchor(run, commit, None, "baseline")
        if history.start == commit:
            return _Anchor(run, commit, None, "start")
        record = next((item for item in history.records if item.entry.commit == commit), None)
        if record is not None:
            return _record_anchor(run, record)
    return None


def _source_blobs(project: Path, commit: str) -> dict[str, bytes | None]:
    """The workflow sources of a commit's own tree, by path, None where the tree lacks one. Only regular files within
    the byte limit are read, by object id from the pinned commit, so no link is followed and no filter runs."""
    listing = _git(project, "ls-tree", "-z", "--long", commit, "--", *SOURCE_PATHS)
    found: dict[str, bytes | None] = dict.fromkeys(SOURCE_PATHS)
    for entry in listing.decode(errors="replace").split("\0"):
        if not entry:
            continue
        meta, _, path = entry.partition("\t")
        fields = meta.split()
        if path not in found:
            continue
        if len(fields) != 4 or fields[0] not in ("100644", "100755") or fields[1] != "blob":
            raise SourceUnreadable
        if not fields[3].isdigit() or int(fields[3]) > MAX_SOURCE_BYTES:
            raise SourceUnreadable
        found[path] = _git(project, "cat-file", "blob", fields[2])
    return found


def _edits(project: Path, base: str, selected: str) -> ComparisonEdits:
    try:
        return EditsAvailable(changes=summarize_edits(_source_blobs(project, base), _source_blobs(project, selected)))
    except SourceMissing:
        return EditsUnavailable(reason="source_missing")
    except SourceUnreadable:
        return EditsUnavailable(reason="source_unreadable")


def _diff(project: Path, base: str, selected: str) -> DiffAvailable | DiffUnavailable:
    text = _git_bounded(
        project,
        MAX_DIFF_BYTES,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--no-renames",
        base,
        selected,
        "--",
        "surfaces/",
        "template.json",
    )
    if text is None:
        return DiffUnavailable(reason="diff_too_large")
    return DiffAvailable(text=text.decode(errors="replace"))


def _message(project: Path, commit: str) -> str:
    return _git(project, "log", "-1", "--format=%B", commit, "--").decode(errors="replace")


def _finite(value: object) -> float | None:
    """The finite number a JSON entry states. A boolean, text, a container, an infinity or an integer too large for a
    float is no measure."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _vector(message: str) -> dict[str, float | None]:
    """The record's own measures by name: the fenced block's `metrics_after`, with the primary metric's name and value
    from its trailers. A name with no valid finite value maps to None, whatever its neighbours state; a block that
    cannot be read at all, or one whose `metrics_after` is not an object, names nothing."""
    measures: dict[str, float | None] = {}
    block = _METRICS_BLOCK.search(message)
    if block is not None:
        try:
            document = json.loads(block.group(1))
        except (ValueError, RecursionError):
            document = None
        after = document.get("metrics_after") if isinstance(document, dict) else None
        if isinstance(after, dict):
            measures = {str(name): _finite(value) for name, value in after.items()}
    stated: dict[str, set[str]] = {}
    for key, value in _FIELD.findall(message):
        stated.setdefault(key, set()).add(value)
    names = stated.get("CLO-Primary-Metric", set())
    if len(names) == 1:
        name = next(iter(names))
        values = stated.get("CLO-Primary-After", set())
        trailer = _number(next(iter(values))) if len(values) == 1 else None
        measures[name] = trailer if trailer is not None else measures.get(name)
    return measures


def _side(measures: dict[str, float | None], name: str) -> MeasureSide:
    value = measures.get(name)
    return MeasureTaken(value=value) if value is not None else MeasureUnavailable()


def _measures(selected: dict[str, float | None], base: dict[str, float | None]) -> list[Measure]:
    return [
        Measure(name=name, selected=_side(selected, name), base=_side(base, name))
        for name in sorted(selected.keys() | base.keys())
    ]


def read_comparison(project: Path, run_id: str, commit: str, base: str | None) -> ComparisonView:
    """The selected experiment against its measured parent, or against `base` when one is chosen.

    Every revision is resolved from one pinned tip per run, read once, so a branch that advances meanwhile cannot
    change the answer. A chosen `base` must be a commit some run records (an experiment, measured baseline or
    unmeasured start); anything else is base_not_found and no other revision replaces it.
    """
    run = _run(project, run_id)
    history = _history(project, run)
    index = next((i for i, item in enumerate(history.records) if item.entry.commit == commit), None)
    if index is None:
        raise StudioError(ErrorKind.EXPERIMENT_NOT_FOUND, "That run records no experiment with that commit.")
    record = history.records[index]
    anchor: _Anchor | BaseUnavailable
    if base is not None:
        histories = [(run, history)] + [(other, _history(project, other)) for other in _runs(project) if other != run]
        found = _locate(histories, base) if _COMMIT.fullmatch(base) else None
        if found is None:
            raise StudioError(ErrorKind.BASE_NOT_FOUND, "No run records a revision with that commit to compare with.")
        anchor = found
    elif record.location.ambiguous:
        anchor = _UNRESOLVED
    elif record.parents:
        anchor = _recorded_parent(run, history, index, record)
    else:
        anchor = _derived_parent(run, history, index)

    base_view: ComparisonBase
    edits: ComparisonEdits
    diff: ComparisonDiff
    base_measures: dict[str, float | None] = {}
    if isinstance(anchor, BaseUnavailable):
        base_view, edits, diff = anchor, EditsUnavailable(reason="base_missing"), DiffUnavailable()
    else:
        reference = RunReference(id=anchor.run.id, branch=anchor.run.branch)
        base_view = (
            SelectedBase(run=reference, commit=anchor.commit, experiment=anchor.experiment, kind=anchor.kind)
            if base is not None
            else MeasuredParent(
                run=reference,
                commit=anchor.commit,
                experiment=anchor.experiment,
                kind=anchor.kind,
                basis="derived" if not record.parents else "recorded",
            )
        )
        edits, diff = _edits(project, anchor.commit, commit), _diff(project, anchor.commit, commit)
        base_measures = _vector(_message(project, anchor.commit))
    return ComparisonView(
        selected=ComparedRecord(commit=commit, experiment=record.entry.experiment),
        base=base_view,
        edits=edits,
        diff=diff,
        measures=_measures(_vector(_message(project, commit)), base_measures),
        checks=[ConstraintCheck(name=name, status=status) for name, status in record.constraints],  # type: ignore[arg-type]
        evidence_ref=record.evidence,
    )
