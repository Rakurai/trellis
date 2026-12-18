"""The operations the Studio Agent can call: Trellis's side of the agent boundary, free of any SDK type.

Arguments arrive as `object` because they come from a model and are validated where each operation runs. A
refusal is a result the agent can act on, never an exception, and its content states what to change in words.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

LIST_REFERENCES = "list_references"
READ_PROPOSAL_VERSION = "read_proposal_version"
DRAFT_RUN_CONFIG = "draft_run_config"
READ_RESULT = "read_result"
LIST_MAIN_REVISIONS = "list_main_revisions"
LIST_FORKS = "list_forks"
LIST_INSTALLED_RESOURCES = "list_installed_resources"
READ_WORKFLOW_TEXT = "read_workflow_text"
READ_MAIN_REVISION = "read_main_revision"
READ_IMAGE = "read_image"

OPERATION_NAMES = (
    LIST_REFERENCES,
    READ_PROPOSAL_VERSION,
    DRAFT_RUN_CONFIG,
    READ_RESULT,
    LIST_MAIN_REVISIONS,
    LIST_FORKS,
    LIST_INSTALLED_RESOURCES,
    READ_WORKFLOW_TEXT,
    READ_MAIN_REVISION,
    READ_IMAGE,
)
"""Every operation the agent can call. Each name is also the `AgentOperations` method that runs it."""


class Refusal(StrEnum):
    """Why an operation did nothing. Persisted in the thread and returned to the agent, so values stay stable."""

    INVALID_INPUT = "invalid_input"
    WORKFLOW_INVALID = "workflow_invalid"
    PROPOSAL_INVALID = "proposal_invalid"
    PROPOSAL_CHANGED = "proposal_changed"
    NOT_FOUND = "not_found"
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

    async def list_references(self) -> OperationResult: ...

    async def read_proposal_version(self, arguments: object) -> OperationResult: ...

    async def draft_run_config(self, arguments: object) -> OperationResult:
        """The only write: a full save of the proposal, attributed to the agent."""

    async def read_result(self, arguments: object) -> OperationResult:
        """One recorded attempt: its state, failure details, scores, detections, checks, aggregates and verdicts."""

    async def list_main_revisions(self) -> OperationResult:
        """Main's revisions by number, source attempt and run config version, oldest first."""

    async def list_forks(self) -> OperationResult:
        """The forks by identifier, title, origin and creation time."""

    async def list_installed_resources(self, arguments: object) -> OperationResult:
        """The node types and models ComfyUI has installed, by name. Unavailable is a state, never a refusal."""

    async def read_workflow_text(self, arguments: object) -> OperationResult:
        """One version's stored workflow text exactly as saved, one page from the offset given."""

    async def read_main_revision(self, arguments: object) -> OperationResult:
        """One Main revision's recorded verdicts, outputs and aggregates by number."""

    async def read_image(self, arguments: object) -> OperationResult:
        """One reference, or one retained output of an attempt, as its stored bytes beside a text description."""
