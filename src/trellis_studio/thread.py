"""A conversation thread: its stored record, its append-only turn log, its replies and its change notification.

The Integration thread and each fork's thread are the same object over their own directory. This module also owns the
write-free read of the first records of a thread's log, which is how a fork copies its source."""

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
    PriorAgentReply,
    PriorOperatorMessage,
    PriorTurn,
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
from trellis_studio.conversation_position import ConversationPosition
from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.trusted import TrustedStore

logger = logging.getLogger("trellis_studio")

THREAD_ID = "integration"
INTEGRATION_TITLE = "Integration"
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


class ForkPrefixCopied(BaseModel):
    kind: Literal["copied"] = "copied"
    records: int


class ForkPrefixEmpty(BaseModel):
    kind: Literal["empty"] = "empty"


class ForkPrefixUnknownPosition(BaseModel):
    kind: Literal["unknown_position"] = "unknown_position"


class ForkPrefixBeyondLog(BaseModel):
    """The recorded position is larger than the source log holds, so records were lost."""

    kind: Literal["beyond_log"] = "beyond_log"
    recorded: int
    held: int


ForkPrefix = Annotated[
    ForkPrefixCopied | ForkPrefixEmpty | ForkPrefixUnknownPosition | ForkPrefixBeyondLog, Field(discriminator="kind")
]
"""What a fork did with its source's recorded position. The stored shape: the sentence is derived, never stored."""


class ForkPrefixCopiedView(ForkPrefixCopied):
    words: str


class ForkPrefixEmptyView(ForkPrefixEmpty):
    words: str


class ForkPrefixUnknownPositionView(ForkPrefixUnknownPosition):
    words: str


class ForkPrefixBeyondLogView(ForkPrefixBeyondLog):
    words: str


ForkPrefixView = Annotated[
    ForkPrefixCopiedView | ForkPrefixEmptyView | ForkPrefixUnknownPositionView | ForkPrefixBeyondLogView,
    Field(discriminator="kind"),
]


def prefix_view(prefix: ForkPrefix) -> ForkPrefixView:
    """The prefix decision with the sentence the operator reads."""
    match prefix:
        case ForkPrefixCopied(records=records):
            noun = "record" if records == 1 else "records"
            words = f"This workspace starts with the first {records} {noun} of the conversation as it stood then."
            return ForkPrefixCopiedView(records=records, words=words)
        case ForkPrefixEmpty():
            words = "The conversation was empty when the result was approved, so this workspace starts afresh."
            return ForkPrefixEmptyView(words=words)
        case ForkPrefixUnknownPosition():
            words = (
                "Where the conversation stood when the result was approved is unknown, "
                "so this workspace starts afresh."
            )
            return ForkPrefixUnknownPositionView(words=words)
        case ForkPrefixBeyondLog(recorded=recorded, held=held):
            words = (
                f"The result was approved at record {recorded} of the conversation, but the conversation now holds "
                f"only {held}, so this workspace starts afresh."
            )
            return ForkPrefixBeyondLogView(recorded=recorded, held=held, words=words)


class ForkOrigin(BaseModel):
    attempt_id: str
    link: str


class ForkDividerEntry(BaseModel):
    """Where a fork's own conversation begins, and the result and position it came from."""

    kind: Literal["fork_divider"] = "fork_divider"
    origin: ForkOrigin
    position: ConversationPosition
    prefix: ForkPrefixView


Entry = Annotated[OperatorEntry | AgentEntry, Field(discriminator="kind")]
ForkEntry = Annotated[OperatorEntry | AgentEntry | ForkDividerEntry, Field(discriminator="kind")]


class ThreadView(BaseModel):
    id: str
    title: str
    revision: int
    entries: list[Entry]


class ForkThreadView(BaseModel):
    """A fork's thread: the copied entries, then the divider where its own conversation begins."""

    id: str
    title: str
    revision: int
    entries: list[ForkEntry]


class MessageAccepted(BaseModel):
    message_id: str
    reply_id: str


class StopAccepted(BaseModel):
    reply_id: str
    state: Literal["stopping"] = "stopping"


class ThreadRecord(BaseModel):
    """The stored identity of the thread's agent session."""

    format: Literal[1]
    thread_id: str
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


class ForkDivider(BaseModel):
    """Stored at the start of a fork's own records. It belongs to no reply."""

    kind: Literal["fork_divider"] = "fork_divider"
    origin_attempt_id: str
    position: ConversationPosition
    prefix: ForkPrefix


ReplyEnd = ReplyCompleted | ReplyInterrupted | ReplyFailed
Record = Annotated[
    ForkDivider
    | OperatorMessage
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


class _LogMalformed(Exception):
    """The records do not fold as a log. The reason is a fixed phrase of ours, never a parser's text."""


def _unreadable(title: str, thread_id: str, what: str) -> StudioError:
    return StudioError(
        ErrorKind.THREAD_UNREADABLE,
        f"The {title} conversation cannot be read because {what}. Its files in the project's "
        f".git/trellis-studio/threads/{thread_id} directory need to be restored or removed.",
    )


def _entries(records: list[Record], live: set[str]) -> list[Entry | ForkDividerEntry]:
    """Fold the turn log into entries; a record that fits no reply is a malformed log."""
    order: list[OperatorMessage | ForkDivider | str] = []
    replies: dict[str, _ReplyBuilder] = {}
    for record in records:
        if isinstance(record, OperatorMessage | ForkDivider):
            order.append(record)
        elif isinstance(record, ReplyStarted):
            replies[record.reply_id] = _ReplyBuilder(record.message_id)
            order.append(record.reply_id)
        else:
            reply = replies.get(record.reply_id)
            if reply is None or reply.end is not None:
                raise _LogMalformed("a record does not belong to a reply in progress")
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
    entries: list[Entry | ForkDividerEntry] = []
    for item in order:
        if isinstance(item, ForkDivider):
            entries.append(
                ForkDividerEntry(
                    origin=ForkOrigin(attempt_id=item.origin_attempt_id, link=f"/results/{item.origin_attempt_id}"),
                    position=item.position,
                    prefix=prefix_view(item.prefix),
                )
            )
        elif isinstance(item, OperatorMessage):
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


@dataclass(frozen=True)
class PrefixHeld:
    """The first records of a log: each complete line verbatim, and the same lines parsed."""

    lines: list[bytes]
    records: list[Record]


@dataclass(frozen=True)
class PrefixShort:
    """The log holds fewer complete records than were asked for."""

    held: int


class PrefixUnreadable(Exception):
    """A record inside the prefix is malformed, the prefix does not fold as a log, or the log cannot be read.

    Carries no text of the cause: a parser's or the filesystem's own words are never shown or logged."""


def read_prefix(directory: Path, count: int) -> PrefixHeld | PrefixShort:
    """The first `count` complete records of the turn log in `directory`, without writing anything.

    The file is opened read-only and at most `count` lines are read; a final line with no newline is a torn record, is
    not counted and is left in place. Only the lines read are validated, so damage after the prefix is not a cause.
    Never repairs the log, which the thread's own first load does. Raises `PrefixUnreadable`.
    """
    lines: list[bytes] = []
    if count > 0:
        try:
            with (directory / _LOG_FILE).open("rb") as log:
                while len(lines) < count and (line := log.readline()).endswith(b"\n"):
                    lines.append(line)
        except FileNotFoundError:
            pass
        except OSError:
            raise PrefixUnreadable from None
    try:
        records = [_RECORD.validate_json(line) for line in lines]
        _entries(records, set())
    except (ValidationError, _LogMalformed):
        raise PrefixUnreadable from None
    if len(lines) < count:
        return PrefixShort(held=len(lines))
    return PrefixHeld(lines, records)


class Thread:
    """One conversation thread of an open project: the Integration thread or a fork's.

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
        *,
        thread_id: str = THREAD_ID,
        title: str = INTEGRATION_TITLE,
        rebuilds_session: bool = False,
        on_change: Callable[[str, int], None] | None = None,
        trusted: TrustedStore | None = None,
    ) -> None:
        self._trusted = trusted
        self._rebuilds = rebuilds_session
        self._on_change = on_change
        self._thread_id = thread_id
        self._title = title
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
        """The thread as a conversation with no fork divider, which is how the Integration thread reads."""
        records = await self._loaded()
        entries: list[Entry] = []
        for entry in _entries(records, set(self._live)):
            if isinstance(entry, ForkDividerEntry):
                raise self._unreadable("it holds a fork divider, which belongs only to a fork's conversation")
            entries.append(entry)
        return ThreadView(id=self._thread_id, title=self._title, revision=len(records), entries=entries)

    async def fork_view(self) -> ForkThreadView:
        """The thread of a fork, whose entries may include its divider."""
        records = await self._loaded()
        return ForkThreadView(
            id=self._thread_id,
            title=self._title,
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
            values = await self._trusted.values() if self._trusted is not None else []
            if any(value in text for value in values):
                logger.warning("Message refused: thread %s, it contained a trusted value", self._thread_id)
                raise StudioError(
                    ErrorKind.TRUSTED_VALUE_DETECTED,
                    "This message contains a trusted value, so it was not stored or sent. Name the value's handle "
                    "instead and send the message again.",
                )
            session = await self._session()
            history = self._history(values) if self._rebuilds and not session.session_established else ()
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
                history=history,
            )
            live = _LiveReply(operations)
            live.task = asyncio.create_task(self._run(reply_id, request, live))
            live.task.add_done_callback(lambda task: self._released(reply_id, task))
            self._live[reply_id] = live
        self._changed()
        logger.info("Message accepted: thread %s, message %s, reply %s", self._thread_id, message_id, reply_id)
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

    def rename(self, title: str) -> None:
        """Show the new title in this thread's views. Nothing stored by the thread changes."""
        self._title = title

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
        if self._on_change is not None and self._records is not None:
            self._on_change(self._thread_id, len(self._records))

    def _history(self, values: list[str]) -> tuple[PriorTurn, ...]:
        """The prior turns for a rebuilt session, leaving out any turn that holds a registered value. The log is
        not changed."""
        assert self._records is not None
        turns: list[PriorTurn] = []
        for entry in _entries(self._records, set()):
            if isinstance(entry, OperatorEntry | AgentEntry) and any(value in entry.text for value in values):
                continue
            if isinstance(entry, OperatorEntry):
                turns.append(PriorOperatorMessage(entry.text))
            elif isinstance(entry, AgentEntry):
                saved = tuple(n.version_id for n in entry.notes if isinstance(n, DraftSavedNote) and n.created)
                if entry.text or saved:
                    turns.append(PriorAgentReply(entry.text, entry.state is not ReplyState.COMPLETED, saved))
        return tuple(turns)

    async def _loaded(self) -> list[Record]:
        if self._records is None:
            async with self._lock:
                if self._records is None:
                    self._thread_record, records = await asyncio.to_thread(self._read)
                    self._check(records)
                    self._records = records
        return self._records

    def _check(self, records: list[Record]) -> None:
        try:
            _entries(records, set())
        except _LogMalformed as error:
            raise self._unreadable(str(error)) from None

    def _unreadable(self, what: str) -> StudioError:
        return _unreadable(self._title, self._thread_id, what)

    def _read(self) -> tuple[ThreadRecord | None, list[Record]]:
        try:
            thread_record = ThreadRecord.model_validate_json((self._directory / _THREAD_FILE).read_bytes())
        except FileNotFoundError:
            thread_record = None
        except (OSError, ValidationError) as error:
            raise self._unreadable("its thread record is unusable") from error
        if thread_record is not None and thread_record.thread_id != self._thread_id:
            raise self._unreadable("its thread record belongs to another thread")
        log = self._directory / _LOG_FILE
        try:
            data = log.read_bytes()
        except FileNotFoundError:
            return thread_record, []
        except OSError as error:
            raise self._unreadable("its turn log cannot be read") from error
        if data and not data.endswith(b"\n"):
            kept = data[: data.rfind(b"\n") + 1]
            logger.warning("Ignoring a torn final record in %s (%d bytes)", log, len(data) - len(kept))
            with log.open("r+b") as stream:
                stream.truncate(len(kept))
            data = kept
        try:
            records = [_RECORD.validate_json(line) for line in data.split(b"\n")[:-1]]
        except ValidationError as error:
            raise self._unreadable("a record in its turn log is malformed") from error
        return thread_record, records

    async def _session(self) -> ThreadRecord:
        """The thread record, created with a new session id the first time a message needs it. Hold the lock."""
        if self._thread_record is None:
            created = ThreadRecord(
                format=1, thread_id=self._thread_id, session_id=str(uuid.uuid4()), session_established=False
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
        logger.info("Reply started: thread %s, reply %s", self._thread_id, reply_id)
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
