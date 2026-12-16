"""Idle forks: a workspace made from a recorded result, with its own conversation and its own proposal line.

A fork starts from what its source attempt recorded and never from a branch tip. The service here reads the attempt
store, the run config stored at the attempt's version and the first records of the source thread, and writes only the
fork's own directory and its own proposal ref. Nothing here can launch: it has no engine adapter, no approval service
and no agent runtime.
"""

import asyncio
import hashlib
import logging
import re
import time
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field, ValidationError

from trellis_studio.agent.evidence import DamagedForkRecord, EvidenceReader, ReadyForkRecord
from trellis_studio.agent.installed_resources import ResourceSource
from trellis_studio.agent.runtime import AgentRuntime
from trellis_studio.agent.studio_operations import StudioOperations
from trellis_studio.atomic_file import write_bytes_atomically, write_json_atomically
from trellis_studio.attempt_store import (
    Attempt,
    AttemptRecordInvalid,
    AttemptState,
    AttemptStore,
    RetainedOutput,
    SlotStatus,
)
from trellis_studio.conversation_position import (
    ConversationPosition,
    EmptyPosition,
    RevisionPosition,
    UnknownPosition,
)
from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.node_types import NodeTypeSource
from trellis_studio.project_store import state_directory
from trellis_studio.proposal import CommitUnusable, ProposalStore
from trellis_studio.references import ReferenceStore
from trellis_studio.run_config import RunConfig
from trellis_studio.thread import (
    THREAD_ID,
    ForkDivider,
    ForkOrigin,
    ForkPrefix,
    ForkPrefixBeyondLog,
    ForkPrefixCopied,
    ForkPrefixEmpty,
    ForkPrefixUnknownPosition,
    ForkPrefixView,
    ForkThreadView,
    MessageAccepted,
    PrefixShort,
    PrefixUnreadable,
    StopAccepted,
    Thread,
    prefix_view,
    read_prefix,
)
from trellis_studio.trusted import TrustedStore

logger = logging.getLogger("trellis_studio")

REQUEST_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
"""A request identifier is chosen by the client and names paths, so it is bounded and path-safe."""
_FORK_ID = re.compile(r"f[0-9a-f]{24}")
_RECORD_FILE = "fork.json"
_LOG_FILE = "turns.jsonl"
FORK_REF_PREFIX = "refs/trellis/proposal/"
TITLE_LIMIT = 80
"""The longest fork title, in characters, after trimming."""

ForkStatus = Literal["idle"]
"""The closed vocabulary of a fork's status. A fork is idle in this feature and never runs."""


def status_words(status: ForkStatus) -> str:
    """The sentence the operator reads for a status. The list and the fork view both use this one function."""
    match status:
        case "idle":
            return "Idle: this fork holds a conversation and a proposal, and nothing in it starts a run."


def fork_id_for(request_id: str) -> str:
    """The workspace's opaque identifier. It is a persisted address, so this derivation never changes."""
    return "f" + hashlib.sha256(request_id.encode()).hexdigest()[:24]


class ForkOriginRecord(BaseModel):
    attempt_id: str
    run_config_version: str
    position: ConversationPosition
    prefix: ForkPrefix


class ForkRecord(BaseModel):
    """The fork's stored identity, written last. A null `title` reads as the default title."""

    format: Literal[1]
    request_id: str
    origin: ForkOriginRecord
    title: str | None = None
    created_at: AwareDatetime


@dataclass(frozen=True)
class RecordAbsent:
    """The fork has no `fork.json`, so there is no fork at that identity."""


@dataclass(frozen=True)
class RecordDamaged:
    """A `fork.json` exists and cannot be read or validated, or does not belong to the directory that holds it."""


RecordRead = ForkRecord | RecordAbsent | RecordDamaged


class AvailableOutput(BaseModel):
    state: Literal["available"] = "available"
    attempt_id: str
    slot_id: str
    index: int
    image_url: str


class UnavailableOutput(BaseModel):
    """The slot had an image and the retained file is gone."""

    state: Literal["unavailable"] = "unavailable"
    attempt_id: str
    slot_id: str
    index: int


class MissingOutput(BaseModel):
    """The slot never had an image. `status` is the slot's own closed vocabulary value."""

    state: Literal["missing"] = "missing"
    attempt_id: str
    slot_id: str
    index: int
    status: SlotStatus


class ForkReference(BaseModel):
    reference_id: str
    slot: str
    purpose: str
    state: Literal["available", "unavailable"]


class ForkView(BaseModel):
    fork_id: str
    title: str
    link: str
    status: ForkStatus = "idle"
    status_words: str
    origin: ForkOrigin
    proposal_version: str
    outputs: list[AvailableOutput | UnavailableOutput | MissingOutput]
    references: list[ForkReference]
    prefix: ForkPrefixView


class ReadyFork(BaseModel):
    """A listed fork whose record reads."""

    state: Literal["ready"] = "ready"
    fork_id: str
    title: str
    link: str
    status: ForkStatus = "idle"
    status_words: str
    origin: ForkOrigin


class DamagedFork(BaseModel):
    """A listed fork whose record exists and cannot be used. It has no link and is never rewritten."""

    state: Literal["damaged"] = "damaged"
    fork_id: str
    words: str


class ForkList(BaseModel):
    forks: list[Annotated[ReadyFork | DamagedFork, Field(discriminator="state")]]


def _failure(kind: ErrorKind, message: str) -> StudioError:
    return StudioError(kind, message)


def _not_found() -> StudioError:
    return _failure(ErrorKind.FORK_NOT_FOUND, "There is no fork workspace with that identity in this project.")


def _damaged(fork_id: str) -> StudioError:
    return _failure(
        ErrorKind.FORK_DAMAGED,
        f"The record of fork {fork_id} is damaged, so that fork cannot be opened or changed. Nothing was "
        "altered. Restore its record file in the project's studio state to use it again.",
    )


def _no_attempt() -> StudioError:
    return _failure(
        ErrorKind.ATTEMPT_NOT_FOUND, "There is no recorded result with that identifier, so there is nothing to fork."
    )


def _default_title(attempt_id: str) -> str:
    return f"Fork of result {attempt_id[:8]}"


def _valid_title(title: str) -> str:
    """The trimmed title, or the refusal that says why it cannot be used."""
    trimmed = title.strip()
    if not trimmed:
        raise _failure(ErrorKind.FORK_TITLE_INVALID, "The title is empty. Give the fork a name of 1 to 80 characters.")
    if len(trimmed) > TITLE_LIMIT:
        raise _failure(
            ErrorKind.FORK_TITLE_INVALID,
            f"The title is longer than {TITLE_LIMIT} characters. Shorten it to {TITLE_LIMIT} characters or fewer.",
        )
    if any(unicodedata.category(character) == "Cc" for character in trimmed):
        raise _failure(
            ErrorKind.FORK_TITLE_INVALID,
            "The title holds a control character such as a line break or a tab. Use plain text on one line.",
        )
    return trimmed


class ForkService:
    """The forks of one open project."""

    def __init__(
        self,
        project: Path,
        attempts: AttemptStore,
        references: ReferenceStore,
        node_types: NodeTypeSource,
        trusted: TrustedStore,
        evidence: EvidenceReader,
        resources: ResourceSource,
        agent: AgentRuntime | None = None,
    ) -> None:
        self._trusted = trusted
        self._evidence = evidence
        self._resources = resources
        self._agent = agent
        self._changes: set[asyncio.Queue[tuple[str, int]]] = set()
        self._project = project
        self._threads_directory = state_directory(project) / "threads"
        self._attempts = attempts
        self._references = references
        self._node_types = node_types
        self._lock = asyncio.Lock()
        self._scan_lock = asyncio.Lock()
        self._scanned = False
        self._lines: dict[str, ProposalStore] = {}
        self._threads: dict[str, Thread] = {}
        self._announced: set[asyncio.Queue[str]] = set()
        self._damaged_logged: set[str] = set()

    @contextmanager
    def announcements(self) -> Iterator[asyncio.Queue[str]]:
        """The identifier of each fork made while the caller holds this, in order. Released on every exit."""
        queue: asyncio.Queue[str] = asyncio.Queue()
        self._announced.add(queue)
        try:
            yield queue
        finally:
            self._announced.discard(queue)

    async def create(self, request_id: str, attempt_id: str) -> ForkView:
        """The workspace this request makes, or the one it already made. Everything readable is checked before any
        write, so a refusal leaves every file and ref as it was."""
        started = time.monotonic()
        fork_id = fork_id_for(request_id)
        logger.info("Fork started: fork %s", fork_id)
        try:
            await self._scan_once()
            async with self._lock:
                existing = await self._load(fork_id)
                if isinstance(existing, RecordDamaged):
                    raise _damaged(fork_id)
                if isinstance(existing, ForkRecord):
                    if existing.origin.attempt_id != attempt_id:
                        raise _failure(
                            ErrorKind.FORK_REQUEST_CONFLICT,
                            "That request already made a workspace from a different result. "
                            "Branch again to make a new workspace.",
                        )
                    view = await self._view(fork_id, existing)
                    created = False
                else:
                    view = await self._make(fork_id, request_id, attempt_id)
                    created = True
        except StudioError as error:
            elapsed = time.monotonic() - started
            logger.warning("Fork refused: fork %s, %s after %.3fs", fork_id, error.kind.value, elapsed)
            raise
        if created:
            for queue in self._announced:
                queue.put_nowait(fork_id)
        logger.info(
            "Fork completed: fork %s (%s) after %.3fs",
            fork_id,
            "created" if created else "found",
            time.monotonic() - started,
        )
        return view

    async def view(self, fork_id: str) -> ForkView:
        await self._scan_once()
        return await self._view(fork_id, await self._record(fork_id))

    async def exists(self, fork_id: str) -> bool:
        """Whether the fork has a record. A damaged record is refused in words and never reads as absent."""
        await self._scan_once()
        read = await self._load(fork_id)
        if isinstance(read, RecordDamaged):
            raise _damaged(fork_id)
        return not isinstance(read, RecordAbsent)

    async def listing(self) -> ForkList:
        """Every fork the records on disk name: ready ones oldest first, then damaged ones by identifier.

        Reads the records only, never the attempt store, and writes nothing."""
        ready, damaged = await self._ordered()
        entries: list[ReadyFork | DamagedFork] = [self._ready(name, record) for name, record in ready]
        entries.extend(DamagedFork(fork_id=name, words=_damaged(name).message) for name in damaged)
        return ForkList(forks=entries)

    async def fork_records(self) -> list[ReadyForkRecord | DamagedForkRecord]:
        """The same forks in the same order as the list, as the facts the Studio Agent may read of each."""
        ready, damaged = await self._ordered()
        records: list[ReadyForkRecord | DamagedForkRecord] = [
            ReadyForkRecord(name, record.origin.attempt_id, record.origin.run_config_version, record.created_at)
            for name, record in ready
        ]
        records.extend(DamagedForkRecord(name) for name in damaged)
        return records

    async def _ordered(self) -> tuple[list[tuple[str, ForkRecord]], list[str]]:
        """Ready forks oldest first and damaged fork identifiers sorted; each damaged fork is logged once."""
        await self._scan_once()
        found = await asyncio.to_thread(self._read_all)
        ready = sorted(
            ((name, item) for name, item in found if isinstance(item, ForkRecord)),
            key=lambda pair: (pair[1].created_at, pair[0]),
        )
        damaged = sorted(name for name, item in found if isinstance(item, RecordDamaged))
        for name in damaged:
            self._log_damaged(name)
        return ready, damaged

    async def rename(self, fork_id: str, title: str) -> ForkView:
        """Give the fork a new title. Only `title` in the record changes, so every address and the thread stay put."""
        started = time.monotonic()
        logger.info("Fork rename started: fork %s", fork_id)
        try:
            await self._scan_once()
            async with self._lock:
                record = await self._record(fork_id)
                trimmed = _valid_title(title)
                changed = trimmed != self._shown_title(record)
                if changed:
                    record = record.model_copy(update={"title": trimmed})
                    path = self._threads_directory / fork_id / _RECORD_FILE
                    try:
                        await asyncio.to_thread(write_json_atomically, path, record)
                    except OSError as error:
                        logger.error("Fork %s title could not be written: %s", fork_id, type(error).__name__)
                        raise _failure(
                            ErrorKind.FORK_WRITE_FAILED,
                            "The new title could not be saved, so the fork keeps its old one. Try again.",
                        ) from None
                    if fork_id in self._threads:
                        self._threads[fork_id].rename(trimmed)
                view = await self._view(fork_id, record)
        except StudioError as error:
            logger.warning(
                "Fork rename refused: fork %s, %s after %.3fs", fork_id, error.kind.value, time.monotonic() - started
            )
            raise
        if changed:
            for queue in self._announced:
                queue.put_nowait(fork_id)
        logger.info(
            "Fork rename completed: fork %s (%s) after %.3fs",
            fork_id,
            "changed" if changed else "unchanged",
            time.monotonic() - started,
        )
        return view

    async def conversation(self, fork_id: str) -> ForkThreadView:
        await self._scan_once()
        return await self._thread(fork_id, await self._record(fork_id)).fork_view()

    def _thread_changed(self, thread_id: str, revision: int) -> None:
        for queue in self._changes:
            queue.put_nowait((thread_id, revision))

    @contextmanager
    def thread_changes(self) -> Iterator[asyncio.Queue[tuple[str, int]]]:
        """Each fork thread change as (fork id, record count) while the caller holds this. Released on every exit."""
        queue: asyncio.Queue[tuple[str, int]] = asyncio.Queue()
        self._changes.add(queue)
        try:
            yield queue
        finally:
            self._changes.discard(queue)

    async def send(self, fork_id: str, text: str) -> MessageAccepted:
        """Send the operator's message to the fork's thread, which answers from its own rebuilt session."""
        await self._scan_once()
        return await self._thread(fork_id, await self._record(fork_id)).send(text)

    async def stop(self, fork_id: str, reply_id: str) -> StopAccepted:
        """Stop one reply of the fork's thread."""
        await self._scan_once()
        return await self._thread(fork_id, await self._record(fork_id)).stop(reply_id)

    async def proposal_line(self, fork_id: str) -> ProposalStore:
        """The fork's own proposal line, which is the only line its versions are read from."""
        await self._scan_once()
        await self._record(fork_id)
        return self._line(fork_id)

    async def close(self) -> None:
        threads = list(self._threads.values())
        self._threads.clear()
        await asyncio.gather(*(thread.close() for thread in threads), return_exceptions=True)

    def _line(self, fork_id: str) -> ProposalStore:
        if fork_id not in self._lines:
            self._lines[fork_id] = ProposalStore(
                self._project, self._references, self._node_types, FORK_REF_PREFIX + fork_id
            )
        return self._lines[fork_id]

    def _thread(self, fork_id: str, record: ForkRecord) -> Thread:
        if fork_id not in self._threads:
            directory = self._threads_directory / fork_id
            title = self._shown_title(record)
            line = self._line(fork_id)
            self._threads[fork_id] = Thread(
                directory,
                directory / "agent",
                self._agent,
                lambda drafts: StudioOperations(
                    self._references, line, drafts, self._trusted, self._evidence, self._resources
                ),
                thread_id=fork_id,
                title=title,
                rebuilds_session=True,
                on_change=self._thread_changed,
                trusted=self._trusted,
            )
        return self._threads[fork_id]

    async def _load(self, fork_id: str) -> RecordRead:
        """The record's outcome. A damaged one is logged once per run by identifier, without its text."""
        read = await asyncio.to_thread(self._read_record, fork_id)
        if isinstance(read, RecordDamaged):
            self._log_damaged(fork_id)
        return read

    def _log_damaged(self, fork_id: str) -> None:
        if fork_id not in self._damaged_logged:
            self._damaged_logged.add(fork_id)
            logger.warning("Fork %s has a damaged record and is not usable until it is restored.", fork_id)

    async def _record(self, fork_id: str) -> ForkRecord:
        read = await self._load(fork_id)
        match read:
            case ForkRecord():
                return read
            case RecordAbsent():
                raise _not_found()
            case RecordDamaged():
                raise _damaged(fork_id)

    def _read_record(self, fork_id: str) -> RecordRead:
        if not _FORK_ID.fullmatch(fork_id):
            return RecordAbsent()
        try:
            content = (self._threads_directory / fork_id / _RECORD_FILE).read_bytes()
        except (FileNotFoundError, NotADirectoryError):
            return RecordAbsent()
        except OSError:
            return RecordDamaged()
        try:
            record = ForkRecord.model_validate_json(content)
        except ValidationError:
            return RecordDamaged()
        return record if fork_id_for(record.request_id) == fork_id else RecordDamaged()

    def _read_all(self) -> list[tuple[str, RecordRead]]:
        try:
            names = sorted(entry.name for entry in self._threads_directory.iterdir() if entry.is_dir())
        except OSError:
            return []
        return [(name, self._read_record(name)) for name in names if name != THREAD_ID]

    def _shown_title(self, record: ForkRecord) -> str:
        return record.title or _default_title(record.origin.attempt_id)

    def _ready(self, fork_id: str, record: ForkRecord) -> ReadyFork:
        return ReadyFork(
            fork_id=fork_id,
            title=self._shown_title(record),
            link=f"/forks/{fork_id}",
            status_words=status_words("idle"),
            origin=ForkOrigin(attempt_id=record.origin.attempt_id, link=f"/results/{record.origin.attempt_id}"),
        )

    async def _scan_once(self) -> None:
        """Log once, by name, each thread directory that is neither Integration's nor holds a fork record."""
        async with self._scan_lock:
            if self._scanned:
                return
            self._scanned = True
            for name in await asyncio.to_thread(self._unrecorded):
                logger.warning("Ignoring thread directory %s: it has no fork record.", name)

    def _unrecorded(self) -> list[str]:
        try:
            entries = sorted(self._threads_directory.iterdir())
        except OSError:
            return []
        return [
            entry.name
            for entry in entries
            if entry.name != THREAD_ID and entry.is_dir() and not (entry / _RECORD_FILE).exists()
        ]

    async def _source(self, attempt_id: str) -> Attempt:
        """The recorded attempt that holds a retained result. Reads the attempt store only."""
        try:
            attempt = await asyncio.to_thread(self._attempts.read, attempt_id)
        except AttemptRecordInvalid:
            attempt = None
        if attempt is None:
            raise _no_attempt()
        if attempt.state is AttemptState.RUNNING:
            raise _failure(
                ErrorKind.FORK_SOURCE_RUNNING,
                "That run has not finished, so it has no result to branch from yet. Branch from it once it ends.",
            )
        if attempt.result is None:
            raise _no_attempt()
        return attempt

    async def _run_config(self, fork_id: str, version: str) -> RunConfig:
        try:
            return await self._line(fork_id).run_config(version)
        except StudioError:
            raise _failure(
                ErrorKind.FORK_RUN_CONFIG_UNREADABLE,
                "The workflow and evaluation this result ran can no longer be read, so it cannot be branched. "
                "Nothing was created.",
            ) from None

    def _prefix(self, position: ConversationPosition) -> tuple[ForkPrefix, list[bytes]]:
        """What the fork does with the recorded position, and the source's first records it copies."""
        match position:
            case UnknownPosition():
                return ForkPrefixUnknownPosition(), []
            case EmptyPosition():
                return ForkPrefixEmpty(), []
            case RevisionPosition(revision=revision) if revision <= 0:
                return ForkPrefixEmpty(), []
            case RevisionPosition(revision=revision):
                try:
                    found = read_prefix(self._threads_directory / THREAD_ID, revision)
                except PrefixUnreadable:
                    raise _failure(
                        ErrorKind.FORK_SOURCE_LOG_UNREADABLE,
                        "The conversation up to where this result was approved cannot be read, so it cannot be "
                        "branched. Nothing was created. Restore the conversation's files and try again.",
                    ) from None
                if isinstance(found, PrefixShort):
                    return ForkPrefixBeyondLog(recorded=revision, held=found.held), []
                return ForkPrefixCopied(records=revision), found.lines

    async def _make(self, fork_id: str, request_id: str, attempt_id: str) -> ForkView:
        attempt = await self._source(attempt_id)
        await self._run_config(fork_id, attempt.run_config_version)
        prefix, lines = await asyncio.to_thread(self._prefix, attempt.conversation_position)
        position = attempt.conversation_position
        divider = ForkDivider(origin_attempt_id=attempt.attempt_id, position=position, prefix=prefix)
        record = ForkRecord(
            format=1,
            request_id=request_id,
            origin=ForkOriginRecord(
                attempt_id=attempt.attempt_id,
                run_config_version=attempt.run_config_version,
                position=attempt.conversation_position,
                prefix=prefix,
            ),
            created_at=datetime.now(UTC),
        )
        directory = self._threads_directory / fork_id
        try:
            await asyncio.to_thread(directory.mkdir, parents=True, exist_ok=True)
            await self._line(fork_id).create_line_at(attempt.run_config_version)
            log = b"".join(lines) + divider.model_dump_json().encode() + b"\n"
            await asyncio.to_thread(write_bytes_atomically, directory / _LOG_FILE, log)
            await asyncio.to_thread(write_json_atomically, directory / _RECORD_FILE, record)
        except CommitUnusable:
            raise _failure(
                ErrorKind.FORK_RUN_CONFIG_UNREADABLE,
                "The workflow and evaluation this result ran can no longer be read, so it cannot be branched. "
                "Nothing was created.",
            ) from None
        except (OSError, StudioError) as error:
            logger.error("Fork %s could not be written: %s", fork_id, type(error).__name__)
            raise _failure(
                ErrorKind.FORK_WRITE_FAILED,
                "The new workspace could not be saved, so it was not created. Try the same request again.",
            ) from None
        return await self._view(fork_id, record)

    async def _view(self, fork_id: str, record: ForkRecord) -> ForkView:
        """The workspace as the attempt record and the reference store say it is now."""
        origin = record.origin
        try:
            attempt = await asyncio.to_thread(self._attempts.read, origin.attempt_id)
        except AttemptRecordInvalid:
            attempt = None
        if attempt is None:
            raise _no_attempt()
        config = await self._run_config(fork_id, origin.run_config_version)
        outputs = [] if attempt.result is None else await asyncio.to_thread(self._outputs, attempt)
        references = [
            ForkReference(
                reference_id=binding.reference_id,
                slot=binding.slot,
                purpose=binding.purpose,
                state="available" if await asyncio.to_thread(self._has_media, binding.reference_id) else "unavailable",
            )
            for binding in config.bindings
        ]
        return ForkView(
            fork_id=fork_id,
            title=self._shown_title(record),
            link=f"/forks/{fork_id}",
            status_words=status_words("idle"),
            origin=ForkOrigin(attempt_id=origin.attempt_id, link=f"/results/{origin.attempt_id}"),
            proposal_version=origin.run_config_version,
            outputs=outputs,
            references=references,
            prefix=prefix_view(origin.prefix),
        )

    def _has_media(self, reference_id: str) -> bool:
        try:
            return self._references.media_file(reference_id).is_file()
        except StudioError:
            return False

    def _outputs(self, attempt: Attempt) -> list[AvailableOutput | UnavailableOutput | MissingOutput]:
        if attempt.result is None:
            return []
        return [self._output(attempt.attempt_id, output) for output in attempt.result.outputs]

    def _output(self, attempt_id: str, output: RetainedOutput) -> AvailableOutput | UnavailableOutput | MissingOutput:
        slot_id, index = output.slot_id, output.index
        if output.status not in (SlotStatus.SCORED, SlotStatus.EVALUATION_FAILED_WITH_IMAGE):
            return MissingOutput(attempt_id=attempt_id, slot_id=slot_id, index=index, status=output.status)
        if self._attempts.read_image(attempt_id, slot_id) is None:
            return UnavailableOutput(attempt_id=attempt_id, slot_id=slot_id, index=index)
        return AvailableOutput(
            attempt_id=attempt_id,
            slot_id=slot_id,
            index=index,
            image_url=f"/api/project/attempts/{attempt_id}/outputs/{slot_id}/image",
        )
