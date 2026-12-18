"""A disposable Optimus project with recorded runs in the current format, for the recorded-comparison tests.

Two halves, kept apart as they are in production:

- Git holds the commits and the workflow sources of every record, built with plain Git on a run branch. A commit's
  message is ordinary prose: it carries no `CLO-` line and no metrics block, so nothing can be read from it.
- The records the installed CLI reports (`clo runs`, `clo history`, `clo show`) are written next to the project, where
  `tests/fake_clo.py` serves them. Each is an adjusted copy of a file of `tests/engine_shapes/clo.*.json`, with the
  commits of this repository in place of the example's. As the installed CLI writes them: `history` is oldest first;
  `eligible` is always a boolean; a metric map holds numeric entries only, so a missing metric is absent from it while
  `primary_before` and `primary_after` are null; an absent hypothesis, lesson or abandon reason has no key; `show` adds
  `changed_paths` and `diff`, the real `git diff` from the measured parent over every changed path with its final
  newline removed, but for an empty change (`changed_paths` is `[]` and there is no `diff`) and for a record with no
  measured parent (neither key).

The scenario (`recorded_project`), all in run `run-hist`, oldest first, after a measured baseline. `main` states
sampler `steps` 20, `cfg` 7.0. Each record's edit is to the sampler surface:

- exp-001 (A): eligible, measured from the baseline, `steps` 20 → 12.
- exp-002 (B): not eligible (constraint `safety` failed), measured from exp-001, `cfg` 7.0 → 3.0 on top of A.
- exp-003 (C): eligible, measured from exp-001, `steps` 12 → 7 on A's tree without B's edit. Its primary is 0.0. Its
  recorded output is `attempt-002`, with a stale `attempt-001` beside it.
- exp-004: not eligible (constraint `style` unverified), measured from exp-003, `steps` 7 → 8, no hypothesis or lesson.
- exp-005: eligible, no measured parent stated and so no `before` measures, `steps` 8 → 9. The commit before it is
  exp-004.
- exp-006: abandoned and not eligible, with a stated reason and no media, measured from exp-001, no edit (its tree is
  exp-001's).

C's Git parent is B, as the producer's chronology leaves it, but its tree is A's with its own edit, so `git diff A C`
is exactly C's edit and `git diff B C` also undoes B's. `leave_incomplete` makes a separate case of a record.
"""

import copy
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from browse_compare_support import START_INPUTS, SURFACE, compare_target, surface_text, tree_with
from browse_history_support import _commit_on  # pyright: ignore[reportPrivateUsage]
from conftest import git
from optimus_target_support import (
    IMAGE_FILE,
    OUTPUT_ROOT,
    ExperimentSpec,
    OptimusTarget,
    _manifest,  # pyright: ignore[reportPrivateUsage]
    _status,  # pyright: ignore[reportPrivateUsage]
    png_for,
)

SHAPES = Path(__file__).with_name("engine_shapes")
RUN = "run-hist"
BRANCH = f"clo/experiments/{RUN}"
SCORE = "score"
LATENCY = "latency"
STALE_ATTEMPT_NUMBER = 90


def shape(name: str) -> Any:
    """A deep copy of the installed CLI's example for `runs`, `history` or `show`."""
    return copy.deepcopy(json.loads((SHAPES / f"clo.{name}.json").read_text()))


def inputs(**changes: object) -> dict[str, object]:
    return {**START_INPUTS, **changes}


@dataclass
class RecordedProject:
    target: OptimusTarget
    commits: dict[str, str]
    """`baseline` and `exp-001` … `exp-006` to the commit that records each."""
    runs: list[dict[str, Any]]
    history: list[dict[str, Any]]
    shows: dict[str, dict[str, Any]]
    other: dict[str, tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]] = field(default_factory=dict)
    """Further runs the CLI lists, by run id: their history and each record's `show`. Git holds no branch for them."""

    @property
    def path(self) -> Path:
        return self.target.path

    @property
    def records(self) -> Path:
        return records_directory(self.path)

    def publish(self) -> None:
        """Write the CLI's answers for the project as they now stand."""
        histories = {RUN: self.history} | {run: history for run, (history, _) in self.other.items()}
        shows = {RUN: self.shows} | {run: shown for run, (_, shown) in self.other.items()}
        write_records(self.path, self.runs, histories, shows)

    def add_partial_run(self, run: str = "run-partial") -> str:
        """A second run the CLI lists with no measured baseline and one measured experiment, whose commit is exp-004's
        and whose output location holds nothing. Returns that experiment's commit."""
        commit = self.commits["exp-004"]
        summary = shape("runs")[0]
        summary.update(run_id=run, ref=f"clo/experiments/{run}", measured=1, abandoned=0, baseline=None)
        entry = history_entry("exp-001", commit, parent=None, before=(None, None), after=(0.3, 2.0), eligible=True)
        entry["run_id"] = run
        entry["output_subpath"] = f"{run}/exp-001/attempt-001"
        self.runs.append(summary)
        self.other[run] = ([entry], {"exp-001": show_entry(self.path, entry)})
        self.publish()
        return commit

    def leave_incomplete(self, experiment: str) -> None:
        """Make a measured record's CLI answers incomplete, as no current CLI writes one: no `eligible`, and the primary
        missing from the after-set and `primary_after`. Nothing else about it changes."""
        for record in (next(e for e in self.history if e["experiment_id"] == experiment), self.shows[experiment]):
            del record["eligible"]
            del record["metrics_after"][SCORE]
            record["primary_after"] = None
        self.publish()

    def invocations(self) -> list[list[str]]:
        log = self.records / "invocations.jsonl"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def clone(self, destination: Path, *, with_media: bool) -> Path:
        """A Git clone of the project, its records copied and its ignored output kept only when `with_media`."""
        git(self.path.parent, "clone", "--quiet", "--no-local", str(self.path), str(destination))
        shutil.copytree(self.records, records_directory(destination))
        (records_directory(destination) / "invocations.jsonl").unlink(missing_ok=True)
        if with_media:
            shutil.copytree(self.path / OUTPUT_ROOT, destination / OUTPUT_ROOT)
        # A clone has the run only as a remote-tracking branch, which the installed CLI lists under its remote name.
        listed = json.loads((records_directory(destination) / "runs.json").read_text())
        listed[0]["ref"] = f"origin/{BRANCH}"
        (records_directory(destination) / "runs.json").write_text(json.dumps(listed, indent=4))
        return destination

    def advance(self) -> str:
        """Append exp-007 on top of the tip, measured from exp-003, as the producer does while a viewer is open."""
        base = self.commits["exp-003"]
        commit = commit_record(self.target, "exp-007", inputs(steps=9), "hypothesis G", tree_from=base)
        self.commits["exp-007"] = commit
        entry = history_entry(
            "exp-007", commit, parent=base, before=(0.0, 6.0), after=(0.2, 6.0), hypothesis="hypothesis G"
        )
        self.history.append(entry)
        self.shows["exp-007"] = show_entry(self.path, entry)
        self.runs[0]["measured"] += 1
        write_artifacts(self.path, 7, entry["output_subpath"], 0.2)
        self.publish()
        return commit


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
        for experiment, shown in shows[run].items():
            (directory / "show" / run / f"{experiment}.json").write_text(json.dumps(shown, indent=4))
    if kept is not None:
        log.write_text(kept)


def commit_record(
    target: OptimusTarget,
    experiment: str,
    edit: dict[str, object] | None,
    subject: str,
    *,
    tree_from: str | None = None,
) -> str:
    """One record's commit on the run branch. Its tree is `tree_from`'s (the tip's when None) with the sampler
    surface stating `edit`, or unchanged when `edit` is None; its Git parent is always the tip."""
    base = tree_from or git(target.path, "rev-parse", f"refs/heads/{BRANCH}")
    tree = tree_with(target, base, {SURFACE: surface_text(edit)}) if edit is not None else None
    if tree is None:
        tree = git(target.path, "rev-parse", f"{base}^{{tree}}")
    return _commit_on(target, RUN, f"{experiment}: {subject}", tree)


def write_artifacts(project: Path, number: int, subpath: str, score: float, *, image_number: int | None = None) -> None:
    """The experiment's output directory in comfy-opt's layout, under the ignored output root."""
    spec = ExperimentSpec(number, scores={SCORE: score})
    image = png_for(RUN, image_number if image_number is not None else number)
    directory = project / OUTPUT_ROOT / subpath
    (directory / IMAGE_FILE).parent.mkdir(parents=True)
    (directory / IMAGE_FILE).write_bytes(image)
    (directory / "status.json").write_text(json.dumps(_status(spec), indent=2))
    (directory / "logs.txt").write_text("")
    (directory / "manifest.json").write_text(json.dumps(_manifest(spec, image), indent=2))


def history_entry(
    experiment: str,
    commit: str,
    *,
    parent: str | None,
    before: tuple[float | None, float | None],
    after: tuple[float | None, float | None],
    outcome: str = "measured",
    eligible: bool = True,
    constraints: dict[str, str] | None = None,
    hypothesis: str = "",
    lesson: str = "",
    abandon_reason: str = "",
    evidence_ref: str | None = None,
    attempt: int = 1,
) -> dict[str, Any]:
    """One `clo history` entry: the installed CLI's example, with this record's own values."""
    entry: dict[str, Any] = shape("history")[0]
    subpath = f"{RUN}/{experiment}/attempt-{attempt:03d}"

    def metrics(pair: tuple[float | None, float | None]) -> dict[str, float]:
        return {name: value for name, value in ((SCORE, pair[0]), (LATENCY, pair[1])) if value is not None}

    entry.update(
        experiment_id=experiment,
        outcome=outcome,
        metrics_before=metrics(before),
        metrics_after=metrics(after),
        primary_before=before[0],
        primary_after=after[0],
        commit_sha=commit,
        measured_parent=parent,
        output_subpath=subpath,
        constraints=constraints if constraints is not None else {"safety": "passed"},
        evidence_ref=evidence_ref,
        eligible=eligible,
    )
    for key, text in (("hypothesis", hypothesis), ("lesson", lesson), ("abandon_reason", abandon_reason)):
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


def recorded_project(path: Path) -> RecordedProject:
    """The scenario in the module docstring, with media for every record but exp-006 and, for exp-003, a stale earlier
    attempt beside the recorded one."""
    target = compare_target(path)
    baseline = _commit_on(target, RUN, f"baseline {RUN}")
    commits = {"baseline": baseline}
    commits["exp-001"] = commit_record(target, "exp-001", inputs(steps=12), "hypothesis A")
    commits["exp-002"] = commit_record(target, "exp-002", inputs(steps=12, cfg=3.0), "hypothesis B")
    commits["exp-003"] = commit_record(target, "exp-003", inputs(steps=7), "hypothesis C", tree_from=commits["exp-001"])
    commits["exp-004"] = commit_record(target, "exp-004", inputs(steps=8), "no description")
    commits["exp-005"] = commit_record(target, "exp-005", inputs(steps=9), "parent not stated")
    commits["exp-006"] = commit_record(target, "exp-006", None, "abandoned", tree_from=commits["exp-001"])

    run = shape("runs")[0]
    run.update(measured=5, abandoned=1)
    run["baseline"].update(commit_sha=baseline, primary_score=0.5, metrics={SCORE: 0.5, LATENCY: 9.0}, eligible=True)
    entries = [
        history_entry("exp-001", commits["exp-001"], parent=baseline, before=(0.5, 9.0), after=(0.7, 5.0),
                      hypothesis="hypothesis A", lesson="lesson A"),
        history_entry("exp-002", commits["exp-002"], parent=commits["exp-001"], before=(0.7, 5.0), after=(0.9, 3.0),
                      eligible=False, constraints={"safety": "failed"}, hypothesis="hypothesis B", lesson="lesson B"),
        history_entry("exp-003", commits["exp-003"], parent=commits["exp-001"], before=(0.7, 5.0), after=(0.0, 6.0),
                      hypothesis="hypothesis C", lesson="lesson C",
                      evidence_ref=f"{OUTPUT_ROOT}/{RUN}/exp-003/attempt-002/render.png", attempt=2),
        history_entry("exp-004", commits["exp-004"], parent=commits["exp-003"], before=(0.0, 6.0), after=(0.2, 5.5),
                      eligible=False, constraints={"safety": "passed", "style": "unverified"}),
        history_entry("exp-005", commits["exp-005"], parent=None, before=(None, None), after=(0.1, 5.0),
                      hypothesis="hypothesis E", lesson="lesson E"),
        history_entry("exp-006", commits["exp-006"], parent=commits["exp-001"], before=(0.7, 5.0), after=(None, None),
                      outcome="abandoned", eligible=False, constraints={}, abandon_reason="no viable change",
                      hypothesis="hypothesis F"),
    ]
    shows = {entry["experiment_id"]: show_entry(path, entry) for entry in entries}
    for number, entry in enumerate(entries, start=1):
        if entry["outcome"] != "abandoned":
            score = entry["primary_after"]
            write_artifacts(path, number, entry["output_subpath"], score if score is not None else 0.0)
    write_artifacts(path, 3, f"{RUN}/exp-003/attempt-001", 0.4, image_number=STALE_ATTEMPT_NUMBER)
    project = RecordedProject(target, commits, [run], entries, shows)
    project.publish()
    return project
