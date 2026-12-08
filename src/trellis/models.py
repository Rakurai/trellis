"""Trellis-owned types for a run: its recorded state, progress and reported status."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

RunState = Literal["pending", "running", "halted", "stopped", "done"]
HaltClass = Literal["retryable", "needs-operator", "unclassified"]


class ProgressEvent(BaseModel):
    """One `clo optimize -o json` progress line from stderr. Unknown keys are ignored."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    run_id: str
    experiment_id: str | None
    phase: str
    message: str


class RunRecord(BaseModel):
    """The persisted record of one run. The only content is identifiers, pids, times and codes."""

    model_config = ConfigDict(frozen=True)

    run_id: str
    original_branch: str
    run_branch: str | None = None
    supervisor_pid: int
    clo_pid: int | None = None
    started_at: datetime
    ended_at: datetime | None = None
    state: RunState = "pending"
    exit_code: int | None = None
    halt_class: HaltClass | None = None
    reason: str | None = None
    stop_reason: str | None = None


class RunStatus(BaseModel):
    """What `status` reports: the derived state, the record, and the latest progress if any."""

    model_config = ConfigDict(frozen=True)

    run_id: str
    state: RunState
    halt_class: HaltClass | None
    reason: str | None
    original_branch: str
    run_branch: str | None
    progress: ProgressEvent | None
    record: RunRecord
