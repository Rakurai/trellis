"""The Integration thread: its stored record, its append-only turn log, its replies and its change notification."""

import asyncio
import logging
import os
import time
import uuid
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated, BinaryIO, Literal

from pydantic import AwareDatetime, BaseModel, Field, TypeAdapter, ValidationError

from trellis_studio.agent.runtime import (
    AgentReply,
    AgentRuntime,
    Completed,
    Failed,
    FailureKind,
    Interrupted,
    ReplyRequest,
    SessionStarted,
    TextDelta,
)
from trellis_studio.agent.studio_operations import (
    DraftOutcome,
    DraftRecorder,
    DraftSavedOutcome,
    NoOperations,
    ReplyOperations,
)
from trellis_studio.atomic_file import write_json_atomically
from trellis_studio.errors import ErrorKind, StudioError

logger = logging.getLogger("trellis_studio")

THREAD_ID: Literal["integration"] = "integration"
_THREAD_FILE = "thread.json"
_LOG_FILE = "turns.jsonl"

_FAILURE_TEXT = {
    FailureKind.RUNTIME_UNAVAILABLE: (
        "The Studio Agent is not available, so this message was not answered.",
        "Your conversation and references are kept, and you can keep working in the project. "
        "Send the message again when the Studio Agent is available.",
    ),
    FailureKind.REPLY_FAILED: (
        "The Studio Agent stopped before it finished this reply.",
        "Whatever it wrote before stopping is kept, with your conversation and references. "
        "You can send another message.",
    ),
}


class ReplyState(StrEnum):
    STREAMING = "streaming"
    STOPPING = "stopping"
    COMPLETED = "completed"
    STOPPED = "stopped"
    PARTIAL = "partial"
    FAILED = "failed"


class Failure(BaseModel):
    kind: FailureKind
    what_failed: str
    what_still_works: str


class IntegrationSubject(BaseModel):
    kind: Literal["integration"] = "integration"


class OperatorEntry(BaseModel):
    kind: Literal["operator"] = "operator"
    id: str
    text: str
    subject: IntegrationSubject
    sent_at: AwareDatetime


class DraftSavedNote(BaseModel):
    """Trellis's own report of a draft the agent saved. `created` is false when the draft changed nothing."""

    kind: Literal["draft_saved"] = "draft_saved"
    version_id: str
    created: bool


class DraftRefusedNote(BaseModel):
    """Trellis's own report, in words, of a draft that made no version."""

    kind: Literal["draft_refused"] = "draft_refused"
    message: str


Note = Annotated[DraftSavedNote | DraftRefusedNote, Field(discriminator="kind")]


class AgentEntry(BaseModel):
    kind: Literal["agent"] = "agent"
    id: str
    message_id: str
    text: str
    state: ReplyState
    failure: Failure | None
    notes: list[Note]


Entry = Annotated[OperatorEntry | AgentEntry, Field(discriminator="kind")]


class ThreadView(BaseModel):
    id: str
    title: str
    revision: int
    entries: list[Entry]


class MessageAccepted(BaseModel):
    message_id: str
    reply_id: str


class StopAccepted(BaseModel):
    reply_id: str
    state: Literal["stopping"] = "stopping"


class ThreadRecord(BaseModel):
    """The stored identity of the thread's agent session."""

    format: Literal[1]
    thread_id: Literal["integration"]
    session_id: str
    session_established: bool


class OperatorMessage(BaseModel):
    kind: Literal["operator_message"] = "operator_message"
    id: str
    text: str
    sent_at: AwareDatetime


class ReplyStarted(BaseModel):
    kind: Literal["reply_started"] = "reply_started"
    reply_id: str
    message_id: str
    started_at: AwareDatetime


class TextRecorded(BaseModel):
    kind: Literal["text_delta"] = "text_delta"
    reply_id: str
    text: str


class StopRequested(BaseModel):
    kind: Literal["stop_requested"] = "stop_requested"
    reply_id: str


class ReplyCompleted(BaseModel):
    kind: Literal["reply_completed"] = "reply_completed"
    reply_id: str


class ReplyInterrupted(BaseModel):
    kind: Literal["reply_interrupted"] = "reply_interrupted"
    reply_id: str


class ReplyFailed(BaseModel):
    kind: Literal["reply_failed"] = "reply_failed"
    reply_id: str
    failure: FailureKind


class DraftSavedRecorded(DraftSavedNote):
    reply_id: str


class DraftRefusedRecorded(DraftRefusedNote):
    reply_id: str


ReplyEnd = ReplyCompleted | ReplyInterrupted | ReplyFailed
Record = Annotated[
    OperatorMessage
    | ReplyStarted
    | TextRecorded
    | StopRequested
    | DraftSavedRecorded
    | DraftRefusedRecorded
    | ReplyCompleted
    | ReplyInterrupted
    | ReplyFailed,
    Field(discriminator="kind"),
]
_RECORD: TypeAdapter[Record] = TypeAdapter(Record)


@dataclass
class _LiveReply:
    """A reply this process is running. `reply` is None until the runtime has started it."""

    operations: ReplyOperations
    task: asyncio.Task[None] | None = None
    reply: AgentReply | None = None
    stop_requested: bool = False


@dataclass
class _ReplyBuilder:
    message_id: str
    text: list[str] = field(default_factory=list)
    notes: list[DraftSavedNote | DraftRefusedNote] = field(default_factory=list)
    stop_requested: bool = False
    end: ReplyEnd | None = None


def _unreadable(what: str) -> StudioError:
    return StudioError(
        ErrorKind.THREAD_UNREADABLE,
        f"The Integration conversation cannot be read because {what}. Its files in the project's "
        ".git/trellis-studio/threads/integration directory need to be restored or removed.",
    )


def _entries(records: list[Record], live: set[str]) -> list[Entry]:
    """Fold the turn log into entries; a record that fits no reply is a malformed log."""
    order: list[OperatorMessage | str] = []
    replies: dict[str, _ReplyBuilder] = {}
    for record in records:
        if isinstance(record, OperatorMessage):
            order.append(record)
        elif isinstance(record, ReplyStarted):
            replies[record.reply_id] = _ReplyBuilder(record.message_id)
            order.append(record.reply_id)
        else:
            reply = replies.get(record.reply_id)
            if reply is None or reply.end is not None:
                raise _unreadable("a record does not belong to a reply in progress")
            if isinstance(record, TextRecorded):
                reply.text.append(record.text)
            elif isinstance(record, DraftSavedRecorded):
                reply.notes.append(DraftSavedNote(version_id=record.version_id, created=record.created))
            elif isinstance(record, DraftRefusedRecorded):
                reply.notes.append(DraftRefusedNote(message=record.message))
            elif isinstance(record, StopRequested):
                reply.stop_requested = True
            else:
                reply.end = record
    entries: list[Entry] = []
    for item in order:
        if isinstance(item, OperatorMessage):
            entries.append(
                OperatorEntry(id=item.id, text=item.text, subject=IntegrationSubject(), sent_at=item.sent_at)
            )
        else:
            reply = replies[item]
            state, failure = _state(item, reply, live)
            entries.append(
                AgentEntry(
                    id=item,
                    message_id=reply.message_id,
                    text="".join(reply.text),
                    state=state,
                    failure=failure,
                    notes=reply.notes,
                )
            )
    return entries


def _state(reply_id: str, reply: _ReplyBuilder, live: set[str]) -> tuple[ReplyState, Failure | None]:
    match reply.end:
        case ReplyCompleted():
            return ReplyState.COMPLETED, None
        case ReplyInterrupted():
            return ReplyState.STOPPED, None
        case ReplyFailed(failure=kind):
            what_failed, what_still_works = _FAILURE_TEXT[kind]
            return ReplyState.FAILED, Failure(kind=kind, what_failed=what_failed, what_still_works=what_still_works)
    if reply_id not in live:
        return ReplyState.PARTIAL, None
    return (ReplyState.STOPPING if reply.stop_requested else ReplyState.STREAMING), None


class IntegrationThread:
    """The Integration thread of one open project.

    The turn log is the authority and this object holds its records in step: every record is on disk before it
    is visible here. Replies are tasks of this object, cancelled by `close` without an end record, so a reply
    with no end and no live task is partial after either a shutdown or a crash.
    """

    def __init__(
        self,
        directory: Path,
        agent_directory: Path,
        agent: AgentRuntime | None,
        operations: Callable[[DraftRecorder], ReplyOperations] | None = None,
    ) -> None:
        self._directory = directory
        self._agent_directory = agent_directory
        self._agent = agent
        self._operations = operations
        self._lock = asyncio.Lock()
        self._records: list[Record] | None = None
        self._thread_record: ThreadRecord | None = None
        self._log: BinaryIO | None = None
        self._live: dict[str, _LiveReply] = {}
        self._subscribers: set[asyncio.Event] = set()

    @property
    def subscribers(self) -> int:
        """How many event streams are open on this thread."""
        return len(self._subscribers)

    async def view(self) -> ThreadView:
        records = await self._loaded()
        return ThreadView(
            id=THREAD_ID,
            title="Integration",
            revision=len(records),
            entries=_entries(records, set(self._live)),
        )

    async def record_count(self) -> int:
        """How many turn log records the thread holds, counted under its lock so a send's message and its reply's
        start are never split. Builds no entries."""
        await self._loaded()
        async with self._lock:
            if self._records is None:
                raise AssertionError("A loaded thread has its records.")
            return len(self._records)

    async def send(self, text: str) -> MessageAccepted:
        """Record the message and the start of its reply, then run the reply. Refused while a reply is running."""
        await self._loaded()
        async with self._lock:
            if self._live:
                raise StudioError(
                    ErrorKind.REPLY_IN_PROGRESS, "The Studio Agent is still replying. Wait for it or stop the reply."
                )
            session = await self._session()
            message_id, reply_id = uuid.uuid4().hex, uuid.uuid4().hex
            now = datetime.now(UTC)
            await self._write(OperatorMessage(id=message_id, text=text, sent_at=now), durable=True)
            await self._write(ReplyStarted(reply_id=reply_id, message_id=message_id, started_at=now), durable=True)
            operations = self._operations(self._drafts_of(reply_id)) if self._operations else NoOperations()
            request = ReplyRequest(
                text=text,
                session_id=session.session_id,
                resume=session.session_established,
                state_dir=self._agent_directory,
                operations=operations,
            )
            live = _LiveReply(operations)
            live.task = asyncio.create_task(self._run(reply_id, request, live))
            live.task.add_done_callback(lambda task: self._released(reply_id, task))
            self._live[reply_id] = live
        self._changed()
        logger.info("Message accepted: thread %s, message %s, reply %s", THREAD_ID, message_id, reply_id)
        return MessageAccepted(message_id=message_id, reply_id=reply_id)

    async def stop(self, reply_id: str) -> StopAccepted:
        """Ask the running reply to stop. It stays stopping until the runtime reports how it ended."""
        records = await self._loaded()
        async with self._lock:
            live = self._live.get(reply_id)
            if live is None:
                if any(isinstance(r, ReplyStarted) and r.reply_id == reply_id for r in records):
                    raise StudioError(ErrorKind.REPLY_NOT_ACTIVE, "That reply is not running, so it cannot be stopped.")
                raise StudioError(ErrorKind.REPLY_NOT_FOUND, "There is no reply with that identity.")
            requested = live.stop_requested
            if not requested:
                await self._write(StopRequested(reply_id=reply_id))
                live.stop_requested = True
            reply = live.reply
        self._changed()
        if not requested:
            logger.info("Stop requested: reply %s", reply_id)
            if reply is not None:
                await self._interrupt(reply_id, reply)
        return StopAccepted(reply_id=reply_id)

    async def watch(self) -> AsyncGenerator[int]:
        """The thread's revision now, then its latest revision after each change. Always releases its subscription."""
        changed = asyncio.Event()
        self._subscribers.add(changed)
        try:
            sent = len(await self._loaded())
            yield sent
            while True:
                await changed.wait()
                changed.clear()
                current = len(await self._loaded())
                if current != sent:
                    sent = current
                    yield sent
        finally:
            self._subscribers.discard(changed)

    async def close(self) -> None:
        """Cancel every running reply without ending it, and close the log."""
        lives = list(self._live.values())
        tasks = [live.task for live in lives if live.task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.gather(*(live.operations.close() for live in lives), return_exceptions=True)
        if self._log is not None:
            await asyncio.to_thread(self._log.close)
            self._log = None

    def _changed(self) -> None:
        for subscriber in self._subscribers:
            subscriber.set()

    async def _loaded(self) -> list[Record]:
        if self._records is None:
            async with self._lock:
                if self._records is None:
                    self._thread_record, records = await asyncio.to_thread(self._read)
                    _entries(records, set())
                    self._records = records
        return self._records

    def _read(self) -> tuple[ThreadRecord | None, list[Record]]:
        try:
            thread_record = ThreadRecord.model_validate_json((self._directory / _THREAD_FILE).read_bytes())
        except FileNotFoundError:
            thread_record = None
        except (OSError, ValidationError) as error:
            raise _unreadable("its thread record is unusable") from error
        log = self._directory / _LOG_FILE
        try:
            data = log.read_bytes()
        except FileNotFoundError:
            return thread_record, []
        except OSError as error:
            raise _unreadable("its turn log cannot be read") from error
        if data and not data.endswith(b"\n"):
            kept = data[: data.rfind(b"\n") + 1]
            logger.warning("Ignoring a torn final record in %s (%d bytes)", log, len(data) - len(kept))
            with log.open("r+b") as stream:
                stream.truncate(len(kept))
            data = kept
        try:
            records = [_RECORD.validate_json(line) for line in data.split(b"\n")[:-1]]
        except ValidationError as error:
            raise _unreadable("a record in its turn log is malformed") from error
        return thread_record, records

    async def _session(self) -> ThreadRecord:
        """The thread record, created with a new session id the first time a message needs it. Hold the lock."""
        if self._thread_record is None:
            created = ThreadRecord(
                format=1, thread_id=THREAD_ID, session_id=str(uuid.uuid4()), session_established=False
            )
            await asyncio.to_thread(self._store_thread_record, created)
            self._thread_record = created
        return self._thread_record

    def _store_thread_record(self, record: ThreadRecord) -> None:
        self._agent_directory.mkdir(parents=True, exist_ok=True)
        write_json_atomically(self._directory / _THREAD_FILE, record)

    async def _write(self, record: Record, *, durable: bool = False) -> None:
        """Append to the log, then to the records. Hold the lock; the caller announces the change."""
        assert self._records is not None
        line = record.model_dump_json().encode() + b"\n"
        await asyncio.to_thread(self._append, line, durable)
        self._records.append(record)

    def _append(self, line: bytes, durable: bool) -> None:
        if self._log is None:
            self._directory.mkdir(parents=True, exist_ok=True)
            self._log = self._directory.joinpath(_LOG_FILE).open("ab")
        self._log.write(line)
        self._log.flush()
        if durable:
            os.fsync(self._log.fileno())

    async def _record(self, record: Record) -> None:
        async with self._lock:
            await self._write(record)
        self._changed()

    def _drafts_of(self, reply_id: str) -> DraftRecorder:
        async def record(outcome: DraftOutcome) -> None:
            if isinstance(outcome, DraftSavedOutcome):
                saved = DraftSavedRecorded(reply_id=reply_id, version_id=outcome.version_id, created=outcome.created)
                await self._record(saved)
            else:
                await self._record(DraftRefusedRecorded(reply_id=reply_id, message=outcome.message))

        return record

    async def _finish(self, end: ReplyEnd) -> None:
        """Write the reply's end and make the thread ready for the next message in the same step."""
        async with self._lock:
            await self._write(end, durable=True)
            self._live.pop(end.reply_id, None)
        self._changed()

    async def _run(self, reply_id: str, request: ReplyRequest, live: _LiveReply) -> None:
        started = time.monotonic()
        logger.info("Reply started: thread %s, reply %s", THREAD_ID, reply_id)
        try:
            end = await self._stream(reply_id, request, live)
        except asyncio.CancelledError:
            await live.operations.close()
            raise
        await live.operations.close()
        await self._finish(end)
        logger.info("Reply ended: reply %s, %s, after %.3fs", reply_id, end.kind, time.monotonic() - started)

    async def _stream(self, reply_id: str, request: ReplyRequest, live: _LiveReply) -> ReplyEnd:
        if self._agent is None:
            return ReplyFailed(reply_id=reply_id, failure=FailureKind.RUNTIME_UNAVAILABLE)
        try:
            live.reply = await self._agent.start_reply(request)
        except Exception as error:
            return self._runtime_failed(reply_id, error)
        if live.stop_requested:
            await self._interrupt(reply_id, live.reply)
        events = aiter(live.reply.events())
        while True:
            try:
                event = await anext(events)
            except StopAsyncIteration:
                logger.warning("Reply %s: the runtime ended it without a final event", reply_id)
                return ReplyFailed(reply_id=reply_id, failure=FailureKind.REPLY_FAILED)
            except Exception as error:
                return self._runtime_failed(reply_id, error)
            match event:
                case SessionStarted():
                    await self._establish_session()
                case TextDelta(text=text):
                    await self._record(TextRecorded(reply_id=reply_id, text=text))
                case Completed():
                    return ReplyCompleted(reply_id=reply_id)
                case Interrupted():
                    return ReplyInterrupted(reply_id=reply_id)
                case Failed(kind=kind):
                    return ReplyFailed(reply_id=reply_id, failure=kind)

    async def _interrupt(self, reply_id: str, reply: AgentReply) -> None:
        """The outcome arrives as the runtime's own event, so a failure to ask only leaves the reply running."""
        try:
            await reply.interrupt()
        except Exception as error:
            logger.warning("Reply %s could not be interrupted: %s", reply_id, type(error).__name__)

    def _runtime_failed(self, reply_id: str, error: Exception) -> ReplyFailed:
        """Only the class of a runtime error is kept: its text can echo content."""
        logger.warning("Reply %s failed in the runtime: %s", reply_id, type(error).__name__)
        return ReplyFailed(reply_id=reply_id, failure=FailureKind.REPLY_FAILED)

    async def _establish_session(self) -> None:
        async with self._lock:
            current = self._thread_record
            assert current is not None
            if not current.session_established:
                established = current.model_copy(update={"session_established": True})
                await asyncio.to_thread(self._store_thread_record, established)
                self._thread_record = established

    def _released(self, reply_id: str, task: asyncio.Task[None]) -> None:
        """Observe how a reply task ended. Only a failure to record can fail it, and the reply is then partial."""
        self._live.pop(reply_id, None)
        if task.cancelled():
            logger.info("Reply %s was cancelled without an end record", reply_id)
        elif (error := task.exception()) is not None:
            logger.error("Reply %s could not be recorded: %s", reply_id, type(error).__name__, exc_info=error)
        self._changed()
