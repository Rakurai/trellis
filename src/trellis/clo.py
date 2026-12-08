"""The only module that knows how `clo` is invoked and what its progress output looks like."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from pydantic import ValidationError

from trellis.errors import TrellisError
from trellis.models import ProgressEvent

_ARGV = ["clo", "optimize", "-o", "json"]


class CloUnavailableError(TrellisError):
    """The `clo` executable could not be started."""


def spawn(target: Path) -> subprocess.Popen[bytes]:
    """Start `clo optimize -o json` in `target`, in its own session with both outputs piped.

    The session makes the child's pid its process group id, so one signal reaches its descendants.
    The caller owns the process and must drain both pipes.
    """
    try:
        return subprocess.Popen(
            _ARGV,
            cwd=target,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
    except OSError as exc:
        raise CloUnavailableError(f"cannot start the clo executable: {exc}") from exc


def run_branch_of(event: ProgressEvent) -> str:
    """The branch `clo` creates for the run a progress event belongs to."""
    return f"clo/experiments/{event.run_id}"


def parse_progress_line(line: str) -> ProgressEvent | None:
    """Return the progress event on one stderr line, or None for anything else.

    Library warnings, the final error object and truncated JSON are not progress events.
    """
    text = line.strip()
    if not text.startswith("{"):
        return None
    try:
        payload = json.loads(text)
        return ProgressEvent.model_validate(payload)
    except (ValueError, ValidationError):
        return None


def latest_progress(stderr_text: str) -> ProgressEvent | None:
    """Return the last progress event in captured stderr text, parsing line by line."""
    latest: ProgressEvent | None = None
    for line in stderr_text.splitlines():
        event = parse_progress_line(line)
        if event is not None:
            latest = event
    return latest
