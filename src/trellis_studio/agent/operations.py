"""The operations the Studio Agent can call: Trellis's side of the agent boundary, free of any SDK type.

Arguments arrive as `object` because they come from a model and are validated where each operation runs. A
refusal is a result the agent can act on, never an exception, and its content states what to change in words.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

LIST_CARDS = "list_cards"
READ_CARD = "read_card"
READ_WORKFLOW = "read_workflow"
READ_IMAGE = "read_image"
READ_ATTACHMENT = "read_attachment"
WRITE_CARD = "write_card"
READ_FORM = "read_form"

OPERATION_NAMES = (LIST_CARDS, READ_CARD, READ_WORKFLOW, READ_IMAGE, READ_ATTACHMENT, READ_FORM, WRITE_CARD)
"""Every operation the agent can call. Each name is also the `AgentOperations` method that runs it."""


class Refusal(StrEnum):
    """Why an operation did nothing."""

    INVALID_INPUT = "invalid_input"
    NOT_FOUND = "not_found"
    REFUSED = "refused"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class ImageBlock:
    """Stored image bytes and their media type, handed to the agent as an image beside the result's text."""

    data: bytes
    media_type: str


@dataclass(frozen=True)
class OperationResult:
    """`content` is JSON-serializable and is the text the agent sees; `image`, when present, arrives beside it.

    A refused result changed nothing.
    """

    refused: bool
    content: dict[str, object]
    image: ImageBlock | None = None


class AgentOperations(Protocol):
    """One reply's operations. They are valid while the reply runs and refuse afterwards."""

    async def list_cards(self, arguments: object) -> OperationResult:
        """The latest 20 cards of a branch, newest first."""

    async def read_card(self, arguments: object) -> OperationResult:
        """One card by id, or this branch's open card."""

    async def read_workflow(self, arguments: object) -> OperationResult:
        """A card's workflow, or this branch's current one, one page from the offset given."""

    async def read_image(self, arguments: object) -> OperationResult:
        """One output image of a card."""

    async def read_attachment(self, arguments: object) -> OperationResult:
        """An uploaded file: an image, or one page of text from the offset given."""

    async def read_form(self, arguments: object) -> OperationResult:
        """Optimus's change, explore or integrate form for this branch: defaults, limits, inputs and rubric row kinds."""

    async def write_card(self, arguments: object) -> OperationResult:
        """The only write: the whole open card of this branch."""


class ReplyOperations(AgentOperations, Protocol):
    """One reply's operations and how the thread ends them."""

    def end(self) -> None:
        """Refuse every call from now on."""

    async def close(self) -> None:
        """End the operations, then wait for every call under way to settle."""


ENDED = "This reply has ended, so the operation did nothing."


def refused(reason: Refusal, message: str) -> OperationResult:
    return OperationResult(refused=True, content={"kind": "refused", "reason": reason.value, "message": message})


class NoOperations:
    """For a thread composed without a project's stores: every call is refused."""

    async def _refuse(self, arguments: object = None) -> OperationResult:
        return refused(Refusal.UNAVAILABLE, ENDED)

    list_cards = read_card = read_workflow = read_image = read_attachment = read_form = write_card = _refuse

    def end(self) -> None:
        return None

    async def close(self) -> None:
        return None
