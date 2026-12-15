"""Builders and fakes shared by the run config tests.

The complete config here is stated field by field, independent of the committed example, so a rule that read both
the same wrong way would still be caught.
"""

import asyncio
from collections.abc import Collection
from dataclasses import dataclass, field

from trellis_studio.completeness import (
    Completeness,
    CompletenessSources,
    NodeTypeAvailability,
    NodeTypesInstalled,
    ProblemCode,
    WorkflowFound,
    WorkflowNotFound,
    WorkflowRead,
    assess,
)
from trellis_studio.run_config import (
    BaselineOnly,
    Budget,
    Check,
    CheckKind,
    CheckScope,
    DetectionState,
    DetectionThreshold,
    Direction,
    Evaluation,
    EvidenceKind,
    ReferenceBinding,
    RunConfig,
    ScoreThreshold,
    WorkflowRef,
)

REFERENCE_ID = "a" * 32
WORKFLOW_PATH = "workflows/baseline.json"
INSTALLED = frozenset({"LoadImage", "SaveImage"})


def workflow_document() -> dict[str, object]:
    """A minimal UI-format workflow: one titled image input feeding one saved output."""
    return {
        "nodes": [
            {
                "id": 4,
                "type": "LoadImage",
                "title": "Structure",
                "inputs": [],
                "outputs": [{"name": "IMAGE", "type": "IMAGE", "links": [1]}],
            },
            {
                "id": 8,
                "type": "SaveImage",
                "inputs": [{"name": "images", "type": "IMAGE", "link": 1}],
                "outputs": [],
            },
        ],
        "links": [[1, 4, 0, 8, 0, "IMAGE"]],
    }


def prompt_check() -> Check:
    return Check(
        id="prompt-adherence",
        label="Follows the prompt",
        kind=CheckKind.REQUIRED,
        scope=CheckScope.PER_OUTPUT,
        measure="prompt_adherence",
        threshold=ScoreThreshold(value=0.7, direction=Direction.AT_LEAST),
        evidence=EvidenceKind.AXIS_SCORE,
    )


def no_watermark_check() -> Check:
    return Check(
        id="no-watermark",
        label="Has no watermark",
        kind=CheckKind.REQUIRED,
        scope=CheckScope.PER_OUTPUT,
        measure="watermark",
        threshold=DetectionThreshold(holds_when=DetectionState.ABSENT),
        evidence=EvidenceKind.DETECTION,
    )


def median_style_target() -> Check:
    return Check(
        id="style-median",
        label="Median style match",
        kind=CheckKind.OPTIONAL_TARGET,
        scope=CheckScope.AGGREGATE,
        measure="style_match",
        threshold=ScoreThreshold(value=0.6, direction=Direction.AT_LEAST),
        evidence=EvidenceKind.AXIS_SCORE,
    )


def complete_config() -> RunConfig:
    return RunConfig(
        workflow=WorkflowRef(path=WORKFLOW_PATH),
        bindings=[ReferenceBinding(reference_id=REFERENCE_ID, purpose="structure", slot="Structure")],
        intended_change=BaselineOnly(),
        evaluation=Evaluation(version="eval-1", checks=[prompt_check(), no_watermark_check(), median_style_target()]),
        budget=Budget(seeds=[11, 12], output_count=2),
    )


@dataclass
class FakeSources:
    workflows: dict[str, object] = field(default_factory=lambda: {WORKFLOW_PATH: workflow_document()})
    node_types: NodeTypeAvailability = NodeTypesInstalled(INSTALLED)
    references: Collection[str] = (REFERENCE_ID,)

    async def read_workflow(self, path: str) -> WorkflowRead:
        if path not in self.workflows:
            return WorkflowNotFound()
        return WorkflowFound(self.workflows[path])

    async def installed_node_types(self) -> NodeTypeAvailability:
        return self.node_types

    async def reference_ids(self) -> Collection[str]:
        return self.references


def judge(config: RunConfig, sources: CompletenessSources | None = None) -> Completeness:
    return asyncio.run(assess(config, sources or FakeSources()))


def named(result: Completeness) -> list[tuple[ProblemCode, str]]:
    """The problems as (code, subject), in a stable order, so a test states what is named and not how it is ordered."""
    return sorted(((problem.code, problem.subject) for problem in result.problems), key=lambda pair: (pair[0], pair[1]))
