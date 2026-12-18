"""What the agent is shown of the studio's records: typed models built field by field from the records themselves.

Recorded text, labels, names and numbers are carried exactly as stored. A field reaches the agent when it is added here
on purpose, and an optional record the engine stated appears only where it stated one.
"""

from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from trellis_studio.approval import ErrorDetailsView
from trellis_studio.attempt_store import AttemptState, SlotStatus
from trellis_studio.explanations import Explanation
from trellis_studio.qualification import Verdict
from trellis_studio.recorded_evidence import (
    CheckSummary,
    DetectionObservation,
    RecordedCheck,
    RecordedMissingEvidence,
)
from trellis_studio.references import ReferenceView
from trellis_studio.run_config import ReferenceBinding, Threshold


class _Projection(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ReferenceListing(_Projection):
    """A reference as the agent sees it: which one, what the operator wrote it is for, its file and its media type."""

    id: str
    purpose: str
    filename: str
    media_type: str

    @classmethod
    def of(cls, reference: ReferenceView) -> "ReferenceListing":
        return cls(
            id=reference.id,
            purpose=reference.purpose,
            filename=reference.filename,
            media_type=reference.media_type,
        )


class BindingListing(_Projection):
    """A binding as the agent sees it: which reference feeds which slot, and the purpose the operator gave it."""

    reference_id: str
    purpose: str
    slot: str

    @classmethod
    def of(cls, binding: ReferenceBinding) -> "BindingListing":
        return cls(reference_id=binding.reference_id, purpose=binding.purpose, slot=binding.slot)


StoredIdentifier = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]+$", max_length=128)]
"""The shape of an identifier the studio generated for a fork, its origin attempt and its run config version."""


class AvailableImage(_Projection):
    """A retained image `read_image` returns for this attempt and slot."""

    state: Literal["available"] = "available"
    attempt_id: str
    slot_id: str


class UnavailableImage(_Projection):
    state: Literal["unavailable"] = "unavailable"


OutputImage = AvailableImage | UnavailableImage


class ReadDetection(_Projection):
    element: str
    evidence: str


class ResultOutput(_Projection):
    """One output slot of an attempt. `scores`, `detections` and `checks` are None where the slot has no record of any.
    The remaining fields are the engine's optional observations, present only where it stated them."""

    slot_id: str
    index: int
    status: SlotStatus
    scores: dict[str, float] | None
    detections: list[ReadDetection] | None
    checks: list[RecordedCheck] | None
    image: OutputImage
    recorded_detections: dict[str, DetectionObservation] | None = Field(default=None, exclude_if=lambda v: v is None)
    missing_evidence: list[RecordedMissingEvidence] | None = Field(default=None, exclude_if=lambda v: v is None)
    metrics: dict[str, float] | None = Field(default=None, exclude_if=lambda v: v is None)
    unreadable_evidence: list[str] = Field(default_factory=list, exclude_if=lambda names: not names)


class ResultVerdict(_Projection):
    """One check judged in one slot, or in the aggregate when `slot_id` is null."""

    check_id: str
    label: str
    kind: Literal["required", "optional"]
    scope: Literal["per_output", "aggregate"]
    measure: str | None
    threshold: Threshold | None
    slot_id: str | None
    verdict: Verdict
    score: float | None


class ResultBody(_Projection):
    evidence: Literal["placeholder", "unrecorded", "measured", "unjudged", "unfamiliar"]
    qualifies: bool
    aggregates: dict[str, float] | None
    checks: dict[str, CheckSummary]
    outputs: list[ResultOutput]
    verdicts: list[ResultVerdict]
    unreadable_evidence: list[str] = Field(default_factory=list, exclude_if=lambda names: not names)


class ResultReading(_Projection):
    """What an attempt came to: its state, the closed code of a failed run in words, what the engine recorded of the
    failure, and its judged result."""

    kind: Literal["result"] = "result"
    attempt_id: str
    state: AttemptState
    run_config_version: str
    explanation: Explanation | None
    explanation_text: str | None
    error_details: ErrorDetailsView
    result: ResultBody | None


class MainRevisionListing(_Projection):
    number: int
    source_attempt: str
    run_config_version: str


class RevisionVerdict(_Projection):
    check_id: str
    label: str
    kind: Literal["required", "optional"]
    scope: Literal["per_output", "aggregate"]
    slot_id: str | None
    verdict: Verdict


class RevisionOutput(_Projection):
    slot_id: str
    index: int
    status: SlotStatus
    scores: dict[str, float] | None
    detections: list[ReadDetection] | None
    image: OutputImage


class RevisionReading(_Projection):
    """One Main revision as its commit recorded it."""

    kind: Literal["revision"] = "revision"
    number: int
    source_attempt: str
    run_config_version: str
    evaluation_version: str
    verdicts: list[RevisionVerdict]
    outputs: list[RevisionOutput]
    aggregates: dict[str, float] | None


class ReadyForkListing(_Projection):
    state: Literal["ready"] = "ready"
    fork_id: StoredIdentifier
    title: str
    origin_attempt_id: StoredIdentifier
    run_config_version: StoredIdentifier
    created_at: AwareDatetime


class DamagedForkListing(_Projection):
    state: Literal["damaged"] = "damaged"
    fork_id: str


ForkListing = ReadyForkListing | DamagedForkListing
