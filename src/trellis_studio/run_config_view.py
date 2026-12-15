"""The run config of the `integration` branch as baseline approval reads it, and why it cannot be approved yet.

The run config types are `trellis_studio.run_config` and the completeness rule is `trellis_studio.completeness`; this
module owns neither. It only finds a version to approve.

PROVISIONAL (slice 120): approval reads `run-config.json` at the root of the `integration` branch, as this feature
was built before the proposal's versions existed. The proposal's versions are commits on
`refs/trellis/proposal/integration` (docs/architecture.md), so a later task replaces `read_run_config` and the
version with them. Until then:

- a version is the latest commit on that branch touching `run-config.json` or the workflow it names, read from Git
  objects and never the working tree;
- the workflow inspector, not a node type source, says which node types are installed and whether ComfyUI can be
  asked, so the completeness rule is given the node types the workflow uses and the inspector's own problems are added;
- a reference exists when the project holds a plain file for it (`project_store.reference_exists`).
"""

import json
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import PurePosixPath

from pydantic import BaseModel, ValidationError

from trellis_studio.comfyui import WorkflowInspector
from trellis_studio.completeness import (
    NodeTypeAvailability,
    NodeTypesInstalled,
    WorkflowFound,
    WorkflowNotFound,
    WorkflowRead,
    assess,
)
from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.project_store import (
    INTEGRATION_BRANCH,
    HeldProject,
    branch_tip,
    latest_commit_touching,
    read_committed_file,
    reference_exists,
)
from trellis_studio.run_config import RunConfig

RUN_CONFIG_FILE = "run-config.json"
OUTPUT_CAPACITY_EXCEEDED = "output_capacity_exceeded"
INSPECTOR_PROBLEM = "workflow_invalid"


class RunConfigProblem(BaseModel):
    """One reason the version cannot be approved. `kind` is a completeness problem code or a capacity limit."""

    kind: str
    message: str


class RunConfigView(BaseModel):
    branch: str
    version: str
    complete: bool
    problems: list[RunConfigProblem]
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


def plain_path(path: str) -> str | None:
    """The path itself when it is a plain path inside the tree."""
    pure = PurePosixPath(path)
    if not path or pure.is_absolute() or ".." in pure.parts or "." in pure.parts:
        return None
    return path


@dataclass(frozen=True)
class CommittedRunConfig:
    """The branch's current run config as committed: its version, the workflow's committed bytes and the problems."""

    version: str
    config: RunConfig
    workflow: bytes | None
    problems: list[RunConfigProblem]


class _CommittedSources:
    """What the completeness rule reads from, taken from the committed tree at one revision of the branch."""

    def __init__(self, held: HeldProject, revision: str, references: list[str]) -> None:
        self._held = held
        self._revision = revision
        self._references = references
        self.workflow: bytes | None = None
        self._used_node_types: frozenset[str] = frozenset()

    async def read_workflow(self, path: str) -> WorkflowRead:
        plain = plain_path(path)
        content = await read_committed_file(self._held, self._revision, plain) if plain else None
        if content is None:
            return WorkflowNotFound()
        self.workflow = content
        try:
            document = json.loads(content)
        except ValueError:
            return WorkflowNotFound()
        nodes = document.get("nodes") if isinstance(document, dict) else None
        if isinstance(nodes, list):
            self._used_node_types = frozenset(
                node["type"] for node in nodes if isinstance(node, dict) and isinstance(node.get("type"), str)
            )
        return WorkflowFound(document)

    async def installed_node_types(self) -> NodeTypeAvailability:
        return NodeTypesInstalled(self._used_node_types)

    async def reference_ids(self) -> Collection[str]:
        return self._references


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
    workflow_file = plain_path(config.workflow.path)
    version = await latest_commit_touching(held, tip, [RUN_CONFIG_FILE, *([workflow_file] if workflow_file else [])])
    if version is None:
        raise AssertionError("A committed run config has a commit that touched it.")
    existing = [
        binding.reference_id for binding in config.bindings if await reference_exists(held, binding.reference_id)
    ]
    sources = _CommittedSources(held, tip, existing)
    completeness = await assess(config, sources)
    problems = [RunConfigProblem(kind=problem.code.value, message=problem.message) for problem in completeness.problems]
    if sources.workflow is not None:
        inspection = await inspector.inspect(sources.workflow)
        problems.extend(
            RunConfigProblem(kind=INSPECTOR_PROBLEM, message=f"The workflow is not valid: {found.detail}")
            for found in inspection.problems
        )
    return CommittedRunConfig(version, config, sources.workflow, problems)
