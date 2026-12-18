"""A disposable Optimus target built with plain Git, standing in for one made at the command line outside Trellis.

Two halves, as in production. Git holds the commits and the workflow sources, each commit an ordinary prose message with
no `CLO-` line. The records the installed CLI reports for them (`clo runs`, `clo history`, `clo show`) are the
target's `ledger`, written beside it for `tests/fake_clo.py` to serve (see `tests/clo_records.py`). Experiment ids
repeat in every run.

- A run is the branch `clo/experiments/<run id>` with run ids like `run-20261201-101500`, starting from the checked-out
  branch.
- An experiment's media sit under the ignored directory `clo/output/<output subpath>/`, by default
  `<run id>/<experiment id>`, claimed as a comfy-opt run directory: `status.json`, `manifest.json`, `logs.txt` and
  `outputs/replica-<r>/<node>-<index>/<file>`. The manifest's `run_id`, and each output identity's, is the experiment
  id; the directory's name is a separate fact (a repair is kept in `<run id>/<experiment id>/attempt-<n>`).

Tests state expectations about behavior and never about this layout, so a correction here changes no assertion.
"""

import hashlib
import json
import stat
import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from clo_records import Ledger, history_entry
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


def recorded_manifest_note(number: int) -> str:
    """The prose note `_manifest` records."""
    return f"{RECORDED_NOTE}-manifest-{experiment_id(number)}"


@dataclass
class ExperimentSpec:
    number: int
    outcome: str = "measured"
    """`measured` or `abandoned`, the two outcomes the CLI reports. An abandoned record has no after-set."""
    evaluator_kind: str = "stub"
    scores: dict[str, float] = field(default_factory=lambda: {PRIMARY_METRIC: 0.5})
    checks: list[dict[str, object]] = field(default_factory=list)
    record_output: bool = True
    """False leaves `output_subpath` null in the record, as a record made without an output location does."""
    output_subpath: str | None = None
    """What the record's `output_subpath` says, and where the media are kept, instead of `<run>/<experiment>`."""
    write_artifacts: bool = True
    abandon_reason: str = "no_viable_change"
    """What `abandon_reason` states for an abandoned record: a token or plain sentence with spaces, or empty."""


@dataclass(frozen=True)
class Experiment:
    run: str
    number: int
    outcome: str
    commit: str
    image: bytes
    output_dir: str = ""

    @property
    def identifier(self) -> str:
        return experiment_id(self.number)


@dataclass
class OptimusTarget:
    path: Path
    experiments: dict[tuple[str, int], Experiment]
    ledger: Ledger = field(default_factory=Ledger)
    """What the target's CLI reports. A builder that adds to it publishes it."""

    def experiment(self, run: str, number: int) -> Experiment:
        return self.experiments[(run, number)]

    def branch(self, run: str) -> str:
        return f"{RUN_BRANCH_PREFIX}{run}"

    def output_directory(self, run: str, number: int) -> Path:
        recorded = self.experiments.get((run, number))
        return self.path / OUTPUT_ROOT / (recorded.output_dir if recorded else f"{run}/{experiment_id(number)}")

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
                    }
                ],
            }
        ],
        "aggregates": spec.scores,
        "references": [],
        "failure": None,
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


def subpath_of(run: str, spec: ExperimentSpec) -> str:
    return spec.output_subpath if spec.output_subpath is not None else f"{run}/{experiment_id(spec.number)}"


def prose(spec: ExperimentSpec) -> str:
    """An ordinary commit message: nothing in it is read, and nothing in it is a record."""
    return f"Experiment {experiment_id(spec.number)}: adjust the sampler"


def record_experiment(
    target: OptimusTarget,
    run: str,
    spec: ExperimentSpec,
    commit: str,
    *,
    parent: str | None = None,
    constraints: dict[str, str] | None = None,
    evidence_ref: str | None = None,
    before: dict[str, float] | None = None,
    after: dict[str, float] | None = None,
) -> None:
    """Add the experiment to the target's records, with its media when `spec` writes them, and publish. The record's
    own after-set is the spec's scores unless `after` says otherwise; an abandoned record has none."""
    abandoned = spec.outcome == "abandoned"
    states = constraints if constraints is not None else {"safety": "passed"}
    entry = history_entry(
        run,
        experiment_id(spec.number),
        commit,
        primary=PRIMARY_METRIC,
        before={PRIMARY_METRIC: 0.4} if before is None else before,
        after={} if abandoned else dict(spec.scores) if after is None else after,
        parent=parent,
        subpath=subpath_of(run, spec) if spec.record_output else None,
        outcome=spec.outcome,
        eligible=not abandoned and all(status == "passed" for status in states.values()),
        constraints={} if abandoned else states,
        hypothesis=recorded_hypothesis(run, spec.number),
        abandon_reason=spec.abandon_reason if abandoned else "",
        evidence_ref=evidence_ref,
    )
    image = png_for(run, spec.number)
    subpath = subpath_of(run, spec)
    target.experiments[(run, spec.number)] = Experiment(run, spec.number, spec.outcome, commit, image, subpath)
    if spec.write_artifacts:
        directory = target.output_directory(run, spec.number)
        target.image_file(run, spec.number).parent.mkdir(parents=True)
        target.image_file(run, spec.number).write_bytes(image)
        (directory / "status.json").write_text(json.dumps(_status(spec), indent=2))
        (directory / "logs.txt").write_text("")
        target.write_manifest(run, spec.number, _manifest(spec, image))
    target.ledger.add(target.path, entry)
    target.ledger.publish(target.path)


def build_target(
    path: Path, runs: dict[str, list[ExperimentSpec]], branch_from: dict[str, str] | None = None
) -> OptimusTarget:
    """A Git repository with an ordinary `main` and, per run, the branch the producer creates from it.

    The producer branches from whatever is checked out. `branch_from` names a run whose branch another run starts from.

    The output directory is ignored by Git and holds each experiment's status, manifest and image as a producer leaves
    them. There is no Trellis marker, proposal, attempt, cache or conversation.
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
    target.ledger.publish(path)
    for run, specs in runs.items():
        base = target.branch((branch_from or {})[run]) if run in (branch_from or {}) else "main"
        git(path, "checkout", "-b", target.branch(run), base)
        for spec in specs:
            (path / "template.json").write_text(json.dumps({"nodes": [], "run": run, "after": spec.number}) + "\n")
            git(path, "add", "template.json")
            git(path, *COMMIT_IDENTITY, "commit", "-m", prose(spec))
            record_experiment(target, run, spec, git(path, "rev-parse", "HEAD"))
    git(path, "checkout", "main")
    return target


def two_runs(path: Path) -> OptimusTarget:
    """An older run and a newer one. Both hold exp-001 and exp-002, and the older also holds exp-003."""
    return build_target(
        path,
        {
            OLDER: [ExperimentSpec(1), ExperimentSpec(2), ExperimentSpec(3)],
            NEWER: [ExperimentSpec(1), ExperimentSpec(2)],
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
