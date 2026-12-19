"""The agent boundary: Trellis's own vocabulary for a Studio Agent reply, free of any SDK type."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from trellis_studio.agent.operations import AgentOperations


class FailureKind(StrEnum):
    """Why a reply failed, classified at the adapter so no provider or runner text crosses this boundary."""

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
    """The project's agent state directory inside `.git/trellis-studio/`."""
    operations: AgentOperations
    """What the agent can call during this reply. They refuse once the reply has ended."""
    branch: str
    """The branch the operator is talking about; the conversation, its open card and its files are this branch's."""
    history: tuple[PriorTurn, ...] = ()
    """The conversation's earlier turns, given only when the session is rebuilt rather than resumed."""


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


ReplyEvent = SessionStarted | TextDelta | Completed | Interrupted | Failed


class AgentReply(Protocol):
    """One reply in flight. Its events end with Completed, Interrupted or Failed."""

    def events(self) -> AsyncIterator[ReplyEvent]: ...

    async def interrupt(self) -> None:
        """Ask this reply, and only this reply, to stop. The outcome arrives as an event."""


class AgentRuntime(Protocol):
    """The substitution point for the Studio Agent. An exception from either method is a failed reply."""

    async def start_reply(self, request: ReplyRequest) -> AgentReply: ...
