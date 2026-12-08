"""Run record, capture-file paths and the target lock under `<target>/.trellis/`."""

from __future__ import annotations

import os
import secrets
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from trellis import procident
from trellis.errors import LockHeldError, RecordError, TargetError
from trellis.models import ClearedLock, RunRecord, RunScan

STORE_DIR = ".trellis"
_GIT_TIMEOUT = 30
_STDERR_TAIL_BYTES = 256 * 1024


def store_dir(target: Path) -> Path:
    return target / STORE_DIR


def runs_dir(target: Path) -> Path:
    return store_dir(target) / "runs"


def record_path(target: Path, run_id: str) -> Path:
    return runs_dir(target) / f"{run_id}.json"


def stderr_path(target: Path, run_id: str) -> Path:
    return runs_dir(target) / f"{run_id}.stderr"


def read_stderr_tail(target: Path, run_id: str) -> str:
    """The last `_STDERR_TAIL_BYTES` of the run's captured stderr, starting at a line boundary."""
    try:
        with stderr_path(target, run_id).open("rb") as handle:
            size = handle.seek(0, 2)
            start = max(0, size - _STDERR_TAIL_BYTES)
            handle.seek(start)
            data = handle.read()
    except FileNotFoundError:
        return ""
    if start > 0:
        data = data.partition(b"\n")[2]
    return data.decode("utf-8", errors="replace")


def stdout_path(target: Path, run_id: str) -> Path:
    return runs_dir(target) / f"{run_id}.stdout"


def stop_marker_path(target: Path, run_id: str) -> Path:
    return runs_dir(target) / f"{run_id}.stop"


def lock_path(target: Path) -> Path:
    return store_dir(target) / "lock"


def new_run_id() -> str:
    """A run id `YYYYMMDDTHHMMSS-<6 hex>` that sorts by start time."""
    return f"{datetime.now(UTC):%Y%m%dT%H%M%S}-{secrets.token_hex(3)}"


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def write_record(target: Path, record: RunRecord) -> None:
    """Replace the run's record atomically; a reader sees the old or the new, never a part."""
    _atomic_write(record_path(target, record.run_id), record.model_dump_json(indent=2))


def read_record(target: Path, run_id: str) -> RunRecord | None:
    """The run's record, or None when it does not exist. A malformed record raises RecordError.

    The error names the file and never quotes its content.
    """
    try:
        text = record_path(target, run_id).read_text()
    except FileNotFoundError:
        return None
    try:
        return RunRecord.model_validate_json(text)
    except ValidationError:
        raise RecordError(f"run record {record_path(target, run_id).name} is malformed") from None


def latest_run_id(target: Path) -> str | None:
    """The id of the most recently started run with a readable record, or None when there is none.

    Raises RecordError when records exist and none is readable.
    """
    return scan_runs(target).latest_run_id


def scan_runs(target: Path) -> RunScan:
    """Read every record: the most recently started run, and the record files that were skipped.

    Latest is by `(started_at, run id)`. A malformed record is skipped and named in
    `skipped_records` by file name. When every record is malformed, raises RecordError naming
    them, because an unreadable store is a failure and not an empty one.
    """
    # Ids carry whole seconds only, so runs started within one second order by `started_at`.
    started: list[tuple[datetime, str]] = []
    skipped: list[str] = []
    for path in sorted(runs_dir(target).glob("*.json")):
        try:
            record = read_record(target, path.stem)
        except RecordError:
            skipped.append(path.name)
            continue
        if record is not None:
            started.append((record.started_at, path.stem))
    if skipped and not started:
        raise RecordError(f"no readable run record; malformed: {', '.join(skipped)}")
    return RunScan(
        latest_run_id=max(started)[1] if started else None, skipped_records=tuple(skipped)
    )


def stale_lock(target: Path) -> ClearedLock | None:
    """The target's lock when its holder is gone, else None.

    Stale means the lock names no run, or names a run whose record exists and whose supervisor is
    not alive (see `supervisor_alive`). A free lock, a live holder and a holder that has no record
    yet (a launch in progress) are not stale.
    """
    try:
        holder = lock_path(target).read_text().strip()
    except FileNotFoundError:
        return None
    if not holder:
        return ClearedLock(run_id=None)
    if read_record(target, holder) is None or supervisor_alive(target, holder):
        return None
    return ClearedLock(run_id=holder)


def clear_stale_lock(target: Path, stale: ClearedLock) -> bool:
    """Remove the lock only if it still names `stale.run_id`; return whether this call removed it.

    Of several concurrent callers clearing the same stale lock at most one returns True, and none
    removes a lock another caller has since taken.
    """
    path = lock_path(target)
    wanted = stale.run_id or ""
    if read_lock_holder(target) != stale.run_id:
        return False
    # Renaming is atomic, so of several callers one claims the lock and the rest find it absent.
    claimed = path.with_name(f".lock.{secrets.token_hex(4)}.clearing")
    try:
        os.rename(path, claimed)
    except FileNotFoundError:
        return False
    try:
        if claimed.read_text().strip() == wanted:
            return True
        # The lock changed hands between the check and the claim: put it back.
        try:
            os.link(claimed, path)
        except FileExistsError:
            pass
        return False
    finally:
        claimed.unlink(missing_ok=True)


def ensure_excluded(target: Path) -> None:
    """Add `.trellis` to the repository's `info/exclude` once. Raises TargetError on a git fault."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--git-path", "info/exclude"],
            cwd=target,
            check=False,
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TargetError(f"cannot run git in {target}: {exc}") from exc
    if result.returncode != 0:
        raise TargetError(f"{target} is not a git repository")
    exclude = Path(result.stdout.strip())
    if not exclude.is_absolute():
        exclude = target / exclude
    existing = exclude.read_text() if exclude.exists() else ""
    if STORE_DIR in (line.strip().rstrip("/") for line in existing.splitlines()):
        return
    exclude.parent.mkdir(parents=True, exist_ok=True)
    separator = "" if not existing or existing.endswith("\n") else "\n"
    with exclude.open("a") as handle:
        handle.write(f"{separator}{STORE_DIR}\n")


def read_lock_holder(target: Path) -> str | None:
    """The run id holding the target's lock, or None when the lock is free."""
    try:
        holder = lock_path(target).read_text().strip()
    except FileNotFoundError:
        return None
    return holder or None


def supervisor_alive(target: Path, run_id: str) -> bool:
    """Whether the run's supervisor process is alive. A run with no record yet is still starting.

    A recorded pid now held by a different process reads as gone. A record with no recorded start
    marker falls back to whether the pid exists.
    """
    record = read_record(target, run_id)
    if record is None:
        return True
    identity = procident.check(record.supervisor_pid, record.supervisor_proc_start)
    return identity in ("verified", "unverifiable")


def acquire_lock(target: Path, run_id: str) -> None:
    """Take the target's lock for `run_id`, or raise LockHeldError naming the holder.

    The lock is published already holding its run id (written to a temporary file and hard-linked
    into place), so a reader never sees a half-made lock, and of any number of concurrent callers
    exactly one succeeds.
    """
    path = lock_path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".lock.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(run_id)
        try:
            os.link(tmp, path)
        except FileExistsError:
            holder = read_lock_holder(target)
            if holder is None:
                raise LockHeldError(
                    "target lock is held but names no run; `trellis start` clears it"
                ) from None
            if supervisor_alive(target, holder):
                raise LockHeldError(
                    f"run {holder} holds the target lock and its supervisor is live; "
                    "stop it with `trellis stop`"
                ) from None
            raise LockHeldError(
                f"run {holder} holds the target lock but its supervisor is gone; "
                "`trellis stop` clears it"
            ) from None
    finally:
        Path(tmp).unlink(missing_ok=True)


def release_lock(target: Path, run_id: str) -> None:
    """Remove the lock if `run_id` holds it. A free lock or another holder is left alone."""
    if read_lock_holder(target) == run_id:
        lock_path(target).unlink(missing_ok=True)


def create_stop_marker(target: Path, run_id: str, reason: str) -> None:
    """Record that a stop was requested, atomically, before the process group is signalled."""
    _atomic_write(stop_marker_path(target, run_id), reason)


def read_stop_marker(target: Path, run_id: str) -> str | None:
    """The reason in the run's stop marker, or None when no stop was requested."""
    try:
        return stop_marker_path(target, run_id).read_text()
    except FileNotFoundError:
        return None
