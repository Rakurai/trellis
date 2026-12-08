"""Run record, capture-file paths and the target lock under `<target>/.trellis/`."""

from __future__ import annotations

import os
import secrets
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from trellis.errors import LockHeldError, TargetError
from trellis.models import RunRecord

STORE_DIR = ".trellis"
_GIT_TIMEOUT = 30


def store_dir(target: Path) -> Path:
    return target / STORE_DIR


def runs_dir(target: Path) -> Path:
    return store_dir(target) / "runs"


def record_path(target: Path, run_id: str) -> Path:
    return runs_dir(target) / f"{run_id}.json"


def stderr_path(target: Path, run_id: str) -> Path:
    return runs_dir(target) / f"{run_id}.stderr"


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
    """The run's record, or None when it does not exist. A malformed record raises."""
    try:
        text = record_path(target, run_id).read_text()
    except FileNotFoundError:
        return None
    return RunRecord.model_validate_json(text)


def latest_run_id(target: Path) -> str | None:
    """The id of the most recently started run with a record, or None when there is none."""
    # Ids carry whole seconds only, so runs started within one second order by `started_at`.
    started: list[tuple[datetime, str]] = []
    for path in runs_dir(target).glob("*.json"):
        record = read_record(target, path.stem)
        if record is not None:
            started.append((record.started_at, path.stem))
    return max(started)[1] if started else None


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


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def read_lock_holder(target: Path) -> str | None:
    """The run id holding the target's lock, or None when the lock is free."""
    try:
        holder = lock_path(target).read_text().strip()
    except FileNotFoundError:
        return None
    return holder or None


def supervisor_alive(target: Path, run_id: str) -> bool:
    """Whether the run's supervisor process exists. A run with no record yet is still starting."""
    record = read_record(target, run_id)
    return True if record is None else _pid_alive(record.supervisor_pid)


def acquire_lock(target: Path, run_id: str) -> None:
    """Take the target's lock for `run_id`, or raise LockHeldError naming the holder.

    Creation is `O_EXCL`, so of any number of concurrent callers exactly one succeeds.
    """
    path = lock_path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        holder = read_lock_holder(target)
        if holder is None:
            raise LockHeldError("target lock is held by a run that is still starting") from None
        if supervisor_alive(target, holder):
            raise LockHeldError(
                f"run {holder} holds the target lock and its supervisor is live; "
                "stop it with `trellis stop`"
            ) from None
        raise LockHeldError(
            f"run {holder} holds the target lock but its supervisor is gone; "
            "`trellis stop` clears it"
        ) from None
    with os.fdopen(fd, "w") as handle:
        handle.write(run_id)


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
