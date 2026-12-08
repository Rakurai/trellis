"""Lifecycle operations shared by the CLI and, later, the HTTP API. No front end logic here."""

from __future__ import annotations

import subprocess
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path

from trellis import runstore
from trellis.clo import latest_progress, run_branch_of
from trellis.errors import TargetError
from trellis.models import RunRecord, RunStatus
from trellis.state import derive_state

_GIT_TIMEOUT = 30
_STDERR_TAIL_BYTES = 256 * 1024


def _current_branch(target: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "branch", "--show-current"],
            cwd=target,
            check=False,
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TargetError(f"cannot run git in {target}: {exc}") from exc
    branch = result.stdout.strip()
    if result.returncode != 0 or not branch:
        raise TargetError(f"{target} has no branch checked out to restore after a run")
    return branch


def _stderr_tail(target: Path, run_id: str) -> str:
    """The last part of the run's captured stderr, starting at a line boundary."""
    try:
        with runstore.stderr_path(target, run_id).open("rb") as handle:
            size = handle.seek(0, 2)
            start = max(0, size - _STDERR_TAIL_BYTES)
            handle.seek(start)
            data = handle.read()
    except FileNotFoundError:
        return ""
    if start > 0:
        data = data.partition(b"\n")[2]
    return data.decode("utf-8", errors="replace")


def start_run(target: Path) -> RunRecord:
    """Launch a detached supervisor running `clo optimize -o json` in the target.

    Returns once the run record exists, not when the run ends. Raises TargetError when the
    target is not a git repository and LockHeldError when the target's lock is held.
    """
    runstore.ensure_excluded(target)
    original_branch = _current_branch(target)
    run_id = runstore.new_run_id()
    runstore.acquire_lock(target, run_id)
    try:
        supervisor = subprocess.Popen(
            [sys.executable, "-m", "trellis.supervisor", str(target), run_id],
            cwd=target,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        runstore.release_lock(target, run_id)
        raise TargetError(f"cannot start the supervisor: {exc}") from exc
    # A caller that outlives the supervisor must reap it, or its zombie reads as a live pid.
    threading.Thread(target=supervisor.wait, daemon=True).start()
    record = RunRecord(
        run_id=run_id,
        original_branch=original_branch,
        supervisor_pid=supervisor.pid,
        started_at=datetime.now(UTC),
    )
    try:
        runstore.write_record(target, record)
    except BaseException:
        supervisor.kill()
        runstore.release_lock(target, run_id)
        raise
    return record


def get_status(target: Path) -> RunStatus | None:
    """Report the current run's state, or the most recent run's. None when no run was recorded."""
    run_id = runstore.latest_run_id(target)
    record = None if run_id is None else runstore.read_record(target, run_id)
    if run_id is None or record is None:
        return None
    state, halt_class, reason = derive_state(
        record, supervisor_alive=runstore.supervisor_alive(target, run_id)
    )
    progress = latest_progress(_stderr_tail(target, run_id))
    run_branch = record.run_branch
    if run_branch is None and progress is not None:
        run_branch = run_branch_of(progress)
    return RunStatus(
        run_id=run_id,
        state=state,
        halt_class=halt_class,
        reason=reason,
        original_branch=record.original_branch,
        run_branch=run_branch,
        progress=progress,
        record=record,
    )


def stop_run(target: Path, *, term_timeout: float = 10.0) -> RunStatus:
    """Stop the target's run: SIGTERM to the clo process group, SIGKILL after `term_timeout`.

    Then remove the orphan worktree, check out the original branch, record `stopped` and
    release the lock. Raises NothingToStopError when no run holds the lock.
    """
    raise NotImplementedError
