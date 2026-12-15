"""Where the Integration conversation stood when an attempt was approved, and the one place that reads it.

A17 (provisional): `docs/model.md` says "the tip of the thread when the operator approved" and names no identifier.
Entry ids are uuids and one agent entry grows while it streams, so an entry id cannot say how much of a reply was
there. The one measure that orders the thread and fixes a prefix of its append-only turn log is the count of its
records, which is `ThreadView.revision`. The position is that count, and 0 records is `empty`. No field is added to
the thread. Nothing else in Studio knows this reading.
"""

from typing import Annotated, Literal, Protocol

from pydantic import BaseModel, Field


class UnknownPosition(BaseModel):
    """An attempt recorded before positions existed; nothing is guessed for it."""

    kind: Literal["unknown"] = "unknown"


class EmptyPosition(BaseModel):
    """The thread had no record at all, which is a position and is not unknown."""

    kind: Literal["empty"] = "empty"


class RevisionPosition(BaseModel):
    """The thread had `revision` turn log records."""

    kind: Literal["at_revision"] = "at_revision"
    revision: int


ConversationPosition = Annotated[UnknownPosition | EmptyPosition | RevisionPosition, Field(discriminator="kind")]


class RecordCounted(Protocol):
    async def record_count(self) -> int: ...


async def conversation_position(thread: RecordCounted) -> EmptyPosition | RevisionPosition:
    """The thread's position now; raises the thread's own error when it cannot be read."""
    count = await thread.record_count()
    return EmptyPosition() if count == 0 else RevisionPosition(revision=count)
