"""The only module that knows how `clo` is invoked and what its progress output looks like."""

from __future__ import annotations

import json

from pydantic import ValidationError

from trellis.models import ProgressEvent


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
