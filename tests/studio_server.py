"""A real studio served over loopback in this process, with a stream reader for its event stream."""

import json
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import TracebackType

import httpx
import uvicorn

from fake_agent import FakeAgent
from trellis_studio.app import create_app
from trellis_studio.node_types import NodeTypeSource


class EventStream:
    """The studio's project event stream, read one event at a time."""

    def __init__(self, response: httpx.Response, lines: Iterator[str]) -> None:
        self.response = response
        self._lines = lines

    def next_event(self) -> tuple[str, dict[str, object]]:
        name, data = "", ""
        for line in self._lines:
            if line.startswith("event:"):
                name = line.removeprefix("event:").strip()
            elif line.startswith("data:"):
                data = line.removeprefix("data:").strip()
            elif line == "" and name:
                return name, json.loads(data)
        raise AssertionError("the event stream ended")

    def wait_for_revision(self, revision: int, thread: str = "integration") -> int:
        """Read until the stream reports the thread at `revision` or later, and return what it reported."""
        while True:
            name, data = self.next_event()
            if name == "ready":
                threads = data["threads"]
                assert isinstance(threads, dict)
                reported = threads[thread]
            elif name == "thread" and data["thread"] == thread:
                reported = data["revision"]
            else:
                continue
            assert isinstance(reported, int)
            if reported >= revision:
                return reported


class Studio:
    """One studio over `project`, using `agent` as its Studio Agent runtime and `node_types` as its node type source."""

    def __init__(self, project: Path | None, agent: FakeAgent | None, node_types: NodeTypeSource | None = None) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = int(probe.getsockname()[1])
        self.agent = agent
        app = create_app(project_path=project, agent=agent, node_types=node_types)
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
        self._thread = threading.Thread(target=self.server.run, daemon=True)
        self._thread.start()
        deadline = time.monotonic() + 30
        while not self.server.started:
            if not self._thread.is_alive() or time.monotonic() > deadline:
                raise AssertionError("the studio did not start")
            time.sleep(0.02)
        self.http = httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=30)

    @contextmanager
    def events(self) -> Iterator[EventStream]:
        with self.http.stream("GET", "/api/project/events", timeout=httpx.Timeout(30)) as response:
            response.raise_for_status()
            yield EventStream(response, response.iter_lines())

    def stop(self) -> None:
        """End the studio as a graceful shutdown does, releasing the project lock."""
        self.http.close()
        self.server.should_exit = True
        self._thread.join(timeout=30)

    def __enter__(self) -> "Studio":
        return self

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        self.stop()
