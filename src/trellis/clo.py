"""The only module that knows how `clo` is invoked and what its progress output looks like."""

from __future__ import annotations

from trellis.models import ProgressEvent


def parse_progress_line(line: str) -> ProgressEvent | None:
    """Return the progress event on one stderr line, or None for anything else.

    Library warnings, the final error object and truncated JSON are not progress events.
    """
    raise NotImplementedError


def latest_progress(stderr_text: str) -> ProgressEvent | None:
    """Return the last progress event in captured stderr text, parsing line by line."""
    raise NotImplementedError
