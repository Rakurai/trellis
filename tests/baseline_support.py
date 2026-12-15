"""Support for the baseline approval tests: a project whose proposal ref holds committed run config versions, a
substitute engine and a fake source of installed ComfyUI node types.

The run config is the contract of `trellis_studio.run_config`. A version is a commit on the proposal ref
`refs/trellis/proposal/integration` (docs/architecture.md) holding `run-config.json` and the workflow at
`workflows/baseline.json`. This module writes one with plain Git plumbing, independently of the studio's own code.
A reference is a directory of the studio's reference store, `.git/trellis-studio/references/<id>/`, holding `media`
and `reference.json`.
"""

import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psutil
import pytest
from fastapi.testclient import TestClient

from conftest import LOOPBACK_BASE_URL, make_project
from proposal_support import FakeNodeTypes
from trellis_studio.agent.runtime import AgentRuntime
from trellis_studio.engine_adapter import ProcessIdentity
from trellis_studio.node_types import NodeTypeSource

PROPOSAL_REF = "refs/trellis/proposal/integration"
RUN_CONFIG_FILE = "run-config.json"
PROPOSED_WORKFLOW = "workflows/baseline.json"
ENGINE_WORKFLOW_FILE = "workflow.json"
REFERENCES = Path(".git") / "trellis-studio" / "references"
ENGINE_SCRIPT = Path(__file__).with_name("substitute_engine.py")
# Deliberately awkward bytes: re-serialising this JSON would change them.
WORKFLOW_BYTES = (
    b'{ "nodes":[ {"id": 1, "type": "LoadImage", "title": "style_ref"},\r\n'
    b'{"id": 2, "type": "SaveImage"} ],\r\n"links" : [],  "version":0.4 }  \r\n'
)
EVALUATION_VERSION = "ev-1"
SLOT = "style_ref"
REFERENCE = "ab" * 16
PNG = b"\x89PNG\r\n\x1a\nreference-image-bytes"


def complete_run_config(**changes: object) -> dict[str, object]:
    """A run config that satisfies the completeness rule in docs/model.md, with `changes` replacing top-level fields."""
    config: dict[str, object] = {
        "format": 1,
        "workflow": {"path": PROPOSED_WORKFLOW},
        "bindings": [{"reference_id": REFERENCE, "purpose": "structure", "slot": SLOT}],
        "intended_change": {"kind": "baseline_only"},
        "evaluation": {
            "version": EVALUATION_VERSION,
            "checks": [
                {
                    "id": "aesthetic-floor",
                    "label": "Aesthetic floor",
                    "kind": "required",
                    "scope": "per_output",
                    "measure": "aesthetic",
                    "threshold": {"kind": "score", "direction": "at_least", "value": 0.7},
                    "evidence": "axis_score",
                }
            ],
        },
        "budget": {"seeds": [1234], "output_count": 1},
    }
    config.update(changes)
    return config


def plumb(project: Path, *args: str, stdin: bytes | None = None) -> str:
    """Run real Git in `project` with the fixture environment, feeding `stdin` as bytes, and return stdout."""
    result = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=project,
        env=os.environ,
        input=stdin,
        capture_output=True,
        check=True,
    )
    return result.stdout.decode().strip()


class BaselineProject:
    """A real Git project whose proposal ref can hold committed run config versions."""

    def __init__(self, path: Path) -> None:
        self.path = make_project(path)
        self.add_reference(REFERENCE)

    def commit(self, config: dict[str, object] | None = None, workflow: bytes = WORKFLOW_BYTES) -> str:
        """Add a version to the proposal ref and return its commit identifier."""
        text = json.dumps(config if config is not None else complete_run_config())
        return self.commit_text(text, workflow)

    def commit_text(self, run_config_text: str, workflow: bytes = WORKFLOW_BYTES) -> str:
        """Add a version whose run config file holds exactly `run_config_text`, readable or not."""
        parent = self.newest()
        config_blob = plumb(self.path, "hash-object", "-w", "--stdin", stdin=run_config_text.encode())
        workflow_blob = plumb(self.path, "hash-object", "-w", "--no-filters", "--stdin", stdin=workflow)
        workflows = plumb(self.path, "mktree", stdin=f"100644 blob {workflow_blob}\tbaseline.json\n".encode())
        entries = f"100644 blob {config_blob}\t{RUN_CONFIG_FILE}\n040000 tree {workflows}\tworkflows\n"
        tree = plumb(self.path, "mktree", stdin=entries.encode())
        parents = ["-p", parent] if parent else []
        commit = plumb(self.path, "commit-tree", tree, *parents, "-m", "Save proposal version")
        plumb(self.path, "update-ref", PROPOSAL_REF, commit)
        return commit

    def newest(self) -> str | None:
        command = ["git", "rev-parse", "--verify", "--quiet", PROPOSAL_REF]
        found = subprocess.run(command, cwd=self.path, env=os.environ, capture_output=True)
        return found.stdout.decode().strip() or None

    def add_reference(self, reference: str, content: bytes = PNG) -> None:
        """Attach a reference as the studio's reference store lays it out, with its purpose and media."""
        root = self.path / REFERENCES
        sequence = len(list(root.iterdir())) + 1 if root.is_dir() else 1
        (root / reference).mkdir(parents=True)
        (root / reference / "media").write_bytes(content)
        (root / reference / "reference.json").write_text(
            json.dumps(
                {
                    "format": 1,
                    "sequence": sequence,
                    "reference": {
                        "id": reference,
                        "purpose": "structure",
                        "filename": "pose.png",
                        "media_type": "image/png",
                        "size_bytes": len(content),
                        "added_at": "2026-01-01T00:00:00+00:00",
                    },
                }
            )
        )


@dataclass
class Invocation:
    run_id: str
    run_dir: Path
    workflow: bytes
    seeds: list[int]
    output_count: int
    bindings: list[dict[str, str]]
    evaluation_version: str


class SubstituteEngine:
    """The substitute engine's launch command and its marker-file controls."""

    def __init__(self, control: Path) -> None:
        self.control = control
        self.command = [sys.executable, str(ENGINE_SCRIPT)]

    def release_render(self) -> None:
        (self.control / "release-render").touch()

    def report(
        self,
        outputs: list[dict[str, object]] | None = None,
        aggregates: dict[str, float] | None = None,
        ending: str | None = None,
        crash_after: int | None = None,
    ) -> None:
        """Shape the evidence the substitute's manifest reports; see `substitute_engine` for the keys."""
        body: dict[str, object] = {"outputs": outputs or []}
        if aggregates is not None:
            body["aggregates"] = aggregates
        if ending is not None:
            body["ending"] = ending
        if crash_after is not None:
            body["crash_after"] = crash_after
        (self.control / "report.json").write_text(json.dumps(body))

    def linger_after_finishing(self) -> None:
        (self.control / "linger").touch()

    def release_exit(self) -> None:
        (self.control / "release-exit").touch()

    def invocations(self) -> list[Invocation]:
        found = []
        for record in sorted((self.control / "invocations").glob("*.json")):
            body = json.loads(record.read_text())
            found.append(
                Invocation(
                    run_id=body["run_id"],
                    run_dir=Path(body["run_dir"]),
                    workflow=record.with_suffix(".workflow").read_bytes(),
                    seeds=body["seeds"],
                    output_count=body["output_count"],
                    bindings=body["bindings"],
                    evaluation_version=body["evaluation_version"],
                )
            )
        return found

    def kill(self, run_id: str) -> None:
        """End the engine process of one run at once, as a crash or the operating system does, with no cleanup."""
        pid = int(json.loads((self.control / "invocations" / f"{run_id}.json").read_text())["pid"])
        os.kill(pid, signal.SIGKILL)

    def await_exit(self, run_id: str) -> int:
        """Wait for one run's engine process to end and return its exit code; negative means a signal ended it.

        The engine is a child of the test process, so reaping it here leaves no zombie behind and the process is wholly
        gone for the studio's next read.
        """
        pid = int(json.loads((self.control / "invocations" / f"{run_id}.json").read_text())["pid"])
        ended: list[int] = []

        def reaped() -> bool:
            try:
                done, status = os.waitpid(pid, os.WNOHANG)
            except ChildProcessError:
                ended.append(0)
                return True
            if done:
                ended.append(os.waitstatus_to_exitcode(status))
            return bool(done)

        wait_until(reaped, f"the engine of run {run_id} to exit")
        return ended[0]

    def launch_stray(self, run_dir: Path, run_id: str, seeds: tuple[int, ...] = (7,)) -> subprocess.Popen[bytes]:
        """Start a substitute engine that no attempt records, as a launch whose record write never happened leaves."""
        run_dir.mkdir(parents=True)
        (run_dir / ENGINE_WORKFLOW_FILE).write_bytes(WORKFLOW_BYTES)
        goal = {"evaluation_version": EVALUATION_VERSION, "seeds": list(seeds), "output_count": len(seeds)}
        (run_dir / "goal-spec.json").write_text(json.dumps({**goal, "bindings": [], "checks": []}))
        return subprocess.Popen(
            [
                *self.command,
                "evaluate",
                "--run-dir",
                str(run_dir),
                "--run-id",
                run_id,
                "--workflow",
                str(run_dir / ENGINE_WORKFLOW_FILE),
                "--goal-spec",
                str(run_dir / "goal-spec.json"),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

    def launch_count(self) -> int:
        return len(self.invocations()) if (self.control / "invocations").exists() else 0

    def await_launches(self, count: int) -> list[Invocation]:
        wait_until(lambda: self.launch_count() >= count, f"{count} engine launches")
        return self.invocations()


def live_identity() -> ProcessIdentity:
    """The identity of a process that is running, the test process itself, as the adapter observes it."""
    return ProcessIdentity(os.getpid(), datetime.fromtimestamp(psutil.Process().create_time(), UTC))


def identity_of_another_start() -> ProcessIdentity:
    """A running process's id with a start time ten seconds off, as a reused process id looks."""
    live = live_identity()
    return ProcessIdentity(live.pid, live.started_at - timedelta(seconds=10))


def gone_identity() -> ProcessIdentity:
    """The identity of a process that existed, ended and was reaped: no process holds its id."""
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    identity = ProcessIdentity(process.pid, datetime.fromtimestamp(psutil.Process(process.pid).create_time(), UTC))
    process.kill()
    process.wait()
    return identity


def wait_until(condition: Callable[[], bool], what: str, timeout: float = 30) -> None:
    """Poll a condition on another process's evidence, failing with a clear message at the deadline."""
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(0.02)


@contextmanager
def open_studio(
    project: Path, engine: SubstituteEngine, node_types: NodeTypeSource | None = None, agent: AgentRuntime | None = None
) -> Iterator[TestClient]:
    """The real application on `project`, with the substitute engine, a source of installed node types and, when a
    test converses, the Studio Agent runtime wired at the root. The default source reports exactly the node types the
    example workflow uses."""
    from trellis_studio.app import create_app

    app = create_app(
        project_path=project,
        engine_command=engine.command,
        node_types=node_types or FakeNodeTypes(),
        agent=agent,
    )
    with TestClient(app, base_url=LOOPBACK_BASE_URL, client=("127.0.0.1", 50000)) as client:
        yield client


def allow_outputs(count: int, monkeypatch: "pytest.MonkeyPatch") -> None:
    """Lift the adapter's one-output capacity so a test can approve a batch; remove with the adapter's limit."""
    from trellis_studio.engine_adapter import EngineAdapter

    monkeypatch.setattr(EngineAdapter, "capacity", count)


def batch_config(*checks: dict[str, object], seeds: tuple[int, ...] = (11, 22, 33)) -> dict[str, object]:
    """A complete run config declaring one output per seed and judged by `checks`."""
    return complete_run_config(
        evaluation={"version": EVALUATION_VERSION, "checks": list(checks)},
        budget={"seeds": list(seeds), "output_count": len(seeds)},
    )


def set_control_directory(directory: Path, monkeypatch_setenv: Callable[[str, str], None]) -> SubstituteEngine:
    directory.mkdir()
    monkeypatch_setenv("SUBSTITUTE_ENGINE_CONTROL", str(directory))
    return SubstituteEngine(directory)

