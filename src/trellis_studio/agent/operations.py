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
LIST_TRUSTED_HANDLES = "list_trusted_handles"
READ_RESULT = "read_result"
LIST_MAIN_REVISIONS = "list_main_revisions"
LIST_FORKS = "list_forks"
LIST_INSTALLED_RESOURCES = "list_installed_resources"

OPERATION_NAMES = (
    LIST_REFERENCES,
    READ_PROPOSAL_VERSION,
    DRAFT_RUN_CONFIG,
    LIST_TRUSTED_HANDLES,
    READ_RESULT,
    LIST_MAIN_REVISIONS,
    LIST_FORKS,
    LIST_INSTALLED_RESOURCES,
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
    TRUSTED_VALUE_WITHHELD = "trusted_value_withheld"


@dataclass(frozen=True)
class OperationResult:
    """`content` is JSON-serializable and is all the agent sees. A refused result changed nothing."""

    refused: bool
    content: dict[str, object]


class AgentOperations(Protocol):
    """One reply's operations. They are valid while the reply runs and refuse afterwards."""

    async def list_references(self) -> OperationResult: ...

    async def read_proposal_version(self, arguments: object) -> OperationResult: ...

    async def draft_run_config(self, arguments: object) -> OperationResult:
        """The only write: a full save of the proposal, attributed to the agent."""

    async def list_trusted_handles(self) -> OperationResult:
        """The public names of the registered trusted values. Never a value."""

    async def read_result(self, arguments: object) -> OperationResult:
        """One recorded attempt: its state, verdicts and scores by check id. Never the engine's words."""

    async def list_main_revisions(self) -> OperationResult:
        """Main's revisions by number, source attempt and run config version, oldest first."""

    async def list_forks(self) -> OperationResult:
        """The forks by identifier, origin and creation time. Never a title."""

    async def list_installed_resources(self, arguments: object) -> OperationResult:
        """The node types and models ComfyUI has installed, by name only. Unavailable is a state, never a refusal."""
