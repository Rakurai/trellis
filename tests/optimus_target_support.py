"""A disposable Optimus target built with plain Git, standing in for one made at the command line outside Trellis.

The layout is the one the pinned producers write: Optimus `3e068cc` (`clo/core/git_ops.py`, `clo/core/run_loop.py`) and
the comfy-opt adapter `b370096` (`comfy_opt/core/run_files.py`, `comfy_opt/core/run_record.py`).

- A run is the branch `clo/experiments/<run id>` with run ids like `run-20261201-101500`. It starts from the checked-out
  branch with an empty `clo: start run <run id>` commit that carries no trailers.
- An experiment commit is `clo-exp: <hypothesis>` (or `clo-abandoned: <id> (<reason>)`) whose message carries the
  `CLO-Run`, `CLO-Experiment` (`exp-001`), `CLO-Outcome` (`success`, `revise` or `abandoned`), `CLO-Primary-*`,
  `CLO-Schema` and `CLO-Output-Dir` (`<run id>/<experiment id>`) trailers. Experiment ids repeat in every run.
- The experiment's media sit under the ignored directory `clo/output/<run id>/<experiment id>/`, claimed as a comfy-opt
  run directory: `status.json`, `manifest.json`, `logs.txt` and `outputs/replica-<r>/<node>-<index>/<file>`. The
  manifest's `run_id`, and each output identity's, is the experiment id (the directory's name), not the outer run id.

Tests state expectations about behavior and never about this syntax, so a correction here changes no assertion.
"""

import hashlib
import json
import stat
import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from conftest import git

OLDER = "run-20261201-101500"
NEWER = "run-20261203-094500"
RUN_BRANCH_PREFIX = "clo/experiments/"
OUTPUT_ROOT = "clo/output"
IMAGE_FILE = "outputs/replica-0/9-0/ComfyUI_00001_.png"
PRIMARY_METRIC = "weighted_blend"
COMMIT_IDENTITY = ("-c", "user.name=CLO", "-c", "user.email=clo@local")

RECORDED_NOTE = "CANARY-RECORDED-TEXT"
"""Text an optimizer or evaluator authored. A record's detail carries it exactly as stored."""

IMAGE_SIDE = 8


def png_for(run: str, number: int) -> bytes:
    """A valid PNG whose pixels differ for every (run, number), so another record's image is visible in the bytes."""
    colour = hashlib.sha256(f"{run}/{number}".encode()).digest()[:3]
    scanlines = (b"\x00" + colour * IMAGE_SIDE) * IMAGE_SIDE

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", IMAGE_SIDE, IMAGE_SIDE, 8, 2, 0, 0, 0)
    body = chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(scanlines)) + chunk(b"IEND", b"")
    return b"\x89PNG\r\n\x1a\n" + body


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def experiment_id(number: int) -> str:
    return f"exp-{number:03d}"


def recorded_hypothesis(run: str, number: int) -> str:
    """The hypothesis text `_commit_message` writes for a non-abandoned record."""
    return f"{RECORDED_NOTE}-hypothesis-{run}-{experiment_id(number)}"


def recorded_abandon_note(run: str, number: int) -> str:
    """The note in the JSON block `_commit_message` writes for an abandoned record."""
    return f"{RECORDED_NOTE}-abandon-{run}-{experiment_id(number)}"


def recorded_manifest_note(number: int) -> str:
    """The prose note `_manifest` records."""
    return f"{RECORDED_NOTE}-manifest-{experiment_id(number)}"


@dataclass
class ExperimentSpec:
    number: int
    outcome: str = "success"
    """`success`, `revise` or `abandoned`, the three outcomes the pinned producer commits."""
    evaluator_kind: str = "stub"
    scores: dict[str, float] = field(default_factory=lambda: {PRIMARY_METRIC: 0.5})
    checks: list[dict[str, object]] = field(default_factory=list)
    record_output: bool = True
    """False leaves the `CLO-Output-Dir` trailer off the commit, as a record made without an output location does."""
    output_subpath: str | None = None
    """What the `CLO-Output-Dir` trailer says, when it differs from the experiment's own directory."""
    write_artifacts: bool = True
    abandon_reason: str = "no_viable_change"
    """What `CLO-Abandoned` states for an abandoned record: a token or plain sentence with spaces."""
    output_error: str | None = None
    """The error text the manifest records on its output slot."""
    failure: dict[str, object] | None = None
    """The failure the manifest records, e.g. a message and the node identifier."""


@dataclass(frozen=True)
class Experiment:
    run: str
    number: int
    outcome: str
    commit: str
    image: bytes

    @property
    def identifier(self) -> str:
        return experiment_id(self.number)


@dataclass
class OptimusTarget:
    path: Path
    experiments: dict[tuple[str, int], Experiment]

    def experiment(self, run: str, number: int) -> Experiment:
        return self.experiments[(run, number)]

    def branch(self, run: str) -> str:
        return f"{RUN_BRANCH_PREFIX}{run}"

    def output_directory(self, run: str, number: int) -> Path:
        return self.path / OUTPUT_ROOT / run / experiment_id(number)

    def manifest_file(self, run: str, number: int) -> Path:
        return self.output_directory(run, number) / "manifest.json"

    def image_file(self, run: str, number: int) -> Path:
        return self.output_directory(run, number) / IMAGE_FILE

    def read_manifest(self, run: str, number: int) -> dict[str, object]:
        manifest: dict[str, object] = json.loads(self.manifest_file(run, number).read_text())
        return manifest

    def write_manifest(self, run: str, number: int, manifest: dict[str, object]) -> None:
        self.manifest_file(run, number).write_text(json.dumps(manifest, indent=2))


def _manifest(spec: ExperimentSpec, image: bytes) -> dict[str, object]:
    """`ResultsManifest` as comfy-opt writes it for one scored output; its run id is the experiment id."""
    name = experiment_id(spec.number)
    return {
        "layout_version": 1,
        "run_id": name,
        "state": "complete",
        "graph_sha256": "0" * 64,
        "evaluator": {"version": "test-1", "kind": spec.evaluator_kind},
        "replicas": [
            {
                "replica_index": 0,
                "seeds": {"3": 1},
                "outputs": [
                    {
                        "identity": {"run_id": name, "replica_index": 0, "node_id": "9", "output_index": 0},
                        "status": "scored",
                        "file": IMAGE_FILE,
                        "sha256": sha256(image),
                        "decoded": True,
                        "width": IMAGE_SIDE,
                        "height": IMAGE_SIDE,
                        "scores": spec.scores,
                        "checks": spec.checks,
                        **({"error": spec.output_error} if spec.output_error is not None else {}),
                    }
                ],
            }
        ],
        "aggregates": spec.scores,
        "references": [],
        "failure": spec.failure,
        "prose": {"note": recorded_manifest_note(spec.number)},
    }


def _status(spec: ExperimentSpec) -> dict[str, object]:
    return {
        "layout_version": 1,
        "run_id": experiment_id(spec.number),
        "state": "complete",
        "started_at": "2026-12-01T10:15:00+00:00",
        "updated_at": "2026-12-01T10:16:00+00:00",
        "failure": None,
    }


def _commit_message(run: str, spec: ExperimentSpec, before: float) -> str:
    """The message `commit_experiment` or `commit_abandoned` writes.

    The producer follows the trailers with a fenced metrics block, so trailers are not the last paragraph. The block's
    exact fence was not among the supplied provider files; the fenced paragraph below stands in for it, and the reader
    must neither depend on its content nor on the trailers being last.
    """
    name = experiment_id(spec.number)
    subpath = spec.output_subpath if spec.output_subpath is not None else f"{run}/{name}"
    output = [f"CLO-Output-Dir: {subpath}"] if spec.record_output else []
    if spec.outcome == "abandoned":
        trailers = [
            f"CLO-Run: {run}",
            f"CLO-Experiment: {name}",
            "CLO-Outcome: abandoned",
            f"CLO-Abandoned: {spec.abandon_reason}",
            "CLO-Schema: 1",
            *output,
        ]
        note = recorded_abandon_note(run, spec.number)
        body = f'```json\n{{"reason": "{spec.abandon_reason}", "note": "{note}"}}\n```'
        return f"clo-abandoned: {name} ({spec.abandon_reason})\n\n{body}\n\n" + "\n".join(trailers)
    after = spec.scores[PRIMARY_METRIC] if spec.outcome == "success" else None
    result = f"{PRIMARY_METRIC}: {before} → {after}" if after is not None else "No metrics."
    hypothesis = recorded_hypothesis(run, spec.number)
    sections = [
        f"Hypothesis:\n{hypothesis}",
        f"Change:\nAdjust the sampler steps for {name}.",
        f"Result:\n{result}",
    ]
    if spec.outcome == "success":
        sections.append("Lesson:\nMore steps helped.")
    trailers = [
        f"CLO-Run: {run}",
        f"CLO-Experiment: {name}",
        f"CLO-Outcome: {spec.outcome}",
        f"CLO-Primary-Metric: {PRIMARY_METRIC}",
        f"CLO-Primary-Before: {before}",
        f"CLO-Primary-After: {after if after is not None else 'N/A'}",
        "CLO-Schema: 1",
        *output,
    ]
    metrics = f'```json\n{{"before": {{"{PRIMARY_METRIC}": {before}}}, "after": {{}}}}\n```'
    subject = f"clo-exp: {hypothesis[:60]}"
    return f"{subject}\n\n" + "\n\n".join(sections) + "\n\n" + "\n".join(trailers) + "\n\n" + metrics


def build_target(
    path: Path, runs: dict[str, list[ExperimentSpec]], branch_from: dict[str, str] | None = None
) -> OptimusTarget:
    """A Git repository with an ordinary `main` and, per run, the branch the producer creates from it.

    The producer branches from whatever is checked out. `branch_from` names a run whose branch another run starts from,
    so the later run's history holds the earlier run's experiment commits and their trailers.

    Each run branch holds the start commit and then that run's experiment commits, so a run's commits are told apart
    by their trailers and never by position. The output directory is ignored by Git and holds each experiment's status,
    manifest and image as a producer leaves them. There is no Trellis marker, proposal, attempt, cache or conversation.
    """
    path.mkdir(parents=True)
    git(path, "init", "-b", "main")
    (path / ".gitignore").write_text(f"{OUTPUT_ROOT}/\n")
    (path / "clo").mkdir()
    (path / "clo" / "manifest.json").write_text('{"id": "lighthouse", "platform": "comfy-opt"}\n')
    policy = f"objective:\n  primary_metric: {PRIMARY_METRIC}\n  direction: maximize\n"
    (path / "clo" / "policy.yaml").write_text(policy)
    (path / "template.json").write_text('{"nodes": []}\n')
    git(path, "add", ".gitignore", "clo/manifest.json", "clo/policy.yaml", "template.json")
    git(path, *COMMIT_IDENTITY, "commit", "-m", "Prepare the target")
    target = OptimusTarget(path, {})
    for run, specs in runs.items():
        base = target.branch((branch_from or {})[run]) if run in (branch_from or {}) else "main"
        git(path, "checkout", "-b", target.branch(run), base)
        git(path, *COMMIT_IDENTITY, "commit", "--allow-empty", "-m", f"clo: start run {run}")
        for spec in specs:
            (path / "template.json").write_text(json.dumps({"nodes": [], "run": run, "after": spec.number}) + "\n")
            git(path, "add", "template.json")
            git(path, *COMMIT_IDENTITY, "commit", "-m", _commit_message(run, spec, before=0.4))
            image = png_for(run, spec.number)
            experiment = Experiment(run, spec.number, spec.outcome, git(path, "rev-parse", "HEAD"), image)
            target.experiments[(run, spec.number)] = experiment
            if spec.write_artifacts:
                directory = target.output_directory(run, spec.number)
                target.image_file(run, spec.number).parent.mkdir(parents=True)
                target.image_file(run, spec.number).write_bytes(image)
                (directory / "status.json").write_text(json.dumps(_status(spec), indent=2))
                (directory / "logs.txt").write_text("")
                target.write_manifest(run, spec.number, _manifest(spec, image))
    git(path, "checkout", "main")
    return target


def two_runs(path: Path) -> OptimusTarget:
    """An older run and a newer one. Both hold exp-001 and exp-002, and the older also holds exp-003."""
    return build_target(
        path,
        {
            OLDER: [ExperimentSpec(1, "success"), ExperimentSpec(2, "revise"), ExperimentSpec(3, "success")],
            NEWER: [ExperimentSpec(1, "revise"), ExperimentSpec(2, "success")],
        },
    )


def one_run(path: Path, spec: ExperimentSpec) -> OptimusTarget:
    return build_target(path, {OLDER: [spec]})


def observable_state(root: Path) -> dict[str, tuple[bytes | str | None, int, int]]:
    """Everything browsing must leave alone: every file and directory under the target, `.git` included.

    Each entry is its content (bytes, a link's target, or nothing for a directory), permission bits and, for a file,
    its modification time, so a rewrite of identical bytes, a new lock file, a cache directory or a refreshed index
    is a difference. Read with the filesystem only, so observing changes nothing.
    """
    state: dict[str, tuple[bytes | str | None, int, int]] = {}
    for path in sorted(root.rglob("*")):
        info = path.lstat()
        mode = stat.S_IMODE(info.st_mode)
        if path.is_symlink():
            state[str(path.relative_to(root))] = (str(path.readlink()), mode, 0)
        elif path.is_file():
            state[str(path.relative_to(root))] = (path.read_bytes(), mode, info.st_mtime_ns)
        else:
            state[str(path.relative_to(root))] = (None, mode, 0)
    return state
