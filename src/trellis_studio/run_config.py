"""The run config as the baseline-execution slice reads it, and what makes it complete.

PROVISIONAL. The proposal feature's run config types are not merged, so every choice here is an assumption from
docs/model.md to reconcile with them, not a settled decision:

- the run config is `run-config.json` at the root of the `integration` branch and its `workflow` names a file in the
  same tree;
- a version is the latest commit on that branch touching either file, read from Git objects and never the working tree;
- only the fields this slice reads are modeled (intended change and constraints are not), and any part a draft has not
  filled in is absent and becomes a named problem, never an invented default.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from trellis_studio.comfyui import WorkflowInspection, WorkflowInspector
from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.project_store import (
    INTEGRATION_BRANCH,
    HeldProject,
    branch_tip,
    latest_commit_touching,
    read_committed_file,
    reference_exists,
)

RUN_CONFIG_FILE = "run-config.json"


class ProblemKind(StrEnum):
    WORKFLOW_INVALID = "workflow_invalid"
    IMAGE_SLOT_UNBOUND = "image_slot_unbound"
    REFERENCE_MISSING = "reference_missing"
    SEEDS_MISSING = "seeds_missing"
    OUTPUT_COUNT_MISSING = "output_count_missing"
    REQUIRED_CHECK_MISSING = "required_check_missing"
    REQUIRED_CHECK_UNDERSPECIFIED = "required_check_underspecified"
    OUTPUT_CAPACITY_EXCEEDED = "output_capacity_exceeded"


class Problem(BaseModel):
    kind: ProblemKind
    message: str


class ReferenceBinding(BaseModel):
    reference: str
    purpose: str
    slot: str


class ScoreThreshold(BaseModel):
    """The score form: the check holds at this score on its axis."""

    model_config = ConfigDict(extra="forbid")

    direction: Literal["at_least", "at_most"]
    value: float


class DetectionThreshold(BaseModel):
    """The detection form: the check holds when the named element is in this state."""

    model_config = ConfigDict(extra="forbid")

    state: Literal["absent", "present"]


Threshold = ScoreThreshold | DetectionThreshold


class Check(BaseModel):
    id: str
    label: str
    kind: Literal["required", "optional"]
    scope: Literal["per_output", "aggregate"]
    measure: str
    threshold: Threshold | None = None


class Evaluation(BaseModel):
    version: str
    checks: list[Check] = []


class Budget(BaseModel):
    seeds: list[int] = []
    output_count: int | None = None


class RunConfig(BaseModel):
    workflow: str | None = None
    reference_bindings: list[ReferenceBinding] = []
    evaluation: Evaluation | None = None
    budget: Budget | None = None

    @property
    def output_count(self) -> int | None:
        return self.budget.output_count if self.budget else None


class RunConfigView(BaseModel):
    branch: str
    version: str
    complete: bool
    problems: list[Problem]
    render_count: int | None
    can_approve: bool
    attempt_id: str | None


def parse_run_config(content: bytes) -> RunConfig:
    try:
        return RunConfig.model_validate_json(content)
    except ValidationError as error:
        raise StudioError(
            ErrorKind.RUN_CONFIG_INVALID,
            f"{RUN_CONFIG_FILE} on the {INTEGRATION_BRANCH} branch is not a readable run config "
            f"({error.error_count()} problem{'s' if error.error_count() != 1 else ''}). "
            "Restore it from the project's history, or correct it.",
        ) from error


def workflow_path(config: RunConfig) -> str | None:
    """The workflow file the config names, when it names a plain path inside the tree."""
    if not config.workflow:
        return None
    path = PurePosixPath(config.workflow)
    if path.is_absolute() or ".." in path.parts or "." in path.parts:
        return None
    return config.workflow


def assess_completeness(
    config: RunConfig,
    inspection: WorkflowInspection | None,
    existing_references: Iterable[str],
) -> list[Problem]:
    """Every reason the config is not complete, per docs/model.md. `inspection` is None when no workflow was read."""
    problems: list[Problem] = []
    if inspection is None:
        named = f" ({config.workflow})" if config.workflow else ""
        problems.append(
            Problem(
                kind=ProblemKind.WORKFLOW_INVALID,
                message=f"The run config does not name a workflow file that can be read{named}.",
            )
        )
    else:
        problems.extend(
            Problem(kind=ProblemKind.WORKFLOW_INVALID, message=f"The workflow is not valid: {found.detail}")
            for found in inspection.problems
        )
        bound = {binding.slot for binding in config.reference_bindings}
        problems.extend(
            Problem(
                kind=ProblemKind.IMAGE_SLOT_UNBOUND,
                message=f"The workflow's image input {slot} has no reference bound to it.",
            )
            for slot in sorted(inspection.image_slots - bound)
        )
    existing = set(existing_references)
    problems.extend(
        Problem(
            kind=ProblemKind.REFERENCE_MISSING,
            message=f"The reference {binding.reference} bound to {binding.slot} does not exist in the project.",
        )
        for binding in config.reference_bindings
        if binding.reference not in existing
    )
    if config.budget is None or not config.budget.seeds:
        problems.append(Problem(kind=ProblemKind.SEEDS_MISSING, message="No seeds are declared."))
    if config.output_count is None or config.output_count < 1:
        problems.append(
            Problem(kind=ProblemKind.OUTPUT_COUNT_MISSING, message="The output count is not declared as at least 1.")
        )
    required = [check for check in config.evaluation.checks if check.kind == "required"] if config.evaluation else []
    if not required:
        problems.append(
            Problem(kind=ProblemKind.REQUIRED_CHECK_MISSING, message="There is no required check in the evaluation.")
        )
    problems.extend(
        Problem(
            kind=ProblemKind.REQUIRED_CHECK_UNDERSPECIFIED,
            message=f"The required check {check.id} has no threshold.",
        )
        for check in required
        if check.threshold is None
    )
    return problems


@dataclass(frozen=True)
class CommittedRunConfig:
    """The branch's current run config as committed: its version, the workflow's committed bytes and the problems."""

    version: str
    config: RunConfig
    workflow: bytes | None
    problems: list[Problem]


async def read_run_config(held: HeldProject, inspector: WorkflowInspector) -> CommittedRunConfig:
    """Read the branch's current run config from Git objects and assess its completeness."""
    tip = await branch_tip(held)
    content = await read_committed_file(held, tip, RUN_CONFIG_FILE) if tip else None
    if tip is None or content is None:
        raise StudioError(
            ErrorKind.RUN_CONFIG_MISSING,
            f"The {INTEGRATION_BRANCH} branch has no {RUN_CONFIG_FILE} yet.",
        )
    config = parse_run_config(content)
    workflow_file = workflow_path(config)
    workflow = await read_committed_file(held, tip, workflow_file) if workflow_file else None
    version = await latest_commit_touching(held, tip, [RUN_CONFIG_FILE, *([workflow_file] if workflow_file else [])])
    if version is None:
        raise AssertionError("A committed run config has a commit that touched it.")
    inspection = await inspector.inspect(workflow) if workflow is not None else None
    existing = [
        binding.reference for binding in config.reference_bindings if await reference_exists(held, binding.reference)
    ]
    return CommittedRunConfig(version, config, workflow, assess_completeness(config, inspection, existing))
