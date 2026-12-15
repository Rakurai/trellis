"""The engine boundary: the only module that knows the engine's launch input, status file and manifest."""

import asyncio
import json
import logging
import subprocess
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

logger = logging.getLogger("trellis_studio")

WORKFLOW_FILE = "workflow.json"
GOAL_SPEC_FILE = "goal-spec.json"
STATUS_FILE = "status.json"
MANIFEST_FILE = "manifest.json"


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
    measure: str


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
class Finished:
    evaluation_version: str
    outputs: tuple[FinishedOutput, ...]
    aggregates: dict[str, float] | None = None  # None: the engine reported no aggregates


EngineReport = NotYetReported | Running | Finished


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")


class _Status(_Strict):
    state: str
    completed: int
    total: int


class _Detection(_Strict):
    element: str
    evidence: str


class _ManifestOutput(_Strict):
    replica_index: int
    file: str
    status: Literal["scored"]
    scores: dict[str, float]
    detections: list[_Detection] | None = None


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
        return await asyncio.to_thread(_read, run.run_dir)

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
                        "checks": [{"id": c.id, "measure": c.measure} for c in request.checks],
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
        return LaunchedRun(request.run_id, run_dir, ProcessIdentity(process.pid, datetime.now(UTC)))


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


def _read(run_dir: Path) -> EngineReport:
    """A manifest decides a finished report; the process being alive or gone is never consulted."""
    manifest = _read_file(run_dir / MANIFEST_FILE, _Manifest)
    if isinstance(manifest, _Manifest):
        return _finished(run_dir, manifest)
    status = _read_file(run_dir / STATUS_FILE, _Status)
    if status is None:
        return NotYetReported()
    assert isinstance(status, _Status)
    if status.state == "running" and 0 <= status.completed <= status.total:
        return Running(status.completed, status.total)
    raise MalformedReport(STATUS_FILE)


def _finished(run_dir: Path, manifest: _Manifest) -> Finished:
    root = run_dir.resolve()
    outputs = []
    for item in manifest.outputs:
        image = (root / item.file).resolve()
        if not image.is_relative_to(root) or not image.is_file():
            raise MalformedReport(MANIFEST_FILE)
        found = item.detections
        detections = None if found is None else tuple(Detection(d.element, d.evidence) for d in found)
        outputs.append(FinishedOutput(item.replica_index, image, dict(item.scores), detections))
    aggregates = None if manifest.aggregates is None else dict(manifest.aggregates)
    return Finished(manifest.evaluation_version, tuple(outputs), aggregates)
