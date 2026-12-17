"""Reading an Optimus target's recorded runs and experiments, read-only, on explicit refs and commit ids.

A run is the branch `clo/experiments/<run id>`. An experiment is a commit reachable from that branch whose message
states `CLO-Run` (that run), `CLO-Experiment` and `CLO-Outcome`. The lines sit before a fenced block, so Git's trailer
parser does not see them; they are read from the whole message. This module only runs read-only plumbing, never checks
out, never touches `HEAD`, the index or the working tree, and never picks a run for the caller. It is reached only
through the project-store boundary.
"""

import hashlib
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from pydantic import BaseModel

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
_FIELD = re.compile(r"^(CLO-Run|CLO-Experiment|CLO-Outcome|CLO-Output-Dir):[ \t]*(\S.*?)[ \t]*$", re.MULTILINE)
_RECORD_END = "\x1e"
_FIELD_SEPARATOR = "\x1f"


class ExperimentEntry(BaseModel):
    commit: str
    experiment: str
    outcome: str


class RunView(BaseModel):
    id: str
    branch: str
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


class ExperimentView(BaseModel):
    run: RunReference
    commit: str
    experiment: str
    outcome: str
    image: ExperimentImage
    """The image of a record with one output slot. A record with several has no single image, so it is unavailable
    and each slot's own image is in `outputs`."""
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


def _records(project: Path, run: _Run) -> list[_Record]:
    """The run's experiments, oldest first: reachable from one pinned tip of its branch and stating this run.

    The branch is resolved to a commit once and the log read from that commit, so the listing and each record's
    message come from the same state even if the branch moves meanwhile.
    """
    tip = _git(project, "rev-parse", "--verify", f"refs/heads/{run.branch}^{{commit}}").decode().strip()
    format_ = f"--format=%H{_FIELD_SEPARATOR}%B{_RECORD_END}"
    log = _git(project, "log", "--reverse", format_, tip, "--").decode(errors="replace")
    found: list[_Record] = []
    for record in log.split(_RECORD_END):
        commit, _, message = record.strip("\n").partition(_FIELD_SEPARATOR)
        if not _COMMIT.fullmatch(commit):
            continue
        stated: dict[str, list[str]] = {}
        for key, value in _FIELD.findall(message):
            stated.setdefault(key, []).append(value)
        if stated.get("CLO-Run", [""])[0] == run.name and "CLO-Experiment" in stated and "CLO-Outcome" in stated:
            experiment = stated["CLO-Experiment"][0]
            location = RecordedLocation(
                run=run.name,
                experiment=experiment,
                output_dir=stated["CLO-Output-Dir"][0] if "CLO-Output-Dir" in stated else None,
                # Prose can repeat a line that looks like a trailer; a record whose identity lines disagree with
                # themselves attributes nothing.
                ambiguous=any(len(set(values)) > 1 for values in stated.values()),
            )
            entry = ExperimentEntry(commit=commit, experiment=experiment, outcome=stated["CLO-Outcome"][0])
            found.append(_Record(entry, location))
    return found


def _experiments(project: Path, run: _Run) -> list[ExperimentEntry]:
    return [record.entry for record in _records(project, run)]


def has_recorded_run(project: Path) -> bool:
    return any(_experiments(project, run) for run in _runs(project))


def list_runs(project: Path) -> RunList:
    runs = [RunView(id=run.id, branch=run.branch, experiments=_experiments(project, run)) for run in _runs(project)]
    return RunList(runs=[run for run in runs if run.experiments])


def _find(project: Path, run_id: str, commit: str) -> tuple[_Run, _Record]:
    run = next((run for run in _runs(project) if run.id == run_id), None)
    if run is None:
        raise StudioError(ErrorKind.RUN_NOT_FOUND, "There is no run with that identifier.")
    record = next((record for record in _records(project, run) if record.entry.commit == commit), None)
    if record is None:
        raise StudioError(ErrorKind.EXPERIMENT_NOT_FOUND, "That run records no experiment with that commit.")
    return run, record


def _image_url(run: _Run, commit: str) -> str:
    return f"/api/project/runs/{run.id}/experiments/{commit}/image"


def _output_url(run: _Run, commit: str, slot: OutputSlot) -> str:
    node = quote(slot.node, safe="")
    return f"/api/project/runs/{run.id}/experiments/{commit}/outputs/{slot.replica}/{node}/{slot.index}/image"


def _shown(content: bytes | ImageUnavailableReason, url: str) -> ExperimentImage:
    return unavailable(content) if isinstance(content, ImageUnavailableReason) else AvailableImage(url=url)


def read_experiment(project: Path, run_id: str, commit: str) -> ExperimentView:
    run, record = _find(project, run_id, commit)
    slots = read_outputs(project, record.location)
    if isinstance(slots, ImageUnavailableReason):
        image: ExperimentImage = unavailable(slots)
        slots = []
    elif len(slots) == 1:
        image = _shown(slots[0].content, _image_url(run, commit))
    else:
        image = unavailable(ImageUnavailableReason.UNSUPPORTED_LAYOUT)
    # A record with one slot shows that slot under its single-image link, so `outputs[0].image` is `image`.
    outputs = [
        ExperimentOutput(
            replica=slot.replica,
            node=slot.node,
            index=slot.index,
            result=slot.status,
            image=image if len(slots) == 1 else _shown(slot.content, _output_url(run, commit, slot)),
        )
        for slot in slots
    ]
    return ExperimentView(
        run=RunReference(id=run.id, branch=run.branch),
        commit=record.entry.commit,
        experiment=record.entry.experiment,
        outcome=record.entry.outcome,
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
    """The PNG bytes of one output slot, verified again now, or output_not_found. A corrupt neighbor that reports the
    same replica, node and index never hides a slot that verifies, because only an owned identity verifies and an
    owned identity is stated once per replica; a key only unverifiable slots share answers not found, and no other
    slot's bytes ever stand in."""
    _, record = _find(project, run_id, commit)
    slots = read_outputs(project, record.location)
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
        raise StudioError(ErrorKind.OUTPUT_NOT_FOUND, "That experiment has no such output to show.")
    return verified[0]
