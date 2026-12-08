"""Trellis-owned types for a run: its recorded state, progress and reported status."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

RunState = Literal["pending", "running", "halted", "stopped", "done"]
HaltClass = Literal["retryable", "needs-operator", "unclassified"]
StatusClass = Literal["2xx", "3xx", "4xx", "5xx"]
CheckResource = Literal["comfyui", "local", "frontier"]
CheckReason = Literal[
    "unreachable",
    "timeout",
    "unhealthy",
    "rejected-key",
    "unexpected-status",
    "key-unset",
    "invalid-request",
    "config-missing",
    "config-malformed",
]


class ProgressEvent(BaseModel):
    """One `clo optimize -o json` progress line from stderr. Unknown keys are ignored."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    run_id: str
    experiment_id: str | None
    phase: str
    message: str


class CloError(BaseModel):
    """The `{"code", "message", "details"}` error object `clo -o json` writes last on stderr.

    Unknown keys are ignored. `message` is shown as `clo` wrote it and never logged.
    """

    model_config = ConfigDict(frozen=True, extra="ignore")

    code: str
    message: str


class ClearedLock(BaseModel):
    """A stale target lock that a launch cleared. `run_id` is None for a lock that named no run."""

    model_config = ConfigDict(frozen=True)

    run_id: str | None


class ScaffoldReport(BaseModel):
    """The result of `clo scaffold-check -o json`. `code` is set when `clo` reported an error object instead of a report."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    valid: bool
    errors: tuple[str, ...]
    code: str | None = None


class RunScan(BaseModel):
    """The result of reading every run record: the latest run and the files that were skipped."""

    model_config = ConfigDict(frozen=True)

    latest_run_id: str | None
    skipped_records: tuple[str, ...]


class RunRecord(BaseModel):
    """The persisted record of one run. The only content is identifiers, pids, times and codes."""

    model_config = ConfigDict(frozen=True)

    run_id: str
    original_branch: str
    run_branch: str | None = None
    supervisor_pid: int
    supervisor_proc_start: str | None = None
    clo_pid: int | None = None
    clo_proc_start: str | None = None
    started_at: datetime
    ended_at: datetime | None = None
    state: RunState = "pending"
    exit_code: int | None = None
    halt_code: str | None = None
    halt_class: HaltClass | None = None
    reason: str | None = None
    stop_reason: str | None = None
    previous_run_id: str | None = None
    cleared_lock: ClearedLock | None = None
    skipped_records: tuple[str, ...] = ()


class RunStatus(BaseModel):
    """What `status` reports: the derived state, the record, and the latest progress if any.

    `halt_message` is `clo`'s own message, read from the captured stderr when the status is
    built and never stored in the record. It is for the local operator's display only.
    """

    model_config = ConfigDict(frozen=True)

    run_id: str
    state: RunState
    halt_code: str | None
    halt_class: HaltClass | None
    reason: str | None
    original_branch: str
    run_branch: str | None
    progress: ProgressEvent | None
    record: RunRecord
    skipped_records: tuple[str, ...] = ()
    halt_message: str | None = None


class CheckResult(BaseModel):
    """The outcome of checking one resource. All five fields are always serialized.

    `variable` names the environment variable of an unset key; it is never the key's value.
    """

    model_config = ConfigDict(frozen=True)

    resource: CheckResource
    status: Literal["ok", "failed"]
    reason: CheckReason | None = None
    http_status_class: StatusClass | None = None
    variable: str | None = None

    @model_validator(mode="after")
    def _reason_matches_status(self) -> CheckResult:
        if self.status == "ok" and self.reason is not None:
            raise ValueError("an ok result has no reason")
        if self.status == "failed" and self.reason is None:
            raise ValueError("a failed result needs a reason")
        return self


class CheckReport(BaseModel):
    """The results of checking every resource."""

    model_config = ConfigDict(frozen=True)

    results: tuple[CheckResult, ...]

    @property
    def ok(self) -> bool:
        return all(result.status == "ok" for result in self.results)
