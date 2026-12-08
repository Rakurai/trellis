"""A lock whose holder is gone is reported and cleared by `start` and `restart`."""

from __future__ import annotations

import os
import signal
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest
from helpers import ORIGINAL_BRANCH, pid_alive, run_git, status_when, trellis_cli, wait_for

from trellis import runstore
from trellis.cleanup import CleanupError
from trellis.errors import LockHeldError, ScaffoldInvalidError
from trellis.models import ClearedLock, RunRecord
from trellis.operations import restart_run, start_run, stop_run


def lose_the_supervisor(target: Path) -> RunRecord:
    """Start a run, wait until clo is working, then kill only its supervisor."""
    start_run(target)
    live = status_when(target, lambda s: s.progress is not None and s.progress.phase == "baseline")
    os.kill(live.record.supervisor_pid, signal.SIGKILL)
    status_when(target, lambda s: s.state == "halted")
    return live.record


def test_start_clears_a_dead_supervisors_lock_and_records_that_it_did(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    lost = lose_the_supervisor(target)

    second = start_run(target)

    assert second.cleared_lock == ClearedLock(run_id=lost.run_id)
    assert second.original_branch == ORIGINAL_BRANCH
    on_disk = runstore.read_record(target, second.run_id)
    assert on_disk is not None
    assert on_disk.cleared_lock == ClearedLock(run_id=lost.run_id)
    assert runstore.read_lock_holder(target) == second.run_id


def test_clearing_a_stale_lock_ends_the_lost_runs_orphaned_clo(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    lost = lose_the_supervisor(target)
    assert lost.clo_pid is not None
    assert pid_alive(lost.clo_pid)

    start_run(target)

    wait_for(lambda: not pid_alive(lost.clo_pid or 0) or None)


def test_a_lock_naming_no_run_is_stale(target: Path, fake_clo: Callable[[str], None]) -> None:
    runstore.lock_path(target).parent.mkdir(parents=True)
    runstore.lock_path(target).write_text("")

    record = start_run(target)

    assert record.cleared_lock == ClearedLock(run_id=None)


def test_a_lock_left_by_a_finished_run_whose_supervisor_exited_is_stale(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("halt")
    first = start_run(target)
    status_when(target, lambda s: s.state == "halted")
    runstore.lock_path(target).write_text(first.run_id)

    second = start_run(target)

    assert second.cleared_lock == ClearedLock(run_id=first.run_id)


def test_a_lock_held_by_a_live_supervisor_still_refuses_and_is_not_cleared(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    first = start_run(target)

    with pytest.raises(LockHeldError, match=first.run_id):
        start_run(target)

    assert runstore.read_lock_holder(target) == first.run_id


def test_restart_after_a_supervisor_was_lost_clears_the_lock_and_links_the_runs(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    lost = lose_the_supervisor(target)

    second = restart_run(target)

    assert second.previous_run_id == lost.run_id
    assert second.cleared_lock == ClearedLock(run_id=lost.run_id)
    assert second.original_branch == ORIGINAL_BRANCH


def test_of_several_starts_over_one_stale_lock_exactly_one_wins(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    lost = lose_the_supervisor(target)
    callers = 4
    barrier = Barrier(callers)

    def attempt(_: int) -> RunRecord | None:
        barrier.wait()
        try:
            return start_run(target)
        except LockHeldError:
            return None

    with ThreadPoolExecutor(max_workers=callers) as pool:
        winners = [r for r in pool.map(attempt, range(callers)) if r is not None]

    assert len(winners) == 1
    assert winners[0].cleared_lock == ClearedLock(run_id=lost.run_id)
    assert runstore.read_lock_holder(target) == winners[0].run_id


def test_the_cli_reports_the_cleared_lock(target: Path, fake_clo: Callable[[str], None]) -> None:
    lost = lose_the_supervisor(target)

    result = trellis_cli("start", str(target))

    assert result.returncode == 0, result.stderr
    assert "stale lock" in result.stdout
    assert lost.run_id in result.stdout
    assert run_git(target, "branch", "--list", "clo/experiments/*") != ""


def test_a_refused_restore_while_clearing_a_stale_lock_keeps_the_way_back_to_the_branch(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    lost = lose_the_supervisor(target)
    (target / "goal.yaml").write_text("goal: changed by the run\n")

    with pytest.raises(CleanupError, match="uncommitted"):
        start_run(target)

    assert runstore.read_lock_holder(target) == lost.run_id
    run_git(target, "checkout", "--", "goal.yaml")
    stopped = stop_run(target, term_timeout=5)
    assert stopped.state == "stopped"
    assert run_git(target, "branch", "--show-current") == ORIGINAL_BRANCH


def test_a_scaffold_refusal_after_the_restore_succeeded_does_not_hand_the_lock_back(
    target: Path, fake_clo: Callable[[str], None], fake_scaffold: Callable[[str], None]
) -> None:
    lose_the_supervisor(target)
    fake_scaffold("invalid")

    with pytest.raises(ScaffoldInvalidError):
        start_run(target)

    # The old run's orphans are gone and the target is back on the user's branch, so nothing is
    # left for a handed-back lock to protect.
    assert runstore.read_lock_holder(target) is None
    assert run_git(target, "branch", "--show-current") == ORIGINAL_BRANCH
    fake_scaffold("valid")
    assert start_run(target).original_branch == ORIGINAL_BRANCH


def test_losing_the_lock_to_another_starter_surfaces_the_original_refusal_with_a_note(
    target: Path, fake_clo: Callable[[str], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    lost = lose_the_supervisor(target)
    (target / "goal.yaml").write_text("goal: changed by the run\n")
    real_release = runstore.release_lock
    other = "20260101T000000-0ther0"

    def release_then_lose_the_gap(path: Path, run_id: str) -> None:
        real_release(path, run_id)
        if run_id != lost.run_id:
            # Another starter takes the lock in the gap before the hand-back.
            runstore.acquire_lock(path, other)

    # The one substitution inside Trellis: the gap between two lock calls cannot be hit on demand.
    monkeypatch.setattr(runstore, "release_lock", release_then_lose_the_gap)

    with pytest.raises(CleanupError, match="uncommitted") as failure:
        start_run(target)

    notes = getattr(failure.value, "__notes__", [])
    assert any("lock" in note for note in notes)
    assert runstore.read_lock_holder(target) == other
