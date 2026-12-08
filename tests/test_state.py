"""State derivation is pure policy: tested with visible inputs."""

from datetime import UTC, datetime

import pytest

from trellis.models import RunRecord, RunState
from trellis.state import derive_state


def record(state: RunState, **fields: object) -> RunRecord:
    return RunRecord(
        run_id="20261208T120000-abc123",
        original_branch="trunk",
        supervisor_pid=4242,
        started_at=datetime(2026, 12, 8, 12, 0, tzinfo=UTC),
        state=state,
        **fields,  # type: ignore[arg-type]  # test helper passes optional fields through
    )


@pytest.mark.parametrize("recorded", ["pending", "running"])
def test_live_supervisor_reports_the_recorded_state(recorded: RunState) -> None:
    assert derive_state(record(recorded), supervisor_alive=True) == (recorded, None, None)


@pytest.mark.parametrize("recorded", ["pending", "running"])
def test_missing_supervisor_reads_as_halted_unclassified(recorded: RunState) -> None:
    assert derive_state(record(recorded), supervisor_alive=False) == (
        "halted",
        "unclassified",
        "supervisor lost",
    )


@pytest.mark.parametrize("recorded", ["halted", "stopped", "done"])
def test_terminal_records_report_as_recorded_whether_or_not_a_process_exists(
    recorded: RunState,
) -> None:
    rec = record(recorded, halt_class="unclassified", reason="clo exited with code 2")
    expected = (recorded, "unclassified", "clo exited with code 2")
    assert derive_state(rec, supervisor_alive=False) == expected
    assert derive_state(rec, supervisor_alive=True) == expected
