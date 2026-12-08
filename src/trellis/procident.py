"""Process identity: tell the process a pid was recorded for from a later holder of the pid.

A pid can be reused after its process exits, so a recorded pid alone is not proof that the
process is ours. The identity is the process start time as `ps` prints it, compared as opaque text.
"""

from __future__ import annotations

from typing import Literal

Identity = Literal["verified", "other", "gone", "unverifiable"]


def start_marker(pid: int) -> str | None:
    """The process's start time as reported by `ps -o lstart=`, or None when no such process exists.

    Runs `ps` with an explicit timeout and a fixed locale so the text is stable across calls.
    """
    raise NotImplementedError


def check(pid: int, marker: str | None) -> Identity:
    """Compare the process now holding `pid` with the marker recorded for it.

    `verified` when the pid exists and its start marker equals `marker`; `other` when it exists
    with a different marker; `gone` when no process has that pid; `unverifiable` when the pid
    exists but no marker was recorded.
    """
    raise NotImplementedError
