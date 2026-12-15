"""The run config contract: the Trellis proposal for one execution. `docs/model.md` owns its meaning.

A draft may be incomplete, so every piece the completeness rule names can be stated as missing here. Nothing in this
module judges completeness.
"""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class _Contract(BaseModel):
    """Unknown fields are refused, so a check can never quietly carry a weight."""

    model_config = ConfigDict(extra="forbid")


class CheckKind(StrEnum):
    REQUIRED = "required"
    OPTIONAL_TARGET = "optional_target"


class CheckScope(StrEnum):
    PER_OUTPUT = "per_output"
    AGGREGATE = "aggregate"


class EvidenceKind(StrEnum):
    AXIS_SCORE = "axis_score"
    DETECTION = "detection"


class Direction(StrEnum):
    AT_LEAST = "at_least"
    AT_MOST = "at_most"


class DetectionState(StrEnum):
    PRESENT = "present"
    ABSENT = "absent"


class ScoreThreshold(_Contract):
    """Holds when the measured score is on the stated side of `value`."""

    kind: Literal["score"] = "score"
    value: float = Field(allow_inf_nan=False)
    direction: Direction


class DetectionThreshold(_Contract):
    """Holds when the detection is in the stated state. A forbidden element holds when it is absent."""

    kind: Literal["detection"] = "detection"
    holds_when: DetectionState


Threshold = Annotated[ScoreThreshold | DetectionThreshold, Field(discriminator="kind")]


class Check(_Contract):
    """`measure`, `threshold` and `evidence` are None while a draft has not stated them yet."""

    id: str = Field(min_length=1)
    label: str
    kind: CheckKind
    scope: CheckScope
    measure: str | None = None
    threshold: Threshold | None = None
    evidence: EvidenceKind | None = None


class Evaluation(_Contract):
    version: str = Field(min_length=1)
    checks: list[Check]


class WorkflowRef(_Contract):
    """A UI-format ComfyUI workflow file, as a POSIX path relative to the project repository root."""

    path: str = Field(min_length=1)


class ReferenceBinding(_Contract):
    reference_id: str
    purpose: str
    slot: str


class BaselineOnly(_Contract):
    """The starting workflow runs as written, with no optimization iterations."""

    kind: Literal["baseline_only"] = "baseline_only"


IntendedChange = BaselineOnly


class Budget(_Contract):
    seeds: list[int] = Field(default_factory=list)
    output_count: int | None = None


class RunConfig(_Contract):
    format: Literal[1] = 1
    workflow: WorkflowRef
    bindings: list[ReferenceBinding] = Field(default_factory=list)
    intended_change: IntendedChange
    evaluation: Evaluation
    budget: Budget
    constraints: list[str] = Field(default_factory=list)
