"""What changes without a request: a project's event hub and the poll that notices its run and cards moving."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import contextmanager
from pathlib import Path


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


def _stamp(path: Path) -> int | None:
    try:
        return path.stat().st_mtime_ns
    except FileNotFoundError:
        return None


async def watch(path: Path, refresh: Callable[[], Awaitable[None]], events: Events, interval: float) -> None:
    """Read the marker before each refresh so writes during a read trigger another pass."""
    seen = await asyncio.to_thread(_stamp, path)
    while True:
        await refresh()
        events.publish("branches", {})
        while True:
            await asyncio.sleep(interval)
            stamp = await asyncio.to_thread(_stamp, path)
            if stamp != seen:
                seen = stamp
                break


async def stream(events: Events) -> AsyncIterator[tuple[str, dict[str, object]]]:
    """`ready`, then every event published until the caller stops iterating."""
    with events.subscribe() as queue:
        yield "ready", {}
        while True:
            yield await queue.get()
