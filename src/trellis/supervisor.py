"""Detached supervisor: `python -m trellis.supervisor <target> <run-id>`.

It is the only writer of the run record while the run is live. It runs `clo`, copies its
output verbatim to the capture files, and records how the run ended.
"""

from __future__ import annotations

import os
import signal
import sys
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import IO

from trellis import procident, runstore
from trellis.clo import (
    CloUnavailableError,
    classify_halt,
    final_error,
    parse_progress_line,
    run_branch_of,
    spawn,
)
from trellis.models import CloError, RunRecord

_RECORD_WAIT_SECONDS = 30.0
_DRAIN_SECONDS = 5.0


def _wait_for_record(target: Path, run_id: str) -> RunRecord | None:
    deadline = time.monotonic() + _RECORD_WAIT_SECONDS
    while time.monotonic() < deadline:
        record = runstore.read_record(target, run_id)
        if record is not None:
            return record
        time.sleep(0.02)
    return None


def _copy(pipe: IO[bytes], destination: Path, on_line: Callable[[str], None] | None = None) -> None:
    with destination.open("wb") as out:
        for raw in iter(pipe.readline, b""):
            out.write(raw)
            out.flush()
            if on_line is not None:
                on_line(raw.decode("utf-8", errors="replace"))


def _read_final_error(target: Path, run_id: str) -> CloError | None:
    path = runstore.stderr_path(target, run_id)
    if not path.exists():
        return None
    return final_error(path.read_text(encoding="utf-8", errors="replace"))


def _finish(target: Path, record: RunRecord, exit_code: int | None, reason: str | None) -> None:
    """Write the terminal record unless a stop was requested, then the stopper owns it."""
    if runstore.read_stop_marker(target, record.run_id) is not None:
        return
    if exit_code == 0:
        final = record.model_copy(
            update={"state": "done", "exit_code": 0, "ended_at": datetime.now(UTC)}
        )
    else:
        error = _read_final_error(target, record.run_id)
        final = record.model_copy(
            update={
                "state": "halted",
                "exit_code": exit_code,
                "halt_code": error.code if error else None,
                "halt_class": classify_halt(error.code if error else None),
                "reason": error.message if error else reason,
                "ended_at": datetime.now(UTC),
            }
        )
    runstore.write_record(target, final)
    runstore.release_lock(target, record.run_id)


def _kill_group(pgid: int) -> None:
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def supervise(target: Path, run_id: str) -> None:
    pending = _wait_for_record(target, run_id)
    if pending is None:
        runstore.release_lock(target, run_id)
        return
    record: RunRecord = pending
    if runstore.read_stop_marker(target, run_id) is not None:
        return
    try:
        process = spawn(target)
    except CloUnavailableError as exc:
        _finish(target, record, None, str(exc))
        return
    assert process.stdout is not None and process.stderr is not None
    record = record.model_copy(
        update={
            "state": "running",
            "clo_pid": process.pid,
            "clo_proc_start": procident.start_marker(process.pid),
        }
    )
    runstore.write_record(target, record)
    if runstore.read_stop_marker(target, run_id) is not None:
        # A stop arrived before clo_pid was recorded, so the stopper could not signal the group.
        _kill_group(process.pid)

    branch_seen = threading.Event()

    def note_progress(line: str) -> None:
        nonlocal record
        event = parse_progress_line(line)
        if event is not None and not branch_seen.is_set():
            branch_seen.set()
            record = record.model_copy(update={"run_branch": run_branch_of(event)})
            runstore.write_record(target, record)

    copiers = [
        threading.Thread(
            target=_copy,
            args=(process.stderr, runstore.stderr_path(target, run_id), note_progress),
            daemon=True,
        ),
        threading.Thread(
            target=_copy,
            args=(process.stdout, runstore.stdout_path(target, run_id)),
            daemon=True,
        ),
    ]
    for copier in copiers:
        copier.start()
    exit_code = process.wait()
    # A descendant that outlives clo may hold the pipes open; do not wait for it forever.
    for copier in copiers:
        copier.join(timeout=_DRAIN_SECONDS)
    _finish(target, record, exit_code, f"clo exited with code {exit_code}")


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("usage: python -m trellis.supervisor <target> <run-id>\n")
        return 64
    supervise(Path(argv[0]), argv[1])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
