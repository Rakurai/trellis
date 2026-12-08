"""`stop` never overwrites an outcome the supervisor already recorded."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from helpers import run_git, status_when, trellis_cli

from trellis import runstore
from trellis.models import RunRecord
from trellis.operations import get_status, start_run, stop_run


def finish_then_hold_the_lock(target: Path, state: str) -> RunRecord:
    """A run that ended on its own, with the lock put back as a stop that read it earlier sees it."""
    run_id = start_run(target).run_id
    ended = status_when(target, lambda s: s.state == state)
    runstore.lock_path(target).write_text(run_id)
    return ended.record


def test_stop_racing_a_clean_exit_leaves_done(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("done")
    before = finish_then_hold_the_lock(target, "done")

    reported = stop_run(target, term_timeout=5)

    assert reported.state == "done"
    assert reported.record == before
    assert reported.record.stop_reason is None
    assert runstore.read_lock_holder(target) is None


def test_stop_racing_a_classified_halt_leaves_the_halt(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("halt")
    before = finish_then_hold_the_lock(target, "halted")

    reported = stop_run(target, term_timeout=5)

    assert reported.state == "halted"
    assert reported.halt_class == "retryable"
    assert reported.record == before
    assert runstore.read_lock_holder(target) is None


def test_the_cli_says_the_run_had_already_ended(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("done")
    before = finish_then_hold_the_lock(target, "done")

    result = trellis_cli("stop", str(target))

    assert result.returncode == 0, result.stderr
    assert f"run {before.run_id}: done" in result.stdout
    assert "already ended" in result.stdout


def test_a_clo_halt_the_supervisor_never_recorded_is_kept_as_that_halt_even_on_a_dirty_branch(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("halt")
    halted = finish_then_hold_the_lock(target, "halted").run_id
    record = runstore.read_record(target, halted)
    assert record is not None
    # The supervisor died after `clo` wrote its error object and before it wrote the outcome.
    runstore.write_record(
        target,
        record.model_copy(
            update={
                "state": "running",
                "exit_code": None,
                "halt_code": None,
                "halt_class": None,
                "reason": None,
                "ended_at": None,
            }
        ),
    )
    (target / "goal.yaml").write_text("goal: changed by the run\n")
    run_branch = run_git(target, "branch", "--show-current")

    reported = stop_run(target, term_timeout=5)

    assert reported.state == "halted"
    assert reported.halt_code == "transient_halt"
    assert reported.halt_class == "retryable"
    assert reported.record.stop_reason is None
    assert run_git(target, "branch", "--show-current") == run_branch
    latest = get_status(target)
    assert latest is not None
    assert latest.reason == "clo reported transient_halt"
    assert runstore.read_lock_holder(target) is None
