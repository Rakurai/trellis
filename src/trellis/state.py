"""Derivation of the reported state from a run record and process liveness."""

from __future__ import annotations

from trellis.models import HaltClass, RunRecord, RunState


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
