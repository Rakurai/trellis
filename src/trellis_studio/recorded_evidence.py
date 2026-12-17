"""What the engine recorded about an attempt's checks and failure, as the engine states it.

These values travel from the engine adapter through retention into the attempt record, the attempt view and the
Studio Agent's reads. They are evidence beside Studio's own verdicts and never decide one. The vocabularies are the
engine's: a check's `status` is carried as written (the engine writes `passed`, `failed` or `unverified`).
"""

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
