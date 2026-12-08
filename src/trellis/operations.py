"""Lifecycle operations shared by the CLI and, later, the HTTP API. No front end logic here."""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from trellis import comfyui, endpoints, procident, runstore
from trellis.cleanup import restore_target
from trellis.clo import (
    final_error,
    latest_progress,
    parse_progress_line,
    run_branch_of,
    scaffold_check,
)
from trellis.config import TierConfig, load_config
from trellis.errors import (
    ConfigError,
    LockHeldError,
    NothingToFollowError,
    NothingToStopError,
    RestartRefusedError,
    ScaffoldInvalidError,
    TargetError,
)
from trellis.models import (
    CheckReport,
    CheckResource,
    CheckResult,
    ClearedLock,
    ProgressEvent,
    RunRecord,
    RunStatus,
)
from trellis.setup_gate import require_confirmed_setup
from trellis.state import derive_state, halted_record

CHECK_TIMEOUT_SECONDS = 5.0

_log = logging.getLogger(__name__)
_GIT_TIMEOUT = 30
_POLL_SECONDS = 0.05
_SUPERVISOR_EXIT_SECONDS = 15.0
_STOP_GRACE_SECONDS = 60.0
_STOP_REASON = "stopped by operator"
_TERMINAL_STATES = ("halted", "stopped", "done")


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


def start_run(target: Path) -> RunRecord:
    """Launch a detached supervisor running `clo optimize -o json` in the target.

    Returns once the run record exists, not when the run ends. Raises TargetError when the
    target is not a git repository and LockHeldError when the target's lock is held.
    """
    runstore.ensure_excluded(target)
    return _launch(target, _current_branch(target), previous_run_id=None, restore_first=False)


def _launch(
    target: Path,
    original_branch: str,
    *,
    previous_run_id: str | None,
    restore_first: bool,
    skipped_records: tuple[str, ...] = (),
) -> RunRecord:
    """Take the lock (recovering a stale one), optionally restore the target, and start a supervisor.

    A stale lock whose run left a record is recovered: its surviving `clo` group is ended, its
    lock cleared, and the target restored to that run's original branch, which the new run
    records as its own. A live holder raises LockHeldError.
    """
    run_id = runstore.new_run_id()
    cleared: ClearedLock | None = None
    stale_record: RunRecord | None = None
    try:
        runstore.acquire_lock(target, run_id)
    except LockHeldError:
        stale = runstore.stale_lock(target)
        if stale is None:
            raise
        stale_record = None if stale.run_id is None else runstore.read_record(target, stale.run_id)
        if stale_record is not None:
            _end_clo_group(stale_record, _SUPERVISOR_EXIT_SECONDS)
        if not runstore.clear_stale_lock(target, stale):
            raise
        cleared = stale
        runstore.acquire_lock(target, run_id)
        if stale_record is not None:
            original_branch = stale_record.original_branch
            restore_first = True
    if not restore_first:
        # The target may still sit on the run branch of a halted or done run; the branch to
        # return the operator to is that run's original branch, not the leftover run branch.
        previous = get_status(target)
        if previous is not None and previous.run_branch == original_branch:
            original_branch = previous.original_branch
            restore_first = True
    restore_refused = False
    try:
        if restore_first:
            try:
                restore_target(target, original_branch)
            except BaseException:
                restore_refused = True
                raise
        _check_launchable(target)
    except BaseException as failure:
        runstore.release_lock(target, run_id)
        if restore_refused and cleared is not None and cleared.run_id is not None:
            # The old run's branch is still checked out: hand the lock back so `stop` and a
            # later start can retry the restore.
            try:
                runstore.acquire_lock(target, cleared.run_id)
            except LockHeldError:
                failure.add_note(
                    "the stale lock could not be handed back: another starter took the lock first"
                )
        raise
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
    except BaseException:
        runstore.release_lock(target, run_id)
        raise
    # A caller that outlives the supervisor must reap it, or its zombie reads as a live pid.
    threading.Thread(target=supervisor.wait, daemon=True).start()
    record = RunRecord(
        run_id=run_id,
        original_branch=original_branch,
        supervisor_pid=supervisor.pid,
        supervisor_proc_start=procident.start_marker(supervisor.pid),
        started_at=datetime.now(UTC),
        previous_run_id=previous_run_id,
        cleared_lock=cleared,
        skipped_records=skipped_records,
    )
    try:
        runstore.write_record(target, record)
    except BaseException:
        supervisor.kill()
        runstore.release_lock(target, run_id)
        raise
    return record


def _check_launchable(target: Path) -> None:
    """Refuse a launch the target is not ready for.

    Runs `clo scaffold-check` through `trellis.clo.scaffold_check` and raises
    ScaffoldInvalidError giving the failure count or error code, never `clo`'s text, when the target is not valid, then calls
    `require_confirmed_setup`. Called by `_launch` with the lock held and the target restored.
    """
    report = scaffold_check(target)
    if not report.valid:
        if report.code is not None:
            detail = f"clo scaffold-check reported {report.code}"
        else:
            count = len(report.errors)
            detail = f"{count} scaffold check{'' if count == 1 else 's'} failed"
        raise ScaffoldInvalidError(f"the scaffold in {target} is not valid: {detail}")
    require_confirmed_setup(target)


def follow_run(target: Path, *, poll_seconds: float = 0.2) -> Iterator[ProgressEvent]:
    """Yield the progress events of the target's latest run, past and future, until it ends.

    Reads only the run record and the run's captured stderr, so it works from any process. Yields
    every event already captured, then new ones as they are written, parsing complete lines and
    ignoring lines that are not progress events. Returns once the derived state is `halted`,
    `stopped` or `done` and the capture has been read to its end, so a finished run yields its
    events and returns. Raises NothingToFollowError when the target has no run. The caller cancels
    by closing the iterator; each wait is at most `poll_seconds`.
    """
    first = get_status(target)
    if first is None:
        raise NothingToFollowError(f"no run recorded for {target} to follow")
    run_id = first.run_id
    path = runstore.stderr_path(target, run_id)
    offset = 0
    pending = b""
    while True:
        # Read the state before draining: the supervisor writes the terminal record after the
        # pipes drain, so a terminal state seen first means the drain below reaches the end.
        current = _status_of(target, run_id)
        ended = current is not None and current.state in _TERMINAL_STATES
        if ended and current is not None and current.state == "halted" and _stop_in_progress(
            target, run_id
        ):
            # A stop kills `clo`, so the supervisor records `halted` before `stop_run` records
            # `stopped`; the run is not over until then.
            ended = False
        try:
            with path.open("rb") as handle:
                handle.seek(offset)
                data = handle.read()
        except FileNotFoundError:
            data = b""
        offset += len(data)
        pending += data
        *lines, pending = pending.split(b"\n")
        for raw in lines:
            event = parse_progress_line(raw.decode("utf-8", errors="replace"))
            if event is not None:
                yield event
        if ended:
            return
        time.sleep(poll_seconds)


def _stop_in_progress(target: Path, run_id: str) -> bool:
    """True while an operator's stop of this run has marked it but not yet released its lock.

    A stop that was refused or crashed leaves the same marker and lock, so the marker counts only
    for `_STOP_GRACE_SECONDS`; after that the run is reported as the halt it is.
    """
    marker = runstore.stop_marker_path(target, run_id)
    try:
        age = time.time() - marker.stat().st_mtime
    except FileNotFoundError:
        return False
    return age < _STOP_GRACE_SECONDS and runstore.read_lock_holder(target) == run_id


def restart_run(target: Path) -> RunRecord:
    """Start a new run after the target's latest run was `halted` or `stopped`.

    First restores the target to the previous run's original branch, which the new run records as
    its own, then launches as `start_run` does and names the previous run in `previous_run_id`.
    Never retries by itself. Raises RestartRefusedError when no run exists or the latest run is
    `pending`, `running` or `done`, and LockHeldError when the target's lock is still held.
    """
    previous = get_status(target)
    if previous is None:
        raise RestartRefusedError(f"no run recorded for {target} to restart")
    if previous.state not in ("halted", "stopped"):
        raise RestartRefusedError(
            f"run {previous.run_id} is {previous.state}; only a halted or stopped run can restart"
        )
    runstore.ensure_excluded(target)
    return _launch(
        target,
        previous.original_branch,
        previous_run_id=previous.run_id,
        restore_first=True,
        skipped_records=previous.skipped_records,
    )


def get_status(target: Path) -> RunStatus | None:
    """Report the current run's state, or the most recent run's. None when no run was recorded."""
    scan = runstore.scan_runs(target)
    run_id = scan.latest_run_id
    if run_id is None:
        return None
    return _status_of(target, run_id, scan.skipped_records)


def _status_of(
    target: Path, run_id: str, skipped_records: tuple[str, ...] = ()
) -> RunStatus | None:
    """Report one run's status from its own record, without scanning the store."""
    record = runstore.read_record(target, run_id)
    if record is None:
        return None
    state, halt_class, reason = derive_state(
        record, supervisor_alive=runstore.supervisor_alive(target, run_id)
    )
    tail = runstore.read_stderr_tail(target, run_id)
    progress = latest_progress(tail)
    halt_message = None
    if state == "halted" and (record.exit_code is not None or record.halt_code is not None):
        error = final_error(tail)
        halt_message = None if error is None else error.message
    run_branch = record.run_branch
    if run_branch is None and progress is not None:
        run_branch = run_branch_of(progress)
    return RunStatus(
        run_id=run_id,
        state=state,
        halt_code=record.halt_code,
        halt_class=halt_class,
        reason=reason,
        original_branch=record.original_branch,
        run_branch=run_branch,
        progress=progress,
        record=record,
        skipped_records=skipped_records,
        halt_message=halt_message,
    )


def stop_run(target: Path, *, term_timeout: float = 10.0) -> RunStatus:
    """Stop the target's run: SIGTERM to the clo process group, SIGKILL after `term_timeout`.

    Then remove the orphan worktree, check out the original branch, record `stopped` and
    release the lock. Raises NothingToStopError when no run holds the lock.
    """
    run_id = runstore.read_lock_holder(target)
    if run_id is None:
        raise NothingToStopError(f"no run holds the lock on {target}")
    record = runstore.read_record(target, run_id)
    if record is None:
        runstore.release_lock(target, run_id)
        raise NothingToStopError(f"run {run_id} was still starting and left no record")

    def beat() -> None:
        # The marker's age is how `follow` tells a stop that is working from one that died.
        runstore.create_stop_marker(target, run_id, _STOP_REASON)

    beat()
    _end_clo_group(record, term_timeout, beat)
    beat()
    _await_supervisor_exit(record.supervisor_pid, record.supervisor_proc_start, beat)
    beat()
    # The supervisor has stopped writing, so this read sees its last record.
    latest = runstore.read_record(target, run_id) or record
    if latest.state in ("done", "halted", "stopped"):
        # The run ended on its own before the stop landed; keep its outcome.
        runstore.release_lock(target, run_id)
        return _reported(target)
    error = final_error(runstore.read_stderr_tail(target, run_id))
    if error is not None:
        # `clo` halted before the stop landed and the supervisor never recorded it.
        runstore.write_record(target, halted_record(latest, None, error))
        runstore.release_lock(target, run_id)
        return _reported(target)
    if latest.clo_pid != record.clo_pid:
        _end_clo_group(latest, term_timeout, beat)
        beat()
    restore_target(target, latest.original_branch)
    stopped = latest.model_copy(
        update={"state": "stopped", "stop_reason": _STOP_REASON, "ended_at": datetime.now(UTC)}
    )
    runstore.write_record(target, stopped)
    runstore.release_lock(target, run_id)
    return _reported(target)


def _reported(target: Path) -> RunStatus:
    status = get_status(target)
    assert status is not None
    return status


def _group_running(pgid: int, marker: str | None) -> bool:
    """Whether the recorded `clo` group still has members worth signalling.

    The group is ours while its leader is the recorded process (`verified`) or while no process
    holds the leader's pid (`gone`) and members remain. A leader that is another process or
    cannot be verified is never ours.
    """
    identity = procident.check(pgid, marker)
    if identity == "verified":
        return True
    if identity != "gone":
        return False
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _signal_group(pgid: int, sig: signal.Signals) -> None:
    try:
        os.killpg(pgid, sig)
    except ProcessLookupError:
        pass


def _end_clo_group(
    record: RunRecord, term_timeout: float, heartbeat: Callable[[], None] = lambda: None
) -> None:
    """SIGTERM the record's `clo` group, then SIGKILL it if it outlives `term_timeout`.

    Signals only a group that `_group_running` accepts; anything else counts as already exited.
    """
    pgid = record.clo_pid
    if pgid is None:
        return
    marker = record.clo_proc_start
    if not _group_running(pgid, marker):
        return
    _signal_group(pgid, signal.SIGTERM)
    deadline = time.monotonic() + term_timeout
    while _group_running(pgid, marker) and time.monotonic() < deadline:
        heartbeat()
        time.sleep(_POLL_SECONDS)
    if _group_running(pgid, marker):
        _signal_group(pgid, signal.SIGKILL)
        kill_deadline = time.monotonic() + _SUPERVISOR_EXIT_SECONDS
        while _group_running(pgid, marker) and time.monotonic() < kill_deadline:
            heartbeat()
            time.sleep(_POLL_SECONDS)


def _await_supervisor_exit(
    pid: int, marker: str | None, heartbeat: Callable[[], None] = lambda: None
) -> None:
    """Wait for the supervisor to exit so it cannot write after the stopper; kill it if stuck.

    Only a process verified as the recorded supervisor is waited on or killed.
    """
    deadline = time.monotonic() + _SUPERVISOR_EXIT_SECONDS
    while procident.check(pid, marker) == "verified" and time.monotonic() < deadline:
        heartbeat()
        time.sleep(_POLL_SECONDS)
    if procident.check(pid, marker) == "verified":
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def check_resources(timeout: float = CHECK_TIMEOUT_SECONDS) -> CheckReport:
    """Check ComfyUI and both endpoint tiers, in that order; one failure never stops the others.

    A missing or malformed config fails all three with the config's reason. A tier whose key
    variable is unset or empty fails as `key-unset` without any request.
    """
    started = time.monotonic()
    _log.info("check started")
    report = _check_resources(timeout)
    _log.info(
        "check finished ok=%s results=%s duration=%.2fs",
        report.ok,
        ",".join(f"{r.resource}:{r.reason or r.status}" for r in report.results),
        time.monotonic() - started,
    )
    return report


def _check_resources(timeout: float) -> CheckReport:
    try:
        config = load_config(os.environ)
    except ConfigError as error:
        resources: tuple[CheckResource, ...] = ("comfyui", "local", "frontier")
        return CheckReport(
            results=tuple(
                CheckResult(resource=name, status="failed", reason=error.reason)
                for name in resources
            )
        )
    return CheckReport(
        results=(
            comfyui.check_health(config.comfyui_url, timeout),
            _check_tier("local", config.local, timeout),
            _check_tier("frontier", config.frontier, timeout),
        )
    )


def _check_tier(
    resource: Literal["local", "frontier"], tier: TierConfig, timeout: float
) -> CheckResult:
    key = os.environ.get(tier.key_env, "")
    if not key:
        return CheckResult(
            resource=resource, status="failed", reason="key-unset", variable=tier.key_env
        )
    return endpoints.check_endpoint(
        resource, tier.base_url, key, timeout, key_variable=tier.key_env
    )
