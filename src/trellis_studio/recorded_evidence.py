"""What the engine recorded about an attempt's checks and failure, as the engine states it.

These values travel from the engine adapter through retention into the attempt record, the attempt view and the
Studio Agent's reads. They are evidence beside Studio's own verdicts and never decide one. The vocabularies are the
engine's: a check's `status` is carried as written (the engine writes `passed`, `failed` or `unverified`).

An optional record the engine stated in a form this module does not know is named in an `unreadable` list beside the
output or run it belongs to, so it reads as stated and unusable, never as absent. It never affects an image or a score.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, JsonValue


class RecordedCheck(BaseModel):
    """One of an output's checks: its name, its status, and the reason the engine gave (`reason` is None when it gave
    none, as for a passed check)."""

    model_config = ConfigDict(frozen=True, strict=True)

    name: str
    status: str
    reason: str | None = None


class CheckSummary(BaseModel):
    """One check name across the run's outputs: its overall status and how many outputs passed, failed or were
    unverified."""

    model_config = ConfigDict(frozen=True, strict=True)

    status: str
    passed: int
    failed: int
    unverified: int


class RecordedFailure(BaseModel):
    """What the engine recorded about a failure or about unscored outputs. A status file states the failure's `phase`,
    `code`, `message` and `node_id`; a manifest states `phase` and `code` and its `prose`. A field the record does not
    state is None."""

    model_config = ConfigDict(frozen=True, strict=True)

    phase: str | None = None
    code: str | None = None
    message: str | None = None
    node_id: str | None = None
    prose: dict[str, JsonValue] | None = None


DetectionObservation = Literal["present", "absent", "not_judged"]

class RecordedMissingEvidence(BaseModel):
    """Evidence an output lacked: the `kind` of evidence and the `target` it was wanted for, as written."""

    model_config = ConfigDict(frozen=True, strict=True)

    kind: str
    target: str


class RecordedObservations(BaseModel):
    """What the engine recorded of one output beside its checks: the element-by-element `detections` observation
    (`present`, `absent` or `not_judged`, kept apart from the positive elements Studio qualifies on), the evidence the
    output lacked, and its numeric metrics. A field the record does not state is None; `[]` and `{}` are stated empty.
    `unreadable` names every optional record of the output, checks included, stated in a form not read."""

    model_config = ConfigDict(frozen=True, strict=True)

    detections: dict[str, DetectionObservation] | None = None
    missing_evidence: tuple[RecordedMissingEvidence, ...] | None = None
    metrics: dict[str, float] | None = None
    unreadable: tuple[str, ...] = ()
