"""What the agent is shown of the studio's records: typed models holding identifiers, closed vocabularies and numbers.

Each model is built field by field from a record, never by removing keys from one, so a field added to a record later
reaches the agent only when it is added here on purpose.
"""

from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, StringConstraints, TypeAdapter, ValidationError

from trellis_studio.attempt_store import AttemptState, SlotStatus
from trellis_studio.explanations import Explanation
from trellis_studio.qualification import Verdict
from trellis_studio.references import ReferenceView
from trellis_studio.run_config import ReferenceBinding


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


Identifier = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]+$", max_length=128)]
"""A name the studio generated or validated as an identifier. A value that is not one cannot be projected."""

_IDENTIFIER = TypeAdapter(Identifier)


def _conforms(value: str) -> bool:
    try:
        _IDENTIFIER.validate_python(value)
    except ValidationError:
        return False
    return True


def identifier_or(value: str, placeholder: str) -> str:
    """The value when it is an identifier, otherwise the positional placeholder, so nothing of it reaches the agent."""
    return value if _conforms(value) else placeholder


class ResultOutput(_Projection):
    slot_id: Identifier
    index: int
    status: SlotStatus


class ResultVerdict(_Projection):
    """One check judged in one slot, or in the aggregate when `slot_id` is null."""

    check_id: Identifier
    slot_id: Identifier | None
    verdict: Verdict
    score: float | None


class ResultBody(_Projection):
    evidence: Literal["placeholder", "unrecorded", "measured", "unjudged", "unfamiliar"]
    qualifies: bool
    outputs: list[ResultOutput]
    verdicts: list[ResultVerdict]


class ResultReading(_Projection):
    """What an attempt came to: its state, the closed code of a failed run, and its judged result."""

    kind: Literal["result"] = "result"
    attempt_id: Identifier
    state: AttemptState
    run_config_version: Identifier
    explanation: Explanation | None
    result: ResultBody | None


class MainRevisionListing(_Projection):
    number: int
    source_attempt: Identifier
    run_config_version: Identifier


class ReadyForkListing(_Projection):
    state: Literal["ready"] = "ready"
    fork_id: Identifier
    origin_attempt_id: Identifier
    run_config_version: Identifier
    created_at: AwareDatetime


class DamagedForkListing(_Projection):
    state: Literal["damaged"] = "damaged"
    fork_id: Identifier


ForkListing = ReadyForkListing | DamagedForkListing
