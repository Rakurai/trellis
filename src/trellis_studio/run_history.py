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

from pydantic import BaseModel

from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.git_support import git_command, git_environment

RUN_BRANCH_PREFIX = "clo/experiments/"
_REFS = f"refs/heads/{RUN_BRANCH_PREFIX}"
_COMMIT = re.compile(r"[0-9a-f]{40}")
_FIELD = re.compile(r"^(CLO-Run|CLO-Experiment|CLO-Outcome):[ \t]*(\S.*?)[ \t]*$", re.MULTILINE)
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


class ExperimentView(BaseModel):
    run: RunReference
    commit: str
    experiment: str
    outcome: str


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


def _experiments(project: Path, run: _Run) -> list[ExperimentEntry]:
    """The experiments the run recorded, oldest first: reachable from its branch and stating this run."""
    format_ = f"--format=%H{_FIELD_SEPARATOR}%B{_RECORD_END}"
    log = _git(project, "log", "--reverse", format_, f"refs/heads/{run.branch}", "--").decode(errors="replace")
    found: list[ExperimentEntry] = []
    for record in log.split(_RECORD_END):
        commit, _, message = record.strip("\n").partition(_FIELD_SEPARATOR)
        if not _COMMIT.fullmatch(commit):
            continue
        stated: dict[str, str] = {}
        for key, value in _FIELD.findall(message):
            stated.setdefault(key, value)
        if stated.get("CLO-Run") == run.name and "CLO-Experiment" in stated and "CLO-Outcome" in stated:
            found.append(
                ExperimentEntry(commit=commit, experiment=stated["CLO-Experiment"], outcome=stated["CLO-Outcome"])
            )
    return found


def has_recorded_run(project: Path) -> bool:
    return any(_experiments(project, run) for run in _runs(project))


def list_runs(project: Path) -> RunList:
    runs = [RunView(id=run.id, branch=run.branch, experiments=_experiments(project, run)) for run in _runs(project)]
    return RunList(runs=[run for run in runs if run.experiments])


def read_experiment(project: Path, run_id: str, commit: str) -> ExperimentView:
    run = next((run for run in _runs(project) if run.id == run_id), None)
    if run is None:
        raise StudioError(ErrorKind.RUN_NOT_FOUND, "There is no run with that identifier.")
    entry = next((entry for entry in _experiments(project, run) if entry.commit == commit), None)
    if entry is None:
        raise StudioError(ErrorKind.EXPERIMENT_NOT_FOUND, "That run records no experiment with that commit.")
    return ExperimentView(
        run=RunReference(id=run.id, branch=run.branch),
        commit=entry.commit,
        experiment=entry.experiment,
        outcome=entry.outcome,
    )
