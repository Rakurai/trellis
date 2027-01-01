"""The Claude Agent SDK adapter: every SDK type stays in this module."""

import asyncio
import json
import logging
import os
import time
import uuid
from collections import deque
from collections.abc import AsyncIterator, Callable, Collection
from contextvars import ContextVar
from dataclasses import replace
from typing import Any, cast

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    CLIConnectionError,
    CLIJSONDecodeError,
    EffortLevel,
    ResultMessage,
    StreamEvent,
    SystemMessage,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

from trellis_studio.agent.prompt import RESOURCE_GUIDANCE, render_query
from trellis_studio.agent.prompt import render as render_prompt
from trellis_studio.agent.runtime import (
    AgentReply,
    AgentRuntime,
    Completed,
    Failed,
    FailureKind,
    Interrupted,
    ReplyEvent,
    ReplyProgress,
    ReplyRequest,
    SessionStarted,
    TextDelta,
    safe_detail,
)
from trellis_studio.agent.tools import ALLOWED_TOOLS, SERVER, tool_server

logger = logging.getLogger(__name__)

SDK_LOGGER = "claude_agent_sdk"
INTERRUPTED_REASON = "aborted_streaming"
UNAUTHENTICATED_STATUSES = frozenset({401, 403})
TRANSCRIPT_RETENTION_DAYS = 36500
"""Passed as `cleanupPeriodDays` so the SDK transcript Trellis resumes from is not pruned."""


CORRELATION: ContextVar[str] = ContextVar("trellis_agent_correlation", default="-")
"""The reply running in this task, so a record from the SDK's own tasks names the reply it belongs to."""
STDERR_TAIL = 20
_MAX_LINE = 500


class _SanitizeRecords(logging.Filter):
    """Keeps the SDK's records with credentials removed and the reply's correlation id in front. The SDK logs a
    reader's exception text, which can echo a line a runner printed, so tracebacks are dropped."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = safe_detail(record.getMessage()) or ""
        record.msg = f"[reply {CORRELATION.get()}] {message[:_MAX_LINE]}"
        record.args = None
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None
        return True


_SANITIZER = _SanitizeRecords()


def _sdk_loggers() -> list[logging.Logger]:
    """The SDK's logger and every logger below it. A filter on a parent logger does not see a child's records."""
    below = [
        logger
        for name, logger in list(logging.root.manager.loggerDict.items())
        if isinstance(logger, logging.Logger) and name.startswith(SDK_LOGGER + ".")
    ]
    return [logging.getLogger(SDK_LOGGER), *below]


def comfy_tool_names(server: dict[str, Any]) -> tuple[str, ...]:
    """Older project adapters expose exactly two reads. An explicit empty selection disables lookups."""
    env = server.get("env", {})
    marker = env.get("COMFY_OPT_RESOURCE_TOOLS", "node_info,list_local_models") if isinstance(env, dict) else None
    if not isinstance(marker, str):
        return ()
    requested = {part.strip() for part in marker.split(",")}
    return tuple(name for name in RESOURCE_GUIDANCE if name in requested)


def build_options(request: ReplyRequest, stderr: Callable[[str], None], model: str | None = None) -> ClaudeAgentOptions:
    """The locked-down options for one reply. `tools=[]` is what keeps the agent to the Trellis operations: the CLI
    refuses any other tool as unknown. CLAUDE_CODE_SIMPLE leaves out the CLI's note about a working directory and
    shell the agent does not have, which it sends as a later system message that local models' templates refuse. It
    also turns SDK hooks off, so none is set here."""
    servers: dict[str, Any] = {SERVER: tool_server(request.operations, request.briefing.get("description"))}
    allowed = list(ALLOWED_TOOLS)
    resources: tuple[str, ...] = ()
    for entry in request.equipment:
        server = entry.get("server")
        if entry["effect"] == "read" and entry["name"] == "comfyui" and isinstance(server, dict):
            resources = comfy_tool_names(server)
            if resources:
                servers["comfyui"] = server
                allowed.extend(f"mcp__comfyui__{name}" for name in resources)
            break
    thinking = os.getenv("TRELLIS_AGENT_THINKING")
    return ClaudeAgentOptions(
        model=model,
        thinking=json.loads(thinking) if thinking else None,
        effort=cast(EffortLevel | None, os.getenv("TRELLIS_AGENT_EFFORT") or None),
        max_turns=int(os.getenv("TRELLIS_AGENT_MAX_TURNS") or 32),
        max_buffer_size=8 * 1024 * 1024,  # A tool result can include the same base64 image twice.
        tools=[],
        allowed_tools=allowed,
        mcp_servers=servers,
        system_prompt=render_prompt(request, resources),
        strict_mcp_config=True,
        setting_sources=[],
        skills=[],
        settings=json.dumps({"cleanupPeriodDays": TRANSCRIPT_RETENTION_DAYS}),
        permission_mode="dontAsk",
        verbatim_prompts=True,
        include_partial_messages=True,
        session_id=None if request.resume else request.session_id,
        resume=request.session_id if request.resume else None,
        cwd=request.state_dir / "work",
        env={
            "CLAUDE_CONFIG_DIR": str(request.state_dir / "config"),
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
            "CLAUDE_CODE_SIMPLE": "1",
            "DISABLE_TELEMETRY": "1",
        },
        stderr=stderr,
    )


def activity(message: object, offered: Collection[str] = ALLOWED_TOOLS) -> list[ReplyProgress]:
    """Report only tool names offered for this reply, without arguments."""
    updates: list[ReplyProgress] = []
    if isinstance(message, StreamEvent) and message.event.get("type") == "message_start":
        updates.append(ReplyProgress("response", "Model response started"))
    elif isinstance(message, AssistantMessage):
        for block in message.content:
            if isinstance(block, ToolUseBlock):
                allowed = block.name in offered
                name = block.name.rsplit("__", 1)[-1] if allowed else "unavailable tool"
                updates.append(ReplyProgress("tool", f"Studio requested {name}"))
    elif isinstance(message, UserMessage) and isinstance(message.content, list):
        for result in message.content:
            if isinstance(result, ToolResultBlock):
                label = "Tool reported an error" if result.is_error else "Tool returned"
                updates.append(ReplyProgress("tool_result", label))
    elif isinstance(message, ResultMessage):
        parts = [f"Studio SDK · {message.duration_ms} ms"]
        for key in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
            count = (message.usage or {}).get(key)
            if type(count) is int:
                parts.append(f"{count} {key.replace('_', ' ')}")
        updates.append(ReplyProgress("usage", " · ".join(parts)))
    return updates


def map_message(message: object) -> ReplyEvent | None:
    """Translate one SDK stream message into a reply event, or None when it carries nothing Trellis needs."""
    if isinstance(message, StreamEvent):
        event = message.event
        delta = event.get("delta") if event.get("type") == "content_block_delta" else None
        if isinstance(delta, dict) and delta.get("type") == "text_delta" and isinstance(delta.get("text"), str):
            return TextDelta(delta["text"])
        return None
    if isinstance(message, SystemMessage):
        return SessionStarted() if message.subtype == "init" else None
    if isinstance(message, ResultMessage):
        if message.terminal_reason == INTERRUPTED_REASON:
            return Interrupted()
        if message.subtype == "error_max_turns" or message.terminal_reason == "max_turns":
            return Failed(FailureKind.REPLY_FAILED, "Studio reached its turn limit. Review any saved draft edits.")
        if not message.is_error:
            return Completed()
        errors = getattr(message, "errors", None)
        text = "; ".join(str(item) for item in errors) if errors else getattr(message, "result", None)
        detail = safe_detail(text if isinstance(text, str) else None)
        if message.api_error_status in UNAUTHENTICATED_STATUSES:
            return Failed(FailureKind.RUNTIME_UNAVAILABLE, detail)
        return Failed(FailureKind.REPLY_FAILED, detail)
    return None


def classify_exception(error: BaseException) -> FailureKind:
    """The failure kind for an SDK or process exception."""
    if isinstance(error, CLIConnectionError):
        return FailureKind.RUNTIME_UNAVAILABLE
    return FailureKind.REPLY_FAILED


def exception_detail(error: BaseException) -> str | None:
    """The exception's own text with its class, passed through `safe_detail`."""
    if isinstance(error, CLIJSONDecodeError):
        if error.line.startswith("JSON message exceeded maximum buffer size"):
            return "A Studio message exceeded the 8 MiB limit. Try a smaller attachment or tool result."
        return "Studio received an unreadable message from the agent runtime."
    text = str(error).strip()
    return safe_detail(f"{type(error).__name__}: {text}" if text else type(error).__name__)


class ClaudeReply:
    """One reply: one SDK client, connected and released inside the task that iterates `events`."""

    def __init__(self, request: ReplyRequest, model: str | None) -> None:
        self._request = request
        self._model = model
        self._client: ClaudeSDKClient | None = None
        self._interrupt_requested = False
        self._correlation = uuid.uuid4().hex[:12]
        self._stderr_lines = 0
        self._stderr_tail: deque[str] = deque(maxlen=STDERR_TAIL)

    def _count_stderr(self, line: str) -> None:
        """The runner's stderr is kept only as a short sanitized tail, logged if the reply fails."""
        self._stderr_lines += 1
        self._stderr_tail.append((safe_detail(line) or "")[:_MAX_LINE])

    def _settled(self, outcome: Completed | Interrupted | Failed) -> Completed | Interrupted | Failed:
        """A reply that failed after the operator asked it to stop was stopped.

        A real run interrupted while a tool call was in flight ended as an error without the aborted-stream reason.
        A genuine failure that lands just after the stop request is also shown as stopped, which hides its cause
        and loses nothing else.
        """
        if not isinstance(outcome, Failed):
            return outcome
        if self._interrupt_requested and outcome.kind is FailureKind.REPLY_FAILED:
            return Interrupted()
        reference = f"(reference {self._correlation})"
        return replace(outcome, detail=f"{outcome.detail} {reference}" if outcome.detail else reference)

    async def events(self) -> AsyncIterator[ReplyEvent]:
        started = time.monotonic()
        outcome: ReplyEvent | None = None
        options = build_options(self._request, self._count_stderr, self._model)
        client = ClaudeSDKClient(options)
        CORRELATION.set(self._correlation)
        for sdk_log in _sdk_loggers():
            sdk_log.addFilter(_SANITIZER)
        try:
            await client.connect()
            self._client = client
            await client.query(render_query(self._request))
            yield ReplyProgress("request", "Studio request sent · awaiting response")
            if self._interrupt_requested:
                await client.interrupt()
            async for message in client.receive_response():
                try:
                    updates = activity(message, options.allowed_tools)
                except Exception as exc:
                    logger.warning("Unavailable SDK activity (%s)", type(exc).__name__)
                else:
                    for update in updates:
                        yield update
                event = map_message(message)
                if event is None:
                    continue
                if isinstance(event, Completed | Interrupted | Failed):
                    event = self._settled(event)
                    outcome = event
                yield event
            if outcome is None:
                outcome = self._settled(Failed(FailureKind.REPLY_FAILED))
                yield outcome
        except Exception as error:
            outcome = self._settled(Failed(classify_exception(error), exception_detail(error)))
            logger.warning("agent reply %s error class: %s", self._correlation, type(error).__name__)
            yield outcome
        finally:
            self._client = None
            await client.disconnect()
            if isinstance(outcome, Failed) and self._stderr_tail:
                logger.warning(
                    "agent reply %s runner stderr tail: %s", self._correlation, " | ".join(self._stderr_tail)
                )
            logger.info(
                "agent reply %s session=%s outcome=%s stderr_lines=%d duration=%.2fs",
                self._correlation,
                self._request.session_id,
                type(outcome).__name__ if outcome else "released",
                self._stderr_lines,
                time.monotonic() - started,
            )

    async def interrupt(self) -> None:
        self._interrupt_requested = True
        if self._client is not None:
            await self._client.interrupt()


class ClaudeAgentRuntime(AgentRuntime):
    """The real runtime, wired at the composition root. Routine tests never construct it. The SDK inherits
    ANTHROPIC_API_KEY and ANTHROPIC_BASE_URL from the environment."""

    def __init__(self, model: str | None = None) -> None:
        self._model = model

    async def start_reply(self, request: ReplyRequest) -> AgentReply:
        await asyncio.to_thread(self._prepare_state, request)
        return ClaudeReply(request, self._model)

    @staticmethod
    def _prepare_state(request: ReplyRequest) -> None:
        (request.state_dir / "config").mkdir(parents=True, exist_ok=True)
        (request.state_dir / "work").mkdir(parents=True, exist_ok=True)
