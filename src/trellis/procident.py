"""Process identity: tell the process a pid was recorded for from a later holder of the pid.

A pid can be reused after its process exits, so a recorded pid alone is not proof that the
process is ours. The identity is the process start time as `ps` prints it, compared as opaque text.
"""

from __future__ import annotations

import os
import subprocess
from typing import Literal

Identity = Literal["verified", "other", "gone", "unverifiable"]

_PS_TIMEOUT = 5


def start_marker(pid: int) -> str | None:
    """The process's start time as reported by `ps -o lstart=`, or None when no such process exists.

    Runs `ps` with an explicit timeout and a fixed locale so the text is stable across calls.
    """
    if pid <= 0:
        return None
    try:
        result = subprocess.run(
            ["ps", "-o", "lstart=", "-p", str(pid)],
            check=False,
            capture_output=True,
            text=True,
            timeout=_PS_TIMEOUT,
            env={**os.environ, "LC_ALL": "C", "LANG": "C"},
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    marker = result.stdout.strip()
    return marker if result.returncode == 0 and marker else None


def _pid_exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def check(pid: int, marker: str | None) -> Identity:
    """Compare the process now holding `pid` with the marker recorded for it.

    `verified` when the pid exists and its start marker equals `marker`; `other` when it exists
    with a different marker; `gone` when no process has that pid; `unverifiable` when the pid
    exists but no marker was recorded. A pid that exists while `ps` cannot report it is
    `unverifiable`.
    """
    current = start_marker(pid)
    if current is None:
        return "unverifiable" if pid > 0 and _pid_exists(pid) else "gone"
    if marker is None:
        return "unverifiable"
    return "verified" if current == marker else "other"
