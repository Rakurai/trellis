"""The CLI as a separate process: closing it must not stop the run, and it only calls operations."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from helpers import ORIGINAL_BRANCH, run_git, wait_for


def trellis(*args: str, timeout: float = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "trellis", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def test_run_survives_the_cli_and_a_new_process_reads_its_state(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    started = trellis("start", str(target))
    assert started.returncode == 0, started.stderr

    def running_with_baseline() -> dict[str, object] | None:
        result = trellis("status", str(target), "--json")
        if result.returncode != 0:
            return None
        report: dict[str, object] = json.loads(result.stdout)
        progress = report.get("progress")
        if report["state"] == "running" and isinstance(progress, dict):
            return report if progress["phase"] == "baseline" else None
        return None

    wait_for(running_with_baseline)
    text = trellis("status", str(target))
    assert text.returncode == 0
    assert "running" in text.stdout
    assert "baseline" in text.stdout


def test_stop_through_the_cli_restores_the_original_branch(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    assert trellis("start", str(target)).returncode == 0
    wait_for(lambda: "baseline" in trellis("status", str(target)).stdout or None)

    stopped = trellis("stop", str(target), timeout=60)

    assert stopped.returncode == 0, stopped.stderr
    assert "stopped" in trellis("status", str(target)).stdout
    assert run_git(target, "branch", "--show-current") == ORIGINAL_BRANCH
    assert ".clo-worktrees" not in run_git(target, "worktree", "list")


def test_second_start_fails_with_a_clear_message(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    assert trellis("start", str(target)).returncode == 0

    second = trellis("start", str(target))

    assert second.returncode != 0
    assert "lock" in second.stderr.lower() or "already" in second.stderr.lower()
    assert "Traceback" not in second.stderr


def test_restart_through_the_cli_links_the_new_run_to_the_halted_one(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("halt-role")
    assert trellis("start", str(target)).returncode == 0
    wait_for(lambda: "halted" in trellis("status", str(target)).stdout or None)
    halted = trellis("status", str(target))
    assert "role_halt" in halted.stdout
    assert "needs-operator" in halted.stdout

    restarted = trellis("restart", str(target))

    assert restarted.returncode == 0, restarted.stderr
    report = json.loads(wait_for(lambda: _latest_json(target)))
    assert report["record"]["previous_run_id"] is not None
    assert report["record"]["original_branch"] == ORIGINAL_BRANCH


def test_restart_of_a_running_target_fails_with_a_clear_message(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    assert trellis("start", str(target)).returncode == 0
    wait_for(lambda: "running" in trellis("status", str(target)).stdout or None)

    refused = trellis("restart", str(target))

    assert refused.returncode != 0
    assert "running" in refused.stderr
    assert "Traceback" not in refused.stderr


def _latest_json(target: Path) -> str | None:
    result = trellis("status", str(target), "--json")
    if result.returncode != 0:
        return None
    report = json.loads(result.stdout)
    return result.stdout if report["record"]["previous_run_id"] is not None else None
