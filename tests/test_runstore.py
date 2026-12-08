"""Run store: record round trip, git exclusion, the target lock and the stop marker."""

from __future__ import annotations

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import Barrier

import pytest

from trellis import runstore
from trellis.errors import LockHeldError, TargetError
from trellis.models import ClearedLock, RunRecord


def make_record(run_id: str, pid: int) -> RunRecord:
    return RunRecord(
        run_id=run_id,
        original_branch="trunk",
        supervisor_pid=pid,
        started_at=datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
    )


def dead_pid() -> int:
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def test_record_round_trips_and_absence_is_none(tmp_path: Path) -> None:
    assert runstore.read_record(tmp_path, "r1") is None
    record = make_record("r1", 123).model_copy(update={"state": "running", "clo_pid": 7})
    runstore.write_record(tmp_path, record)
    assert runstore.read_record(tmp_path, "r1") == record
    runstore.write_record(tmp_path, record.model_copy(update={"state": "done", "exit_code": 0}))
    updated = runstore.read_record(tmp_path, "r1")
    assert updated is not None
    assert (updated.state, updated.exit_code) == ("done", 0)
    assert list(runstore.runs_dir(tmp_path).glob("*.tmp")) == []


def test_malformed_record_is_a_failure_not_absence(tmp_path: Path) -> None:
    runstore.runs_dir(tmp_path).mkdir(parents=True)
    runstore.record_path(tmp_path, "bad").write_text("{not json")
    with pytest.raises(ValueError):
        runstore.read_record(tmp_path, "bad")


def test_latest_run_is_the_last_started(tmp_path: Path) -> None:
    assert runstore.latest_run_id(tmp_path) is None
    for run_id in ("20260101T000000-aaaaaa", "20260301T000000-bbbbbb", "20260201T000000-cccccc"):
        runstore.write_record(tmp_path, make_record(run_id, 1))
    assert runstore.latest_run_id(tmp_path) == "20260301T000000-bbbbbb"


def test_new_run_ids_match_the_documented_shape_and_differ() -> None:
    first, second = runstore.new_run_id(), runstore.new_run_id()
    stamp, _, suffix = first.partition("-")
    assert len(stamp) == 15 and stamp[8] == "T" and len(suffix) == 6
    assert first != second


def test_exclude_entry_is_added_once(target: Path) -> None:
    exclude = target / ".git" / "info" / "exclude"
    runstore.ensure_excluded(target)
    runstore.ensure_excluded(target)
    assert exclude.read_text().splitlines().count(".trellis") == 1


def test_exclude_keeps_existing_lines_without_trailing_newline(target: Path) -> None:
    exclude = target / ".git" / "info" / "exclude"
    exclude.write_text("*.bak")
    runstore.ensure_excluded(target)
    assert exclude.read_text().splitlines() == ["*.bak", ".trellis"]


def test_exclude_hides_the_store_from_git_status(target: Path) -> None:
    runstore.ensure_excluded(target)
    runstore.write_record(target, make_record("r1", 1))
    status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=target, capture_output=True, text=True, check=True
    )
    assert status.stdout == ""


def test_exclude_on_a_non_repository_is_a_target_error(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(TargetError):
        runstore.ensure_excluded(plain)


def test_lock_is_free_then_held_then_free(tmp_path: Path) -> None:
    assert runstore.read_lock_holder(tmp_path) is None
    runstore.acquire_lock(tmp_path, "r1")
    assert runstore.read_lock_holder(tmp_path) == "r1"
    assert runstore.lock_path(tmp_path).read_text() == "r1"
    runstore.release_lock(tmp_path, "r1")
    assert runstore.read_lock_holder(tmp_path) is None
    runstore.acquire_lock(tmp_path, "r2")


def test_release_by_a_non_holder_leaves_the_lock(tmp_path: Path) -> None:
    runstore.acquire_lock(tmp_path, "r1")
    runstore.release_lock(tmp_path, "other")
    assert runstore.read_lock_holder(tmp_path) == "r1"
    runstore.release_lock(tmp_path, "r1")
    runstore.release_lock(tmp_path, "r1")


def test_held_lock_names_the_holder_and_a_live_supervisor(tmp_path: Path) -> None:
    runstore.write_record(tmp_path, make_record("r1", pid=os.getpid()))
    runstore.acquire_lock(tmp_path, "r1")
    with pytest.raises(LockHeldError) as info:
        runstore.acquire_lock(tmp_path, "r2")
    assert "r1" in str(info.value) and "live" in str(info.value)
    assert runstore.read_lock_holder(tmp_path) == "r1"


def test_held_lock_names_the_holder_and_a_gone_supervisor(tmp_path: Path) -> None:
    runstore.write_record(tmp_path, make_record("r1", pid=dead_pid()))
    runstore.acquire_lock(tmp_path, "r1")
    with pytest.raises(LockHeldError) as info:
        runstore.acquire_lock(tmp_path, "r2")
    assert "r1" in str(info.value) and "gone" in str(info.value)
    assert runstore.read_lock_holder(tmp_path) == "r1"


def test_concurrent_acquisition_lets_exactly_one_caller_win(tmp_path: Path) -> None:
    callers = 16
    barrier = Barrier(callers)

    def attempt(index: int) -> str | None:
        barrier.wait()
        try:
            runstore.acquire_lock(tmp_path, f"run-{index}")
        except LockHeldError:
            return None
        return f"run-{index}"

    with ThreadPoolExecutor(max_workers=callers) as pool:
        winners = [w for w in pool.map(attempt, range(callers)) if w is not None]
    assert len(winners) == 1
    assert runstore.read_lock_holder(tmp_path) == winners[0]


def test_stop_marker_carries_its_reason_and_is_absent_until_created(tmp_path: Path) -> None:
    assert runstore.read_stop_marker(tmp_path, "r1") is None
    runstore.create_stop_marker(tmp_path, "r1", "operator requested stop")
    assert runstore.read_stop_marker(tmp_path, "r1") == "operator requested stop"
    assert runstore.read_stop_marker(tmp_path, "r2") is None


def test_a_lock_is_stale_when_it_names_no_run_or_a_run_whose_supervisor_is_gone(
    tmp_path: Path,
) -> None:
    assert runstore.stale_lock(tmp_path) is None
    runstore.lock_path(tmp_path).parent.mkdir(parents=True)
    runstore.lock_path(tmp_path).write_text("")
    assert runstore.stale_lock(tmp_path) == ClearedLock(run_id=None)

    runstore.lock_path(tmp_path).write_text("r1")
    assert runstore.stale_lock(tmp_path) is None  # no record yet: a launch in progress
    runstore.write_record(tmp_path, make_record("r1", pid=os.getpid()))
    assert runstore.stale_lock(tmp_path) is None
    runstore.write_record(tmp_path, make_record("r1", pid=dead_pid()))
    assert runstore.stale_lock(tmp_path) == ClearedLock(run_id="r1")


def test_clearing_a_stale_lock_never_removes_a_lock_that_changed_hands(tmp_path: Path) -> None:
    runstore.write_record(tmp_path, make_record("r1", pid=dead_pid()))
    runstore.acquire_lock(tmp_path, "r1")
    stale = runstore.stale_lock(tmp_path)
    assert stale is not None

    runstore.lock_path(tmp_path).write_text("r2")
    assert runstore.clear_stale_lock(tmp_path, stale) is False
    assert runstore.read_lock_holder(tmp_path) == "r2"

    runstore.lock_path(tmp_path).write_text("r1")
    assert runstore.clear_stale_lock(tmp_path, stale) is True
    assert runstore.read_lock_holder(tmp_path) is None
    assert runstore.clear_stale_lock(tmp_path, stale) is False


def test_concurrent_clearing_of_one_stale_lock_removes_it_once(tmp_path: Path) -> None:
    runstore.write_record(tmp_path, make_record("r1", pid=dead_pid()))
    runstore.acquire_lock(tmp_path, "r1")
    stale = runstore.stale_lock(tmp_path)
    assert stale is not None
    callers = 8
    barrier = Barrier(callers)

    def clear(_: int) -> bool:
        barrier.wait()
        return runstore.clear_stale_lock(tmp_path, stale)

    with ThreadPoolExecutor(max_workers=callers) as pool:
        results = list(pool.map(clear, range(callers)))

    assert results.count(True) == 1
