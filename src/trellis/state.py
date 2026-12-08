"""Derivation of the reported state from a run record and process liveness."""

from __future__ import annotations

from datetime import UTC, datetime

from trellis.clo import classify_halt
from trellis.models import CloError, HaltClass, RunRecord, RunState


def derive_state(
    record: RunRecord, *, supervisor_alive: bool
) -> tuple[RunState, HaltClass | None, str | None]:
    """Return the state, halt class and reason to report for a record.

    A record that says `pending` or `running` with no live supervisor reads as `halted`,
    class `unclassified`, reason "supervisor lost". Any other record reports as recorded.
    """
    if record.state in ("pending", "running") and not supervisor_alive:
        return "halted", "unclassified", "supervisor lost"
    return record.state, record.halt_class, record.reason


def halted_record(record: RunRecord, exit_code: int | None, error: CloError | None) -> RunRecord:
    """Return `record` as halted, with the code, class and a fixed Trellis phrase as the reason.

    The reason is `clo reported <code>` for a `clo` error object and `clo exited with code <n>`
    otherwise. `clo`'s own message is never copied into the record.
    """
    reason = f"clo reported {error.code}" if error else f"clo exited with code {exit_code}"
    return record.model_copy(
        update={
            "state": "halted",
            "exit_code": exit_code,
            "halt_code": error.code if error else None,
            "halt_class": classify_halt(error.code if error else None),
            "reason": reason,
            "ended_at": datetime.now(UTC),
        }
    )
