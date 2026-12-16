"""The completeness rule for a run config (`docs/model.md`, "Completeness")."""

from collections.abc import Collection
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel, computed_field

from trellis_studio.run_config import (
    Check,
    CheckKind,
    CheckScope,
    DetectionThreshold,
    EvidenceKind,
    RunConfig,
    ScoreThreshold,
)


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
    """The provider could not say which node types are installed. It is never read as none installed.

    `reason` says why, in words safe to show; without one the problem reports that no source is configured.
    """

    reason: str | None = None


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


def is_ui_workflow(document: object) -> bool:
    """Whether `document` is a UI-format workflow, the only format the rule and a saved proposal accept."""
    return _parse_workflow(document) is not None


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
        message = availability.reason or (
            "No source of installed node types is configured, so this version cannot be checked against them."
        )
        return [_problem(ProblemCode.NODE_TYPES_UNAVAILABLE, "node types", message)]
    used = {node["type"] for node in workflow.nodes if isinstance(node.get("type"), str)}
    return [
        _problem(ProblemCode.NODE_TYPE_NOT_INSTALLED, str(missing), f"Node type {missing} is not installed.")
        for missing in sorted(str(t) for t in used if t not in availability.types)
    ]


def _output_problems(workflow: _Workflow) -> list[Problem]:
    if any(node.get("type") == _OUTPUT_TYPE for node in workflow.nodes):
        return []
    return [_problem(ProblemCode.NO_OUTPUT_NODE, "workflow", "The workflow has no SaveImage node.")]


def image_slot_names(document: object) -> list[str]:
    """The names the rule gives a UI-format workflow's image input slots, in node order and with any repeats."""
    workflow = _parse_workflow(document)
    return _slot_names(workflow) if workflow is not None else []


@dataclass(frozen=True)
class ImageSlot:
    """An image input slot of a UI-format workflow: the name the rule gives it and the id of its node."""

    name: str
    node_id: str


def image_slots(document: object) -> list[ImageSlot]:
    """The image input slots of a UI-format workflow with their node ids, in node order and with any repeats."""
    workflow = _parse_workflow(document)
    return _image_slots(workflow) if workflow is not None else []


def _image_slots(workflow: _Workflow) -> list[ImageSlot]:
    slots: list[ImageSlot] = []
    for node in workflow.nodes:
        if node.get("type") not in _IMAGE_SLOT_TYPES:
            continue
        title = node.get("title")
        name = title.strip() if isinstance(title, str) and title.strip() else f"{node['type']} {node.get('id')}"
        slots.append(ImageSlot(name, str(node.get("id"))))
    return slots


def _slot_names(workflow: _Workflow) -> list[str]:
    return [slot.name for slot in _image_slots(workflow)]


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


def _budget_problems(config: RunConfig) -> list[Problem]:
    problems: list[Problem] = []
    if not config.budget.seeds:
        problems.append(_problem(ProblemCode.SEEDS_MISSING, "seeds", "No seeds are stated."))
    if not _output_count_valid(config):
        problems.append(
            _problem(ProblemCode.OUTPUT_COUNT_INVALID, "output count", "The output count must be at least one.")
        )
    return problems


def _output_count_valid(config: RunConfig) -> bool:
    count = config.budget.output_count
    return count is not None and count >= 1


def _missing_pieces(check: Check) -> list[str]:
    pieces = {
        "measure": check.measure is not None and bool(check.measure.strip()),
        "threshold": check.threshold is not None,
        "evidence": check.evidence is not None,
    }
    return [name for name, stated in pieces.items() if not stated]


def _evidence_consistent(check: Check) -> bool:
    match check.threshold, check.evidence:
        case ScoreThreshold(), evidence if evidence is not None:
            return evidence == EvidenceKind.AXIS_SCORE
        case DetectionThreshold(), evidence if evidence is not None:
            return evidence == EvidenceKind.DETECTION
        case _:
            return True


def _scores_outputs(check: Check) -> bool:
    return check.scope == CheckScope.PER_OUTPUT and not _missing_pieces(check) and _evidence_consistent(check)


def _check_problems(config: RunConfig) -> list[Problem]:
    checks = config.evaluation.checks
    problems: list[Problem] = []
    if not any(check.kind == CheckKind.REQUIRED for check in checks):
        problems.append(_problem(ProblemCode.NO_REQUIRED_CHECK, "evaluation", "No check is required."))
    ids = [check.id for check in checks]
    problems += [
        _problem(ProblemCode.CHECK_ID_DUPLICATE, check_id, f"More than one check is named {check_id}.")
        for check_id in sorted({i for i in ids if ids.count(i) > 1})
    ]
    for check in checks:
        if check.kind == CheckKind.REQUIRED:
            problems += [
                _problem(ProblemCode.CHECK_UNDERSPECIFIED, f"{check.id}.{piece}", f"Check {check.id} lacks {piece}.")
                for piece in _missing_pieces(check)
            ]
        if not _evidence_consistent(check):
            message = f"Check {check.id} threshold and evidence differ."
            problems.append(_problem(ProblemCode.CHECK_EVIDENCE_MISMATCH, check.id, message))
    return problems


def _unscored_output_problems(config: RunConfig) -> list[Problem]:
    count = config.budget.output_count
    if count is None or not _output_count_valid(config):
        return []
    if any(_scores_outputs(check) for check in config.evaluation.checks):
        return []
    return [
        _problem(ProblemCode.OUTPUT_UNSCORED, str(slot), f"Output {slot} is not scored.")
        for slot in range(1, count + 1)
    ]


async def assess(config: RunConfig, sources: CompletenessSources) -> Completeness:
    """Every missing or invalid piece of `config`, or none when it is complete."""
    read = await sources.read_workflow(config.workflow.path)
    availability = await sources.installed_node_types()
    references = await sources.reference_ids()
    problems = [
        *_workflow_problems(config, read, availability),
        *_reference_problems(config, references),
        *_budget_problems(config),
        *_check_problems(config),
        *_unscored_output_problems(config),
    ]
    return Completeness(problems=problems)
