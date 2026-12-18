"""The engine boundary: the only module that knows the engine's launch input, status file and manifest.

What it reads is the contract comfy-opt keeps (the shapes are in `tests/engine_shapes/`):

- A launch builds a per-attempt target with `comfy-opt import`, rewrites its `goal.yaml`, writes `bindings.yaml`,
  points `platform_config.output_root` at the attempt's run directory and starts `clo evaluate` on the target with the
  attempt id as `COMFY_OPT_RUN_ID`. The goal pins the approved seed at exactly the locations the successful import
  reports as `seed_inputs` on stdout; the importer owns detection and nothing is guessed from the template. A report
  without a list of `{node_id, key}` string locations (an empty list is valid) stops the launch before evaluation.
  Nothing else the import prints, and nothing `evaluate` prints, is read; no exit code or stderr is read after it.
- The run's files are `<run dir>/evaluations/<run id>/status.json` and `manifest.json`. The manifest decides first,
  read by `recorded_evidence.read_record`, the one reader external browsing uses too; else the status.
  The engine reports no progress. What it recorded of a failure (a status file's
  `phase`, `code`, `message` and `node_id`; a manifest's `phase`, `code` and `prose`) and of its checks (each output's
  `[{name, status, reason}]` and the manifest's `checks` map of name to `{status, passed, failed, unverified}`) is
  carried as recorded, apart from the fixed `Explanation`. So is each output's optional `detections` (element to
  `present`, `absent` or `not_judged`), `missing_evidence` (`[{kind, target}]`, no target for a whole-output entry)
  and `metrics` (name to number). None of it is logged. An optional record stated in a form not known is named as
  unreadable beside what it belongs to; it never refuses the manifest or the output's image.
- A manifest or status in a shape this module does not know is unrecognized: a typed `MalformedReport` while the
  engine process lives (it may be half written) and `Interrupted` with `Explanation.RESULT_UNRECOGNIZED` once it is
  gone. A failed manifest or status carries the fixed `Explanation` its failure's phase and code choose.
- The engine process is identified by its process id together with the operating system's start time of that
  process. A process id held by a process with another start time (more than one second apart, the clock resolution) is
  not the engine. A process that has ended is gone whether or not it has been reaped (a zombie is gone). Nothing is
  ever signalled, waited on or cleaned up.
- Liveness is observed first and the files are read after, so a run that finishes and exits between the two is
  never called interrupted.
- The goal's score axes are the axes; the required, optional and forbidden elements are written to the goal's
  `required_elements`, `optional_elements` and `forbidden_elements`. The engine judges them and records the outcome.
  Trellis keeps no threshold and no verdict of its own.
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
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import psutil
from pydantic import BaseModel, ConfigDict, JsonValue, ValidationError

from trellis_studio.atomic_file import write_bytes_atomically
from trellis_studio.completeness import image_slots
from trellis_studio.explanations import Explanation, explanation_for_failure
from trellis_studio.recorded_evidence import (
    MANIFEST_FILE,
    SUPPORTED_LAYOUT,
    CheckSummary,
    ImageUnavailableReason,
    OutputIdentity,
    RecordedCheck,
    RecordedFailure,
    RecordedObservations,
    RecordedOutput,
    RecordedResult,
    RecordUnavailable,
    StatedFailure,
    read_record,
)

logger = logging.getLogger("trellis_studio")

WORKFLOW_FILE = "workflow.json"
STATUS_FILE = "status.json"
GOAL_FILE = "goal.yaml"
BINDINGS_FILE = "bindings.yaml"
TARGET_MANIFEST = Path("clo") / "manifest.json"
IMPORT_TIMEOUT_SECONDS = 120.0
_CLOCK_RESOLUTION_SECONDS = 1.0
_REASON_LIMIT = 400


class EngineUnavailable(Exception):
    """The engine could not be started. The message carries the engine's own reason when it gave a structured one."""

    def __init__(self, reason: str | None = None) -> None:
        started = "The render engine could not be started"
        super().__init__(f"{started}: {reason}" if reason else f"{started}.")


class _ImportFailed(Exception):
    def __init__(self, reason: str | None) -> None:
        super().__init__()
        self.reason = reason


def _import_reason(stderr: bytes, private_paths: Sequence[str]) -> str | None:
    """The engine's `{code, message, details}` error from stderr, as the operator reads it.

    Only the message is kept, with this attempt's own paths removed. Output that is not that structure is dropped.
    """
    try:
        error = json.loads(stderr.decode())
    except (UnicodeDecodeError, ValueError):
        return None
    message = error.get("message") if isinstance(error, dict) else None
    if not isinstance(message, str) or not message.strip():
        return None
    for path in private_paths:
        message = message.replace(path, "<path>")
    message = re.sub(r"(?<![\w.])/[^\s'\"]+", "<path>", message)
    return message.strip()[:_REASON_LIMIT]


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
class Goal:
    """What the engine is asked to measure: the score axes, and the elements it judges or only observes."""

    axes: tuple[str, ...]
    required_elements: tuple[str, ...] = ()
    optional_elements: tuple[str, ...] = ()
    forbidden_elements: tuple[str, ...] = ()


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
    goal: Goal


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
    """The engine reports no progress count."""


@dataclass(frozen=True)
class FinishedOutput:
    slot: int  # zero-based position across replicas in replica order, then the manifest's order within a replica
    image_path: Path | None  # None: the output's own file is unusable or does not match its digest; scores are kept
    scores: dict[str, float]
    identity: OutputIdentity | None = field(default=None, compare=False)
    checks: tuple[RecordedCheck, ...] | None = field(default=None, compare=False)  # None: the output states none
    observed: RecordedObservations | None = field(default=None, compare=False)  # None: the output states none


@dataclass(frozen=True)
class RenderFailed:
    slot: int
    identity: OutputIdentity | None = field(default=None, compare=False)
    checks: tuple[RecordedCheck, ...] | None = field(default=None, compare=False)
    observed: RecordedObservations | None = field(default=None, compare=False)


@dataclass(frozen=True)
class EvaluationFailed:
    slot: int
    image_path: Path | None  # None: the failure kept no image, or its file is unusable
    identity: OutputIdentity | None = field(default=None, compare=False)
    checks: tuple[RecordedCheck, ...] | None = field(default=None, compare=False)
    observed: RecordedObservations | None = field(default=None, compare=False)


@dataclass(frozen=True)
class MissingOutput:
    slot: int


@dataclass(frozen=True)
class EndedWithoutOutput:
    """The run reached its terminal failed state and reported no manifest."""

    explanation: Explanation
    # None: the status recorded no failure field. Left out of repr so the engine's text never lands in a log line.
    details: RecordedFailure | None = field(default=None, compare=False, repr=False)


Output = FinishedOutput | RenderFailed | EvaluationFailed | MissingOutput


PLACEHOLDER_EVALUATOR_KIND = "stub"  # the placeholder scorer's kind; any other kind is carried, never refused
PIPELINE_EVALUATOR_KIND = "pipeline"  # the kind whose per-output scores Trellis reads as measured evidence


@dataclass(frozen=True)
class Finished:
    outputs: tuple[Output, ...]
    aggregates: dict[str, float] | None = None  # None: the engine reported no aggregates
    explanation: Explanation | None = None  # None: the result was not a failure
    evaluator_kind: str = PLACEHOLDER_EVALUATOR_KIND  # the manifest's evaluator kind, as written
    checks: dict[str, CheckSummary] | None = field(default=None, compare=False)  # None: the manifest recorded none
    details: RecordedFailure | None = field(default=None, compare=False, repr=False)  # None: no failure or prose
    unreadable: tuple[str, ...] = field(default=(), compare=False)  # run records stated in a form not read


@dataclass(frozen=True)
class Interrupted:
    """The engine process is gone and reported neither a manifest nor a terminal status, or reported a shape this
    adapter does not know. It keeps no outputs. `explanation` is None for a plain death."""

    explanation: Explanation | None


EngineReport = NotYetReported | Running | Finished | EndedWithoutOutput | Interrupted


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")  # the engine adds fields additively


class _Status(_Strict):
    layout_version: int
    run_id: str
    state: Literal["running", "complete", "failed"]
    failure: StatedFailure | None = None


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
        except _ImportFailed as failed:
            logger.error("engine import failed run=%s duration=%.3fs", request.run_id, time.monotonic() - started)
            raise EngineUnavailable(failed.reason) from None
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
        imported = subprocess.run(
            [*self._commands.import_command, "import", str(workflow), str(target)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            env=environment,
            timeout=IMPORT_TIMEOUT_SECONDS,
            check=False,
        )
        if imported.returncode != 0:
            raise _ImportFailed(_import_reason(imported.stderr, (str(workflow), str(target))))
        pinned = [{**location, "value": request.seed} for location in _reported_seed_inputs(imported.stdout)]
        slots = {slot.name: slot.node_id for slot in image_slots(json.loads(request.workflow))}
        # JSON is valid YAML, so the engine reads these files without Trellis taking a YAML dependency.
        goal: dict[str, Any] = {
            "task_type": "text_to_image",
            "axes": [{"name": axis, "description": axis, "weight": 1} for axis in request.goal.axes],
            "pinned_inputs": pinned,
            "input_slots": [{"name": binding.slot, "node_id": slots[binding.slot]} for binding in request.bindings],
        }
        for key, elements in (
            ("required_elements", request.goal.required_elements),
            ("optional_elements", request.goal.optional_elements),
            ("forbidden_elements", request.goal.forbidden_elements),
        ):
            if elements:
                goal[key] = [{"name": element} for element in elements]
        write_bytes_atomically(target / GOAL_FILE, _json_bytes(goal))
        write_bytes_atomically(target / BINDINGS_FILE, _json_bytes({"bindings": self._copy_references(request)}))
        manifest_file = target / TARGET_MANIFEST
        manifest = json.loads(manifest_file.read_text())
        # One approved render is one replica; the engine runs four when the count is unset. Other imported
        # platform settings are the platform's own and stay. A null `platform_config` is as good as an omitted one.
        imported_settings = manifest.get("platform_config")
        if imported_settings is None:
            imported_settings = {}
        if not isinstance(imported_settings, dict):
            raise ValueError("platform_config is not an object")
        manifest["platform_config"] = {
            **imported_settings,
            "output_root": str(request.run_dir),
            "seed_replicas": 1,
        }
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


def _reported_seed_inputs(stdout: bytes) -> list[dict[str, str]]:
    """The `{node_id, key}` locations the successful import reported, as reported.

    A report that is not a JSON object with a `seed_inputs` list of string locations cannot establish where the
    approved seed goes, so it is an import problem. Nothing of the output is kept in the reason.
    """
    try:
        report = json.loads(stdout.decode())
    except (UnicodeDecodeError, ValueError):
        report = None
    reported = report.get("seed_inputs") if isinstance(report, dict) else None
    locations: list[dict[str, str]] = []
    if isinstance(reported, list):
        for item in reported:
            node_id = item.get("node_id") if isinstance(item, dict) else None
            key = item.get("key") if isinstance(item, dict) else None
            if not isinstance(node_id, str) or not isinstance(key, str):
                break
            locations.append({"node_id": node_id, "key": key})
        else:
            return locations
    raise _ImportFailed("the import did not report its seed_inputs as a list of node_id and key locations")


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


def _read_status(path: Path) -> _Status | None:
    try:
        text = path.read_text()
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError):
        raise MalformedReport(path.name) from None
    try:
        return _Status.model_validate_json(text)
    except ValidationError:
        raise MalformedReport(path.name) from None


def _decide(run: LaunchedRun, expected_outputs: int, gone: bool) -> EngineReport:
    evaluation = run.run_dir / "evaluations" / run.run_id
    try:
        record = read_record(evaluation, evaluation.resolve(), run.run_id)
    except RecordUnavailable as failure:
        if failure.reason is not ImageUnavailableReason.MISSING_FILE:
            raise MalformedReport(MANIFEST_FILE) from None
        record = None
    if record is not None:
        return _finished(record, expected_outputs)
    status = _read_status(evaluation / STATUS_FILE)
    if status is None:
        return Interrupted(None) if gone else NotYetReported()
    if status.layout_version != SUPPORTED_LAYOUT or status.run_id != run.run_id:
        raise MalformedReport(STATUS_FILE)
    match status.state:
        case "failed":
            return EndedWithoutOutput(_explanation(status.failure), _details(status.failure, None))
        case "running":
            return Interrupted(None) if gone else Running()
        case _:  # the engine writes the manifest before a complete status
            raise MalformedReport(STATUS_FILE)


def _explanation(failure: StatedFailure | None) -> Explanation:
    if failure is None:
        return Explanation.RESULT_UNRECOGNIZED
    return explanation_for_failure(failure.phase, failure.code)


def _details(failure: StatedFailure | None, prose: dict[str, JsonValue] | None) -> RecordedFailure | None:
    """What the engine recorded of a failure, or None when it recorded no failure field and no prose."""
    details = RecordedFailure(
        phase=None if failure is None else failure.phase,
        code=None if failure is None else failure.code,
        message=None if failure is None else failure.message,
        node_id=None if failure is None or failure.node_id is None else str(failure.node_id),
        prose=prose or None,
    )
    return details if details.model_dump(exclude_none=True) else None


def _finished(record: RecordedResult, expected_outputs: int) -> Finished:
    """The reader has checked the manifest's structure; each output is judged on its own."""
    if len(record.outputs) != expected_outputs:
        raise MalformedReport(MANIFEST_FILE)
    outputs = [_output(slot, item) for slot, item in enumerate(record.outputs)]
    explanation = _explanation(record.failure) if record.state == "failed" else None
    return Finished(
        tuple(outputs),
        record.aggregates,
        explanation,
        record.evaluator_kind,
        record.checks,
        _details(record.failure, record.prose),
        record.unreadable,
    )


def _output(slot: int, item: RecordedOutput) -> Output:
    image = item.image if isinstance(item.image, Path) else None
    match item.status:
        case "scored":
            if item.scores is None:
                raise MalformedReport(MANIFEST_FILE)
            return FinishedOutput(
                slot, image, dict(item.scores), identity=item.identity, checks=item.checks, observed=item.observed
            )
        case "evaluator_failed_with_image":
            return EvaluationFailed(slot, image, item.identity, item.checks, item.observed)
        case "evaluator_failed_without_image":
            return EvaluationFailed(slot, None, item.identity, item.checks, item.observed)
        case "render_failed":
            return RenderFailed(slot, item.identity, item.checks, item.observed)
        case "missing":
            return MissingOutput(slot)
