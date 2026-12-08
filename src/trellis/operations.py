"""Lifecycle operations shared by the CLI and, later, the HTTP API. No front end logic here."""

from __future__ import annotations

from pathlib import Path

from trellis.models import RunRecord, RunStatus


def start_run(target: Path) -> RunRecord:
    """Launch a detached supervisor running `clo optimize -o json` in the target.

    Returns once the run record exists, not when the run ends. Raises TargetError when the
    target is not a git repository and LockHeldError when the target's lock is held.
    """
    raise NotImplementedError


def get_status(target: Path) -> RunStatus | None:
    """Report the current run's state, or the most recent run's. None when no run was recorded."""
    raise NotImplementedError


def stop_run(target: Path, *, term_timeout: float = 10.0) -> RunStatus:
    """Stop the target's run: SIGTERM to the clo process group, SIGKILL after `term_timeout`.

    Then remove the orphan worktree, check out the original branch, record `stopped` and
    release the lock. Raises NothingToStopError when no run holds the lock.
    """
    raise NotImplementedError
