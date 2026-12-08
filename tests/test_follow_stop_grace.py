"""`follow` waits for a stop that is making progress and gives up on one that is not."""

from __future__ import annotations

import os
import signal
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from helpers import status_when, wait_for

from trellis import operations, runstore
from trellis.models import RunState
from trellis.operations import follow_run, get_status, start_run, stop_run


def lose_the_supervisor_during_a_stop(target: Path) -> str:
    """Start a run, kill only its supervisor and mark a stop, as a stop in progress looks."""
    start_run(target)
    live = status_when(target, lambda s: s.progress is not None and s.progress.phase == "baseline")
    os.kill(live.record.supervisor_pid, signal.SIGKILL)
    status_when(target, lambda s: s.state == "halted")
    return live.run_id


class Follower:
    """Runs `follow_run` in a thread and records the derived state at the moment it returns."""

    def __init__(self, target: Path) -> None:
        self.state: RunState | None = None
        self.thread = threading.Thread(target=self._run, args=(target,), daemon=True)
        self.thread.start()

    def _run(self, target: Path) -> None:
        for _ in follow_run(target, poll_seconds=0.05):
            pass
        status = get_status(target)
        self.state = None if status is None else status.state


def test_follow_waits_while_a_stop_keeps_working_even_past_the_grace(
    target: Path, fake_clo: Callable[[str], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_clo("ignore-term")
    monkeypatch.setattr(operations, "_STOP_GRACE_SECONDS", 1.0)
    lose_the_supervisor_during_a_stop(target)
    follower = Follower(target)

    # SIGTERM is ignored, so the stop spends its whole term timeout, longer than the grace,
    # before it kills the group and records `stopped`.
    stopped = stop_run(target, term_timeout=4)

    follower.thread.join(timeout=20)
    assert not follower.thread.is_alive()
    assert stopped.state == "stopped"
    assert follower.state == "stopped"


def test_follow_waits_on_a_fresh_stop_marker_and_returns_halted_once_it_is_stale(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    run_id = lose_the_supervisor_during_a_stop(target)
    runstore.create_stop_marker(target, run_id, "stopped by operator")
    follower = Follower(target)

    time.sleep(1.0)
    assert follower.thread.is_alive()

    marker = runstore.stop_marker_path(target, run_id)
    stale = time.time() - 2 * operations._STOP_GRACE_SECONDS
    os.utime(marker, (stale, stale))
    wait_for(lambda: not follower.thread.is_alive() or None, timeout=10)
    assert follower.state == "halted"
