"""Support for the baseline approval tests: a project holding a committed run config, a substitute engine and a
fake ComfyUI workflow inspector.

The run config is the contract of `trellis_studio.run_config`. Where it is read from is PROVISIONAL (slice 120):

- the run config is `run-config.json` at the root of the `integration` branch, and its workflow is the file it names;
- a version is the latest commit on that branch that touches `run-config.json` or the workflow it names;
- a reference is a project-local file `.git/trellis-studio/references/<reference id>`.

The later task that reads versions from the proposal ref replaces these.
"""

import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import LOOPBACK_BASE_URL, git, make_project

BRANCH = "integration"
RUN_CONFIG_FILE = "run-config.json"
WORKFLOW_FILE = "workflow.json"
REFERENCES = Path(".git") / "trellis-studio" / "references"
ENGINE_SCRIPT = Path(__file__).with_name("substitute_engine.py")
# Deliberately awkward bytes: re-serialising this JSON would change them.
WORKFLOW_BYTES = (
    b'{ "nodes":[ {"id": 1, "type": "LoadImage", "title": "style_ref"},\r\n'
    b'{"id": 2, "type": "SaveImage"} ],\r\n"links" : [],  "version":0.4 }  \r\n'
)
EVALUATION_VERSION = "ev-1"
SLOT = "style_ref"
REFERENCE = "ref-lighthouse"


def complete_run_config(**changes: object) -> dict[str, object]:
    """A run config that satisfies the completeness rule in docs/model.md, with `changes` replacing top-level fields."""
    config: dict[str, object] = {
        "format": 1,
        "workflow": {"path": WORKFLOW_FILE},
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


@dataclass
class FakeInspector:
    """The ComfyUI boundary: reports the image input slots a workflow needs and its structural problems."""

    image_slots: set[str] = field(default_factory=lambda: {SLOT})
    problems: list[tuple[str, str]] = field(default_factory=list)

    async def inspect(self, workflow: bytes) -> "Inspection":
        return Inspection(frozenset(self.image_slots), tuple(Problem(kind, detail) for kind, detail in self.problems))


@dataclass(frozen=True)
class Problem:
    kind: str
    detail: str


@dataclass(frozen=True)
class Inspection:
    image_slots: frozenset[str]
    problems: tuple[Problem, ...]


class BaselineProject:
    """A real Git project whose `integration` branch holds committed run config versions."""

    def __init__(self, path: Path) -> None:
        self.path = make_project(path)
        git(self.path, "checkout", "-b", BRANCH)
        self.add_reference(REFERENCE)

    def commit(self, config: dict[str, object] | None = None, workflow: bytes = WORKFLOW_BYTES) -> str:
        """Commit a run config version to the branch and return its commit identifier."""
        (self.path / WORKFLOW_FILE).write_bytes(workflow)
        (self.path / RUN_CONFIG_FILE).write_text(json.dumps(config if config is not None else complete_run_config()))
        git(self.path, "add", RUN_CONFIG_FILE, WORKFLOW_FILE)
        git(self.path, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-m", "Draft run config")
        return git(self.path, "rev-parse", "HEAD")

    def add_reference(self, reference: str) -> None:
        file = self.path / REFERENCES / reference
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"reference-image-bytes")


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
        (run_dir / WORKFLOW_FILE).write_bytes(WORKFLOW_BYTES)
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
                str(run_dir / WORKFLOW_FILE),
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


def wait_until(condition: Callable[[], bool], what: str, timeout: float = 30) -> None:
    """Poll a condition on another process's evidence, failing with a clear message at the deadline."""
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(0.02)


@contextmanager
def open_studio(
    project: Path, engine: SubstituteEngine, inspector: FakeInspector | None = None
) -> Iterator[TestClient]:
    """The real application on `project`, with the substitute engine and fake inspector wired at the root."""
    from trellis_studio.app import create_app

    app = create_app(
        project_path=project,
        engine_command=engine.command,
        workflow_inspector=inspector or FakeInspector(),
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

