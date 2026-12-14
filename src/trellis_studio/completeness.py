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


_IMAGE_SLOT_TYPES = frozenset({"LoadImage", "LoadImageMask"})
_OUTPUT_TYPE = "SaveImage"


@dataclass(frozen=True)
class _Workflow:
    """The parts of a UI-format workflow the rule reads, narrowed from the foreign document."""

    nodes: list[dict[str, object]]
    links: list[list[object]]


def _parse_workflow(document: object) -> _Workflow | None:
    if not isinstance(document, dict):
        return None
    nodes, links = document.get("nodes"), document.get("links")
    if not isinstance(nodes, list) or not isinstance(links, list):
        return None
    return _Workflow(
        nodes=[node for node in nodes if isinstance(node, dict)],
        links=[link for link in links if isinstance(link, list)],
    )


def _problem(code: ProblemCode, subject: str, message: str) -> Problem:
    return Problem(code=code, subject=subject, message=message)


def _link_problems(workflow: _Workflow) -> list[Problem]:
    node_ids = {node.get("id") for node in workflow.nodes}
    link_ids = {link[0] for link in workflow.links if link}
    problems = [
        _problem(ProblemCode.LINK_UNRESOLVED, f"link {link[0]}", f"Link {link[0]} joins a node the workflow lacks.")
        for link in workflow.links
        if len(link) >= 4 and (link[1] not in node_ids or link[3] not in node_ids)
    ]
    for node in workflow.nodes:
        inputs = node.get("inputs")
        for entry in inputs if isinstance(inputs, list) else []:
            if isinstance(entry, dict) and entry.get("link") is not None and entry["link"] not in link_ids:
                subject = f"node {node.get('id')} input {entry.get('name')}"
                problems.append(_problem(ProblemCode.LINK_UNRESOLVED, subject, f"{subject} uses a missing link."))
    return problems


def _node_type_problems(workflow: _Workflow, availability: NodeTypeAvailability) -> list[Problem]:
    if isinstance(availability, NodeTypesUnavailable):
        return [
            _problem(ProblemCode.NODE_TYPES_UNAVAILABLE, "node types", "The installed node types could not be read.")
        ]
    used = {node["type"] for node in workflow.nodes if isinstance(node.get("type"), str)}
    return [
        _problem(ProblemCode.NODE_TYPE_NOT_INSTALLED, str(missing), f"Node type {missing} is not installed.")
        for missing in sorted(str(t) for t in used if t not in availability.types)
    ]


def _output_problems(workflow: _Workflow) -> list[Problem]:
    if any(node.get("type") == _OUTPUT_TYPE for node in workflow.nodes):
        return []
    return [_problem(ProblemCode.NO_OUTPUT_NODE, "workflow", "The workflow has no SaveImage node.")]


def _slot_names(workflow: _Workflow) -> list[str]:
    names: list[str] = []
    for node in workflow.nodes:
        if node.get("type") not in _IMAGE_SLOT_TYPES:
            continue
        title = node.get("title")
        names.append(title.strip() if isinstance(title, str) and title.strip() else f"{node['type']} {node.get('id')}")
    return names


def _slot_problems(config: RunConfig, workflow: _Workflow) -> list[Problem]:
    names = _slot_names(workflow)
    ambiguous = {name for name in names if names.count(name) > 1}
    bound = {binding.slot for binding in config.bindings}
    problems = [
        _problem(ProblemCode.SLOT_NAME_AMBIGUOUS, name, f"More than one image input is named {name}.")
        for name in sorted(ambiguous)
    ]
    problems += [
        _problem(ProblemCode.SLOT_UNBOUND, name, f"Image input {name} has no reference bound.")
        for name in sorted(set(names) - ambiguous - bound)
    ]
    problems += [
        _problem(ProblemCode.BINDING_SLOT_UNKNOWN, slot, f"The workflow has no image input {slot}.")
        for slot in sorted(bound - set(names))
    ]
    return problems


def _workflow_problems(config: RunConfig, read: WorkflowRead, availability: NodeTypeAvailability) -> list[Problem]:
    workflow = _parse_workflow(read.document) if isinstance(read, WorkflowFound) else None
    if workflow is None:
        path = config.workflow.path
        return [_problem(ProblemCode.WORKFLOW_UNREADABLE, path, f"{path} is missing or not a UI-format workflow.")]
    return [
        *_link_problems(workflow),
        *_node_type_problems(workflow, availability),
        *_output_problems(workflow),
        *_slot_problems(config, workflow),
    ]


def _reference_problems(config: RunConfig, known: Collection[str]) -> list[Problem]:
    missing = sorted({b.reference_id for b in config.bindings if b.reference_id not in known})
    return [_problem(ProblemCode.REFERENCE_MISSING, ref, f"Reference {ref} does not exist.") for ref in missing]


async def assess(config: RunConfig, sources: CompletenessSources) -> Completeness:
    """Every missing or invalid piece of `config`, or none when it is complete."""
    read = await sources.read_workflow(config.workflow.path)
    availability = await sources.installed_node_types()
    references = await sources.reference_ids()
    problems = [
        *_workflow_problems(config, read, availability),
        *_reference_problems(config, references),
    ]
    return Completeness(problems=problems)
