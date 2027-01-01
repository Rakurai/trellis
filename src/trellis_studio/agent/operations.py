"""The operations the Studio Agent can call: Trellis's side of the agent boundary, free of any SDK type.

Arguments arrive as `object` because they come from a model and are validated where each operation runs. A
refusal is a result the agent can act on, never an exception, and its content states what to change in words.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from trellis_studio.agent.draft_tools import TOOLS
from trellis_studio.agent.pictures import Picture

LIST_TABS = "list_tabs"
LIST_CHANGES = "list_changes"
READ_CHANGE = "read_change"
READ_ARTIFACT = "read_artifact"
READ_ATTACHMENT = "read_attachment"
READ_DRAFT = "read_draft"


OPERATION_NAMES = (LIST_TABS, LIST_CHANGES, READ_CHANGE, READ_ARTIFACT, READ_ATTACHMENT, READ_DRAFT, *TOOLS)
"""Every operation the agent can call. Draft tools share the edit handler."""


class Refusal(StrEnum):
    """Why an operation did nothing."""

    INVALID_INPUT = "invalid_input"
    NOT_FOUND = "not_found"
    REFUSED = "refused"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class FrameCitation:
    """A still delivered to the Studio tool caller, distinct from a shared clip or poster."""

    path: str
    source: str
    requested_seconds: float
    time_seconds: float
    pts: int
    time_base: str


@dataclass(frozen=True)
class ImageBlock:
    """Stored image bytes and their media type, handed to the agent as an image beside the result's text."""

    data: bytes
    media_type: str


@dataclass(frozen=True)
class OperationResult:
    """`content` is JSON-serializable and is the text the agent sees; `image`, when present, arrives beside it.

    A refused result changed nothing. `decision` is set only by an operation that names a choice only the operator
    can make; no wording of `content` ever has that effect.
    """

    refused: bool
    content: dict[str, object]
    image: ImageBlock | None = None
    decision: str | None = None


class AgentOperations(Protocol):
    """One reply's operations. They are valid while the reply runs and refuse afterwards."""

    async def list_tabs(self, arguments: object) -> OperationResult:
        """The open tabs, which one this conversation belongs to, and the active tab."""

    async def list_changes(self, arguments: object) -> OperationResult:
        """Project changes newest first, one page of summaries."""

    async def read_change(self, arguments: object) -> OperationResult:
        """One change with its runs, observations and combined results, one page from the offset given."""

    async def read_artifact(self, arguments: object) -> OperationResult:
        """The draft workflow or a recorded artifact, one page from the offset given."""

    async def read_attachment(self, arguments: object) -> OperationResult:
        """An attachment, input or reported output file by path: an image, or one page of text."""

    async def read_draft(self, arguments: object) -> OperationResult:
        """This tab's draft as the operator sees it, or a fresh instruction basis."""

    async def edit(self, name: str, arguments: object) -> OperationResult:
        """The only write: edit fields of this tab's draft. Never submits."""


class ReplyOperations(AgentOperations, Protocol):
    """One reply's operations and how the thread ends them."""

    stale_choice: bool = False
    question: str | None = None
    """The operator-only choice that closed this reply's operations. The first one stays."""
    on_question: Callable[[], None] | None = None
    """Called once, on the event loop, when `question` is first set."""

    @property
    def citations(self) -> tuple[FrameCitation, ...]: ...

    def source_key(self) -> str:
        """Identify the current draft, basis and pending source for a replacement choice."""

    def briefing(self, attachments: dict[str, str], pictures: Sequence[Picture] = ()) -> dict[str, Any]:
        """Capture the draft, image labels and referenced pictures for the operator message."""

    def end(self) -> None:
        """Refuse every call from now on."""

    async def close(self) -> None:
        """End the operations, then wait for every call under way to settle."""


ENDED = "This reply has ended, so the operation did nothing."
ASKED = "A question for the operator is pending, so the operation did nothing. Stop here; they will answer next."


def refused(reason: Refusal, message: str) -> OperationResult:
    if not message.startswith(("Fix:", "Stale:", "Ask:")):
        message = ("Fix: " if reason in (Refusal.INVALID_INPUT, Refusal.NOT_FOUND) else "") + message
    return OperationResult(refused=True, content={"kind": "refused", "reason": reason.value, "message": message})


def asked(question: str) -> OperationResult:
    """Refuse because only the operator can choose. The thread ends the reply on this typed result."""
    content: dict[str, object] = {"kind": "refused", "reason": Refusal.REFUSED.value, "message": f"Ask: {question}"}
    return OperationResult(refused=True, content=content, decision=question)


class NoOperations:
    """For a thread composed without a project: every call is refused."""

    async def _refuse(self, arguments: object = None) -> OperationResult:
        return refused(Refusal.UNAVAILABLE, ENDED)

    list_tabs = list_changes = read_change = read_artifact = read_attachment = read_draft = _refuse

    async def edit(self, name: str, arguments: object) -> OperationResult:
        return await self._refuse()

    citations: tuple[FrameCitation, ...] = ()
    stale_choice: bool = False
    question: str | None = None
    on_question: Callable[[], None] | None = None

    def source_key(self) -> str:
        return ""

    def briefing(self, attachments: dict[str, str], pictures: Sequence[Picture] = ()) -> dict[str, Any]:
        return {}

    def end(self) -> None:
        return None

    async def close(self) -> None:
        return None
