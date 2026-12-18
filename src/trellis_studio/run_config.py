"""The run config contract: the Trellis proposal for one execution. `docs/model.md` owns its meaning.

A draft may be incomplete, so every piece the completeness rule names can be stated as missing here. Nothing in this
module judges completeness.
"""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Contract(BaseModel):
    """Unknown fields are refused, so a check can never quietly carry a weight or a threshold."""

    model_config = ConfigDict(extra="forbid")


class CheckKind(StrEnum):
    """What a check asks of the engine. A score axis is a preference the engine scores. A required or forbidden
    element is an explicit search constraint the engine judges and reports. An optional element is a preference: the
    engine reports its detection and makes no check of it."""

    SCORE_AXIS = "score_axis"
    REQUIRED_ELEMENT = "required_element"
    OPTIONAL_ELEMENT = "optional_element"
    FORBIDDEN_ELEMENT = "forbidden_element"


class Check(_Contract):
    """`measure` names the axis or element and is None while a draft has not stated it yet. Trellis sets no threshold
    and judges nothing: the engine reports each outcome."""

    id: str = Field(min_length=1)
    label: str
    kind: CheckKind
    measure: str | None = None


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


class Budget(_Contract):
    seeds: list[int] = Field(default_factory=list)
    output_count: int | None = None


class RunConfig(_Contract):
    format: Literal[1] = 1
    workflow: WorkflowRef
    bindings: list[ReferenceBinding] = Field(default_factory=list)
    intended_change: BaselineOnly
    evaluation: Evaluation
    budget: Budget
