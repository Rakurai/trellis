"""Attempts and their retained results, kept inside the project-store boundary under the Git directory."""

import hashlib
import logging
import os
import re
import shutil
import stat
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, Field, ValidationError

from trellis_studio.atomic_file import write_bytes_atomically, write_json_atomically
from trellis_studio.conversation_position import ConversationPosition, UnknownPosition
from trellis_studio.explanations import Explanation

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


def attempt_failed(attempt: "Attempt") -> bool:
    """Whether the attempt is failed: complete, with no scored slot.

    A16, PROVISIONAL and the lead's open question: the story says "failed or interrupted" and does not define failed.
    This reads it as a run that ended without usable output, which includes a run whose every output failed to render
    or to evaluate. A complete attempt with any scored slot is a successful finish, qualifying or not. This is the one
    place the reading lives.
    """
    return (
        attempt.state is AttemptState.COMPLETE
        and attempt.result is not None
        and not any(output.status is SlotStatus.SCORED for output in attempt.result.outputs)
    )


def may_run_again(attempt: "Attempt") -> bool:
    """Whether Run again may follow the attempt: it was interrupted, or it is complete and failed (A16)."""
    return attempt.state is AttemptState.INTERRUPTED or attempt_failed(attempt)


class RetainedFileProblem(StrEnum):
    ABSENT = "absent"
    UNSAFE = "unsafe"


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


class RetainedIdentity(BaseModel):
    """The producer's identity of an output, kept so a slot's position alone cannot reassign media."""

    run_id: str
    replica_index: int
    node_id: str
    output_index: int


class OutputRecord(BaseModel):
    """What an output's slot says about it. Main's evidence record builds on this alone, so its format is unchanged."""

    slot_id: str
    index: int
    status: SlotStatus = SlotStatus.SCORED  # a record written before statuses existed holds only scored outputs
    scores: dict[str, float] | None  # None: the slot has no scores, which is absence and not an empty map
    detections: list[RetainedDetection] | None = None  # None: no evidence reported; []: reported nothing found


class RetainedOutput(OutputRecord):
    identity: RetainedIdentity | None = None  # None: a missing slot, or a record written before identities were kept
    sha256: str | None = None  # of the copied image; None: no image, or a record written before digests were kept


class RetainedResult(BaseModel):
    evaluation_version: str
    outputs: list[RetainedOutput]
    aggregates: dict[str, float] | None = None  # None: the engine reported no aggregates
    explanation: Explanation | None = None  # None: not a failure, or a record written before explanations existed
    evaluator_kind: str | None = None  # None: no manifest was reported, or a record written before the kind was kept


@dataclass(frozen=True)
class OutputToRetain:
    """A finished output: its slot, its scores as reported and the engine file its image is copied from, if it has a
    usable one."""

    slot_id: str
    index: int
    scores: dict[str, float]
    source: Path | None
    detections: Sequence[RetainedDetection] | None = None
    identity: RetainedIdentity | None = None


@dataclass(frozen=True)
class UnscoredOutputToRetain:
    """A slot with no scores. `source` is the engine file to copy, given only for a failed evaluation with its image."""

    slot_id: str
    index: int
    status: SlotStatus
    source: Path | None = None
    identity: RetainedIdentity | None = None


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
    rerun_of: str | None = None  # the attempt a Run again followed; absent reads as an original
    # Where the Integration conversation stood at approval; absent reads as unknown and is never rewritten.
    conversation_position: ConversationPosition = Field(default_factory=UnknownPosition)


class BranchHasActiveAttempt(Exception):
    """The branch already has a running attempt for another run config version."""

    def __init__(self, branch: str, active: Attempt) -> None:
        super().__init__(f"Branch {branch} already has the running attempt {active.attempt_id}.")
        self.branch = branch
        self.active = active


class AttemptRecordInvalid(Exception):
    """A stored attempt record cannot be read; it is a failure, never an absent attempt."""


def _retained(output: OutputToRetain | UnscoredOutputToRetain, sha256: str | None) -> RetainedOutput:
    if isinstance(output, UnscoredOutputToRetain):
        return RetainedOutput(
            slot_id=output.slot_id,
            index=output.index,
            status=output.status,
            scores=None,
            identity=output.identity,
            sha256=sha256,
        )
    return RetainedOutput(
        slot_id=output.slot_id,
        index=output.index,
        status=SlotStatus.SCORED,
        scores=output.scores,
        detections=None if output.detections is None else list(output.detections),
        identity=output.identity,
        sha256=sha256,
    )


def _chain(attempts: list[Attempt], run_config_version: str) -> list[Attempt]:
    """The version's attempts from the original through each successor; order never comes from names or the clock."""
    of_version = [a for a in attempts if a.run_config_version == run_config_version]
    by_predecessor = {a.rerun_of: a for a in of_version}
    chain: list[Attempt] = []
    seen: set[str] = set()
    link = by_predecessor.get(None)
    while link is not None and link.attempt_id not in seen:
        chain.append(link)
        seen.add(link.attempt_id)
        link = by_predecessor.get(link.attempt_id)
    return chain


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
        conversation_position: ConversationPosition | None = None,
    ) -> tuple[Attempt, bool]:
        """The version's existing attempt, else a new one launched by `launch(attempt_id)`; the flag marks a new one.

        Lookup, active check, launch and record creation are one decision, so concurrent callers get one attempt.
        A launch that raises leaves no record. Raises BranchHasActiveAttempt when another version is running.
        """
        with self._lock:
            attempts = self._read_all()
            chain = _chain(attempts, run_config_version)
            if chain:
                return chain[0], False
            return self._launch_new(
                attempts,
                branch=branch,
                run_config_version=run_config_version,
                seeds=seeds,
                output_count=output_count,
                bindings=bindings,
                launch=launch,
                conversation_position=conversation_position,
                rerun_of=None,
            ), True

    def rerun(
        self,
        after_attempt_id: str,
        *,
        branch: str,
        run_config_version: str,
        seeds: list[int],
        output_count: int,
        bindings: list[Binding],
        launch: Callable[[str], EngineRun],
        conversation_position: ConversationPosition | None = None,
    ) -> tuple[Attempt, bool]:
        """The attempt that already follows `after_attempt_id`, else a new one launched by `launch(attempt_id)`.

        The flag marks a new one. Lookup, active check, launch and record creation are one decision under the store
        lock, so retries and simultaneous callers record one attempt. A launch that raises leaves no record. Raises
        BranchHasActiveAttempt when any attempt on the branch is running, and KeyError for an unknown attempt.
        """
        with self._lock:
            attempts = self._read_all()
            for attempt in attempts:
                if attempt.rerun_of == after_attempt_id:
                    return attempt, False
            if not any(a.attempt_id == after_attempt_id for a in attempts):
                raise KeyError(after_attempt_id)
            return self._launch_new(
                attempts,
                branch=branch,
                run_config_version=run_config_version,
                seeds=seeds,
                output_count=output_count,
                bindings=bindings,
                launch=launch,
                conversation_position=conversation_position,
                rerun_of=after_attempt_id,
            ), True

    def _launch_new(
        self,
        attempts: list[Attempt],
        *,
        branch: str,
        run_config_version: str,
        seeds: list[int],
        output_count: int,
        bindings: list[Binding],
        launch: Callable[[str], EngineRun],
        conversation_position: ConversationPosition | None,
        rerun_of: str | None,
    ) -> Attempt:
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
                rerun_of=rerun_of,
                conversation_position=conversation_position or UnknownPosition(),
            )
            self._write(created)
        except BaseException:
            shutil.rmtree(self._root / attempt_id, ignore_errors=True)
            raise
        return created

    def read(self, attempt_id: str) -> Attempt | None:
        """The attempt, or None when no such attempt exists; an unreadable record raises AttemptRecordInvalid."""
        if not _SLOT_ID.fullmatch(attempt_id):
            return None
        return self._read_file(self._record(attempt_id))

    def exists(self, attempt_id: str) -> bool:
        """Whether an attempt record exists under this identifier; malformed identifiers name no attempt."""
        return bool(_SLOT_ID.fullmatch(attempt_id)) and self._record(attempt_id).is_file()

    def for_version(self, run_config_version: str) -> list[Attempt]:
        """The version's attempts as a chain, oldest first: the original, then each Run again after its predecessor."""
        with self._lock:
            return _chain(self._read_all(), run_config_version)

    def successor(self, attempt_id: str) -> Attempt | None:
        """The attempt a Run again recorded after this one, if any."""
        with self._lock:
            return next((a for a in self._read_all() if a.rerun_of == attempt_id), None)

    def active_on(self, branch: str) -> list[Attempt]:
        """The branch's attempts still recorded as running, for a caller to reconcile with the engine's report."""
        with self._lock:
            return [a for a in self._read_all() if a.branch == branch and a.state is AttemptState.RUNNING]

    def run_directory(self, attempt_id: str) -> Path:
        """Where the engine runs an attempt, inside the attempt's own directory."""
        return self._root / attempt_id / "run"

    def target_directory(self, attempt_id: str) -> Path:
        """Where the engine's import target for an attempt is created; it does not exist until the import makes it."""
        return self._root / attempt_id / "target"

    def retain(
        self,
        attempt_id: str,
        evaluation_version: str,
        outputs: Sequence[OutputToRetain | UnscoredOutputToRetain],
        aggregates: dict[str, float] | None = None,
        explanation: Explanation | None = None,
        evaluator_kind: str | None = None,
    ) -> Attempt:
        """Copy the outputs' images into the attempt and mark it complete; a terminal attempt is returned unchanged.

        Idempotent under concurrent callers: the check, the copies and the record are one decision. Each image is
        written to a temporary name and then replaced, so an interrupted copy leaves nothing half written, and the
        record is written last, so an attempt is never complete without its images.
        """
        return self._finish(
            attempt_id, AttemptState.COMPLETE, evaluation_version, outputs, aggregates, explanation, evaluator_kind
        )

    def interrupt(
        self,
        attempt_id: str,
        evaluation_version: str,
        outputs: Sequence[OutputToRetain | UnscoredOutputToRetain],
        aggregates: dict[str, float] | None = None,
        explanation: Explanation | None = None,
        evaluator_kind: str | None = None,
    ) -> Attempt:
        """Retain what a run that died finished and mark the attempt interrupted; a terminal attempt is unchanged.

        It is `retain` with the other terminal state, so the first terminal outcome stands.
        """
        return self._finish(
            attempt_id, AttemptState.INTERRUPTED, evaluation_version, outputs, aggregates, explanation, evaluator_kind
        )

    def _finish(
        self,
        attempt_id: str,
        state: AttemptState,
        evaluation_version: str,
        outputs: Sequence[OutputToRetain | UnscoredOutputToRetain],
        aggregates: dict[str, float] | None,
        explanation: Explanation | None,
        evaluator_kind: str | None,
    ) -> Attempt:
        with self._lock:
            attempt = self.read(attempt_id)
            if attempt is None:
                raise KeyError(attempt_id)
            if attempt.state is not AttemptState.RUNNING:
                return attempt
            digests: dict[str, str] = {}
            for output in outputs:
                if not _SLOT_ID.fullmatch(output.slot_id):
                    raise KeyError(f"{attempt_id}/{output.slot_id}")
                if output.source is not None:
                    content = output.source.read_bytes()
                    write_bytes_atomically(self._image(attempt_id, output.slot_id), content)
                    digests[output.slot_id] = hashlib.sha256(content).hexdigest()
            result = RetainedResult(
                evaluation_version=evaluation_version,
                outputs=[_retained(o, digests.get(o.slot_id)) for o in outputs],
                aggregates=aggregates,
                explanation=explanation,
                evaluator_kind=evaluator_kind,
            )
            finished = attempt.model_copy(update={"state": state, "result": result})
            self._write(finished)
            return finished

    def read_image(self, attempt_id: str, slot_id: str) -> bytes | None:
        if not _SLOT_ID.fullmatch(attempt_id) or not _SLOT_ID.fullmatch(slot_id):
            return None
        try:
            return self._image(attempt_id, slot_id).read_bytes()
        except FileNotFoundError:
            return None

    def read_regular_image(self, attempt_id: str, slot_id: str, limit: int) -> bytes | RetainedFileProblem:
        """The bytes of a slot's retained file, read only if every step down to it is a real directory or a regular
        file inside this attempt: a link, a special file, a file longer than `limit` or any failure to read it is
        `UNSAFE`, and a path with nothing at it is `ABSENT`. Host error text never leaves this method."""
        if not _SLOT_ID.fullmatch(attempt_id) or not _SLOT_ID.fullmatch(slot_id):
            return RetainedFileProblem.ABSENT
        descriptors: list[int] = []
        try:
            directory = os.open(self._root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            descriptors.append(directory)
            for name in (attempt_id, "outputs"):
                directory = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
                descriptors.append(directory)
            file = os.open(f"{slot_id}.png", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            descriptors.append(file)
            if not stat.S_ISREG(os.fstat(file).st_mode):
                return RetainedFileProblem.UNSAFE
            with os.fdopen(os.dup(file), "rb") as handle:
                content = handle.read(limit + 1)
            return content if len(content) <= limit else RetainedFileProblem.UNSAFE
        except FileNotFoundError:
            return RetainedFileProblem.ABSENT
        except OSError:
            return RetainedFileProblem.UNSAFE
        finally:
            for descriptor in descriptors:
                os.close(descriptor)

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
