"""A disposable Optimus project with recorded runs in the current format, for the recorded-comparison tests.

Two halves, kept apart as they are in production:

- Git holds the commits and the workflow sources of every record, built with plain Git on a run branch. A commit's
  message is ordinary prose: it carries no `CLO-` line and no metrics block, so nothing can be read from it.
- The records the installed CLI reports (`clo runs`, `clo history`, `clo show`) are written next to the project, where
  `tests/fake_clo.py` serves them (`tests/clo_records.py` writes them). Each is an adjusted copy of a file of
  `tests/engine_shapes/clo.*.json`, with the commits of this repository in place of the example's. As the installed
  CLI writes them: `history` is oldest first;
  `eligible` is always a boolean; a metric map holds numeric entries only, so a missing metric is absent from it while
  `primary_before` and `primary_after` are null; an absent hypothesis or lesson has no key and an abandon reason may be
  empty; `show` adds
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

The measured baseline keeps its media in `run-hist/baseline/attempt-001`, which its `evidence_ref` names as that
directory (`baseline_evidence="directory"`) or through the picture inside it (`"file"`).

The browser specs (`web/e2e`) build the same scenario through this module's command line, so a studio started on it
finds the stand-in `clo` first on its `PATH` and reads the same records:

    python tests/recorded_support.py build DIRECTORY [--slots single|two|damaged] [--abandoned-media]
        [--baseline-evidence directory|file] [--marked]
    python tests/recorded_support.py advance DIRECTORY
    python tests/recorded_support.py clone DIRECTORY DESTINATION [--with-media]

`build` makes the project, adds the later run (`add_later_run`), and prints what a spec expects as JSON: the commits,
the run ids and branches, and the expected picture of every record with media as base64 PNG bytes. `advance` appends
exp-007 to the project `build` made, as the producer does while a viewer is open, and prints its commit and picture.
`clone` makes a Git clone of it with its records and, with `--with-media`, its ignored output (`RecordedProject.clone`).
"""

import argparse
import base64
import json
import shutil
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import clo_records
from browse_compare_support import START_INPUTS, SURFACE, compare_target, surface_text, tree_with
from browse_history_support import (
    _commit_on,  # pyright: ignore[reportPrivateUsage]
    baseline_image,
    write_baseline_artifacts,
)
from browse_output_support import slot_file, slot_image, slot_record
from clo_records import records_directory, shape, show_entry, write_records
from conftest import MARKER_FILE, git
from optimus_target_support import (
    COMMIT_IDENTITY,
    IMAGE_FILE,
    OUTPUT_ROOT,
    ExperimentSpec,
    OptimusTarget,
    _manifest,  # pyright: ignore[reportPrivateUsage]
    _status,  # pyright: ignore[reportPrivateUsage]
    png_for,
    sha256,
)

RUN = "run-hist"
BRANCH = f"clo/experiments/{RUN}"
SCORE = "score"
LATENCY = "latency"
STALE_ATTEMPT_NUMBER = 90
LATER_RUN = "run-later"
LATER_BRANCH = f"clo/experiments/{LATER_RUN}"
LATER_IMAGE_NUMBER = 91
WRONG_DIGEST_NUMBER = 92
BASELINE_ATTEMPT = f"{RUN}/baseline/attempt-001"

Slot = tuple[int, str, int]
"""One output of a record: replica, node and output index."""
DAMAGED_SLOTS: dict[Slot, str] = {
    (0, "9", 0): "good",
    (0, "9", 1): "missing-file",
    (0, "12", 0): "good",
    (1, "9", 0): "good",
    (1, "9", 1): "wrong-digest",
    (1, "12", 0): "good",
}
"""Two replicas repeating the same node and output indices, one file never written and one digest that is wrong."""
TWO_SLOTS: dict[Slot, str] = {(0, "9", 0): "good", (1, "9", 0): "good"}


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

    def add_later_run(self, run: str = LATER_RUN) -> str:
        """A later run the CLI lists with no measured baseline and one measured experiment that states no measured
        parent, whose own commit (on a branch of its own, `steps` 22) and own retained picture are the run's. Its
        experiment id repeats exp-001's. Returns that experiment's commit."""
        main = git(self.path, "rev-parse", "main")
        tree = tree_with(self.target, main, {SURFACE: surface_text(inputs(steps=22))})
        commit = _commit_on(self.target, run, f"{run}: more steps", tree)
        summary = shape("runs")[0]
        summary.update(run_id=run, ref=f"clo/experiments/{run}", measured=1, abandoned=0, baseline=None)
        entry = history_entry("exp-001", commit, parent=None, before=(None, None), after=(0.3, 2.0), eligible=True)
        entry["run_id"] = run
        entry["output_subpath"] = f"{run}/exp-001/attempt-001"
        write_artifacts(self.path, 1, entry["output_subpath"], 0.3, image_number=LATER_IMAGE_NUMBER)
        self.runs.append(summary)
        self.other[run] = ([entry], {"exp-001": show_entry(self.path, entry)})
        self.publish()
        return commit

    def lay_out_slots(self, experiment: str, slots: dict[Slot, str]) -> None:
        """Replace a record's single output with a slot per identity, each with its own file, as a producer lays out
        several replicas. A `missing-file` slot's file is never written and a `wrong-digest` slot's manifest states
        another picture's digest."""
        number = int(experiment.removeprefix("exp-"))
        entry = next(item for item in self.history if item["experiment_id"] == experiment)
        directory = self.path / OUTPUT_ROOT / entry["output_subpath"]
        shutil.rmtree(directory / "outputs")
        replicas: dict[int, list[dict[str, Any]]] = {}
        for identity, kind in slots.items():
            if kind != "missing-file":
                file = directory / slot_file(*identity)
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(slot_image(RUN, number, identity))
            stated = png_for(RUN, WRONG_DIGEST_NUMBER) if kind == "wrong-digest" else slot_image(RUN, number, identity)
            record = slot_record(RUN, number, identity, sha256=sha256(stated))
            replicas.setdefault(identity[0], []).append(record)
        manifest = json.loads((directory / "manifest.json").read_text())
        manifest["replicas"] = [
            {"replica_index": index, "seeds": {"3": index}, "outputs": outputs} for index, outputs in replicas.items()
        ]
        (directory / "manifest.json").write_text(json.dumps(manifest, indent=2))

    def give_abandoned_media(self) -> None:
        """One retained picture for exp-006, which has none in the scenario."""
        entry = next(item for item in self.history if item["experiment_id"] == "exp-006")
        write_artifacts(self.path, 6, entry["output_subpath"], 0.0)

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
    """One `clo history` entry of the scenario's run: its score and latency, and its own output attempt."""

    def metrics(pair: tuple[float | None, float | None]) -> dict[str, float]:
        return {name: value for name, value in ((SCORE, pair[0]), (LATENCY, pair[1])) if value is not None}

    return clo_records.history_entry(
        RUN,
        experiment,
        commit,
        primary=SCORE,
        before=metrics(before),
        after=metrics(after),
        parent=parent,
        subpath=f"{RUN}/{experiment}/attempt-{attempt:03d}",
        outcome=outcome,
        eligible=eligible,
        constraints=constraints,
        hypothesis=hypothesis,
        lesson=lesson,
        abandon_reason=abandon_reason,
        evidence_ref=evidence_ref,
    )


def recorded_project(path: Path, *, baseline_evidence: str = "directory", marked: bool = False) -> RecordedProject:
    """The scenario in the module docstring, with media for the baseline and every record but exp-006 and, for
    exp-003, a stale earlier attempt beside the recorded one. The baseline's `evidence_ref` names its attempt directory
    or, for `baseline_evidence="file"`, the picture inside it. `marked` commits Trellis's project marker to `main`, so
    every run starts from a Studio project instead of an external target."""
    target = compare_target(path)
    if marked:
        (path / MARKER_FILE).write_text('{"format": 1}\n')
        git(path, "add", MARKER_FILE)
        git(path, *COMMIT_IDENTITY, "commit", "-m", "Mark the project")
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
    evidence = f"{OUTPUT_ROOT}/{BASELINE_ATTEMPT}" + (f"/{IMAGE_FILE}" if baseline_evidence == "file" else "")
    run["baseline"].update(
        commit_sha=baseline,
        primary_score=0.5,
        metrics={SCORE: 0.5, LATENCY: 9.0},
        eligible=True,
        evidence_ref=evidence,
        evidence_available=True,
    )
    write_baseline_artifacts(path / OUTPUT_ROOT / BASELINE_ATTEMPT, RUN)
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


# --- The command line the browser specs build their projects with -------------------------------------------------


def _encoded(image: bytes) -> str:
    return base64.b64encode(image).decode("ascii")


def _scenario_file(path: Path) -> Path:
    return path.parent / f"{path.name}.scenario.json"


def describe(project: RecordedProject, slots: dict[Slot, str] | None, later_commit: str) -> dict[str, Any]:
    """What a spec expects of the project: commits, runs and the expected picture of every record with media."""
    with_media = [
        entry["experiment_id"]
        for entry in project.history
        if (project.path / OUTPUT_ROOT / entry["output_subpath"] / "manifest.json").is_file()
    ]
    return {
        "path": str(project.path),
        "run": project.runs[0]["run_id"],
        "branch": BRANCH,
        "commits": project.commits,
        "images": {
            name: _encoded(png_for(RUN, int(name.removeprefix("exp-"))))
            for name in with_media
            if not (name == "exp-001" and slots is not None)
        },
        "stale_image": _encoded(png_for(RUN, STALE_ATTEMPT_NUMBER)),
        "baseline_image": _encoded(baseline_image(RUN)),
        "slots": [
            {
                "replica": replica,
                "node": node,
                "index": index,
                "kind": kind,
                "image": _encoded(slot_image(RUN, 1, (replica, node, index))),
            }
            for (replica, node, index), kind in (slots or {}).items()
        ],
        "later": {
            "run": LATER_RUN,
            "branch": LATER_BRANCH,
            "commit": later_commit,
            "image": _encoded(png_for(RUN, LATER_IMAGE_NUMBER)),
        },
    }


def reopen(path: Path) -> RecordedProject:
    """The project `build` made, read back from what it left: the records the CLI serves and the commits it noted."""
    records = records_directory(path)
    runs: list[dict[str, Any]] = json.loads((records / "runs.json").read_text())
    histories = {run["run_id"]: json.loads((records / "history" / f"{run['run_id']}.json").read_text()) for run in runs}
    shows = {
        run: {file.stem: json.loads(file.read_text()) for file in (records / "show" / run).glob("*.json")}
        for run in histories
    }
    noted = json.loads(_scenario_file(path).read_text())
    other = {run: (histories[run], shows[run]) for run in histories if run != RUN}
    return RecordedProject(OptimusTarget(path, {}), noted["commits"], runs, histories[RUN], shows[RUN], other)


def main(arguments: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="make the scenario in a new directory and print what a spec expects")
    build.add_argument("directory", type=Path)
    build.add_argument("--slots", choices=("single", "two", "damaged"), default="single")
    build.add_argument("--abandoned-media", action="store_true")
    build.add_argument("--marked", action="store_true")
    build.add_argument("--baseline-evidence", choices=("directory", "file"), default="directory")
    advance = commands.add_parser("advance", help="append exp-007 to a project `build` made")
    advance.add_argument("directory", type=Path)
    clone = commands.add_parser("clone", help="clone a project `build` made, with its records and, if asked, its media")
    clone.add_argument("directory", type=Path)
    clone.add_argument("destination", type=Path)
    clone.add_argument("--with-media", action="store_true")
    parsed = parser.parse_args(arguments)
    path: Path = parsed.directory.resolve()
    if parsed.command == "build":
        project = recorded_project(path, baseline_evidence=parsed.baseline_evidence, marked=parsed.marked)
        later = project.add_later_run()
        slots = {"single": None, "two": TWO_SLOTS, "damaged": DAMAGED_SLOTS}[parsed.slots]
        if slots is not None:
            project.lay_out_slots("exp-001", slots)
        if parsed.abandoned_media:
            project.give_abandoned_media()
        description = describe(project, slots, later)
        _scenario_file(path).write_text(json.dumps({"commits": project.commits}))
    elif parsed.command == "clone":
        cloned = reopen(path).clone(parsed.destination.resolve(), with_media=parsed.with_media)
        description = {"path": str(cloned), "branch": f"origin/{BRANCH}"}
    else:
        project = reopen(path)
        commit = project.advance()
        _scenario_file(path).write_text(json.dumps({"commits": project.commits}))
        description = {"experiment": "exp-007", "commit": commit, "image": _encoded(png_for(RUN, 7))}
    sys.stdout.write(json.dumps(description))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
