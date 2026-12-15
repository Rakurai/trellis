"""The engine boundary: the only module that knows the engine's launch input, status file and manifest.

Assumptions about the manifest and status shape (slice #96, PROVISIONAL; none is stated by docs/model.md):

- A5. Each manifest output has a `status`: `scored`, `render_failed`, `evaluation_failed_with_image`,
  `evaluation_failed_without_image` or `missing`. Only `scored` and `evaluation_failed_with_image` carry `file`, a path
  inside the run directory; only `scored` carries `scores`. A replica index the manifest does not list is the caller's
  concern. The engine's own `message` on a failed output is free text and is never read. Any other status, a duplicate
  or negative `replica_index`, or an image that is absent or outside the run directory is a malformed manifest.
- A6. A status file in the terminal state `failed` with no manifest is a run that ended without usable outputs,
  whatever its recorded `outputs` hold; they are never converted or validated. A
  manifest that exists still decides the report. Terminal `succeeded` without a manifest stays malformed.
- A10. While it runs the engine records each output it has finished in `status.json` as `outputs`: manifest output
  entries in the A5 shape, in the order they finished, with `completed` counting them. With no manifest this is the
  only durable evidence of what a run that died finished. Under a `running` status an entry that is malformed, or an
  image outside the run directory, is a malformed status; under `failed` the outputs are not read.
- A11. The engine process is identified by its process id together with the operating system's start time of that
  process. A process id held by a process with another start time (more than one second apart, the clock resolution) is
  not the engine. A process that has ended is gone whether or not it has been reaped (a zombie is gone). Nothing is
  ever signalled, waited on or cleaned up.
- A12. Liveness is observed first and the files are read after, so a run that finishes and exits between the two is
  never called interrupted. A manifest decides finished whatever the process is doing. A terminal `failed` status with
  no manifest is a run that ended without output whatever its outputs record. A malformed status or manifest is a
  typed failure while the process is alive, and an interrupted run with no outputs when it is gone (a malformed report
  cannot be told from a half-written one, so none of its outputs are kept). A readable manifest or terminal status
  decides first. A process that is gone with neither a manifest nor a terminal status (not yet reported, or `running`)
  is interrupted.
- A14. (PROVISIONAL; the merge worker's reading, raised with the lead.) `docs/model.md` does not say how an optional
  check with no `measure` reaches the engine. The launch sends the engine only the checks that have a measure; a check
  without one is unverified in qualification, so it never passes and never disqualifies. Callers pass every configured
  check and this launch is the one place that decides.
"""

import asyncio
import json
import logging
import subprocess
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

import psutil
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

logger = logging.getLogger("trellis_studio")

WORKFLOW_FILE = "workflow.json"
GOAL_SPEC_FILE = "goal-spec.json"
STATUS_FILE = "status.json"
MANIFEST_FILE = "manifest.json"
_CLOCK_RESOLUTION_SECONDS = 1.0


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
class SlotBinding:
    slot: str
    reference_file: Path


@dataclass(frozen=True)
class Check:
    id: str
    measure: str | None


@dataclass(frozen=True)
class LaunchRequest:
    run_id: str
    run_dir: Path
    workflow: bytes
    evaluation_version: str
    seeds: tuple[int, ...]
    output_count: int
    bindings: tuple[SlotBinding, ...]
    checks: tuple[Check, ...]


@dataclass(frozen=True)
class ProcessIdentity:
    pid: int
    started_at: datetime


@dataclass(frozen=True)
class LaunchedRun:
    run_id: str
    run_dir: Path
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
    """An element the engine found in an output, with an opaque reference to where in the output."""

    element: str
    evidence: str


@dataclass(frozen=True)
class FinishedOutput:
    replica_index: int
    image_path: Path
    scores: dict[str, float]
    detections: tuple[Detection, ...] | None = None  # None: no evidence reported; (): reported nothing found


@dataclass(frozen=True)
class RenderFailed:
    replica_index: int


@dataclass(frozen=True)
class EvaluationFailed:
    replica_index: int
    image_path: Path | None  # None: the failure kept no image


@dataclass(frozen=True)
class MissingOutput:
    replica_index: int


@dataclass(frozen=True)
class EndedWithoutOutput:
    """The run reached its terminal failed state and reported no manifest."""


Output = FinishedOutput | RenderFailed | EvaluationFailed | MissingOutput


@dataclass(frozen=True)
class Finished:
    evaluation_version: str
    outputs: tuple[Output, ...]
    aggregates: dict[str, float] | None = None  # None: the engine reported no aggregates


@dataclass(frozen=True)
class Interrupted:
    """The engine process is gone and reported neither a manifest nor a terminal status.

    `outputs` are those its status file recorded as finished, in the order recorded; empty when none.
    """

    outputs: tuple[Output, ...]


EngineReport = NotYetReported | Running | Finished | EndedWithoutOutput | Interrupted


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")


class _Detection(_Strict):
    element: str
    evidence: str


class _ScoredOutput(_Strict):
    replica_index: Annotated[int, Field(ge=0)]
    status: Literal["scored"]
    file: str
    scores: dict[str, float]
    detections: list[_Detection] | None = None


class _EvaluationFailedWithImage(_Strict):
    replica_index: Annotated[int, Field(ge=0)]
    status: Literal["evaluation_failed_with_image"]
    file: str


class _OutputWithoutImage(_Strict):
    replica_index: Annotated[int, Field(ge=0)]
    status: Literal["render_failed", "evaluation_failed_without_image", "missing"]


_ManifestOutput = _ScoredOutput | _EvaluationFailedWithImage | _OutputWithoutImage
_RecordedOutputs = TypeAdapter(list[_ManifestOutput] | None)


class _Status(_Strict):
    state: str
    completed: int
    total: int
    outputs: object = None  # held raw; validated only where a status is read as running (A10)


class _Manifest(_Strict):
    evaluation_version: str
    aggregates: dict[str, float] | None = None
    outputs: list[_ManifestOutput]


class EngineAdapter:
    """Launches the engine as a detached process and reads what it reports."""

    capacity = 1  # outputs per approval; remove when comfy-opt reports one

    def __init__(self, command: Sequence[str]) -> None:
        if not command:
            raise ValueError("The engine command is empty.")
        self._command = tuple(command)

    async def launch(self, request: LaunchRequest) -> LaunchedRun:
        return await asyncio.to_thread(self._launch, request)

    async def read(self, run: LaunchedRun) -> EngineReport:
        return await asyncio.to_thread(_read, run)

    def _launch(self, request: LaunchRequest) -> LaunchedRun:
        started = time.monotonic()
        logger.info("engine launch started run=%s", request.run_id)
        run_dir = request.run_dir
        try:
            run_dir.mkdir(parents=True, exist_ok=True)
            workflow = run_dir / WORKFLOW_FILE
            workflow.write_bytes(request.workflow)
            goal_spec = run_dir / GOAL_SPEC_FILE
            goal_spec.write_text(
                json.dumps(
                    {
                        "evaluation_version": request.evaluation_version,
                        "seeds": list(request.seeds),
                        "output_count": request.output_count,
                        "bindings": [
                            {"slot": b.slot, "reference_file": str(b.reference_file)} for b in request.bindings
                        ],
                        "checks": [{"id": c.id, "measure": c.measure} for c in request.checks if c.measure],
                    }
                )
            )
            process = subprocess.Popen(
                [
                    *self._command,
                    "evaluate",
                    "--run-dir",
                    str(run_dir),
                    "--run-id",
                    request.run_id,
                    "--workflow",
                    str(workflow),
                    "--goal-spec",
                    str(goal_spec),
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError:
            logger.error("engine launch failed run=%s duration=%.3fs", request.run_id, time.monotonic() - started)
            raise EngineUnavailable from None
        logger.info(
            "engine launch completed run=%s pid=%d duration=%.3fs",
            request.run_id,
            process.pid,
            time.monotonic() - started,
        )
        return LaunchedRun(request.run_id, run_dir, ProcessIdentity(process.pid, _start_time(process.pid)))


def _read_file(path: Path, model: type[_Status] | type[_Manifest]) -> _Status | _Manifest | None:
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
        # Idle is the state macOS reports for a process in the instant between a kill and its becoming a zombie.
        if process.status() in (psutil.STATUS_ZOMBIE, psutil.STATUS_IDLE):
            return True
        started = datetime.fromtimestamp(process.create_time(), UTC)
    except psutil.NoSuchProcess:
        return True
    except psutil.Error:
        return False  # cannot be observed; never call a run interrupted on doubt
    return abs((started - identity.started_at).total_seconds()) > _CLOCK_RESOLUTION_SECONDS


def _read(run: LaunchedRun) -> EngineReport:
    """Observe the process first, then read the files (A12)."""
    gone = _is_gone(run.process)
    try:
        return _decide(run, gone)
    except MalformedReport:
        if not gone:
            raise
        # Nothing about a half-written file can be trusted, so no outputs are kept and nothing of the file is logged.
        logger.warning("engine report unreadable and process gone; interrupted run=%s", run.run_id)
        return Interrupted(())


def _decide(run: LaunchedRun, gone: bool) -> EngineReport:
    run_dir = run.run_dir
    manifest = _read_file(run_dir / MANIFEST_FILE, _Manifest)
    if isinstance(manifest, _Manifest):
        return _finished(run_dir, manifest)
    status = _read_file(run_dir / STATUS_FILE, _Status)
    if status is None:
        return Interrupted(()) if gone else NotYetReported()
    assert isinstance(status, _Status)
    if status.state == "failed":
        return EndedWithoutOutput()
    if status.state == "running" and 0 <= status.completed <= status.total:
        finished = tuple(_converted(run_dir, _recorded_outputs(status), STATUS_FILE))
        return Interrupted(finished) if gone else Running(status.completed, status.total)
    raise MalformedReport(STATUS_FILE)


def _recorded_outputs(status: _Status) -> list[_ManifestOutput]:
    try:
        return _RecordedOutputs.validate_python(status.outputs) or []
    except ValidationError:
        raise MalformedReport(STATUS_FILE) from None


def _retained_image(root: Path, file: str, report: str) -> Path:
    image = (root / file).resolve()
    if not image.is_relative_to(root) or not image.is_file():
        raise MalformedReport(report)
    return image


def _converted(run_dir: Path, items: Sequence[_ManifestOutput], report: str) -> list[Output]:
    root = run_dir.resolve()
    if len({item.replica_index for item in items}) != len(items):
        raise MalformedReport(report)
    outputs: list[Output] = []
    for item in items:
        if isinstance(item, _ScoredOutput):
            image = _retained_image(root, item.file, report)
            found = item.detections
            detections = None if found is None else tuple(Detection(d.element, d.evidence) for d in found)
            outputs.append(FinishedOutput(item.replica_index, image, dict(item.scores), detections))
        elif isinstance(item, _EvaluationFailedWithImage):
            outputs.append(EvaluationFailed(item.replica_index, _retained_image(root, item.file, report)))
        elif item.status == "render_failed":
            outputs.append(RenderFailed(item.replica_index))
        elif item.status == "missing":
            outputs.append(MissingOutput(item.replica_index))
        else:
            outputs.append(EvaluationFailed(item.replica_index, None))
    return outputs


def _finished(run_dir: Path, manifest: _Manifest) -> Finished:
    outputs = _converted(run_dir, manifest.outputs, MANIFEST_FILE)
    aggregates = None if manifest.aggregates is None else dict(manifest.aggregates)
    return Finished(manifest.evaluation_version, tuple(outputs), aggregates)
