"""What changes without a request: a project's event hub and the poll that notices refs, the run and cards moving."""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import contextmanager

logger = logging.getLogger("trellis_studio")


class Events:
    """Fan-out of named events to every open event stream. A stream's queue is released when its client leaves.

    `publish` may be called from any thread: card writes and Submit run off the event loop.
    """

    def __init__(self) -> None:
        self._queues: dict[asyncio.Queue[tuple[str, dict[str, object]]], asyncio.AbstractEventLoop] = {}

    def publish(self, name: str, data: dict[str, object]) -> None:
        for queue, loop in list(self._queues.items()):
            loop.call_soon_threadsafe(queue.put_nowait, (name, data))

    @contextmanager
    def subscribe(self) -> Iterator[asyncio.Queue[tuple[str, dict[str, object]]]]:
        queue: asyncio.Queue[tuple[str, dict[str, object]]] = asyncio.Queue()
        self._queues[queue] = asyncio.get_running_loop()
        try:
            yield queue
        finally:
            self._queues.pop(queue, None)


async def watch(observe: Callable[[], object], changed: Callable[[], None], interval: float) -> None:
    """Call `changed` whenever `observe()` returns something different from last time, until cancelled."""
    seen = await asyncio.to_thread(observe)
    while True:
        await asyncio.sleep(interval)
        try:
            now = await asyncio.to_thread(observe)
        except Exception:
            logger.exception("The project watcher could not read the project")
            continue
        if now != seen:
            seen = now
            changed()


async def stream(events: Events) -> AsyncIterator[tuple[str, dict[str, object]]]:
    """`ready`, then every event published until the caller stops iterating."""
    with events.subscribe() as queue:
        yield "ready", {}
        while True:
            yield await queue.get()
