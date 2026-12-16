"""The engine boundary: the only module that knows the engine's launch input, status file and manifest.

What it reads is the contract comfy-opt keeps (`plans/live-baseline/spec.md`, "Engine contract"; the recorded shapes
are in `tests/engine_shapes/`):

- A launch builds a per-attempt target with `comfy-opt import`, rewrites its `goal.yaml`, writes `bindings.yaml`,
  points `platform_config.output_root` at the attempt's run directory and starts `clo evaluate` on the target with the
  attempt id as `COMFY_OPT_RUN_ID`. Neither command's output, exit code or stderr is ever read after the import.
- The run's files are `<run dir>/evaluations/<run id>/status.json` and `manifest.json`. The manifest decides first;
  else the status. The engine reports no progress and no detections, and its `message`, `node_id` and `prose` are
  free text that is never read, logged or carried.
- A manifest or status in a shape this module does not know is unrecognized: a typed `MalformedReport` while the
  engine process lives (it may be half written) and `Interrupted` with `Explanation.RESULT_UNRECOGNIZED` once it is
  gone. A failed manifest or status carries the fixed `Explanation` its failure's phase and code choose.
- The engine process is identified by its process id together with the operating system's start time of that
  process. A process id held by a process with another start time (more than one second apart, the clock resolution) is
  not the engine. A process that has ended is gone whether or not it has been reaped (a zombie is gone). Nothing is
  ever signalled, waited on or cleaned up.
- Liveness is observed first and the files are read after, so a run that finishes and exits between the two is
  never called interrupted.
- A14. (PROVISIONAL; the merge worker's reading, raised with the lead.) `docs/model.md` does not say how an optional
  check with no `measure` reaches the engine. The launch sends the engine only the checks that have a measure, as the
  goal's axes; a check without one is unverified in qualification, so it never passes and never disqualifies.
  Callers pass every configured check and this launch is the one place that decides.
"""

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import psutil
from pydantic import BaseModel, ConfigDict, ValidationError

from trellis_studio.atomic_file import write_bytes_atomically
from trellis_studio.completeness import image_slots
from trellis_studio.explanations import Explanation, explanation_for_failure

logger = logging.getLogger("trellis_studio")

WORKFLOW_FILE = "workflow.json"
STATUS_FILE = "status.json"
MANIFEST_FILE = "manifest.json"
TEMPLATE_FILE = "template.json"
GOAL_FILE = "goal.yaml"
BINDINGS_FILE = "bindings.yaml"
TARGET_MANIFEST = Path("clo") / "manifest.json"
LAYOUT_VERSION = 1
IMPORT_TIMEOUT_SECONDS = 120.0
_CLOCK_RESOLUTION_SECONDS = 1.0
_SEED_KEYS = frozenset({"seed", "noise_seed", "rand_seed"})


class EngineUnavailable(Exception):
    """The engine could not be started. The message is fixed and carries no runner output."""

    def __init__(self) -> None:
        super().__init__("The render engine could not be started.")


class MalformedReport(Exception):
    """The engine's status file or manifest is not in the shape the adapter reads."""

    def __init__(self, file: str) -> None:
        super().__init__(f"The engine's {file} is malformed.")
        self.file = file


@dataclass(frozen=True)
class EngineCommands:
    """The command prefixes that run `comfy-opt import` and `clo evaluate`."""

    import_command: Sequence[str]
    evaluate_command: Sequence[str]


@dataclass(frozen=True)
class SlotBinding:
    slot: str
    reference_file: Path
    purpose: str


@dataclass(frozen=True)
class Check:
    id: str
    measure: str | None


@dataclass(frozen=True)
class LaunchRequest:
    """`target_dir` is where the import creates the attempt's target (it must not exist) and `run_dir` is the
    engine's output root."""

    run_id: str
    target_dir: Path
    run_dir: Path
    workflow: bytes
    seed: int
    bindings: tuple[SlotBinding, ...]
    checks: tuple[Check, ...]


@dataclass(frozen=True)
class ProcessIdentity:
    pid: int
    started_at: datetime


@dataclass(frozen=True)
class LaunchedRun:
    run_id: str
    run_dir: Path  # the engine's output root
    process: ProcessIdentity


@dataclass(frozen=True)
class NotYetReported:
    pass


@dataclass(frozen=True)
class Running:
    completed: int
    total: int


@dataclass(frozen=True)
class Detection:
    """An element found in an output, with an opaque reference to where in the output. The engine reports none."""

    element: str
    evidence: str


@dataclass(frozen=True)
class FinishedOutput:
    slot: int  # zero-based position in the manifest's order
    image_path: Path
    scores: dict[str, float]
    detections: tuple[Detection, ...] | None = None  # the engine reports no detections, so always None


@dataclass(frozen=True)
class RenderFailed:
    slot: int


@dataclass(frozen=True)
class EvaluationFailed:
    slot: int
    image_path: Path | None  # None: the failure kept no image


@dataclass(frozen=True)
class MissingOutput:
    slot: int


@dataclass(frozen=True)
class EndedWithoutOutput:
    """The run reached its terminal failed state and reported no manifest."""

    explanation: Explanation


Output = FinishedOutput | RenderFailed | EvaluationFailed | MissingOutput


PLACEHOLDER_EVALUATOR_KIND = "stub"  # the placeholder scorer's kind, the only one this adapter recognizes


@dataclass(frozen=True)
class Finished:
    outputs: tuple[Output, ...]
    aggregates: dict[str, float] | None = None  # None: the engine reported no aggregates
    explanation: Explanation | None = None  # None: the result was not a failure
    evaluator_kind: str = PLACEHOLDER_EVALUATOR_KIND  # the manifest's evaluator kind, the only one recognized


@dataclass(frozen=True)
class Interrupted:
    """The engine process is gone and reported neither a manifest nor a terminal status, or reported a shape this
    adapter does not know. It keeps no outputs. `explanation` is None for a plain death."""

    explanation: Explanation | None


EngineReport = NotYetReported | Running | Finished | EndedWithoutOutput | Interrupted


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")  # the engine adds fields additively


class _Failure(_Strict):
    phase: str | None = None
    code: str | None = None


class _Status(_Strict):
    layout_version: int
    run_id: str
    state: Literal["running", "complete", "failed"]
    failure: _Failure | None = None


class _Evaluator(_Strict):
    kind: str


class _Identity(_Strict):
    run_id: str
    replica_index: int
    node_id: str
    output_index: int


class _ManifestOutput(_Strict):
    identity: _Identity
    status: Literal[
        "scored", "render_failed", "evaluator_failed_with_image", "evaluator_failed_without_image", "missing"
    ]
    file: str | None = None
    scores: dict[str, float] | None = None


class _Replica(_Strict):
    replica_index: int
    outputs: list[_ManifestOutput]


class _Manifest(_Strict):
    layout_version: int
    run_id: str
    state: Literal["complete", "failed"]
    evaluator: _Evaluator
    replicas: list[_Replica]
    aggregates: dict[str, float] | None = None
    failure: _Failure | None = None


class EngineAdapter:
    """Launches the engine as a detached process and reads what it reports."""

    capacity = 1  # outputs per approval; remove when comfy-opt reports one

    def __init__(self, commands: EngineCommands, comfyui_address: str) -> None:
        if not commands.import_command or not commands.evaluate_command:
            raise ValueError("The engine command is empty.")
        self._commands = commands
        self._address = comfyui_address

    async def launch(self, request: LaunchRequest) -> LaunchedRun:
        return await asyncio.to_thread(self._launch, request)

    async def read(self, run: LaunchedRun, expected_outputs: int) -> EngineReport:
        return await asyncio.to_thread(_read, run, expected_outputs)

    def _launch(self, request: LaunchRequest) -> LaunchedRun:
        started = time.monotonic()
        logger.info("engine launch started run=%s", request.run_id)
        try:
            process = self._start(request)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            logger.error("engine launch failed run=%s duration=%.3fs", request.run_id, time.monotonic() - started)
            raise EngineUnavailable from None
        logger.info(
            "engine launch completed run=%s pid=%d duration=%.3fs",
            request.run_id,
            process.pid,
            time.monotonic() - started,
        )
        return LaunchedRun(request.run_id, request.run_dir, ProcessIdentity(process.pid, _start_time(process.pid)))

    def _start(self, request: LaunchRequest) -> "subprocess.Popen[bytes]":
        target = request.target_dir
        environment = {**os.environ, "COMFYUI_URL": self._address}
        workflow = target.parent / WORKFLOW_FILE
        write_bytes_atomically(workflow, request.workflow)
        # Nothing the commands print is read or kept, so a runner's free text cannot reach a log or a response.
        imported = subprocess.run(
            [*self._commands.import_command, "import", str(workflow), str(target)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=environment,
            timeout=IMPORT_TIMEOUT_SECONDS,
            check=False,
        )
        if imported.returncode != 0:
            raise OSError("The import failed.")
        slots = {slot.name: slot.node_id for slot in image_slots(json.loads(request.workflow))}
        pinned = _pinned_inputs(json.loads((target / TEMPLATE_FILE).read_text()), request.seed)
        # JSON is valid YAML, so the engine reads these files without Trellis taking a YAML dependency.
        goal = {
            "task_type": "text_to_image",
            "axes": [
                {"name": measure, "description": measure, "weight": 1} for measure in _measures(request.checks)
            ],
            "pinned_inputs": pinned,
            "input_slots": [{"name": binding.slot, "node_id": slots[binding.slot]} for binding in request.bindings],
        }
        write_bytes_atomically(target / GOAL_FILE, _json_bytes(goal))
        write_bytes_atomically(target / BINDINGS_FILE, _json_bytes({"bindings": self._copy_references(request)}))
        manifest_file = target / TARGET_MANIFEST
        manifest = json.loads(manifest_file.read_text())
        manifest["platform_config"] = {"output_root": str(request.run_dir)}
        write_bytes_atomically(manifest_file, _json_bytes(manifest))
        request.run_dir.mkdir(parents=True, exist_ok=True)
        return subprocess.Popen(
            [*self._commands.evaluate_command, "evaluate", "-d", str(target), "-o", "json"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={**environment, "COMFY_OPT_RUN_ID": request.run_id},
            start_new_session=True,
        )

    @staticmethod
    def _copy_references(request: LaunchRequest) -> list[dict[str, str]]:
        input_directory = request.target_dir / "input"
        input_directory.mkdir(exist_ok=True)
        bindings: list[dict[str, str]] = []
        for number, binding in enumerate(request.bindings, start=1):
            safe = re.sub(r"[^A-Za-z0-9_-]+", "-", binding.slot).strip("-") or "slot"
            image = f"input/{number}-{safe}.png"
            shutil.copyfile(binding.reference_file, request.target_dir / image)
            bindings.append({"slot": binding.slot, "image": image, "purpose": binding.purpose})
        return bindings


def _json_bytes(content: object) -> bytes:
    return (json.dumps(content, indent=2) + "\n").encode()


def _measures(checks: Sequence[Check]) -> list[str]:
    """The distinct measures of the checks that have one, in first-seen order (A14)."""
    return list(dict.fromkeys(check.measure for check in checks if check.measure))


def _pinned_inputs(template: object, seed: int) -> list[dict[str, Any]]:
    """Every seed input of the imported template, pinned to the approval's seed under the key as written."""
    pinned: list[dict[str, Any]] = []
    if not isinstance(template, dict):
        return pinned
    for node_id, node in template.items():
        inputs = node.get("inputs") if isinstance(node, dict) else None
        if not isinstance(inputs, dict):
            continue
        for key, value in inputs.items():
            if key.lower() in _SEED_KEYS and isinstance(value, int) and not isinstance(value, bool):
                pinned.append({"node_id": str(node_id), "key": key, "value": seed})
    return pinned


def _start_time(pid: int) -> datetime:
    """The operating system's start time of the process just started."""
    try:
        return datetime.fromtimestamp(psutil.Process(pid).create_time(), UTC)
    except psutil.Error:
        # The process is already gone; any identity that cannot match a live process says so.
        return datetime.now(UTC)


def _is_gone(identity: ProcessIdentity) -> bool:
    """Observe the engine process: it ended (reaped or not), or its id is held by a process that started elsewhen."""
    try:
        process = psutil.Process(identity.pid)
        if process.status() == psutil.STATUS_ZOMBIE:
            return True
        started = datetime.fromtimestamp(process.create_time(), UTC)
    except psutil.NoSuchProcess:
        return True
    except psutil.Error:
        return False  # cannot be observed; never call a run interrupted on doubt
    return abs((started - identity.started_at).total_seconds()) > _CLOCK_RESOLUTION_SECONDS


def _read(run: LaunchedRun, expected_outputs: int) -> EngineReport:
    """Observe the process first, then read the files."""
    gone = _is_gone(run.process)
    try:
        return _decide(run, expected_outputs, gone)
    except MalformedReport:
        if not gone:
            raise
        # Nothing about a half-written file can be trusted, so no outputs are kept and nothing of the file is logged.
        logger.warning("engine report unrecognized and process gone; interrupted run=%s", run.run_id)
        return Interrupted(Explanation.RESULT_UNRECOGNIZED)


def _read_file[Model: _Strict](path: Path, model: type[Model]) -> Model | None:
    try:
        text = path.read_text()
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError):
        raise MalformedReport(path.name) from None
    try:
        return model.model_validate_json(text)
    except ValidationError:
        raise MalformedReport(path.name) from None


def _decide(run: LaunchedRun, expected_outputs: int, gone: bool) -> EngineReport:
    evaluation = run.run_dir / "evaluations" / run.run_id
    manifest = _read_file(evaluation / MANIFEST_FILE, _Manifest)
    if manifest is not None:
        return _finished(run, evaluation, manifest, expected_outputs)
    status = _read_file(evaluation / STATUS_FILE, _Status)
    if status is None:
        return Interrupted(None) if gone else NotYetReported()
    if status.layout_version != LAYOUT_VERSION or status.run_id != run.run_id:
        raise MalformedReport(STATUS_FILE)
    match status.state:
        case "failed":
            return EndedWithoutOutput(_explanation(status.failure))
        case "running":
            return Interrupted(None) if gone else Running(completed=0, total=1)
        case _:  # the engine writes the manifest before a complete status
            raise MalformedReport(STATUS_FILE)


def _explanation(failure: _Failure | None) -> Explanation:
    if failure is None:
        return Explanation.RESULT_UNRECOGNIZED
    return explanation_for_failure(failure.phase, failure.code)


def _finished(run: LaunchedRun, evaluation: Path, manifest: _Manifest, expected_outputs: int) -> Finished:
    recognized = manifest.evaluator.kind == PLACEHOLDER_EVALUATOR_KIND
    if manifest.layout_version != LAYOUT_VERSION or manifest.run_id != run.run_id or not recognized:
        raise MalformedReport(MANIFEST_FILE)
    if manifest.state == "complete" and manifest.failure is not None:
        raise MalformedReport(MANIFEST_FILE)
    if len(manifest.replicas) != 1 or manifest.replicas[0].replica_index != 0:
        raise MalformedReport(MANIFEST_FILE)
    items = manifest.replicas[0].outputs
    keys = {(item.identity.node_id, item.identity.output_index) for item in items}
    if len(items) != expected_outputs or len(keys) != len(items):
        raise MalformedReport(MANIFEST_FILE)
    if any(item.identity.run_id != run.run_id or item.identity.replica_index != 0 for item in items):
        raise MalformedReport(MANIFEST_FILE)
    root = evaluation.resolve()
    outputs = tuple(_output(root, slot, item) for slot, item in enumerate(items))
    explanation = _explanation(manifest.failure) if manifest.state == "failed" else None
    aggregates = None if manifest.aggregates is None else dict(manifest.aggregates)
    return Finished(outputs, aggregates, explanation, manifest.evaluator.kind)


def _image(root: Path, file: str | None) -> Path:
    if file is None:
        raise MalformedReport(MANIFEST_FILE)
    image = (root / file).resolve()
    if not image.is_relative_to(root) or not image.is_file():
        raise MalformedReport(MANIFEST_FILE)
    return image


def _output(root: Path, slot: int, item: _ManifestOutput) -> Output:
    match item.status:
        case "scored":
            if item.scores is None:
                raise MalformedReport(MANIFEST_FILE)
            return FinishedOutput(slot, _image(root, item.file), dict(item.scores))
        case "evaluator_failed_with_image":
            return EvaluationFailed(slot, _image(root, item.file))
        case "evaluator_failed_without_image":
            return EvaluationFailed(slot, None)
        case "render_failed":
            return RenderFailed(slot)
        case "missing":
            return MissingOutput(slot)
