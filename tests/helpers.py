"""Shared test helpers."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from trellis.models import RunStatus
from trellis.operations import get_status

ORIGINAL_BRANCH = "trunk"


def run_git(cwd: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return result.stdout.strip()


def wait_for[T](probe: Callable[[], T | None], timeout: float = 20.0) -> T:
    """Poll `probe` until it returns something other than None or False."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = probe()
        if value is not None and value is not False:
            return value
        time.sleep(0.05)
    raise AssertionError("condition not met before timeout")


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def status_when(
    target: Path, predicate: Callable[[RunStatus], bool], timeout: float = 20.0
) -> RunStatus:
    def probe() -> RunStatus | None:
        current = get_status(target)
        return current if current is not None and predicate(current) else None

    return wait_for(probe, timeout)


def trellis_cli(*args: str, timeout: float = 30) -> subprocess.CompletedProcess[str]:
    """Run the Trellis CLI as a separate process."""
    return subprocess.run(
        [sys.executable, "-m", "trellis", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
