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
from datetime import UTC, datetime
from pathlib import Path

import psutil
import pytest
from fastapi.testclient import TestClient

from conftest import LOOPBACK_BASE_URL, make_project
from proposal_support import PROPOSAL_REF, RUN_CONFIG_FILE, FakeNodeTypes
from substitute_engine import SCORES
from trellis_studio.agent.runtime import AgentRuntime
from trellis_studio.completeness import NodeTypeSource
from trellis_studio.engine_adapter import EngineCommands, ProcessIdentity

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
                    "kind": "score_axis",
                    "measure": "aesthetic",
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
        parent = self.newest()
        config_blob = plumb(self.path, "hash-object", "-w", "--stdin", stdin=text.encode())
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
    """What one `evaluate` invocation recorded: the target it was given and what the target held."""

    run_id: str
    run_dir: Path  # the engine's output root
    target: Path
    argv: list[str]
    comfyui_url: str | None
    has_import_record: bool
    axes: list[str]
    pinned_inputs: list[dict[str, object]]
    bindings: list[dict[str, str]]
    workflow: bytes  # the target's `source.json`

    @property
    def evaluation_dir(self) -> Path:
        """Where the engine writes this run's `status.json`, `manifest.json` and outputs."""
        return self.run_dir / "evaluations" / self.run_id

    @property
    def seed(self) -> object:
        return self.pinned_inputs[0]["value"] if self.pinned_inputs else None


@dataclass
class ImportRecord:
    """What one `import` invocation recorded."""

    argv: list[str]
    target: Path
    comfyui_url: str | None


class SubstituteEngine:
    """The substitute engine's command and its marker-file controls."""

    def __init__(self, control: Path) -> None:
        self.control = control
        self.command = [sys.executable, str(ENGINE_SCRIPT)]
        self.commands = EngineCommands(import_command=self.command, evaluate_command=self.command)

    def release_render(self) -> None:
        (self.control / "release-render").touch()

    def report(
        self,
        outputs: list[dict[str, object]] | None = None,
        aggregates: dict[str, float] | None = None,
        ending: str | None = None,
        evaluator_kind: str | None = None,
        failure: dict[str, str | None] | None = None,
    ) -> None:
        """Shape what the substitute reports; see `substitute_engine` for the keys."""
        body: dict[str, object] = {"outputs": outputs or []}
        for key, value in (
            ("aggregates", aggregates),
            ("ending", ending),
            ("evaluator_kind", evaluator_kind),
            ("failure", failure),
        ):
            if value is not None:
                body[key] = value
        (self.control / "report.json").write_text(json.dumps(body))

    def default_scores(self, scores: dict[str, float]) -> None:
        (self.control / "default-scores.json").write_text(json.dumps(scores))

    def output_count(self, count: int) -> None:
        """The number of `SaveImage` outputs the next imports create."""
        (self.control / "output-count").write_text(str(count))

    def template(self, template: dict[str, object]) -> None:
        """The API-format template the next imports write, in place of the default."""
        (self.control / "template.json").write_text(json.dumps(template))

    def imported_platform_config(self, settings: dict[str, object] | None) -> None:
        """The `platform_config` the next imports write into the target's manifest, as the engine's own import would;
        `None` writes an explicit null, which the manifest schema allows as it does an omitted key."""
        (self.control / "platform-config.json").write_text(json.dumps(settings))

    def reported_seed_inputs(self, reported: object) -> None:
        """The `seed_inputs` value the next imports print, in place of the locations derived from the template."""
        (self.control / "seed-inputs.json").write_text(json.dumps(reported))

    def omit_seed_inputs(self) -> None:
        """Make the next imports print a successful report without a `seed_inputs` key."""
        (self.control / "omit-seed-inputs").touch()

    def print_import_stdout(self, text: str) -> None:
        """Make the next imports print `text`, as is, as their stdout."""
        (self.control / "import-stdout.txt").write_text(text)

    def fail_import(self, text: str) -> None:
        """Make `import` print `text` to stderr and exit 1 before creating anything."""
        (self.control / "fail-import").write_text(text)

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
                    target=Path(body["target"]),
                    argv=body["argv"],
                    comfyui_url=body["comfyui_url"],
                    has_import_record=body["has_import_record"],
                    axes=body["axes"],
                    pinned_inputs=body["pinned_inputs"],
                    bindings=body["bindings"],
                    workflow=record.with_suffix(".workflow").read_bytes(),
                )
            )
        return found

    def imports(self) -> list[ImportRecord]:
        directory = self.control / "imports"
        files = sorted(directory.glob("*.json")) if directory.exists() else []
        records = [json.loads(file.read_text()) for file in files]
        return [ImportRecord(r["argv"], Path(r["target"]), r["comfyui_url"]) for r in records]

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

    def launch_stray(self, run_dir: Path, run_id: str) -> subprocess.Popen[bytes]:
        """Start a substitute engine that no attempt records, as a launch whose record write never happened leaves."""
        run_dir.mkdir(parents=True)
        source, target = run_dir.parent / ENGINE_WORKFLOW_FILE, run_dir.parent / "stray-target"
        source.write_bytes(WORKFLOW_BYTES)
        subprocess.run([*self.command, "import", str(source), str(target)], check=True, capture_output=True)
        manifest = target / "clo" / "manifest.json"
        configured = {**json.loads(manifest.read_text()), "platform_config": {"output_root": str(run_dir)}}
        manifest.write_text(json.dumps(configured))
        (target / "bindings.yaml").write_text(json.dumps({"bindings": []}))
        return subprocess.Popen(
            [*self.command, "evaluate", "-d", str(target), "-o", "json"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={**os.environ, "COMFY_OPT_RUN_ID": run_id},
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


def wait_until(condition: Callable[[], bool], what: str) -> None:
    """Poll a condition on another process's evidence, failing with a clear message at the deadline."""
    deadline = time.monotonic() + 30
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(0.02)


@contextmanager
def open_studio(
    project: Path,
    engine: SubstituteEngine,
    node_types: NodeTypeSource | None = None,
    agent: AgentRuntime | None = None,
    resources: object | None = None,
) -> Iterator[TestClient]:
    """The real application on `project`, with the substitute engine, a source of installed node types and, when a
    test converses, the Studio Agent runtime wired at the root. The default source reports exactly the node types the
    example workflow uses. `resources` is the source of installed resources the agent reads; None leaves
    the studio's default, a ComfyUI nothing listens on."""
    from trellis_studio.app import create_app

    seam: dict[str, object] = {} if resources is None else {"resources": resources}
    app = create_app(
        project_path=project,
        engine_commands=engine.commands,
        node_types=node_types or FakeNodeTypes(),
        agent=agent,
        **seam,  # type: ignore[arg-type]
    )
    with TestClient(app, base_url=LOOPBACK_BASE_URL, client=("127.0.0.1", 50000)) as client:
        yield client


def allow_outputs(count: int, monkeypatch: "pytest.MonkeyPatch", engine: SubstituteEngine) -> None:
    """Lift the adapter's one-output capacity so a test can approve a batch, and make the substitute's imports create
    that many `SaveImage` outputs; remove with the adapter's limit."""
    from trellis_studio.engine_adapter import EngineAdapter

    monkeypatch.setattr(EngineAdapter, "capacity", count)
    engine.output_count(count)


def batch_config(*checks: dict[str, object], seeds: tuple[int, ...] = (11, 22, 33)) -> dict[str, object]:
    """A complete run config declaring one output per seed and judged by `checks`."""
    return complete_run_config(
        evaluation={"version": EVALUATION_VERSION, "checks": list(checks)},
        budget={"seeds": list(seeds), "output_count": len(seeds)},
    )


def set_control_directory(directory: Path, monkeypatch_setenv: Callable[[str, str], None]) -> SubstituteEngine:
    directory.mkdir()
    monkeypatch_setenv("SUBSTITUTE_ENGINE_CONTROL", str(directory))
    engine = SubstituteEngine(directory)
    engine.default_scores(SCORES)  # an axis a test does not name scores 0.0, as the engine's placeholder scorer does
    return engine

