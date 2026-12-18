"""Disposable Optimus targets whose run branches advance and begin with a baseline record (slice #248).

Commits are made with Git plumbing on the run branch without a checkout, so the target's `HEAD`, index and working
files stay as a viewer finds them, as when the producer appends to a branch while another checkout is in use.

Producer layout, read from the supplied provider files (Optimus `ee12097`, `clo/core/git_ops.py` and
`clo/core/run_loop.py`; comfy-opt `aac7e36`):

- A measured baseline is the first commit of a run branch. Subject `clo: baseline <run>`, then the lines `CLO-Run`,
  `CLO-Baseline: measured`, `CLO-Primary-Metric`, `CLO-Primary-After` and `CLO-Schema`, then a fenced metrics block. It
  carries no `CLO-Experiment`, `CLO-Outcome` or `CLO-Output-Dir` line. Its artifacts sit in
  `clo/output/<run>/baseline/`, claimed as a run directory named `baseline`, so the manifest and every output identity
  state `run_id` `baseline`.
- The pinned installed version `3e068cc` has no baseline commit. Its run starts with an empty `clo: start run <run>`
  commit that has no trailers and measures nothing.
- An abandoned record states `CLO-Outcome: abandoned` and `CLO-Abandoned: <reason>` after a fenced envelope.

The baseline's fenced block is the producer's `clo-metrics` JSON object (`ee12097`,
`clo/core/metrics_envelope.py`): `metrics_before` is empty for a baseline and `metrics_after` holds the measured
vector. The reader takes the primary measure from the trailers and never from this block.
"""

import json
from pathlib import Path

from conftest import git
from optimus_target_support import (
    COMMIT_IDENTITY,
    IMAGE_FILE,
    IMAGE_SIDE,
    OUTPUT_ROOT,
    PRIMARY_METRIC,
    RUN_BRANCH_PREFIX,
    ExperimentSpec,
    OptimusTarget,
    _commit_message,  # pyright: ignore[reportPrivateUsage]
    _manifest,  # pyright: ignore[reportPrivateUsage]
    _status,  # pyright: ignore[reportPrivateUsage]
    build_target,
    experiment_id,
    png_for,
    sha256,
)

BASELINE_VALUE = 0.4
START_MARKER = "start"
"""How a run begun by the pinned installed version records its start: no measure, no trailer."""


def _commit_on(target: OptimusTarget, run: str, message: str, tree: str | None = None) -> str:
    """A commit on the run's branch, or on `main` for the first one, that never touches `HEAD`, the index or files."""
    branch = f"refs/heads/{RUN_BRANCH_PREFIX}{run}"
    tip = f"{branch}^{{commit}}"
    base = git(target.path, "rev-parse", tip) if _exists(target, branch) else git(target.path, "rev-parse", "main")
    tree = tree or git(target.path, "rev-parse", f"{base}^{{tree}}")
    # The message goes on stdin: a very large one overflows the argument list. `-m` ends the message with a newline, so
    # add the same one that `-F -` does not.
    commit = git(target.path, *COMMIT_IDENTITY, "commit-tree", tree, "-p", base, "-F", "-", input=f"{message}\n")
    git(target.path, "update-ref", branch, commit)
    return commit


def _exists(target: OptimusTarget, ref: str) -> bool:
    try:
        git(target.path, "rev-parse", "--verify", "--quiet", ref)
    except Exception:  # noqa: BLE001 - `git` raises for a missing ref, which is the answer
        return False
    return True


def empty_target(path: Path) -> OptimusTarget:
    """The prepared target with an ordinary `main` and no run branch."""
    return build_target(path, {})


def begin_unmeasured(target: OptimusTarget, run: str) -> str:
    """The pinned producer's run start: an empty commit, no trailers, nothing measured."""
    return _commit_on(target, run, f"clo: start run {run}")


def begin_measured(
    target: OptimusTarget,
    run: str,
    *,
    value: float | str = BASELINE_VALUE,
    artifacts: bool = True,
    marker: str = "measured",
    stated_run: str | None = None,
    output_dir: str | None = None,
) -> str:
    """A measured baseline commit and, unless `artifacts` is False, its `clo/output/<run>/baseline/` directory, or the
    directory its `CLO-Output-Dir` line names when `output_dir` is given.

    `stated_run` is the run the commit states, which differs from the branch it sits on when the commit was inherited
    from another run's branch.
    """
    stated = stated_run or run
    trailers = "\n".join(
        [
            f"CLO-Run: {stated}",
            f"CLO-Baseline: {marker}",
            f"CLO-Primary-Metric: {PRIMARY_METRIC}",
            f"CLO-Primary-After: {value}",
            "CLO-Schema: 1",
            *([f"CLO-Output-Dir: {output_dir}"] if output_dir else []),
        ]
    )
    payload = json.dumps({"metrics_before": {}, "metrics_after": {PRIMARY_METRIC: value}}, indent=2)
    block = f"```clo-metrics\n{payload}\n```"
    commit = _commit_on(target, run, f"clo: baseline {stated}\n\n{trailers}\n\n{block}")
    if artifacts:
        directory = target.path / OUTPUT_ROOT / output_dir if output_dir else baseline_directory(target, run)
        write_baseline_artifacts(directory, run)
    return commit


def baseline_image(run: str) -> bytes:
    return png_for(run, 0)


def baseline_directory(target: OptimusTarget, run: str) -> Path:
    return target.path / OUTPUT_ROOT / run / "baseline"


def write_baseline_artifacts(directory: Path, run: str) -> None:
    image = baseline_image(run)
    (directory / IMAGE_FILE).parent.mkdir(parents=True)
    (directory / IMAGE_FILE).write_bytes(image)
    spec = ExperimentSpec(0, scores={PRIMARY_METRIC: BASELINE_VALUE})
    manifest = _manifest(spec, image)
    manifest["run_id"] = "baseline"
    outputs = manifest["replicas"][0]["outputs"]  # type: ignore[index]
    outputs[0]["identity"]["run_id"] = "baseline"
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2))
    (directory / "status.json").write_text(json.dumps(_status(spec) | {"run_id": "baseline"}, indent=2))
    (directory / "logs.txt").write_text("")


def advance(target: OptimusTarget, run: str, spec: ExperimentSpec) -> str:
    """Append one real experiment commit, with its artifacts, to the run's branch, leaving the checkout alone."""
    commit = _commit_on(target, run, _commit_message(run, spec, before=BASELINE_VALUE))
    image = png_for(run, spec.number)
    from optimus_target_support import Experiment

    subpath = spec.output_subpath or f"{run}/{experiment_id(spec.number)}"
    target.experiments[(run, spec.number)] = Experiment(run, spec.number, spec.outcome, commit, image, subpath)
    if spec.write_artifacts:
        directory = target.output_directory(run, spec.number)
        target.image_file(run, spec.number).parent.mkdir(parents=True)
        target.image_file(run, spec.number).write_bytes(image)
        (directory / "status.json").write_text(json.dumps(_status(spec), indent=2))
        (directory / "logs.txt").write_text("")
        target.write_manifest(run, spec.number, _manifest(spec, image))
    return commit


def rewind(target: OptimusTarget, run: str, commit: str) -> None:
    """Move the run's branch back to `commit`, as a reset or a force-push elsewhere would."""
    git(target.path, "update-ref", f"refs/heads/{RUN_BRANCH_PREFIX}{run}", commit)


def run_with_start(target: OptimusTarget, run: str, specs: list[ExperimentSpec], *, measured: bool) -> None:
    begin_measured(target, run) if measured else begin_unmeasured(target, run)
    for spec in specs:
        advance(target, run, spec)


__all__ = [
    "BASELINE_VALUE",
    "IMAGE_SIDE",
    "START_MARKER",
    "advance",
    "baseline_directory",
    "baseline_image",
    "begin_measured",
    "begin_unmeasured",
    "empty_target",
    "rewind",
    "run_with_start",
    "sha256",
]
