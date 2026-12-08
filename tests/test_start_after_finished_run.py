"""`start` after a halted or done run records the user's branch, not the run branch left behind."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from helpers import ORIGINAL_BRANCH, run_git, status_when

from trellis.errors import LockHeldError
from trellis.operations import start_run, stop_run


@pytest.mark.parametrize(("scenario", "ended"), [("halt", "halted"), ("done", "done")])
def test_start_after_a_finished_run_returns_the_operator_to_their_own_branch_on_stop(
    target: Path, fake_clo: Callable[[str], None], scenario: str, ended: str
) -> None:
    fake_clo(scenario)
    start_run(target)
    status_when(target, lambda s: s.state == ended)
    assert run_git(target, "branch", "--show-current") != ORIGINAL_BRANCH
    fake_clo("sleep")

    second = start_run(target)

    assert second.original_branch == ORIGINAL_BRANCH
    status_when(target, lambda s: s.progress is not None and s.progress.phase == "baseline")
    stop_run(target, term_timeout=5)
    assert run_git(target, "branch", "--show-current") == ORIGINAL_BRANCH


def test_start_after_a_stop_records_the_branch_the_stop_restored(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    start_run(target)
    status_when(target, lambda s: s.progress is not None and s.progress.phase == "baseline")
    stop_run(target, term_timeout=5)

    second = start_run(target)

    assert second.original_branch == ORIGINAL_BRANCH
    status_when(target, lambda s: s.run_id == second.run_id and s.progress is not None)
    stop_run(target, term_timeout=5)
    assert run_git(target, "branch", "--show-current") == ORIGINAL_BRANCH


def test_start_beside_a_live_run_is_still_refused_before_anything_is_restored(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    first = start_run(target)
    live = status_when(target, lambda s: s.progress is not None and s.progress.phase == "baseline")

    with pytest.raises(LockHeldError, match=first.run_id):
        start_run(target)

    assert run_git(target, "branch", "--show-current") == live.run_branch
