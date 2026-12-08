"""Start, status and stop for one run, with the real detached supervisor, real git and fake clo."""

from __future__ import annotations

import json
import os
import shutil
import signal
from collections.abc import Callable
from pathlib import Path

import pytest
from helpers import ORIGINAL_BRANCH, pid_alive, run_git, wait_for

from trellis.errors import LockHeldError, NothingToStopError, TargetError
from trellis.models import RunStatus
from trellis.operations import get_status, start_run, stop_run


def status_when(target: Path, predicate: Callable[[RunStatus], bool]) -> RunStatus:
    def probe() -> RunStatus | None:
        current = get_status(target)
        return current if current is not None and predicate(current) else None

    return wait_for(probe)


def worktree_paths(target: Path) -> list[str]:
    listing = run_git(target, "worktree", "list", "--porcelain")
    return [line for line in listing.splitlines() if line.startswith("worktree ")]


def test_start_returns_with_a_run_record_while_the_run_continues(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    record = start_run(target)

    on_disk = json.loads((target / ".trellis" / "runs" / f"{record.run_id}.json").read_text())
    assert on_disk["run_id"] == record.run_id
    assert on_disk["original_branch"] == ORIGINAL_BRANCH
    assert pid_alive(on_disk["supervisor_pid"])
    running = status_when(target, lambda s: s.state == "running")
    assert running.record.clo_pid is not None
    assert pid_alive(running.record.clo_pid)
    assert running.record.ended_at is None


def test_run_records_are_excluded_from_git(target: Path, fake_clo: Callable[[str], None]) -> None:
    start_run(target)

    assert ".trellis" in (target / ".git" / "info" / "exclude").read_text()
    assert ".trellis" not in run_git(target, "status", "--porcelain")


def test_status_reports_the_latest_progress_event_and_skips_library_warnings(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    start_run(target)

    # The captured stderr interleaves a non-JSON warning after the baseline event.
    reported = status_when(target, lambda s: s.progress is not None and s.progress.phase == "baseline")
    assert reported.state == "running"
    assert reported.progress is not None
    assert reported.progress.message.startswith("Baseline evaluation:")
    assert reported.run_branch == f"clo/experiments/{reported.progress.run_id}"


def test_stop_restores_the_target_and_records_stopped(
    target: Path, fake_clo: Callable[[str], None], child_pidfile: Path
) -> None:
    start_run(target)
    live = status_when(target, lambda s: s.progress is not None and s.progress.phase == "baseline")
    wait_for(lambda: len(worktree_paths(target)) == 2 or None)
    assert run_git(target, "branch", "--show-current") == live.run_branch
    clo_pid = live.record.clo_pid
    assert clo_pid is not None
    grandchild = int(wait_for(lambda: child_pidfile.read_text() if child_pidfile.exists() else None))

    stopped = stop_run(target, term_timeout=5)

    assert stopped.state == "stopped"
    assert stopped.record.stop_reason
    assert stopped.record.ended_at is not None
    assert get_status(target) is not None
    assert get_status(target).state == "stopped"  # type: ignore[union-attr]
    assert run_git(target, "branch", "--show-current") == ORIGINAL_BRANCH
    assert len(worktree_paths(target)) == 1
    assert not (target / ".clo-worktrees").exists() or not any((target / ".clo-worktrees").iterdir())
    wait_for(lambda: not pid_alive(clo_pid) or None)
    wait_for(lambda: not pid_alive(grandchild) or None)
    assert not pid_alive(stopped.record.supervisor_pid)


def test_stop_escalates_to_sigkill_when_sigterm_is_ignored(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("ignore-term")
    start_run(target)
    live = status_when(target, lambda s: s.progress is not None and s.progress.phase == "baseline")
    clo_pid = live.record.clo_pid
    assert clo_pid is not None

    stopped = stop_run(target, term_timeout=0.5)

    assert stopped.state == "stopped"
    wait_for(lambda: not pid_alive(clo_pid) or None)
    assert run_git(target, "branch", "--show-current") == ORIGINAL_BRANCH


def test_a_lost_supervisor_reads_as_halted_and_stop_cleans_up(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    start_run(target)
    live = status_when(target, lambda s: s.progress is not None and s.progress.phase == "baseline")
    os.kill(live.record.supervisor_pid, signal.SIGKILL)

    lost = status_when(target, lambda s: s.state == "halted")

    assert lost.halt_class == "unclassified"
    assert lost.reason == "supervisor lost"
    stopped = stop_run(target, term_timeout=5)
    assert stopped.state == "stopped"
    assert run_git(target, "branch", "--show-current") == ORIGINAL_BRANCH
    assert live.record.clo_pid is not None
    wait_for(lambda: not pid_alive(live.record.clo_pid) or None)  # type: ignore[arg-type]


def test_second_start_is_refused_while_a_run_is_live(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    first = start_run(target)

    with pytest.raises(LockHeldError, match=first.run_id):
        start_run(target)

    assert len(list((target / ".trellis" / "runs").glob("*.json"))) == 1


def test_a_new_run_can_start_after_the_previous_one_was_stopped(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    first = start_run(target)
    status_when(target, lambda s: s.state == "running")
    stop_run(target, term_timeout=5)

    second = start_run(target)

    assert second.run_id != first.run_id
    assert status_when(target, lambda s: s.state == "running").run_id == second.run_id


def test_a_halted_clo_run_is_reported_halted_and_releases_the_target(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("halt")
    first = start_run(target)

    halted = status_when(target, lambda s: s.state == "halted")

    assert halted.record.exit_code == 2
    assert halted.record.ended_at is not None
    assert halted.progress is not None
    assert halted.progress.phase == "halt"
    assert halted.halt_class == "unclassified"
    assert start_run(target).run_id != first.run_id


def test_a_clo_run_that_exits_zero_is_done(target: Path, fake_clo: Callable[[str], None]) -> None:
    fake_clo("done")
    start_run(target)

    done = status_when(target, lambda s: s.state == "done")

    assert done.record.exit_code == 0
    assert done.halt_class is None


def test_a_missing_clo_executable_halts_the_run_with_a_reason(
    target: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A PATH holding only git: `clo` is absent, but Trellis's own git calls still work.
    git_only = tmp_path / "git-only"
    git_only.mkdir()
    (git_only / "git").symlink_to(shutil.which("git") or "git")
    monkeypatch.setenv("PATH", str(git_only))
    start_run(target)

    halted = status_when(target, lambda s: s.state == "halted")

    assert halted.halt_class == "unclassified"
    assert halted.reason is not None
    assert "clo" in halted.reason
    assert halted.record.exit_code is None


def test_start_refuses_a_target_that_is_not_a_git_repository(
    tmp_path: Path, fake_clo: Callable[[str], None]
) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()

    with pytest.raises(TargetError):
        start_run(plain)

    assert not (plain / ".trellis").exists()


def test_status_of_a_target_with_no_runs_is_absence_not_failure(target: Path) -> None:
    assert get_status(target) is None


def test_stop_with_no_run_says_there_is_nothing_to_stop(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    with pytest.raises(NothingToStopError):
        stop_run(target)
