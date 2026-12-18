"""Disposable Optimus targets whose run branches advance and begin with a baseline record.

Commits are made with Git plumbing on the run branch without a checkout, so the target's `HEAD`, index and working
files stay as a viewer finds them, as when the producer appends to a branch while another checkout is in use. Each
commit has an ordinary prose message; what the CLI reports about it is added to the target's `ledger`
(`optimus_target_support.record_experiment`, `begin_measured`) and published.

A measured baseline is the first commit of a run branch, with the run's tree. The CLI reports it as the run's
`baseline` (its commit, primary metric and score, the whole measured vector, and the evidence location when the run
states one), and the run lists it apart from its experiments. Its artifacts sit in `clo/output/<run>/baseline/`, claimed
as a run directory named `baseline`, so the manifest and every output identity state `run_id` `baseline`.
"""

import json
from pathlib import Path
from typing import Any

from clo_records import shape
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
    _manifest,  # pyright: ignore[reportPrivateUsage]
    _status,  # pyright: ignore[reportPrivateUsage]
    build_target,
    png_for,
    prose,
    record_experiment,
    sha256,
)

BASELINE_VALUE = 0.4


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


def begin_measured(
    target: OptimusTarget,
    run: str,
    *,
    value: float | None = BASELINE_VALUE,
    metrics: dict[str, float] | None = None,
    artifacts: bool = True,
    output_dir: str | None = None,
) -> str:
    """A measured baseline commit, the run's `baseline` in the CLI's records, and, unless `artifacts` is False, its
    `clo/output/<run>/baseline/` directory (or `output_dir`, which the baseline's evidence then names).

    `metrics` is the whole measured vector, else the primary metric alone at `value`; a `value` of None states no
    primary score. The record states the evidence location whether or not the files exist.
    """
    commit = _commit_on(target, run, f"Baseline {run}")
    vector = metrics if metrics is not None else {} if value is None else {PRIMARY_METRIC: value}
    directory = output_dir or f"{run}/baseline"
    baseline: dict[str, Any] = shape("runs")[0]["baseline"]
    baseline.update(
        run_id=run,
        commit_sha=commit,
        primary_metric=PRIMARY_METRIC,
        primary_score=vector.get(PRIMARY_METRIC),
        metrics=vector,
        evidence_ref=f"{OUTPUT_ROOT}/{directory}/{IMAGE_FILE}",
    )
    target.ledger.run(run)["baseline"] = baseline
    target.ledger.publish(target.path)
    if artifacts:
        write_baseline_artifacts(target.path / OUTPUT_ROOT / directory, run)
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


def advance(target: OptimusTarget, run: str, spec: ExperimentSpec, *, parent: str | None = None) -> str:
    """Append one experiment commit, with its record and artifacts, to the run's branch, leaving the checkout alone."""
    commit = _commit_on(target, run, prose(spec))
    record_experiment(target, run, spec, commit, parent=parent)
    return commit


def rewind(target: OptimusTarget, run: str, commit: str) -> None:
    """Move the run's branch back to `commit`, as a reset or a force-push elsewhere would; its records follow."""
    git(target.path, "update-ref", f"refs/heads/{RUN_BRANCH_PREFIX}{run}", commit)
    target.ledger.cut_after(run, commit)
    target.ledger.publish(target.path)


def remove_run(target: OptimusTarget, run: str) -> None:
    """Delete the run's branch; the CLI no longer lists the run."""
    git(target.path, "branch", "-D", target.branch(run))
    target.ledger.drop(run)
    target.ledger.publish(target.path)


def run_with_start(target: OptimusTarget, run: str, specs: list[ExperimentSpec], *, measured: bool) -> None:
    if measured:
        begin_measured(target, run)
    for spec in specs:
        advance(target, run, spec)


__all__ = [
    "BASELINE_VALUE",
    "IMAGE_SIDE",
    "advance",
    "baseline_directory",
    "baseline_image",
    "begin_measured",
    "empty_target",
    "remove_run",
    "rewind",
    "run_with_start",
    "sha256",
]
