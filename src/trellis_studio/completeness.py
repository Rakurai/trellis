"""The completeness rule for a run config (`docs/model.md`, "Completeness")."""

from collections.abc import Collection
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel, computed_field

from trellis_studio.run_config import RunConfig


class ProblemCode(StrEnum):
    WORKFLOW_UNREADABLE = "workflow_unreadable"
    LINK_UNRESOLVED = "link_unresolved"
    NODE_TYPE_NOT_INSTALLED = "node_type_not_installed"
    NODE_TYPES_UNAVAILABLE = "node_types_unavailable"
    NO_OUTPUT_NODE = "no_output_node"
    SLOT_NAME_AMBIGUOUS = "slot_name_ambiguous"
    SLOT_UNBOUND = "slot_unbound"
    BINDING_SLOT_UNKNOWN = "binding_slot_unknown"
    REFERENCE_MISSING = "reference_missing"
    SEEDS_MISSING = "seeds_missing"
    OUTPUT_COUNT_INVALID = "output_count_invalid"
    NO_REQUIRED_CHECK = "no_required_check"
    CHECK_ID_DUPLICATE = "check_id_duplicate"
    CHECK_UNDERSPECIFIED = "check_underspecified"
    CHECK_EVIDENCE_MISMATCH = "check_evidence_mismatch"
    OUTPUT_UNSCORED = "output_unscored"


class Problem(BaseModel):
    """One missing or invalid piece. `subject` names it and the code says what is wrong with it."""

    code: ProblemCode
    subject: str
    message: str


class Completeness(BaseModel):
    problems: list[Problem]

    @computed_field  # type: ignore[prop-decorator]  # pydantic's documented decorator stack; mypy rejects the property
    @property
    def complete(self) -> bool:
        return not self.problems


@dataclass(frozen=True)
class WorkflowFound:
    document: object


@dataclass(frozen=True)
class WorkflowNotFound:
    """No file at the path, or one that cannot be read as JSON."""


WorkflowRead = WorkflowFound | WorkflowNotFound


@dataclass(frozen=True)
class NodeTypesInstalled:
    types: frozenset[str]


@dataclass(frozen=True)
class NodeTypesUnavailable:
    """The provider could not say which node types are installed. It is never read as none installed."""


NodeTypeAvailability = NodeTypesInstalled | NodeTypesUnavailable


class CompletenessSources(Protocol):
    """What the rule needs from outside. Injected at the composition root, so the rule inspects no real ComfyUI."""

    async def read_workflow(self, path: str) -> WorkflowRead: ...

    async def installed_node_types(self) -> NodeTypeAvailability: ...

    async def reference_ids(self) -> Collection[str]: ...


async def assess(config: RunConfig, sources: CompletenessSources) -> Completeness:
    """Every missing or invalid piece of `config`, or none when it is complete."""
    raise NotImplementedError
