"""What the agent is shown of the studio's records: typed models holding identifiers, closed vocabularies and numbers.

Each model is built field by field from a record, never by removing keys from one, so a field added to a record later
reaches the agent only when it is added here on purpose.
"""

from pydantic import BaseModel, ConfigDict

from trellis_studio.references import ReferenceView
from trellis_studio.run_config import ReferenceBinding


class _Projection(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ReferenceListing(_Projection):
    """A reference as the agent sees it: which one and what kind of image."""

    id: str
    media_type: str

    @classmethod
    def of(cls, reference: ReferenceView) -> "ReferenceListing":
        return cls(id=reference.id, media_type=reference.media_type)


class BindingListing(_Projection):
    """A binding as the agent sees it: which reference feeds which slot, without the operator's purpose."""

    reference_id: str
    slot: str

    @classmethod
    def of(cls, binding: ReferenceBinding) -> "BindingListing":
        return cls(reference_id=binding.reference_id, slot=binding.slot)
