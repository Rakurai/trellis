"""The agent boundary: Trellis's own vocabulary for a Studio Agent reply, free of any SDK type."""

import os
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal, Protocol

from trellis_studio.agent.operations import AgentOperations

_SECRET_VARIABLES = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN",
    "CLAUDE_CODE_OAUTH_TOKEN",
)
_SECRET_SHAPES = re.compile(
    r"(sk-[A-Za-z0-9_\-]{8,}|Bearer\s+[A-Za-z0-9._~+/=\-]{8,}"
    r"|(?i:(?:api[_-]?key|token|secret|authorization|password)\s*[=:]\s*(?:(?:bearer|basic)\s+)?)\S+)"
)
_MAX_DETAIL = 2000


def safe_detail(text: str | None) -> str | None:
    """The runtime's own error text for the operator, with credentials removed and the length bounded."""
    if text is None or not text.strip():
        return None
    shown = text.strip()
    for name in _SECRET_VARIABLES:
        value = os.environ.get(name)
        if value:
            shown = shown.replace(value, "[hidden]")
    shown = _SECRET_SHAPES.sub("[hidden]", shown)
    return shown if len(shown) <= _MAX_DETAIL else shown[:_MAX_DETAIL] + "…"


class FailureKind(StrEnum):
    """Why a reply failed. Redacted runtime details travel with the failure."""

    RUNTIME_UNAVAILABLE = "runtime_unavailable"
    REPLY_FAILED = "reply_failed"


@dataclass(frozen=True)
class PriorOperatorMessage:
    """An operator message from earlier in the conversation."""

    text: str


@dataclass(frozen=True)
class PriorAgentReply:
    """An agent reply from earlier in the conversation."""

    text: str
    cut_off: bool
    """True when the reply did not complete."""


PriorTurn = PriorOperatorMessage | PriorAgentReply


@dataclass(frozen=True)
class ReplyRequest:
    """One operator message to answer inside the thread's agent session."""

    text: str
    session_id: str
    """Trellis-generated and stable for the thread. The adapter creates the session under it, or resumes it."""
    resume: bool
    """True once an earlier reply established the session, so the adapter resumes it instead of creating it."""
    state_dir: Path
    """The project's agent state directory inside `.trellis/`."""
    operations: AgentOperations
    """What the agent can call during this reply. They refuse once the reply has ended."""
    branch: str
    """The branch the operator is talking about; the conversation, its open card and its files are this branch's."""
    briefing: dict[str, Any] = field(default_factory=dict)
    equipment: tuple[dict[str, Any], ...] = ()
    history: tuple[PriorTurn, ...] = ()
    """The conversation's earlier turns, given only when the session is rebuilt rather than resumed."""
    question: str | None = None
    """The operator-only question the previous reply ended on. This message is the operator's answer to it."""


@dataclass(frozen=True)
class SessionStarted:
    """The agent session exists and can be resumed by id."""


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class Completed:
    pass


@dataclass(frozen=True)
class Interrupted:
    """The reply ended because the operator stopped it. Distinct from Failed."""


@dataclass(frozen=True)
class Failed:
    kind: FailureKind
    detail: str | None = None
    """The runtime's actual error text, already passed through `safe_detail`."""


@dataclass(frozen=True)
class ReplyProgress:
    """Mechanical SDK facts only. Never include text deltas, raw tool names or data."""

    kind: Literal["request", "response", "tool", "tool_result", "usage"]
    label: str


ReplyEvent = SessionStarted | TextDelta | Completed | Interrupted | Failed | ReplyProgress


class AgentReply(Protocol):
    """One reply in flight. Its events end with Completed, Interrupted or Failed."""

    def events(self) -> AsyncIterator[ReplyEvent]: ...

    async def interrupt(self) -> None:
        """Ask this reply, and only this reply, to stop. The outcome arrives as an event."""


class AgentRuntime(Protocol):
    """The substitution point for the Studio Agent. An exception from either method is a failed reply."""

    async def start_reply(self, request: ReplyRequest) -> AgentReply: ...
