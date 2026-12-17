"""A controllable fake at the agent boundary: the test decides when each reply emits, ends or fails.

Control methods are safe to call from the test thread while the studio runs on its own event loop, so tests
order work by events and never by sleeping.
"""

import asyncio
import threading
from collections.abc import AsyncIterator
from concurrent.futures import Future
from typing import cast

from claude_agent_sdk import McpSdkServerConfig
from mcp import Client
from mcp.types import CallToolResult

from trellis_studio.agent.claude_runtime import build_options
from trellis_studio.agent.operations import OPERATION_NAMES, OperationResult
from trellis_studio.agent.runtime import (
    AgentReply,
    AgentRuntime,
    Completed,
    Failed,
    FailureKind,
    Interrupted,
    ReplyEvent,
    ReplyRequest,
    SessionStarted,
    TextDelta,
)

_TERMINAL = (Completed, Interrupted, Failed)
ARGUMENT_FREE = ("list_references", "list_main_revisions", "list_forks")
"""The operations the agent calls with no arguments. A literal, so the fake reads before every operation exists."""


class FakeReply(AgentReply):
    def __init__(self, request: ReplyRequest, *, announce_session: bool) -> None:
        self.request = request
        self.interrupt_calls = 0
        self._announce_session = announce_session
        self._loop = asyncio.get_running_loop()
        self._queue: asyncio.Queue[ReplyEvent | BaseException] = asyncio.Queue()

    def _put(self, item: ReplyEvent | BaseException) -> None:
        self._loop.call_soon_threadsafe(self._queue.put_nowait, item)

    def emit(self, text: str) -> None:
        self._put(TextDelta(text))

    def complete(self) -> None:
        self._put(Completed())

    def fail(self, kind: FailureKind) -> None:
        self._put(Failed(kind))

    def crash(self, error: BaseException) -> None:
        """The runtime raises mid-reply, as an SDK or process error would."""
        self._put(error)

    def start_call(self, name: str, arguments: object | None = None) -> "Future[OperationResult]":
        """The agent calls one of its operations, as a tool call does, on the studio's own event loop."""
        assert name in OPERATION_NAMES, f"{name} is not an operation the agent can call"
        operations = self.request.operations
        assert operations is not None, "the studio gave the agent no operations"
        operation = getattr(operations, name)
        call = operation() if name in ARGUMENT_FREE else operation(arguments)
        return asyncio.run_coroutine_threadsafe(call, self._loop)

    def call(self, name: str, arguments: object | None = None) -> OperationResult:
        """Like `start_call`, waiting for the operation's result."""
        return self.start_call(name, arguments).result(20)

    def call_through_sdk(self, name: str, arguments: dict[str, object] | None = None) -> CallToolResult:
        """Like `call`, through the SDK's own in-process tool server and an MCP client, as the agent's tool call
        arrives: the operations are the studio's, the content blocks are what the model receives."""
        assert name in OPERATION_NAMES, f"{name} is not an operation the agent can call"

        async def run() -> CallToolResult:
            servers = build_options(self.request, lambda _: None).mcp_servers
            assert isinstance(servers, dict)
            async with Client(cast(McpSdkServerConfig, servers["trellis"])["instance"]) as client:
                return await client.call_tool(name, arguments or {})

        return asyncio.run_coroutine_threadsafe(run(), self._loop).result(20)

    async def events(self) -> AsyncIterator[ReplyEvent]:
        if self._announce_session:
            yield SessionStarted()
        while True:
            item = await self._queue.get()
            if isinstance(item, BaseException):
                raise item
            yield item
            if isinstance(item, _TERMINAL):
                return

    async def interrupt(self) -> None:
        self.interrupt_calls += 1
        self._queue.put_nowait(Interrupted())


class FakeAgent(AgentRuntime):
    """Records every reply it is asked to start. `requests` stays empty when nothing starts an agent."""

    def __init__(self, *, announce_session: bool = True) -> None:
        self.announce_session = announce_session
        self.refuse_with: BaseException | None = None
        self.requests: list[ReplyRequest] = []
        self._replies: list[FakeReply] = []
        self._started = threading.Condition()

    async def start_reply(self, request: ReplyRequest) -> FakeReply:
        if self.refuse_with is not None:
            raise self.refuse_with
        reply = FakeReply(request, announce_session=self.announce_session)
        with self._started:
            self.requests.append(request)
            self._replies.append(reply)
            self._started.notify_all()
        return reply

    def reply(self, number: int = 1) -> FakeReply:
        """The `number`th reply the studio started, waiting for it if it has not started yet."""
        with self._started:
            if not self._started.wait_for(lambda: len(self._replies) >= number, 10):
                raise AssertionError(f"the studio never started reply {number}")
            return self._replies[number - 1]
