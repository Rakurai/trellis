"""Stop and restart on a run branch with uncommitted changes, and stray errors during restore."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from helpers import ORIGINAL_BRANCH, run_git, status_when

from trellis import operations, runstore
from trellis.cleanup import CleanupError
from trellis.errors import TargetError
from trellis.operations import get_status, restart_run, start_run, stop_run


def dirty_the_run_branch(target: Path) -> None:
    (target / "goal.yaml").write_text("goal: changed by the run\n")


def test_stop_on_a_dirty_run_branch_fails_naming_the_way_forward_and_a_retry_works(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    start_run(target)
    live = status_when(target, lambda s: s.progress is not None and s.progress.phase == "baseline")
    dirty_the_run_branch(target)

    with pytest.raises(CleanupError, match="uncommitted") as refusal:
        stop_run(target, term_timeout=5)

    assert "stop" in str(refusal.value)
    assert run_git(target, "branch", "--show-current") == live.run_branch
    assert (target / "goal.yaml").read_text() == "goal: changed by the run\n"
    assert runstore.read_lock_holder(target) == live.run_id

    run_git(target, "checkout", "--", "goal.yaml")
    stopped = stop_run(target, term_timeout=5)

    assert stopped.state == "stopped"
    assert run_git(target, "branch", "--show-current") == ORIGINAL_BRANCH
    assert runstore.read_lock_holder(target) is None


def test_restart_on_a_dirty_halted_branch_refuses_and_releases_the_lock(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("halt")
    first = start_run(target)
    status_when(target, lambda s: s.state == "halted")
    dirty_the_run_branch(target)

    with pytest.raises(CleanupError, match="uncommitted"):
        restart_run(target)

    assert runstore.read_lock_holder(target) is None
    assert len(list((target / ".trellis" / "runs").glob("*.json"))) == 1
    run_git(target, "checkout", "--", "goal.yaml")
    assert restart_run(target).previous_run_id == first.run_id


def test_a_stray_oserror_while_restoring_is_not_reported_as_a_supervisor_spawn_failure(
    target: Path, fake_clo: Callable[[str], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_clo("halt")
    start_run(target)
    status_when(target, lambda s: s.state == "halted")

    def fail(_target: Path, _branch: str) -> None:
        raise OSError("disk trouble")

    # The one substitution inside Trellis: a real OSError from restoring cannot be provoked.
    monkeypatch.setattr(operations, "restore_target", fail)

    with pytest.raises(OSError, match="disk trouble") as failure:
        restart_run(target)

    assert not isinstance(failure.value, TargetError)
    assert "supervisor" not in str(failure.value)
    assert runstore.read_lock_holder(target) is None
    status = get_status(target)
    assert status is not None
    assert status.state == "halted"
