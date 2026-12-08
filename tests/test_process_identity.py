"""A recorded pid is trusted only while the process holding it is the one that was recorded."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from helpers import status_when

from trellis import procident, runstore
from trellis.models import RunRecord
from trellis.operations import get_status, start_run, stop_run

NOT_ITS_START = "Thu Jan  1 00:00:00 1970"


@pytest.fixture
def unrelated() -> Iterator[subprocess.Popen[bytes]]:
    """A live process in its own session and group, as a recycled pid's new owner might be."""
    proc = subprocess.Popen(["sleep", "300"], start_new_session=True)
    yield proc
    proc.kill()
    proc.wait()


def record_naming(pid: int, *, run_id: str = "20260101T000000-aaaaaa") -> RunRecord:
    return RunRecord(
        run_id=run_id,
        original_branch="trunk",
        supervisor_pid=pid,
        supervisor_proc_start=NOT_ITS_START,
        clo_pid=pid,
        clo_proc_start=NOT_ITS_START,
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        state="running",
    )


def test_a_process_has_a_stable_start_marker_and_a_missing_one_has_none() -> None:
    mine = procident.start_marker(os.getpid())
    assert mine
    assert procident.start_marker(os.getpid()) == mine
    assert procident.start_marker(2**22 + 12345) is None


def test_check_tells_the_recorded_process_from_another_one_and_from_none(
    unrelated: subprocess.Popen[bytes],
) -> None:
    marker = procident.start_marker(unrelated.pid)
    assert marker is not None

    assert procident.check(unrelated.pid, marker) == "verified"
    assert procident.check(unrelated.pid, NOT_ITS_START) == "other"
    assert procident.check(unrelated.pid, None) == "unverifiable"
    assert procident.check(2**22 + 12345, marker) == "gone"


def test_a_started_run_records_the_identity_of_both_of_its_processes(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    record = start_run(target)
    live = status_when(target, lambda s: s.record.clo_pid is not None)

    assert record.supervisor_proc_start
    assert procident.check(record.supervisor_pid, record.supervisor_proc_start) == "verified"
    assert live.record.clo_pid is not None
    assert live.record.clo_proc_start
    assert procident.check(live.record.clo_pid, live.record.clo_proc_start) == "verified"


def test_a_supervisor_pid_now_held_by_another_process_reads_as_lost(
    target: Path, unrelated: subprocess.Popen[bytes]
) -> None:
    runstore.write_record(target, record_naming(unrelated.pid))
    runstore.acquire_lock(target, "20260101T000000-aaaaaa")

    status = get_status(target)

    assert status is not None
    assert status.state == "halted"
    assert status.reason == "supervisor lost"


def test_stop_signals_neither_pid_when_another_process_now_holds_them(
    target: Path, unrelated: subprocess.Popen[bytes]
) -> None:
    run_id = "20260101T000000-aaaaaa"
    runstore.write_record(target, record_naming(unrelated.pid, run_id=run_id))
    runstore.acquire_lock(target, run_id)

    stopped = stop_run(target, term_timeout=0.5)

    assert stopped.state == "stopped"
    assert unrelated.poll() is None
    assert runstore.read_lock_holder(target) is None
