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
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ValidationError

from trellis_studio.agent.evidence import EvidenceReader, ForkRecordSummary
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
from trellis_studio.completeness import NodeTypeSource
from trellis_studio.conversation_position import ConversationPosition, EmptyPosition, RevisionPosition
from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.project_store import state_directory
from trellis_studio.proposal import CommitUnusable, ProposalStore
from trellis_studio.references import ReferenceStore
from trellis_studio.run_config import RunConfig
from trellis_studio.thread import (
    THREAD_ID,
    ForkDivider,
    ForkOrigin,
    ForkPrefix,
    ForkPrefixCopied,
    ForkPrefixEmpty,
    ForkPrefixView,
    ForkThreadView,
    MessageAccepted,
    PrefixUnreadable,
    StopAccepted,
    Thread,
    prefix_view,
    read_prefix,
)

logger = logging.getLogger("trellis_studio")

REQUEST_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
"""A request identifier is chosen by the client and names paths, so it is bounded and path-safe."""
_FORK_ID = re.compile(r"f[0-9a-f]{24}")
_RECORD_FILE = "fork.json"
_LOG_FILE = "turns.jsonl"
FORK_REF_PREFIX = "refs/trellis/proposal/"
TITLE_LIMIT = 80
"""The longest fork title, in characters, after trimming."""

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
    origin: ForkOriginRecord
    title: str | None = None
    created_at: AwareDatetime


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
    origin: ForkOrigin
    proposal_version: str
    outputs: list[AvailableOutput | UnavailableOutput | MissingOutput]
    references: list[ForkReference]
    prefix: ForkPrefixView


class ReadyFork(BaseModel):
    fork_id: str
    title: str
    link: str
    origin: ForkOrigin


class ForkList(BaseModel):
    forks: list[ReadyFork]


def _failure(kind: ErrorKind, message: str) -> StudioError:
    return StudioError(kind, message)


def _not_found() -> StudioError:
    return _failure(ErrorKind.FORK_NOT_FOUND, "There is no fork workspace with that identity in this project.")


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
    return trimmed


class ForkService:
    """The forks of one open project."""

    def __init__(
        self,
        project: Path,
        attempts: AttemptStore,
        references: ReferenceStore,
        node_types: NodeTypeSource,
        evidence: EvidenceReader,
        resources: ResourceSource,
        agent: AgentRuntime | None = None,
    ) -> None:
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
        self._lines: dict[str, ProposalStore] = {}
        self._threads: dict[str, Thread] = {}
        self._announced: set[asyncio.Queue[str]] = set()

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
            async with self._lock:
                existing = await asyncio.to_thread(self._read_record, fork_id)
                if existing is None:
                    view = await self._make(fork_id, attempt_id)
                    created = True
                else:
                    view = await self._view(fork_id, existing)
                    created = False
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
        return await self._view(fork_id, await self._record(fork_id))

    async def listing(self) -> ForkList:
        """Every fork the records on disk name, oldest first. Reads the records only and writes nothing."""
        return ForkList(forks=[self._ready(name, record) for name, record in await self._ordered()])

    async def fork_records(self) -> list[ForkRecordSummary]:
        """The same forks in the same order as the list, as the facts the Studio Agent reads of each, with the title the
        operator sees."""
        return [
            ForkRecordSummary(
                name,
                record.origin.attempt_id,
                record.origin.run_config_version,
                record.created_at,
                self._shown_title(record),
            )
            for name, record in await self._ordered()
        ]

    async def _ordered(self) -> list[tuple[str, ForkRecord]]:
        found = await asyncio.to_thread(self._read_all)
        return sorted(found, key=lambda pair: (pair[1].created_at, pair[0]))

    async def rename(self, fork_id: str, title: str) -> ForkView:
        """Give the fork a new title. Only `title` in the record changes, so every address and the thread stay put."""
        started = time.monotonic()
        logger.info("Fork rename started: fork %s", fork_id)
        try:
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
        return await self._thread(fork_id, await self._record(fork_id)).send(text)

    async def stop(self, fork_id: str, reply_id: str) -> StopAccepted:
        """Stop one reply of the fork's thread."""
        return await self._thread(fork_id, await self._record(fork_id)).stop(reply_id)

    async def proposal_line(self, fork_id: str) -> ProposalStore:
        """The fork's own proposal line, which is the only line its versions are read from."""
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
                lambda drafts: StudioOperations(self._references, line, drafts, self._evidence, self._resources),
                thread_id=fork_id,
                title=title,
                on_change=self._thread_changed,
            )
        return self._threads[fork_id]

    async def _record(self, fork_id: str) -> ForkRecord:
        record = await asyncio.to_thread(self._read_record, fork_id)
        if record is None:
            raise _not_found()
        return record

    def _read_record(self, fork_id: str) -> ForkRecord | None:
        """The fork's record, or None when the identity names no fork or its record cannot be used."""
        if not _FORK_ID.fullmatch(fork_id):
            return None
        try:
            return ForkRecord.model_validate_json((self._threads_directory / fork_id / _RECORD_FILE).read_bytes())
        except FileNotFoundError:
            return None
        except (OSError, ValidationError):
            logger.warning("Fork %s has an unusable record and is not listed.", fork_id)
            return None

    def _read_all(self) -> list[tuple[str, ForkRecord]]:
        try:
            names = sorted(entry.name for entry in self._threads_directory.iterdir() if entry.is_dir())
        except OSError:
            return []
        records = ((name, self._read_record(name)) for name in names if name != THREAD_ID)
        return [(name, record) for name, record in records if record is not None]

    def _shown_title(self, record: ForkRecord) -> str:
        return record.title or _default_title(record.origin.attempt_id)

    def _ready(self, fork_id: str, record: ForkRecord) -> ReadyFork:
        return ReadyFork(
            fork_id=fork_id,
            title=self._shown_title(record),
            link=f"/forks/{fork_id}",
            origin=ForkOrigin(attempt_id=record.origin.attempt_id, link=f"/results/{record.origin.attempt_id}"),
        )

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
                return ForkPrefixCopied(records=revision), found.lines

    async def _make(self, fork_id: str, attempt_id: str) -> ForkView:
        attempt = await self._source(attempt_id)
        await self._run_config(fork_id, attempt.run_config_version)
        prefix, lines = await asyncio.to_thread(self._prefix, attempt.conversation_position)
        position = attempt.conversation_position
        divider = ForkDivider(origin_attempt_id=attempt.attempt_id, position=position, prefix=prefix)
        record = ForkRecord(
            format=1,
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
