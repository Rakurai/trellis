"""A branch's conversation: its stored record, its append-only turn log, and its replies.

A branch made from a card reads its parent's first records and then its own, so nothing is copied. This module owns
the write-free read of the first records of a log, which is how the shared prefix is read."""

import asyncio
import json
import logging
import os
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, BinaryIO, Literal

from pydantic import AwareDatetime, BaseModel, Field, TypeAdapter, ValidationError

from trellis_studio.activity import Feed
from trellis_studio.agent.operations import FrameCitation, NoOperations, ReplyOperations
from trellis_studio.agent.pictures import Picture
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
    ReplyProgress,
    ReplyRequest,
    SessionStarted,
    TextDelta,
    safe_detail,
)
from trellis_studio.atomic_file import write_bytes_atomically, write_json_atomically
from trellis_studio.errors import ErrorKind, InvalidAction, StudioError

logger = logging.getLogger("trellis_studio")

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
    detail: str | None = None
    """The agent runtime's actual error text, credentials removed."""


class OperatorEntry(BaseModel):
    kind: Literal["operator"] = "operator"
    id: str
    text: str
    attachments: list[str]
    pictures: list[Picture] = Field(default_factory=list)
    sent_at: AwareDatetime


class AgentEntry(BaseModel):
    frames: list[FrameCitation] = Field(default_factory=list)
    question: str | None = None
    edit_summary: str | None = None
    kind: Literal["agent"] = "agent"
    id: str
    message_id: str
    text: str
    state: ReplyState
    failure: Failure | None


Entry = Annotated[OperatorEntry | AgentEntry, Field(discriminator="kind")]


class ThreadView(BaseModel):
    id: str
    branch: str
    parent: str | None
    """The branch whose conversation this one shares up to `shared` entries."""
    shared: int
    revision: int
    entries: list[Entry]


class MessageAccepted(BaseModel):
    message_id: str
    reply_id: str


class StopAccepted(BaseModel):
    reply_id: str
    state: Literal["stopping"] = "stopping"


class ParentLink(BaseModel):
    """The first `count` entries of the parent's own view are this thread's beginning."""

    thread_id: str
    count: int


class ThreadRecord(BaseModel):
    """The stored identity of a branch's thread and of its agent session."""

    thread_id: str
    branch: str
    session_id: str
    session_established: bool
    parent: ParentLink | None = None
    deleted: bool = False
    """The branch is gone, but a child still reads this conversation, so its files stay until the last child goes."""


class OperatorMessage(BaseModel):
    kind: Literal["operator_message"] = "operator_message"
    id: str
    text: str
    attachments: list[str] = []
    pictures: list[Picture] = []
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


class QuestionAsked(BaseModel):
    """The operator-only choice a reply ended on. Written as soon as it is raised, so no ending can lose it."""

    kind: Literal["question_asked"] = "question_asked"
    reply_id: str
    question: str
    source_key: str


class ReplyCompleted(BaseModel):
    frames: list[FrameCitation] = Field(default_factory=list)
    edit_summary: str | None = None
    kind: Literal["reply_completed"] = "reply_completed"
    reply_id: str


class ReplyInterrupted(BaseModel):
    frames: list[FrameCitation] = Field(default_factory=list)
    question: str | None = None
    """Only older logs carry the question here; it is now a `QuestionAsked` record."""
    edit_summary: str | None = None
    kind: Literal["reply_interrupted"] = "reply_interrupted"
    reply_id: str


class ReplyFailed(BaseModel):
    frames: list[FrameCitation] = Field(default_factory=list)
    edit_summary: str | None = None
    kind: Literal["reply_failed"] = "reply_failed"
    reply_id: str
    failure: FailureKind
    detail: str | None = None


ReplyEnd = ReplyCompleted | ReplyInterrupted | ReplyFailed
Record = Annotated[
    OperatorMessage
    | ReplyStarted
    | TextRecorded
    | StopRequested
    | QuestionAsked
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
    edit_summary: str | None = None
    task: asyncio.Task[None] | None = None
    reply: AgentReply | None = None
    stop_requested: bool = False
    asking: asyncio.Task[None] | None = None
    """Interrupts the reply once and records its question; the reply ends only after this settles."""
    question_interrupted: bool = False


@dataclass
class _ReplyBuilder:
    message_id: str
    text: list[str] = field(default_factory=list)
    stop_requested: bool = False
    question: str | None = None
    end: ReplyEnd | None = None


class _LogMalformed(Exception):
    """The records do not fold as a log. The reason is a fixed phrase of ours, never a parser's text."""


def _with_attachments(text: str, attachments: list[str], pictures: Sequence[Picture] = ()) -> str:
    """The operator's words, then the ids and paths the agent reads attachments and pictures by."""
    notes = [f"[Attached: {', '.join(attachments)}]"] if attachments else []
    notes += [f"[Picture: {p.label} = {p.path}]" for p in pictures]
    return "\n\n".join([text, *notes])


def _unreadable(branch: str, thread_id: str, what: str) -> StudioError:
    return StudioError(
        ErrorKind.THREAD_UNREADABLE,
        f"The conversation on {branch} cannot be read because {what}. Its files in the project's "
        f".trellis/threads/{thread_id} directory need to be restored or removed.",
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
                raise _LogMalformed("a record does not belong to a reply in progress")
            if isinstance(record, TextRecorded):
                reply.text.append(record.text)
            elif isinstance(record, StopRequested):
                reply.stop_requested = True
            elif isinstance(record, QuestionAsked):
                reply.question = reply.question or record.question
            else:
                reply.end = record
    entries: list[Entry] = []
    for item in order:
        if isinstance(item, OperatorMessage):
            entries.append(
                OperatorEntry(
                    id=item.id,
                    text=item.text,
                    attachments=item.attachments,
                    pictures=item.pictures,
                    sent_at=item.sent_at,
                )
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
                    frames=reply.end.frames if reply.end else [],
                    edit_summary=reply.end.edit_summary if reply.end else None,
                    question=reply.question
                    or (reply.end.question if isinstance(reply.end, ReplyInterrupted) else None),
                )
            )
    return entries


def _state(reply_id: str, reply: _ReplyBuilder, live: set[str]) -> tuple[ReplyState, Failure | None]:
    match reply.end:
        case ReplyCompleted():
            return ReplyState.COMPLETED, None
        case ReplyInterrupted():
            return ReplyState.STOPPED, None
        case ReplyFailed(failure=kind, detail=detail):
            what_failed, what_still_works = _FAILURE_TEXT[kind]
            return ReplyState.FAILED, Failure(
                kind=kind, what_failed=what_failed, what_still_works=what_still_works, detail=detail
            )
    if reply_id not in live:
        return ReplyState.PARTIAL, None
    return (ReplyState.STOPPING if reply.stop_requested else ReplyState.STREAMING), None


@dataclass(frozen=True)
class PrefixHeld:
    """The first records of a log: each complete line verbatim, and the same lines parsed."""

    lines: list[bytes]
    records: list[Record]


class PrefixUnreadable(Exception):
    """A record inside the prefix is malformed, the prefix does not fold as a log, or the log cannot be read.

    Carries no text of the cause: a parser's or the filesystem's own words are never shown or logged."""


def read_prefix(directory: Path, count: int) -> PrefixHeld:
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
        raise PrefixUnreadable from None
    return PrefixHeld(lines, records)


def new_record(thread_id: str, branch: str, parent: ParentLink | None = None) -> ThreadRecord:
    return ThreadRecord(
        thread_id=thread_id,
        branch=branch,
        session_id=str(uuid.uuid4()),
        session_established=False,
        parent=parent,
    )


def record_in(directory: Path) -> ThreadRecord | None:
    try:
        return ThreadRecord.model_validate_json((directory / _THREAD_FILE).read_bytes())
    except FileNotFoundError:
        return None
    except (OSError, ValidationError):
        raise PrefixUnreadable from None


def read_inherited(root: Path, link: ParentLink) -> list[Record]:
    """The first `link.count` entries of the parent's own view: what it inherits, then its own first records."""
    directory = root / link.thread_id
    parent = record_in(directory)
    inherited = read_inherited(root, parent.parent) if parent is not None and parent.parent is not None else []
    if link.count <= len(inherited):
        return inherited[: link.count]
    return inherited + read_prefix(directory, link.count - len(inherited)).records


def conversation_count(root: Path, thread_id: str) -> int:
    """How many records the conversation of `thread_id` has now: those it inherits plus its own complete lines.

    Write-free; a torn final line is not counted. Raises `PrefixUnreadable`."""
    directory = root / thread_id
    record = record_in(directory)
    inherited = read_inherited(root, record.parent) if record is not None and record.parent is not None else []
    try:
        data = (directory / _LOG_FILE).read_bytes()
    except FileNotFoundError:
        data = b""
    except OSError:
        raise PrefixUnreadable from None
    try:
        own = [_RECORD.validate_json(line) for line in data.split(b"\n")[:-1]]
    except ValidationError:
        raise PrefixUnreadable from None
    return len(inherited) + len(own)


class Thread:
    """One branch's conversation. Its directory is `threads/<thread id>`, beside its parent's if it has one.

    The turn log is the authority and this object holds its records in step: every record is on disk before it
    is visible here. Replies are tasks of this object, cancelled by `close` without an end record, so a reply
    with no end and no live task is partial after either a shutdown or a crash.
    """

    def __init__(
        self,
        directory: Path,
        agent_directory: Path,
        agent: AgentRuntime | None,
        operations: Callable[[], ReplyOperations] | None = None,
        *,
        branch: str,
        feed: Feed | None = None,
    ) -> None:
        self._feed = feed
        self._thread_id = directory.name
        self._branch = branch
        self._directory = directory
        self._agent_directory = agent_directory
        self._agent = agent
        self._operations = operations
        self._lock = asyncio.Lock()
        self._records: list[Record] | None = None
        self._shared = 0
        self._parent_branch: str | None = None
        self._thread_record: ThreadRecord | None = None
        self._log: BinaryIO | None = None
        self._live: dict[str, _LiveReply] = {}

    @property
    def reply_id(self) -> str | None:
        """A thread accepts one reply at a time, including while stopping."""
        return next(iter(self._live), None)

    def edited(self, reply_id: str, summary: str) -> None:
        """Keep the latest cumulative edit description with this reply, independent of Undo eligibility."""
        self._live[reply_id].edit_summary = summary

    @property
    def replying(self) -> bool:
        """Whether a reply is running on this thread."""
        return bool(self._live)

    @staticmethod
    def _pending(records: list[Record]) -> QuestionAsked | None:
        for record in reversed(records):
            if isinstance(record, QuestionAsked):
                return record
            if isinstance(record, ReplyStarted):
                break
        return None

    async def view(self) -> ThreadView:
        records = await self._loaded()
        entries = _entries(records, set(self._live))
        if self._operations and (pending := self._pending(records)) and entries:
            last = entries[-1]
            if isinstance(last, AgentEntry) and last.question and self._operations().source_key() != pending.source_key:
                last.question = None
        return ThreadView(
            id=self._thread_id,
            branch=self._branch,
            parent=self._parent_branch,
            shared=self._shared,
            revision=len(records),
            entries=entries,
        )

    async def send(
        self,
        text: str,
        attachments: list[str],
        *,
        basis: str | None,
        pictures: Sequence[Picture] = (),
        labels: dict[str, str] | None = None,
        equipment: tuple[dict[str, Any], ...] = (),
    ) -> MessageAccepted:
        """Record the message and the start of its reply, then run the reply. Refused while a reply is running.

        `basis` is the draft parent the operator saw. The draft is captured after every await that could let a
        refresh move it and before the first write, so a reply never starts on a different basis."""
        records = await self._loaded()
        async with self._lock:
            if self._live:
                raise StudioError(
                    ErrorKind.REPLY_IN_PROGRESS, "The Studio Agent is still replying. Wait for it or stop the reply."
                )
            session = await self._session()
            history = () if session.session_established else self._history()
            operations = self._operations() if self._operations else NoOperations()
            briefing = operations.briefing(labels or {}, pictures)
            if briefing.get("draft", {}).get("parent") != basis:
                await operations.close()
                raise InvalidAction("The draft's basis changed since you wrote this. Review it and send again.")
            pending = self._pending(records)
            operations.stale_choice = pending is not None and pending.source_key != operations.source_key()
            answering = pending.question if pending and not operations.stale_choice else None
            message_id, reply_id = uuid.uuid4().hex, uuid.uuid4().hex
            now = datetime.now(UTC)
            await self._write(
                OperatorMessage(
                    id=message_id, text=text, attachments=attachments, pictures=list(pictures), sent_at=now
                ),
                durable=True,
            )
            await self._write(ReplyStarted(reply_id=reply_id, message_id=message_id, started_at=now), durable=True)
            request = ReplyRequest(
                text=text,
                briefing=briefing,
                equipment=equipment,
                session_id=session.session_id,
                resume=session.session_established,
                state_dir=self._agent_directory,
                operations=operations,
                branch=self._branch,
                history=history,
                question=answering,
            )
            live = _LiveReply(operations)
            operations.on_question = lambda: self._asked(reply_id, live)
            live.task = asyncio.create_task(self._run(reply_id, request, live))
            live.task.add_done_callback(lambda task: self._released(reply_id, task))
            self._live[reply_id] = live
            if self._feed:
                self._feed.reply(self._branch, reply_id, "accepted", "Studio reply started")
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
                live.operations.end()
                if self._feed:
                    self._feed.reply(self._branch, reply_id, "stopping", "Stopping Studio reply")
            reply = live.reply
        if not requested:
            logger.info("Stop requested: reply %s", reply_id)
            if reply is not None and not live.question_interrupted:
                await self._interrupt(reply_id, reply)
        return StopAccepted(reply_id=reply_id)

    async def close(self) -> None:
        """Cancel every running reply without ending it, and close the log."""
        lives = list(self._live.values())
        for live in lives:
            live.stop_requested = True
            if live.task:
                live.task.cancel()
            if live.asking and live.question_interrupted:
                live.asking.cancel()  # Already persisted. Don't wait for the SDK on close.
        await asyncio.gather(*(live.task for live in lives if live.task), return_exceptions=True)
        await asyncio.gather(*(live.operations.close() for live in lives), return_exceptions=True)
        await asyncio.gather(*(live.asking for live in lives if live.asking), return_exceptions=True)
        if self._log is not None:
            await asyncio.to_thread(self._log.close)
            self._log = None

    def _history(self) -> tuple[PriorTurn, ...]:
        """The prior turns for a rebuilt session, as the log holds them."""
        assert self._records is not None
        turns: list[PriorTurn] = []
        for entry in _entries(self._records, set()):
            if isinstance(entry, OperatorEntry):
                turns.append(PriorOperatorMessage(_with_attachments(entry.text, entry.attachments, entry.pictures)))
            elif entry.text:
                turns.append(PriorAgentReply(entry.text, entry.state is not ReplyState.COMPLETED))
        return tuple(turns)

    async def _loaded(self) -> list[Record]:
        if self._records is None:
            async with self._lock:
                if self._records is None:
                    self._thread_record, inherited, own = await asyncio.to_thread(self._read)
                    records = inherited + own
                    self._check(records)
                    self._shared = len(_entries(inherited, set()))
                    self._records = records
        return self._records

    def _check(self, records: list[Record]) -> None:
        try:
            _entries(records, set())
        except _LogMalformed as error:
            raise self._unreadable(str(error)) from None

    def _unreadable(self, what: str) -> StudioError:
        return _unreadable(self._branch, self._thread_id, what)

    def _read(self) -> tuple[ThreadRecord | None, list[Record], list[Record]]:
        try:
            thread_record = record_in(self._directory)
        except PrefixUnreadable:
            raise self._unreadable("its thread record is unusable") from None
        if thread_record is not None and thread_record.thread_id != self._thread_id:
            raise self._unreadable("its thread record belongs to another thread")
        inherited: list[Record] = []
        if thread_record is not None and thread_record.parent is not None:
            try:
                inherited = read_inherited(self._directory.parent, thread_record.parent)
                parent = record_in(self._directory.parent / thread_record.parent.thread_id)
            except PrefixUnreadable:
                raise self._unreadable("the conversation it shares with its parent cannot be read") from None
            self._parent_branch = parent.branch if parent is not None else None
        log = self._directory / _LOG_FILE
        try:
            data = log.read_bytes()
        except FileNotFoundError:
            return thread_record, inherited, []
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
        return thread_record, inherited, records

    async def _session(self) -> ThreadRecord:
        """The thread record, created with a new session id the first time a message needs it. Hold the lock."""
        if self._thread_record is None:
            self._thread_record = await asyncio.to_thread(record_in, self._directory)
        if self._thread_record is None:
            created = new_record(self._thread_id, self._branch)
            await asyncio.to_thread(self._store_thread_record, created)
            self._thread_record = created
        await asyncio.to_thread(self._index_session, self._thread_record)
        return self._thread_record

    def _index_session(self, record: ThreadRecord) -> None:
        """Keep the SDK transcript identifiable even after the thread is discarded."""
        path = self._agent_directory / "index" / f"{record.session_id}.json"
        try:
            if not path.exists():
                data = record.model_dump(mode="json", include={"session_id", "thread_id", "parent"})
                data["tab"] = record.branch
                write_bytes_atomically(path, (json.dumps(data) + "\n").encode())
        except OSError:
            logger.warning("Could not index Studio session %s", record.session_id)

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

    async def _finish(self, end: ReplyEnd) -> None:
        """Write the reply's end and make the thread ready for the next message in the same step."""
        async with self._lock:
            live = self._live[end.reply_id]
            if live.asking is not None and isinstance(end, ReplyInterrupted) and not live.stop_requested:
                end = ReplyCompleted(reply_id=end.reply_id)  # A question ended the reply.
            end.frames = list(live.operations.citations)
            end.edit_summary = live.edit_summary
            await self._write(end, durable=True)
            self._live.pop(end.reply_id, None)
            if self._feed:
                outcome = "stopped" if isinstance(end, ReplyInterrupted) else end.kind.removeprefix("reply_")
                self._feed.reply(self._branch, end.reply_id, outcome, f"Studio reply {outcome}")

    async def _run(self, reply_id: str, request: ReplyRequest, live: _LiveReply) -> None:
        started = time.monotonic()
        logger.info("Reply started: thread %s, reply %s", self._thread_id, reply_id)
        try:
            end = await self._stream(reply_id, request, live)
        except asyncio.CancelledError:
            await live.operations.close()
            raise
        await live.operations.close()  # Every admitted write settles, and may still raise the question, before the end.
        if live.asking is not None:
            await asyncio.shield(live.asking)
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
        await self._interrupt_for_question(reply_id, live)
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
                case ReplyProgress(kind=activity, label=label):
                    if self._feed:
                        self._feed.reply(self._branch, reply_id, activity, label, "detail")
                case SessionStarted():
                    await self._establish_session()
                case TextDelta(text=text):
                    await self._record(TextRecorded(reply_id=reply_id, text=text))
                case Completed():
                    return ReplyCompleted(reply_id=reply_id)
                case Interrupted():
                    return ReplyInterrupted(reply_id=reply_id)
                case Failed(kind=kind, detail=detail):
                    return ReplyFailed(reply_id=reply_id, failure=kind, detail=detail)

    def _asked(self, reply_id: str, live: _LiveReply) -> None:
        """The operations raised an operator-only question. Runs on the event loop, once per reply."""
        if live.asking is None:
            assert live.operations.question
            choice = QuestionAsked(
                reply_id=reply_id, question=live.operations.question, source_key=live.operations.source_key()
            )
            live.asking = asyncio.create_task(self._ask(choice, live))

    async def _ask(self, choice: QuestionAsked, live: _LiveReply) -> None:
        async with self._lock:
            await self._write(choice, durable=True)
        await self._interrupt_for_question(choice.reply_id, live)

    async def _interrupt_for_question(self, reply_id: str, live: _LiveReply) -> None:
        """Interrupt once for the question. A Stop already interrupting the reply, or one not yet started, is left."""
        if live.asking is None or live.reply is None or live.question_interrupted or live.stop_requested:
            return
        live.question_interrupted = True  # Claimed before the await, so no second caller interrupts as well.
        live.question_interrupted = await self._interrupt(reply_id, live.reply)  # A failed one leaves Stop its turn.

    async def _interrupt(self, reply_id: str, reply: AgentReply) -> bool:
        """The outcome arrives as the runtime's own event, so a failure to ask only leaves the reply running."""
        try:
            await reply.interrupt()
        except Exception as error:
            logger.warning("Reply %s could not be interrupted: %s", reply_id, type(error).__name__)
            return False
        return True

    def _runtime_failed(self, reply_id: str, error: Exception) -> ReplyFailed:
        """The log keeps only the class; the operator sees the error's text with credentials removed."""
        logger.warning("Reply %s failed in the runtime: %s", reply_id, type(error).__name__)
        text = str(error).strip()
        detail = safe_detail(f"{type(error).__name__}: {text}" if text else type(error).__name__)
        return ReplyFailed(reply_id=reply_id, failure=FailureKind.REPLY_FAILED, detail=detail)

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
        if self._live.pop(reply_id, None) and self._feed:
            self._feed.reply(self._branch, reply_id, "interrupted", "Studio reply interrupted")
        if task.cancelled():
            logger.info("Reply %s was cancelled without an end record", reply_id)
        elif (error := task.exception()) is not None:
            logger.error("Reply %s could not be recorded: %s", reply_id, type(error).__name__, exc_info=error)
