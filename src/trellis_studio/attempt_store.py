"""Attempts and their retained results, kept inside the project-store boundary under the Git directory."""

import logging
import re
import shutil
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, ValidationError

from trellis_studio.atomic_file import write_bytes_atomically, write_json_atomically

_LOG = logging.getLogger(__name__)
_SLOT_ID = re.compile(r"[A-Za-z0-9_-]+")


class AttemptState(StrEnum):
    RUNNING = "running"
    COMPLETE = "complete"
    INTERRUPTED = "interrupted"


class SlotStatus(StrEnum):
    """What became of an output slot; the one vocabulary the store persists and the wire reports."""

    SCORED = "scored"
    RENDER_FAILED = "render_failed"
    EVALUATION_FAILED_WITH_IMAGE = "evaluation_failed_with_image"
    EVALUATION_FAILED_WITHOUT_IMAGE = "evaluation_failed_without_image"
    MISSING = "missing"


class Binding(BaseModel):
    slot: str
    reference: str
    purpose: str


class EngineRun(BaseModel):
    """The engine process an attempt owns."""

    run_id: str
    run_directory: str
    process_id: int
    process_started_at: AwareDatetime  # the operating system's start time of the process, to tell it from a reused id


@dataclass(frozen=True)
class RetainedDetection:
    """An element the engine found in an output, with an opaque reference to where in the output."""

    element: str
    evidence: str


class RetainedOutput(BaseModel):
    slot_id: str
    index: int
    status: SlotStatus = SlotStatus.SCORED  # a record written before statuses existed holds only scored outputs
    scores: dict[str, float] | None  # None: the slot has no scores, which is absence and not an empty map
    detections: list[RetainedDetection] | None = None  # None: no evidence reported; []: reported nothing found


class RetainedResult(BaseModel):
    evaluation_version: str
    outputs: list[RetainedOutput]
    aggregates: dict[str, float] | None = None  # None: the engine reported no aggregates


@dataclass(frozen=True)
class OutputToRetain:
    """A finished output: its slot, its scores as reported and the engine file its image is copied from."""

    slot_id: str
    index: int
    scores: dict[str, float]
    source: Path
    detections: Sequence[RetainedDetection] | None = None


@dataclass(frozen=True)
class UnscoredOutputToRetain:
    """A slot with no scores. `source` is the engine file to copy, given only for a failed evaluation with its image."""

    slot_id: str
    index: int
    status: SlotStatus
    source: Path | None = None


class Attempt(BaseModel):
    format: int = 1
    attempt_id: str
    branch: str
    run_config_version: str
    seeds: list[int]
    output_count: int
    bindings: list[Binding]
    engine: EngineRun
    state: AttemptState
    created_at: AwareDatetime
    result: RetainedResult | None = None


class BranchHasActiveAttempt(Exception):
    """The branch already has a running attempt for another run config version."""

    def __init__(self, branch: str, active: Attempt) -> None:
        super().__init__(f"Branch {branch} already has the running attempt {active.attempt_id}.")
        self.branch = branch
        self.active = active


class AttemptRecordInvalid(Exception):
    """A stored attempt record cannot be read; it is a failure, never an absent attempt."""


def _retained(output: OutputToRetain | UnscoredOutputToRetain) -> RetainedOutput:
    if isinstance(output, UnscoredOutputToRetain):
        return RetainedOutput(slot_id=output.slot_id, index=output.index, status=output.status, scores=None)
    return RetainedOutput(
        slot_id=output.slot_id,
        index=output.index,
        status=SlotStatus.SCORED,
        scores=output.scores,
        detections=None if output.detections is None else list(output.detections),
    )


class AttemptStore:
    """Attempts under `<git directory>/trellis-studio/attempts/<attempt_id>/`, keyed by opaque ids."""

    def __init__(self, git_directory: Path, clock: Callable[[], datetime] | None = None) -> None:
        self._root = git_directory / "trellis-studio" / "attempts"
        self._clock = clock or (lambda: datetime.now(UTC))
        self._lock = threading.Lock()
        self._reported_orphans: set[str] = set()

    def create_or_get(
        self,
        *,
        branch: str,
        run_config_version: str,
        seeds: list[int],
        output_count: int,
        bindings: list[Binding],
        launch: Callable[[str], EngineRun],
    ) -> tuple[Attempt, bool]:
        """The version's existing attempt, else a new one launched by `launch(attempt_id)`; the flag marks a new one.

        Lookup, active check, launch and record creation are one decision, so concurrent callers get one attempt.
        A launch that raises leaves no record. Raises BranchHasActiveAttempt when another version is running.
        """
        with self._lock:
            attempts = self._read_all()
            for attempt in attempts:
                if attempt.run_config_version == run_config_version:
                    return attempt, False
            for attempt in attempts:
                if attempt.branch == branch and attempt.state is AttemptState.RUNNING:
                    raise BranchHasActiveAttempt(branch, attempt)
            attempt_id = uuid4().hex
            try:
                created = Attempt(
                    attempt_id=attempt_id,
                    branch=branch,
                    run_config_version=run_config_version,
                    seeds=seeds,
                    output_count=output_count,
                    bindings=bindings,
                    engine=launch(attempt_id),
                    state=AttemptState.RUNNING,
                    created_at=self._clock(),
                )
                self._write(created)
            except BaseException:
                shutil.rmtree(self._root / attempt_id, ignore_errors=True)
                raise
            return created, True

    def read(self, attempt_id: str) -> Attempt | None:
        """The attempt, or None when no such attempt exists; an unreadable record raises AttemptRecordInvalid."""
        if not _SLOT_ID.fullmatch(attempt_id):
            return None
        return self._read_file(self._record(attempt_id))

    def for_version(self, run_config_version: str) -> list[Attempt]:
        with self._lock:
            return [a for a in self._read_all() if a.run_config_version == run_config_version]

    def active_on(self, branch: str) -> list[Attempt]:
        """The branch's attempts still recorded as running, for a caller to reconcile with the engine's report."""
        with self._lock:
            return [a for a in self._read_all() if a.branch == branch and a.state is AttemptState.RUNNING]

    def run_directory(self, attempt_id: str) -> Path:
        """Where the engine runs an attempt, inside the attempt's own directory."""
        return self._root / attempt_id / "run"

    def retain(
        self,
        attempt_id: str,
        evaluation_version: str,
        outputs: Sequence[OutputToRetain | UnscoredOutputToRetain],
        aggregates: dict[str, float] | None = None,
    ) -> Attempt:
        """Copy the outputs' images into the attempt and mark it complete; a terminal attempt is returned unchanged.

        Idempotent under concurrent callers: the check, the copies and the record are one decision. Each image is
        written to a temporary name and then replaced, so an interrupted copy leaves nothing half written, and the
        record is written last, so an attempt is never complete without its images.
        """
        return self._finish(attempt_id, AttemptState.COMPLETE, evaluation_version, outputs, aggregates)

    def interrupt(
        self,
        attempt_id: str,
        evaluation_version: str,
        outputs: Sequence[OutputToRetain | UnscoredOutputToRetain],
        aggregates: dict[str, float] | None = None,
    ) -> Attempt:
        """Retain what a run that died finished and mark the attempt interrupted; a terminal attempt is unchanged.

        It is `retain` with the other terminal state, so the first terminal outcome stands.
        """
        return self._finish(attempt_id, AttemptState.INTERRUPTED, evaluation_version, outputs, aggregates)

    def _finish(
        self,
        attempt_id: str,
        state: AttemptState,
        evaluation_version: str,
        outputs: Sequence[OutputToRetain | UnscoredOutputToRetain],
        aggregates: dict[str, float] | None,
    ) -> Attempt:
        with self._lock:
            attempt = self.read(attempt_id)
            if attempt is None:
                raise KeyError(attempt_id)
            if attempt.state is not AttemptState.RUNNING:
                return attempt
            for output in outputs:
                if not _SLOT_ID.fullmatch(output.slot_id):
                    raise KeyError(f"{attempt_id}/{output.slot_id}")
                if output.source is not None:
                    write_bytes_atomically(self._image(attempt_id, output.slot_id), output.source.read_bytes())
            result = RetainedResult(
                evaluation_version=evaluation_version,
                outputs=[_retained(o) for o in outputs],
                aggregates=aggregates,
            )
            finished = attempt.model_copy(update={"state": state, "result": result})
            self._write(finished)
            return finished

    def mark_complete(self, attempt_id: str, result: RetainedResult) -> Attempt:
        with self._lock:
            attempt = self.read(attempt_id)
            if attempt is None:
                raise KeyError(attempt_id)
            completed = attempt.model_copy(update={"state": AttemptState.COMPLETE, "result": result})
            self._write(completed)
            return completed

    def store_image(self, attempt_id: str, slot_id: str, content: bytes) -> None:
        if not _SLOT_ID.fullmatch(slot_id) or self.read(attempt_id) is None:
            raise KeyError(f"{attempt_id}/{slot_id}")
        write_bytes_atomically(self._image(attempt_id, slot_id), content)

    def read_image(self, attempt_id: str, slot_id: str) -> bytes | None:
        if not _SLOT_ID.fullmatch(attempt_id) or not _SLOT_ID.fullmatch(slot_id):
            return None
        try:
            return self._image(attempt_id, slot_id).read_bytes()
        except FileNotFoundError:
            return None

    def _record(self, attempt_id: str) -> Path:
        return self._root / attempt_id / "attempt.json"

    def _image(self, attempt_id: str, slot_id: str) -> Path:
        return self._root / attempt_id / "outputs" / f"{slot_id}.png"

    def _write(self, attempt: Attempt) -> None:
        write_json_atomically(self._record(attempt.attempt_id), attempt)

    def _read_all(self) -> list[Attempt]:
        if not self._root.is_dir():
            return []
        attempts: list[Attempt] = []
        for directory in sorted(self._root.iterdir()):
            attempt = self._read_file(directory / "attempt.json")
            if attempt is not None:
                attempts.append(attempt)
            elif directory.name not in self._reported_orphans:
                self._reported_orphans.add(directory.name)
                _LOG.warning("Ignoring attempt directory %s: it has no attempt record.", directory.name)
        return attempts

    def _read_file(self, file: Path) -> Attempt | None:
        try:
            content = file.read_bytes()
        except FileNotFoundError:
            return None
        try:
            return Attempt.model_validate_json(content)
        except ValidationError as error:
            raise AttemptRecordInvalid(f"The attempt record {file} is invalid.") from error
