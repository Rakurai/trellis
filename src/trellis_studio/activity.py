"""One open project's transient activity, owned entirely by the Studio event loop."""

import asyncio
import logging
from bisect import insort_right
from collections.abc import AsyncIterator
from contextlib import aclosing, suppress
from datetime import UTC, datetime
from itertools import islice
from typing import Literal
from uuid import uuid4

from loam.activity import Activity, Event, LiveItem, Snapshot
from loam.client import Client
from pydantic import BaseModel, ConfigDict
from sse_starlette import ServerSentEvent

logger = logging.getLogger(__name__)
HISTORY_LIMIT = 2000
type Level = Literal["detail", "summary"]
type Health = Literal["connecting", "live", "stale"]


class ReplyItem(BaseModel):
    model_config = ConfigDict(frozen=True)
    source: Literal["Studio"] = "Studio"
    kind: Literal["reply"] = "reply"
    tab: str
    id: str
    root: str
    accepted_at: str
    phase_at: str
    updated_at: str
    state: Literal["active", "stopping"]
    phase: str


class ReplyEvent(BaseModel):
    model_config = ConfigDict(frozen=True)
    type: Literal["event"] = "event"
    source: Literal["Studio"] = "Studio"
    tab: str
    id: str
    root: str
    at: str
    level: Level
    kind: str
    label: str


class Current(BaseModel):
    scope: str | None
    loam: Health
    gap: bool
    items: list[LiveItem | ReplyItem]


class FeedActivity(Current):
    type: Literal["activity"] = "activity"


class FeedSnapshot(Current):
    type: Literal["snapshot"] = "snapshot"
    history: list[Event | ReplyEvent]


type Message = FeedSnapshot | FeedActivity | Event | ReplyEvent
type Mailbox = asyncio.Queue[ServerSentEvent | None]


def disconnect(queue: Mailbox) -> None:
    while not queue.empty():
        queue.get_nowait()
    queue.put_nowait(None)


def frame(message: Message) -> ServerSentEvent:
    return ServerSentEvent(
        event=message.type, data=message.model_dump_json(), retry=300 if isinstance(message, FeedSnapshot) else None
    )


def observed(event: Event | ReplyEvent) -> datetime:
    return datetime.fromisoformat(event.at)


class Feed:
    def __init__(self, *, empty: bool = False) -> None:
        self.scope = None if empty else uuid4().hex
        self.loam: Health = "connecting"
        self.gap = False
        self.items: list[LiveItem] = []
        self.replies: dict[str, ReplyItem] = {}
        self.history: list[Event | ReplyEvent] = []
        self.readers: set[Mailbox] = set()
        self.task: asyncio.Task[None] | None = None
        self.closed = False

    def start(self, client: Client, project: str) -> None:
        self.task = asyncio.create_task(self._listen(client, project))

    async def _listen(self, client: Client, project: str) -> None:
        while not self.closed:
            try:
                async with aclosing(client.stream(project)) as messages:
                    async for message in messages:
                        if self.closed:
                            return
                        self._receive(message)
            except Exception as exc:
                if self.loam != "stale":
                    logger.warning("Lost Loam activity (%s)", type(exc).__name__)
            if self.loam != "stale" and not self.closed:
                self.gap |= self.loam == "live"
                self.loam = "stale"
                self._publish(self._current())
            await asyncio.sleep(1)

    def _receive(self, message: Activity | Snapshot | Event) -> None:
        if isinstance(message, Event):
            self._append(message)
            return
        self.items = message.items
        self.loam = "live"
        self.gap |= message.gap
        if isinstance(message, Snapshot):
            self.history = [entry for entry in self.history if isinstance(entry, ReplyEvent)]
            self.history.extend(message.history)
            self.history.sort(key=observed)
            self._trim()
            self._publish(self._snapshot())
        else:
            self._publish(self._current())

    def _current(self) -> FeedActivity:
        return FeedActivity(scope=self.scope, loam=self.loam, gap=self.gap, items=[*self.items, *self.replies.values()])

    def _snapshot(self) -> FeedSnapshot:
        return FeedSnapshot(
            scope=self.scope,
            loam=self.loam,
            gap=self.gap,
            items=[*self.items, *self.replies.values()],
            history=self.history,
        )

    def _append(self, event: Event | ReplyEvent) -> None:
        insort_right(self.history, event, key=observed)
        gap = self.gap
        self._trim()
        self._publish(event)
        if self.gap and not gap:
            self._publish(self._current())

    def _trim(self) -> None:
        excess = len(self.history) - HISTORY_LIMIT
        if excess > 0:
            self.gap = True
            details = (i for i, e in enumerate(self.history) if e.level == "detail")
            removed = set(islice(details, excess))
            self.history = [e for i, e in enumerate(self.history) if i not in removed][-HISTORY_LIMIT:]

    def _publish(self, message: Message) -> None:
        if not self.readers:
            return
        data = frame(message)
        for queue in self.readers.copy():
            if queue.full():
                self.readers.remove(queue)
                disconnect(queue)
            else:
                queue.put_nowait(data)

    async def stream(self) -> AsyncIterator[ServerSentEvent]:
        if self.closed:
            return
        queue: Mailbox = asyncio.Queue(maxsize=128)
        self.readers.add(queue)
        try:
            yield frame(self._snapshot())
            while (data := await queue.get()) is not None:
                yield data
        finally:
            self.readers.discard(queue)

    def disconnect_all(self) -> None:
        self.closed = True
        for queue in self.readers:
            disconnect(queue)
        self.readers.clear()

    async def close(self) -> None:
        self.disconnect_all()
        if self.task:
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task

    def reply(self, tab: str, reply_id: str, kind: str, label: str, level: Level = "summary") -> None:
        """Only mechanical labels from reply lifecycle and SDK boundaries enter the feed."""
        if self.closed:
            return
        try:
            now = datetime.now(UTC).isoformat()
            old = self.replies.get(reply_id)
            if kind in {"completed", "stopped", "failed", "interrupted"}:
                self.replies.pop(reply_id, None)
            elif not old or old.state != "stopping":
                self.replies[reply_id] = ReplyItem(
                    tab=tab,
                    id=reply_id,
                    root=reply_id,
                    accepted_at=old.accepted_at if old else now,
                    phase_at=now,
                    updated_at=now,
                    phase=label,
                    state="stopping" if kind == "stopping" else "active",
                )
            self._append(ReplyEvent(tab=tab, id=reply_id, root=reply_id, at=now, level=level, kind=kind, label=label))
            self._publish(self._current())
        except Exception as exc:
            logger.warning("Studio activity unavailable (%s)", type(exc).__name__)
