"""The records the installed `clo` read commands report, as the tests write them for `tests/fake_clo.py` to serve.

Each record is an adjusted copy of an example of `tests/engine_shapes/clo.*.json`. The shapes are the installed CLI's:
`history` is oldest first; `eligible` is always a boolean; a metric map holds numeric entries only, so a missing metric
is absent from it while `primary_before` and `primary_after` are null; an absent hypothesis or lesson has no key and an
abandon reason may be empty; `show` adds `changed_paths` and `diff`, the real `git diff` from the measured parent over
every changed path with its final newline removed, but for an empty change (`changed_paths` is `[]` and there is no
`diff`) and for a record with no measured parent (neither key). A run with no measured baseline has `baseline: null`.

`Ledger` is every answer one project's CLI gives. A builder adds to it as it commits and `publish` writes it, so
a test never writes a record by hand. No commit message is read by the product or written here.
"""

import copy
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from conftest import git

SHAPES = Path(__file__).with_name("engine_shapes")


def shape(name: str) -> Any:
    """A deep copy of the installed CLI's example for `runs`, `history` or `show`."""
    return copy.deepcopy(json.loads((SHAPES / f"clo.{name}.json").read_text()))


def records_directory(project: Path) -> Path:
    return project.parent / f"{project.name}.clo-records"


def write_records(
    project: Path,
    runs: list[dict[str, Any]],
    histories: dict[str, list[dict[str, Any]]],
    shows: dict[str, dict[str, dict[str, Any]]],
) -> None:
    """Replace the CLI's answers for `project`: its run list, each run's history and each record's `show`."""
    directory = records_directory(project)
    log = directory / "invocations.jsonl"
    kept = log.read_text() if log.exists() else None
    shutil.rmtree(directory, ignore_errors=True)
    (directory / "history").mkdir(parents=True)
    (directory / "runs.json").write_text(json.dumps(runs, indent=4))
    for run, history in histories.items():
        (directory / "history" / f"{run}.json").write_text(json.dumps(history, indent=4))
        (directory / "show" / run).mkdir(parents=True)
        for experiment, shown in shows.get(run, {}).items():
            (directory / "show" / run / f"{experiment}.json").write_text(json.dumps(shown, indent=4))
    if kept is not None:
        log.write_text(kept)


def history_entry(
    run: str,
    experiment: str,
    commit: str,
    *,
    primary: str,
    before: dict[str, float],
    after: dict[str, float],
    parent: str | None,
    subpath: str | None,
    outcome: str = "measured",
    eligible: bool = True,
    constraints: dict[str, str] | None = None,
    hypothesis: str = "",
    lesson: str = "",
    abandon_reason: str = "",
    evidence_ref: str | None = None,
) -> dict[str, Any]:
    """One `clo history` entry: the installed CLI's example with this record's own values."""
    entry: dict[str, Any] = shape("history")[0]
    entry.update(
        run_id=run,
        experiment_id=experiment,
        outcome=outcome,
        primary_metric=primary,
        metrics_before=before,
        metrics_after=after,
        primary_before=before.get(primary),
        primary_after=after.get(primary),
        commit_sha=commit,
        measured_parent=parent,
        output_subpath=subpath,
        constraints=constraints if constraints is not None else {"safety": "passed"},
        evidence_ref=evidence_ref,
        eligible=eligible,
        abandon_reason=abandon_reason,
    )
    for key, text in (("hypothesis", hypothesis), ("lesson", lesson)):
        if text:
            entry[key] = text
        else:
            entry.pop(key, None)
    return entry


def show_entry(project: Path, entry: dict[str, Any]) -> dict[str, Any]:
    """`clo show` for a history entry: the entry plus `changed_paths` and the real Git diff from the measured parent
    over every changed path, without its final newline. An empty change has `changed_paths` `[]` and no `diff`, and a
    record with no measured parent has neither."""
    shown: dict[str, Any] = copy.deepcopy(entry)
    parent = entry["measured_parent"]
    if parent is None:
        return shown
    shown["changed_paths"] = git(project, "diff", "--name-only", parent, entry["commit_sha"]).splitlines()
    if shown["changed_paths"]:
        shown["diff"] = git(project, "diff", "--no-ext-diff", "--no-color", parent, entry["commit_sha"])
    return shown


@dataclass
class Ledger:
    """Every answer one project's CLI gives, in the order it gives them."""

    runs: dict[str, dict[str, Any]] = field(default_factory=dict)
    histories: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    shows: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)

    def run(self, run: str) -> dict[str, Any]:
        """The run's summary, listed from now on with no baseline and no experiment."""
        if run not in self.runs:
            summary: dict[str, Any] = shape("runs")[0]
            summary.update(run_id=run, ref=f"clo/experiments/{run}", measured=0, abandoned=0, baseline=None)
            self.runs[run], self.histories[run], self.shows[run] = summary, [], {}
        return self.runs[run]

    def add(self, project: Path, entry: dict[str, Any]) -> None:
        run = entry["run_id"]
        self.run(run)
        self.histories[run].append(entry)
        self.shows[run][entry["experiment_id"]] = show_entry(project, entry)
        self._count(run)

    def cut_after(self, run: str, commit: str) -> None:
        """Forget the experiments recorded after `commit`, as a run whose branch was rewound to it reports."""
        history = self.histories[run]
        position = next(i for i, entry in enumerate(history) if entry["commit_sha"] == commit) + 1
        for entry in history[position:]:
            del self.shows[run][entry["experiment_id"]]
        del history[position:]
        self._count(run)

    def drop(self, run: str) -> None:
        for table in (self.runs, self.histories, self.shows):
            del table[run]

    def _count(self, run: str) -> None:
        outcomes = [entry["outcome"] for entry in self.histories[run]]
        self.runs[run].update(measured=outcomes.count("measured"), abandoned=outcomes.count("abandoned"))

    def publish(self, project: Path) -> None:
        write_records(project, list(self.runs.values()), self.histories, self.shows)
