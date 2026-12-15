"""The run config view of the current proposal version, and why it cannot be approved yet.

The run config types are `trellis_studio.run_config`, the completeness rule is `trellis_studio.completeness` and the
versions are `trellis_studio.proposal`; this module owns none of them. It only shapes what approval shows.
"""

from pydantic import BaseModel

OUTPUT_CAPACITY_EXCEEDED = "output_capacity_exceeded"


class RunConfigProblem(BaseModel):
    """One reason the version cannot be approved. `kind` is a completeness problem code or a capacity limit."""

    kind: str
    message: str


class AttemptRef(BaseModel):
    attempt_id: str
    link: str


class RunConfigView(BaseModel):
    branch: str
    version: str
    complete: bool
    problems: list[RunConfigProblem]
    render_count: int | None
    can_approve: bool
    attempt_id: str | None  # the latest attempt of the version
    attempts: list[AttemptRef]  # every attempt of the version, oldest first
    can_run_again: bool
