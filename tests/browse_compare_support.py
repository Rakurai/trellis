"""Disposable Optimus histories with real workflow sources, for the revision comparison of slice #252.

Wire contract the comparison route must satisfy (designer-stated; the producers add nothing):

`GET /api/project/runs/{run id}/experiments/{commit}/comparison`, with an optional `base=<commit>`. The selected
revision is resolved by run and commit as the experiment route resolves it. A user-selected `base` is a 40-hex commit
the project's run histories record (an experiment or a measured baseline, in any run); anything
else answers 404 `base_not_found` and is never replaced by another revision. The body is:

- `selected`: `{"commit", "experiment"}`.
- `base`: `{"status": "measured_parent", "run": {"id", "branch"}, "commit", "experiment", "kind", "basis"}` for the
  automatic base, `{"status": "selected", "run", "commit", "experiment", "kind"}` for a user-selected one, or
  `{"status": "unavailable", "reason"}` with `reason` `no_measured_parent` or `unresolved_parent`. `kind` is
  `experiment`, `baseline` or `start`; `experiment` is the record's id or null; `basis` is `recorded` (a valid
  `CLO-Measured-Parent` trailer named it) or `derived`.
- `edits`: `{"status": "available", "changes": [{"node", "class_type", "input", "change", "before", "after"}]}` or
  `{"status": "unavailable", "reason"}` with `reason` `base_missing`, `source_missing` or `source_unreadable`. `change`
  is `added`, `changed` or `removed`; an absent side is null. Changes are ordered by node then input.
- `diff`: `{"status": "available", "text"}` (unified diff of `surfaces/` and `template.json`, empty when nothing
  changed) or `{"status": "unavailable", "reason": "base_missing"}`.
- `measures`: `[{"name", "selected", "base"}]` ordered by name, each side `{"status": "measured", "value"}` or
  `{"status": "unavailable"}`. A side states a name only from its own record.
- `checks`: the selected record's `[{"name", "status"}]` with `status` `passed`, `failed` or `unverified`.
- `evidence_ref`: the selected record's `CLO-Evidence` text or null.

Producer layout, read from the supplied provider files (Optimus `d69f7ff` and `ee12097` `clo/core/git_ops.py`, and
`experiment_history.py`): `CLO-Constraint: <name>=<status>` once per constraint, `CLO-Evidence: <ref>`,
`CLO-Measured-Parent: <commit>` on abandoned records, and the fenced `clo-metrics` block with `metrics_before` and
`metrics_after`. A success commits the evaluated tree; `revise` and `abandoned` are empty marker commits that keep the
tip's tree. The surface file is single-quoted node keys with indented inputs, `template.json` maps node strings to
`class_type` and `inputs`.
"""

import json
import os
import subprocess
from pathlib import Path

from browse_history_support import (
    _commit_on,  # pyright: ignore[reportPrivateUsage]
    baseline_directory,
    empty_target,
    write_baseline_artifacts,
)
from conftest import git
from optimus_target_support import (
    OUTPUT_ROOT,
    PRIMARY_METRIC,
    RECORDED_NOTE,
    RUN_BRANCH_PREFIX,
    ExperimentSpec,
    OptimusTarget,
    _manifest,  # pyright: ignore[reportPrivateUsage]
    _status,  # pyright: ignore[reportPrivateUsage]
    experiment_id,
    png_for,
)

SURFACE = "surfaces/sampler.yaml"
TEMPLATE = "template.json"
START_INPUTS: dict[str, object] = {"steps": 20, "cfg": 7.0, "denoise": 1.0}
RUNS = "/api/project/runs"


def surface_text(inputs: dict[str, object]) -> str:
    """The producer's layout: the node as a single-quoted key, its inputs indented beneath."""
    lines = ["'3':"] + [f"  {name}: {_scalar(value)}" for name, value in inputs.items()]
    return "\n".join(lines) + "\n"


def _scalar(value: object) -> str:
    return f"'{value}'" if isinstance(value, str) else str(value)


def template_text(inputs: dict[str, object] | None = None) -> str:
    graph = {
        "3": {"class_type": "KSampler", "inputs": inputs if inputs is not None else dict(START_INPUTS)},
        "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "model.safetensors"}},
    }
    return json.dumps(graph, indent=2) + "\n"


def compare_target(path: Path) -> OptimusTarget:
    """A target whose `main` carries the real source layout, so every run starts from steps 20."""
    target = empty_target(path)
    (path / "surfaces").mkdir()
    (path / SURFACE).write_text(surface_text(START_INPUTS))
    (path / TEMPLATE).write_text(template_text())
    git(path, "add", SURFACE, TEMPLATE)
    git(path, "-c", "user.name=CLO", "-c", "user.email=clo@local", "commit", "-m", "Add the workflow sources")
    return target


def tree_with(target: OptimusTarget, commit: str, files: dict[str, str | None]) -> str:
    """The tree of `commit` with `files` replaced (None removes one), built in a private index outside the target."""
    index = target.path.parent / "private-index"
    env = os.environ | {"GIT_INDEX_FILE": str(index)}

    def plumb(*args: str, text: str | None = None) -> str:
        done = subprocess.run(
            ["git", *args], cwd=target.path, env=env, input=text, capture_output=True, text=True, check=True
        )
        return done.stdout.strip()

    plumb("read-tree", commit)
    for name, content in files.items():
        if content is None:
            plumb("update-index", "--force-remove", name)
        else:
            blob = plumb("hash-object", "-w", "--stdin", text=content)
            plumb("update-index", "--add", "--cacheinfo", f"100644,{blob},{name}")
    tree = plumb("write-tree")
    index.unlink()
    return tree


def tip(target: OptimusTarget, run: str) -> str:
    """The run branch's tip, or `main`'s while the run has recorded nothing."""
    branch = f"refs/heads/{RUN_BRANCH_PREFIX}{run}"
    try:
        return git(target.path, "rev-parse", "--verify", "--quiet", branch)
    except Exception:  # noqa: BLE001 - `git` raises for a missing ref, which is the answer
        return git(target.path, "rev-parse", "main")


def measured_baseline(target: OptimusTarget, run: str, metrics: dict[str, float]) -> str:
    """A producer baseline whose fenced block carries a whole measured vector; its tree is `main`'s."""
    value = metrics[PRIMARY_METRIC]
    trailers = (
        f"CLO-Run: {run}\nCLO-Baseline: measured\nCLO-Primary-Metric: {PRIMARY_METRIC}\n"
        f"CLO-Primary-After: {value}\nCLO-Schema: 1"
    )
    block = json.dumps({"metrics_before": {}, "metrics_after": metrics}, indent=2)
    commit = _commit_on(target, run, f"clo: baseline {run}\n\n{trailers}\n\n```clo-metrics\n{block}\n```")
    write_baseline_artifacts(baseline_directory(target, run), run)
    return commit


def record(
    target: OptimusTarget,
    run: str,
    number: int,
    *,
    outcome: str = "success",
    inputs: dict[str, object] | None = None,
    files: dict[str, str | None] | None = None,
    constraints: list[tuple[str, str]] | None = None,
    measured_parent: list[str] | None = None,
    evidence: str | None = None,
    before: float | None = None,
    after: float | None = 0.5,
    metrics_before: dict[str, float] | None = None,
    metrics_after: dict[str, float] | None = None,
    fenced: bool = True,
    raw_block: str | None = None,
    hypothesis: str | None = None,
    artifacts: bool = True,
) -> str:
    """One experiment commit written as the producer writes it, on the run's branch, leaving the checkout alone.

    A success with `inputs` commits a tree whose surface file states them; every other record keeps the tip's tree.
    """
    name = experiment_id(number)
    parent = tip(target, run)
    changes = dict(files or {})
    if inputs is not None:
        changes[SURFACE] = surface_text(inputs)
    tree = tree_with(target, parent, changes) if changes else None
    spec = ExperimentSpec(number, outcome, scores={PRIMARY_METRIC: after if after is not None else 0.0})
    trailers = [f"CLO-Run: {run}", f"CLO-Experiment: {name}", f"CLO-Outcome: {outcome}"]
    if outcome == "abandoned":
        trailers.append("CLO-Abandoned: no_viable_change")
    trailers += [
        f"CLO-Primary-Metric: {PRIMARY_METRIC}",
        f"CLO-Primary-Before: {before if before is not None else 'N/A'}",
        f"CLO-Primary-After: {after if after is not None else 'N/A'}",
    ]
    trailers += [f"CLO-Constraint: {key}={status}" for key, status in constraints or []]
    if evidence is not None:
        trailers.append(f"CLO-Evidence: {evidence}")
    trailers += [f"CLO-Measured-Parent: {commit}" for commit in measured_parent or []]
    trailers += ["CLO-Schema: 1", f"CLO-Output-Dir: {run}/{name}"]
    story = hypothesis or f"{RECORDED_NOTE}-hypothesis-{run}-{name}"
    sections = f"Hypothesis:\n{story}\n\nChange:\nAdjust the sampler.\n\nResult:\nNo metrics."
    block = ""
    if raw_block is not None:
        block = f"\n\n```clo-metrics\n{raw_block}\n```"
    elif fenced:
        payload = {"metrics_before": metrics_before or {}, "metrics_after": metrics_after or {}}
        block = "\n\n```clo-metrics\n" + json.dumps(payload, indent=2) + "\n```"
    message = f"clo-exp: {story[:60]}\n\n{sections}\n\n" + "\n".join(trailers) + block
    commit = _commit_on(target, run, message, tree)
    if artifacts:
        image = png_for(run, number)
        directory = target.output_directory(run, number)
        target.image_file(run, number).parent.mkdir(parents=True)
        target.image_file(run, number).write_bytes(image)
        (directory / "status.json").write_text(json.dumps(_status(spec), indent=2))
        (directory / "logs.txt").write_text("")
        target.write_manifest(run, number, _manifest(spec, image))
    return commit


def artifacts_root(target: OptimusTarget) -> Path:
    return target.path / OUTPUT_ROOT


def comparison_url(run: dict[str, object], commit: str, base: str | None = None) -> str:
    suffix = f"?base={base}" if base is not None else ""
    return f"{RUNS}/{run['id']}/experiments/{commit}/comparison{suffix}"
