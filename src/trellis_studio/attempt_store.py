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
from trellis_studio.conversation_position import ConversationPosition
from trellis_studio.explanations import Explanation
from trellis_studio.recorded_evidence import (
    CheckSummary,
    DetectionObservation,
    RecordedCheck,
    RecordedFailure,
    RecordedMissingEvidence,
    RecordedObservations,
)

_LOG = logging.getLogger(__name__)
_SLOT_ID = re.compile(r"[A-Za-z0-9_-]+")
MANIFEST_NAME = "manifest.json"
# What the engine's import leaves that is scaffolding and not the runnable definition.
IMPORT_SCAFFOLDING = frozenset({"AGENTS.md", ".gitignore", "input/.gitkeep"})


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
    or to evaluate. A complete attempt with any scored slot is a successful finish, whatever its checks recorded.
    This is the one place the reading lives.
    """
    return (
        attempt.state is AttemptState.COMPLETE
        and attempt.result is not None
        and not any(output.status is SlotStatus.SCORED for output in attempt.result.outputs)
    )


def may_run_again(attempt: "Attempt") -> bool:
    """Whether Run again may follow the attempt: it was interrupted, or it is complete and failed (A16)."""
    return attempt.state is AttemptState.INTERRUPTED or attempt_failed(attempt)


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


class RetainedIdentity(BaseModel):
    """The producer's identity of an output, kept so a slot's position alone cannot reassign media."""

    run_id: str
    replica_index: int
    node_id: str
    output_index: int


class OutputRecord(BaseModel):
    """What an output's slot says about it and what the engine recorded of it, as recorded. Main's evidence record
    builds on this alone."""

    slot_id: str
    index: int
    status: SlotStatus
    scores: dict[str, float] | None  # None: the slot has no scores, which is absence and not an empty map
    checks: list[RecordedCheck] | None = None  # None: the engine recorded none for the slot; []: it recorded no check
    # The engine's own observation of each element (present, absent, not_judged). None: the engine stated none.
    detections: dict[str, DetectionObservation] | None = None
    missing_evidence: list[RecordedMissingEvidence] | None = None  # None: stated none; []: stated nothing missing
    metrics: dict[str, float] | None = None  # None: stated none
    # The optional records of the slot (checks, detections, missing_evidence, metrics) stated in a form not read.
    unreadable_evidence: list[str] = Field(default_factory=list)


class RetainedOutput(OutputRecord):
    identity: RetainedIdentity | None = None  # None: a missing slot
    sha256: str | None = None  # the retained image's digest; None: no image


class RetainedResult(BaseModel):
    evaluation_version: str
    outputs: list[RetainedOutput]
    aggregates: dict[str, float] | None = None  # None: the engine reported no aggregates
    explanation: Explanation | None = None  # None: not a failure
    evaluator_kind: str | None = None  # None: no manifest was reported
    checks: dict[str, CheckSummary] | None = None  # None: the engine recorded no check counts for the run
    error_details: RecordedFailure | None = None  # None: the engine recorded no failure fields or prose
    unreadable_evidence: list[str] = Field(default_factory=list)  # run records stated in a form not read


@dataclass(frozen=True)
class OutputToRetain:
    """A finished output: its slot, its scores as reported and the engine file its image is copied from, if it has a
    usable one."""

    slot_id: str
    index: int
    scores: dict[str, float]
    source: Path | None
    identity: RetainedIdentity | None = None
    checks: Sequence[RecordedCheck] | None = None
    observed: RecordedObservations | None = None


@dataclass(frozen=True)
class UnscoredOutputToRetain:
    """A slot with no scores. `source` is the engine file to copy, given only for a failed evaluation with its image."""

    slot_id: str
    index: int
    status: SlotStatus
    source: Path | None = None
    identity: RetainedIdentity | None = None
    checks: Sequence[RecordedCheck] | None = None
    observed: RecordedObservations | None = None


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
    conversation_position: ConversationPosition  # where the Integration conversation stood at approval


class BranchHasActiveAttempt(Exception):
    """The branch already has a running attempt for another run config version."""

    def __init__(self, branch: str, active: Attempt) -> None:
        super().__init__(f"Branch {branch} already has the running attempt {active.attempt_id}.")
        self.branch = branch
        self.active = active


class AttemptRecordInvalid(Exception):
    """A stored attempt record cannot be read; it is a failure, never an absent attempt."""


def _retained(output: OutputToRetain | UnscoredOutputToRetain, sha256: str | None) -> RetainedOutput:
    checks = None if output.checks is None else list(output.checks)
    observed = output.observed or RecordedObservations()
    missing = None if observed.missing_evidence is None else list(observed.missing_evidence)
    if isinstance(output, UnscoredOutputToRetain):
        return RetainedOutput(
            slot_id=output.slot_id,
            index=output.index,
            status=output.status,
            scores=None,
            identity=output.identity,
            sha256=sha256,
            checks=checks,
            detections=observed.detections,
            missing_evidence=missing,
            metrics=observed.metrics,
            unreadable_evidence=list(observed.unreadable),
        )
    return RetainedOutput(
        slot_id=output.slot_id,
        index=output.index,
        status=SlotStatus.SCORED,
        scores=output.scores,
        identity=output.identity,
        sha256=sha256,
        checks=checks,
        detections=observed.detections,
        missing_evidence=missing,
        metrics=observed.metrics,
        unreadable_evidence=list(observed.unreadable),
    )


class RetainedUnavailable(StrEnum):
    """Why a retained image is not read: the attempt or the slot is not recorded, or the slot is recorded and its image
    is not there to be trusted."""

    NO_ATTEMPT = "no_attempt"
    NO_SLOT = "no_slot"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class RetainedImage:
    """A retained output image after every check: `sha256` is the digest of the bytes, which match the record's."""

    attempt_id: str
    slot_id: str
    content: bytes
    sha256: str
    media_type: str = "image/png"


def _chain(attempts: list[Attempt], run_config_version: str) -> list[Attempt]:
    """The version's attempts from the original through each successor; order never comes from names or the clock."""
    of_version = [a for a in attempts if a.run_config_version == run_config_version]
    by_predecessor = {a.rerun_of: a for a in of_version}
    chain: list[Attempt] = []
    link = by_predecessor.get(None)
    while link is not None:
        chain.append(link)
        link = by_predecessor.get(link.attempt_id)
    return chain


def _mode(path: Path) -> int | None:
    """The kind of the path itself, a link not followed; None when nothing is there."""
    try:
        return os.lstat(path).st_mode
    except FileNotFoundError:
        return None


def _plain_directory(path: Path) -> bool:
    """True for a directory, False for nothing there. A link, or anything else in its place, is a failure."""
    mode = _mode(path)
    if mode is None:
        return False
    if not stat.S_ISDIR(mode):
        raise AttemptRecordInvalid(f"{path.name} is a link or not a directory, so the attempt store is not read.")
    return True


def _read_unlinked(path: Path) -> bytes | None:
    """The bytes of a regular file reached through no link; None when nothing is there, a failure for a link."""
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise AttemptRecordInvalid(f"The attempt record {path.name} is a link or cannot be opened.") from error
    with os.fdopen(descriptor, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise AttemptRecordInvalid(f"The attempt record {path.name} is not a file.")
        return stream.read()


class AttemptStore:
    """Attempts under `<git directory>/trellis-studio/attempts/<attempt_id>/`, keyed by opaque ids."""

    def __init__(self, git_directory: Path, clock: Callable[[], datetime] | None = None) -> None:
        self._store = git_directory / "trellis-studio"  # the Git directory is the anchor; nothing above it is judged
        self._root = self._store / "attempts"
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
        conversation_position: ConversationPosition,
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
        conversation_position: ConversationPosition,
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
        conversation_position: ConversationPosition,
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
                conversation_position=conversation_position,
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
        return self._read_directory(attempt_id) if self._store_present() else None

    def exists(self, attempt_id: str) -> bool:
        """Whether an attempt record exists under this identifier; malformed identifiers name no attempt."""
        if not _SLOT_ID.fullmatch(attempt_id):
            return False
        try:
            if not self._store_present() or not _plain_directory(self._record(attempt_id).parent):
                return False
        except AttemptRecordInvalid:
            return False
        mode = _mode(self._record(attempt_id))
        return mode is not None and stat.S_ISREG(mode)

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
        *,
        checks: dict[str, CheckSummary] | None = None,
        error_details: RecordedFailure | None = None,
        unreadable_evidence: Sequence[str] = (),
        manifest: Path | None = None,
    ) -> Attempt:
        """Copy the outputs' images into the attempt and mark it complete; a terminal attempt is returned unchanged.

        Idempotent under concurrent callers: the check, the copies and the record are one decision. Each image is
        written to a temporary name and then replaced, so an interrupted copy leaves nothing half written, and the
        record is written last, so an attempt is never complete without its images. The producer's `manifest`, when the
        engine reported one, is copied byte for byte beside them, and the target the launch ran is kept with them.
        """
        return self._finish(
            attempt_id,
            AttemptState.COMPLETE,
            evaluation_version,
            outputs,
            aggregates,
            explanation,
            evaluator_kind,
            checks,
            error_details,
            unreadable_evidence,
            manifest,
        )

    def interrupt(
        self,
        attempt_id: str,
        evaluation_version: str,
        outputs: Sequence[OutputToRetain | UnscoredOutputToRetain],
        aggregates: dict[str, float] | None = None,
        explanation: Explanation | None = None,
        evaluator_kind: str | None = None,
        *,
        checks: dict[str, CheckSummary] | None = None,
        error_details: RecordedFailure | None = None,
        unreadable_evidence: Sequence[str] = (),
    ) -> Attempt:
        """Retain what a run that died finished and mark the attempt interrupted; a terminal attempt is unchanged.

        It is `retain` with the other terminal state, so the first terminal outcome stands.
        """
        return self._finish(
            attempt_id,
            AttemptState.INTERRUPTED,
            evaluation_version,
            outputs,
            aggregates,
            explanation,
            evaluator_kind,
            checks,
            error_details,
            unreadable_evidence,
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
        checks: dict[str, CheckSummary] | None,
        error_details: RecordedFailure | None,
        unreadable_evidence: Sequence[str],
        manifest: Path | None = None,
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
            if manifest is not None:
                write_bytes_atomically(self._root / attempt_id / MANIFEST_NAME, manifest.read_bytes())
            self._retain_target(attempt_id)
            result = RetainedResult(
                evaluation_version=evaluation_version,
                outputs=[_retained(o, digests.get(o.slot_id)) for o in outputs],
                aggregates=aggregates,
                explanation=explanation,
                evaluator_kind=evaluator_kind,
                checks=checks,
                error_details=error_details,
                unreadable_evidence=list(unreadable_evidence),
            )
            finished = attempt.model_copy(update={"state": state, "result": result})
            self._write(finished)
            return finished

    def _retain_target(self, attempt_id: str) -> None:
        """Keep the definition the launch ran under the attempt's own `launched/` directory, so it outlives the
        temporary target. Import scaffolding, Git data and links are not part of it."""
        source = self.target_directory(attempt_id)
        if not source.is_dir():
            return
        for current, directories, files in os.walk(source):
            directories[:] = [name for name in directories if name != ".git"]
            for name in files:
                path = Path(current) / name
                relative = path.relative_to(source).as_posix()
                if relative not in IMPORT_SCAFFOLDING and not path.is_symlink():
                    write_bytes_atomically(self._launched(attempt_id) / relative, path.read_bytes())

    def read_launched(self, attempt_id: str) -> dict[str, bytes] | None:
        """The retained launched definition, path to bytes; None when the attempt kept none. A link is a failure."""
        root = self._launched(attempt_id)
        if not self._store_present() or not _plain_directory(root.parent) or not _plain_directory(root):
            return None
        found: dict[str, bytes] = {}
        for current, directories, files in os.walk(root):
            for directory in directories:
                _plain_directory(Path(current) / directory)
            for name in files:
                path = Path(current) / name
                content = _read_unlinked(path)
                if content is not None:
                    found[path.relative_to(root).as_posix()] = content
        return found

    def read_image(self, attempt_id: str, slot_id: str) -> bytes | None:
        """The slot's retained PNG bytes, or None for every reason `read_retained_image` gives."""
        image = self.read_retained_image(attempt_id, slot_id)
        return None if isinstance(image, RetainedUnavailable) else image.content

    def read_retained_image(self, attempt_id: str, slot_id: str) -> RetainedImage | RetainedUnavailable:
        """One slot's retained image, read only from the attempt's own directory and judged on its own.

        The attempt record must name the slot and the slot must hold an image. The file is the one fixed path of that
        slot, reached through no link, a regular file whose digest is the one the record kept. A record that kept no
        digest for the slot's image serves none; no digest is inferred from the disk. Nothing is written. An unreadable
        attempt record raises AttemptRecordInvalid.
        """
        attempt = self.read(attempt_id)
        if attempt is None:
            return RetainedUnavailable.NO_ATTEMPT
        return self._retained_image(attempt, slot_id)

    def readable_digests(self, attempt: Attempt) -> dict[str, str]:
        """The digest of each slot's bytes for the slots whose retained image `read_retained_image` would return now.
        Each slot is read and digested once."""
        if attempt.result is None:
            return {}
        digests: dict[str, str] = {}
        for output in attempt.result.outputs:
            image = self._retained_image(attempt, output.slot_id)
            if isinstance(image, RetainedImage):
                digests[output.slot_id] = image.sha256
        return digests

    def readable_slots(self, attempt: Attempt) -> set[str]:
        """The slots of the attempt whose retained image `read_retained_image` would return now."""
        return set(self.readable_digests(attempt))

    def _retained_image(self, attempt: Attempt, slot_id: str) -> RetainedImage | RetainedUnavailable:
        outputs = [] if attempt.result is None else attempt.result.outputs
        positions = [position for position, output in enumerate(outputs) if output.slot_id == slot_id]
        if not positions:
            return RetainedUnavailable.NO_SLOT
        # The slot is the record's one statement of that name, at the position its own index states; any other
        # reading is ambiguous and serves no image, and the record's other slots are judged on their own.
        if len(positions) > 1 or outputs[positions[0]].index != positions[0] + 1:
            return RetainedUnavailable.UNAVAILABLE
        recorded = outputs[positions[0]]
        if recorded.status not in (SlotStatus.SCORED, SlotStatus.EVALUATION_FAILED_WITH_IMAGE):
            return RetainedUnavailable.UNAVAILABLE
        if recorded.sha256 is None:
            return RetainedUnavailable.UNAVAILABLE
        content = self._own_file_bytes(attempt.attempt_id, slot_id)
        if content is None:
            return RetainedUnavailable.UNAVAILABLE
        digest = hashlib.sha256(content).hexdigest()
        if digest != recorded.sha256.lower():
            return RetainedUnavailable.UNAVAILABLE
        return RetainedImage(attempt.attempt_id, slot_id, content, digest)

    def _own_file_bytes(self, attempt_id: str, slot_id: str) -> bytes | None:
        """The bytes of the slot's file when its path from the Git directory crosses no link."""
        try:
            if not self._store_present() or not _plain_directory(self._root / attempt_id / "outputs"):
                return None
            descriptor = os.open(self._image(attempt_id, slot_id), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except (OSError, AttemptRecordInvalid):
            return None
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                return None
            with os.fdopen(descriptor, "rb", closefd=False) as stream:
                return stream.read()
        except OSError:
            return None
        finally:
            os.close(descriptor)

    def _launched(self, attempt_id: str) -> Path:
        return self._root / attempt_id / "launched"

    def _record(self, attempt_id: str) -> Path:
        return self._root / attempt_id / "attempt.json"

    def _image(self, attempt_id: str, slot_id: str) -> Path:
        return self._root / attempt_id / "outputs" / f"{slot_id}.png"

    def _write(self, attempt: Attempt) -> None:
        write_json_atomically(self._record(attempt.attempt_id), attempt)

    def _store_present(self) -> bool:
        """Whether the store exists; a link or a file where a store directory belongs is a failure, never an absence."""
        return all(_plain_directory(directory) for directory in (self._store, self._root))

    def _read_all(self) -> list[Attempt]:
        if not self._store_present():
            return []
        attempts: list[Attempt] = []
        for directory in sorted(self._root.iterdir()):
            if directory.is_file() and not directory.is_symlink():
                continue  # not an attempt directory
            attempt = self._read_directory(directory.name)
            if attempt is not None:
                attempts.append(attempt)
            elif directory.name not in self._reported_orphans:
                self._reported_orphans.add(directory.name)
                _LOG.warning("Ignoring attempt directory %s: it has no attempt record.", directory.name)
        return attempts

    def _read_directory(self, attempt_id: str) -> Attempt | None:
        """The attempt of one directory, read without following a link at the directory or the record."""
        record = self._record(attempt_id)
        if not _plain_directory(record.parent):
            return None
        content = _read_unlinked(record)
        if content is None:
            return None
        try:
            attempt = Attempt.model_validate_json(content)
        except ValidationError as error:
            raise AttemptRecordInvalid(f"The attempt record {record} is invalid.") from error
        if attempt.attempt_id != attempt_id:
            raise AttemptRecordInvalid(f"The attempt record {record} names another attempt.")
        return attempt
