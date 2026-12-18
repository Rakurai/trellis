"""Disposable Optimus histories with real workflow sources, for the revision comparison.

Wire contract the comparison route must satisfy (designer-stated; the producers add nothing):

`GET /api/project/runs/{run id}/experiments/{commit}/comparison`, with an optional `base=<commit>`. The selected
revision is resolved by run and commit as the experiment route resolves it. A user-selected `base` is a 40-hex commit
the project's run histories record (an experiment or a measured baseline, in any run); anything
else answers 404 `base_not_found` and is never replaced by another revision. The body is:

- `selected`: `{"commit", "experiment"}`.
- `base`: `{"status": "measured_parent", "run": {"id", "branch"}, "commit", "experiment", "kind", "basis"}` for the
  automatic base, `{"status": "selected", "run", "commit", "experiment", "kind"}` for a user-selected one, or
  `{"status": "unavailable", "reason"}` with `reason` `unresolved_parent`. `kind` is `experiment` or `baseline`;
  `experiment` is the record's id or null; `basis` is `recorded`. The automatic base is the record's `measured_parent`
  when its run records that commit, and nothing else.
- `edits`: `{"status": "available", "changes": [{"node", "class_type", "input", "change", "before", "after"}]}` or
  `{"status": "unavailable", "reason"}` with `reason` `base_missing`, `source_missing` or `source_unreadable`. `change`
  is `added`, `changed` or `removed`; an absent side is null. Changes are ordered by node then input.
- `diff`: `{"status": "available", "text"}` (the CLI's patch for the automatic base, Git's unified diff for a chosen
  one; empty when nothing changed) or `{"status": "unavailable", "reason"}` with `reason` `base_missing` or
  `diff_too_large`.
- `measures`: `[{"name", "selected", "base"}]` ordered by name, each side `{"status": "measured", "value"}` or
  `{"status": "unavailable"}`. A side states a name only from its own record's after-set.
- `checks`: the selected record's `[{"name", "status"}]` with `status` `passed`, `failed` or `unverified`.
- `evidence_ref`: the selected record's `evidence_ref` or null.

A success commits the evaluated tree; an abandoned record keeps its parent's tree. The surface file is single-quoted
node keys with indented inputs, `template.json` maps node strings to `class_type` and `inputs`.
"""

import json
import os
import subprocess
from pathlib import Path

from browse_history_support import (
    _commit_on,  # pyright: ignore[reportPrivateUsage]
    empty_target,
)
from conftest import git
from optimus_target_support import (
    OUTPUT_ROOT,
    PRIMARY_METRIC,
    RUN_BRANCH_PREFIX,
    ExperimentSpec,
    OptimusTarget,
    prose,
    record_experiment,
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


def record(
    target: OptimusTarget,
    run: str,
    number: int,
    *,
    outcome: str = "measured",
    inputs: dict[str, object] | None = None,
    files: dict[str, str | None] | None = None,
    constraints: dict[str, str] | None = None,
    measured_parent: str | None = None,
    evidence: str | None = None,
    after: float | None = 0.5,
    metrics_before: dict[str, float] | None = None,
    metrics_after: dict[str, float] | None = None,
    artifacts: bool = True,
) -> str:
    """One experiment commit on the run's branch, leaving the checkout alone, and its record in the CLI's answers.

    A record with `inputs` or `files` commits a tree stating them; every other record keeps the tip's tree. Its
    after-set is `metrics_after`, else the primary metric at `after` (none when `after` is None).
    """
    changes = dict(files or {})
    if inputs is not None:
        changes[SURFACE] = surface_text(inputs)
    parent = tip(target, run)
    tree = tree_with(target, parent, changes) if changes else None
    scores = {PRIMARY_METRIC: after if after is not None else 0.0}
    spec = ExperimentSpec(number, outcome, scores=scores, write_artifacts=artifacts)
    commit = _commit_on(target, run, prose(spec), tree)
    stated = metrics_after if metrics_after is not None else {} if after is None else {PRIMARY_METRIC: after}
    record_experiment(
        target,
        run,
        spec,
        commit,
        parent=measured_parent,
        constraints=constraints,
        evidence_ref=evidence,
        before=metrics_before,
        after=stated,
    )
    return commit


def artifacts_root(target: OptimusTarget) -> Path:
    return target.path / OUTPUT_ROOT


def comparison_url(run: dict[str, object], commit: str, base: str | None = None) -> str:
    suffix = f"?base={base}" if base is not None else ""
    return f"{RUNS}/{run['id']}/experiments/{commit}/comparison{suffix}"
