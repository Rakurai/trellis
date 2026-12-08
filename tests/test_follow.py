"""Reattach: follow a run's progress from its record and captured stderr, from any process."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import FIXTURES
from helpers import status_when, trellis_cli, wait_for

from trellis import runstore
from trellis.errors import NothingToFollowError
from trellis.models import ProgressEvent, RunScan
from trellis.operations import follow_run, get_status, start_run, stop_run


def captured_phases() -> list[str]:
    """The phases of the progress lines in the captured halt, read straight from the fixture."""
    phases = []
    for line in (FIXTURES / "optimize-unreachable.stderr").read_text().splitlines():
        if line.startswith("{") and '"phase"' in line:
            phases.append(json.loads(line)["phase"])
    return phases


class Follower:
    """Runs `follow_run` in a thread and collects the events it yields."""

    def __init__(self, target: Path) -> None:
        self.events: list[ProgressEvent] = []
        self.thread = threading.Thread(target=self._run, args=(target,), daemon=True)
        self.thread.start()

    def _run(self, target: Path) -> None:
        for event in follow_run(target, poll_seconds=0.05):
            self.events.append(event)

    def phases(self) -> list[str]:
        return [event.phase for event in list(self.events)]


def test_following_a_finished_run_yields_its_captured_events_and_returns(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("halt")
    start_run(target)
    status_when(target, lambda s: s.state == "halted")

    events = list(follow_run(target, poll_seconds=0.05))

    assert [event.phase for event in events] == captured_phases()
    assert events[-1].phase == "halt"


def test_following_a_live_run_yields_events_as_they_arrive_and_ends_with_the_run(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    start_run(target)
    follower = Follower(target)

    wait_for(lambda: "baseline" in follower.phases() or None)
    assert get_state(target) == "running"
    assert follower.thread.is_alive()
    stop_run(target, term_timeout=5)

    follower.thread.join(timeout=20)
    assert not follower.thread.is_alive()
    seen = follower.phases()
    assert seen == captured_phases()[: len(seen)]
    assert "halt" not in seen


def get_state(target: Path) -> str:
    status = get_status(target)
    assert status is not None
    return status.state


def test_following_ends_when_the_supervisor_is_lost(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    start_run(target)
    live = status_when(target, lambda s: s.progress is not None and s.progress.phase == "baseline")
    follower = Follower(target)
    wait_for(lambda: "baseline" in follower.phases() or None)

    os.kill(live.record.supervisor_pid, signal.SIGKILL)

    follower.thread.join(timeout=20)
    assert not follower.thread.is_alive()


def test_following_a_target_with_no_run_is_absence_not_an_empty_stream(target: Path) -> None:
    with pytest.raises(NothingToFollowError):
        list(follow_run(target, poll_seconds=0.05))


def test_a_new_process_follows_a_run_started_by_another_until_it_is_stopped(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    started = trellis_cli("start", str(target))
    assert started.returncode == 0, started.stderr

    follow = subprocess.Popen(
        [sys.executable, "-m", "trellis", "follow", str(target)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    lines: list[str] = []
    reader = threading.Thread(target=lambda: lines.extend(follow.stdout or []), daemon=True)
    reader.start()
    try:
        wait_for(lambda: any("Baseline evaluation" in line for line in list(lines)) or None)
        assert follow.poll() is None
        stopped = trellis_cli("stop", str(target), timeout=60)
        assert stopped.returncode == 0, stopped.stderr
        assert follow.wait(timeout=30) == 0
        reader.join(timeout=10)
    finally:
        if follow.poll() is None:
            follow.kill()
    assert "stopped" in lines[-1]


def test_cli_follow_on_a_finished_run_prints_its_events_and_returns(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("halt")
    start_run(target)
    status_when(target, lambda s: s.state == "halted")

    text = trellis_cli("follow", str(target))
    as_json = trellis_cli("follow", str(target), "--json")

    assert text.returncode == 0, text.stderr
    assert "halted" in text.stdout.splitlines()[-1]
    assert as_json.returncode == 0, as_json.stderr
    assert [json.loads(line)["phase"] for line in as_json.stdout.splitlines()] == captured_phases()


def test_cli_follow_with_no_run_is_an_error_without_a_traceback(target: Path) -> None:
    result = trellis_cli("follow", str(target))

    assert result.returncode == 1
    assert result.stderr.startswith("trellis:")
    assert "Traceback" not in result.stderr


def test_follow_resolves_the_run_once_and_does_not_rescan_every_record_each_poll(
    target: Path, fake_clo: Callable[[str], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    start_run(target)
    status_when(target, lambda s: s.progress is not None and s.progress.phase == "baseline")
    scans: list[Path] = []
    real_scan = runstore.scan_runs

    def counting_scan(path: Path) -> RunScan:
        scans.append(path)
        return real_scan(path)

    # Observes a read without changing it; the real scan still runs.
    monkeypatch.setattr(runstore, "scan_runs", counting_scan)
    follower = Follower(target)

    time.sleep(1.0)  # about twenty polls
    scans_while_following = len(scans)
    stop_run(target, term_timeout=5)
    follower.thread.join(timeout=20)

    assert scans_while_following <= 2
