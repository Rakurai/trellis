"""The only module that knows how `clo` is invoked and what its progress output looks like."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from pydantic import ValidationError

from trellis.errors import TrellisError
from trellis.models import CloError, HaltClass, ProgressEvent, ScaffoldReport

_ARGV = ["clo", "optimize", "-o", "json"]
_SCAFFOLD_ARGV = ["clo", "scaffold-check", "-o", "json"]
_SCAFFOLD_TIMEOUT = 60


class CloUnavailableError(TrellisError):
    """The `clo` executable could not be started."""


class CloContractError(TrellisError):
    """`clo` produced output that does not match the documented contract."""


def scaffold_check(target: Path) -> ScaffoldReport:
    """Run `clo scaffold-check -o json` in `target` with an explicit timeout.

    A `{"valid": ..., "errors": [...]}` object on stdout is the report, whatever the exit code.
    A final error object on stderr (for example a missing manifest) is reported as invalid with
    its code on the report; the message is not kept. Raises CloUnavailableError when `clo` cannot be started and
    CloContractError, naming the field, when neither shape is present or the output is
    malformed.
    """
    try:
        completed = subprocess.run(
            _SCAFFOLD_ARGV,
            cwd=target,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=_SCAFFOLD_TIMEOUT,
            check=False,
        )
    except OSError as exc:
        raise CloUnavailableError(f"cannot start the clo executable: {exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise CloContractError(
            f"clo scaffold-check did not finish within {_SCAFFOLD_TIMEOUT} seconds"
        ) from exc
    report = _scaffold_report(completed.stdout)
    if report is not None:
        return report
    error = final_error(completed.stderr)
    if error is not None:
        return ScaffoldReport(valid=False, errors=(), code=error.code)
    raise CloContractError(
        "clo scaffold-check produced no report: expected a JSON object with `valid` and "
        f"`errors` on stdout (exit code {completed.returncode})"
    )


def _scaffold_report(stdout_text: str) -> ScaffoldReport | None:
    text = stdout_text.strip()
    if not text:
        return None
    try:
        payload = json.loads(text)
    except ValueError as exc:
        raise CloContractError(
            f"clo scaffold-check stdout is not valid JSON: {exc.__class__.__name__}"
        ) from exc
    if not isinstance(payload, dict) or "valid" not in payload:
        return None
    try:
        return ScaffoldReport.model_validate(payload)
    except ValidationError as exc:
        fields = ", ".join(str(".".join(map(str, e["loc"]))) for e in exc.errors())
        raise CloContractError(
            f"clo scaffold-check report has an invalid field: {fields}"
        ) from exc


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


def final_error(stderr_text: str) -> CloError | None:
    """Return the last JSON object with a string `code` and `message` in captured stderr.

    Progress events carry no `code`, so they never match; library warnings and truncated JSON
    are skipped. None means `clo` wrote no error object, for example when it was killed.
    """
    latest: CloError | None = None
    for line in stderr_text.splitlines():
        text = line.strip()
        if not text.startswith("{"):
            continue
        try:
            latest_candidate = CloError.model_validate(json.loads(text))
        except (ValueError, ValidationError):
            continue
        latest = latest_candidate
    return latest


_HALT_CLASSES: dict[str, HaltClass] = {
    "transient_halt": "retryable",
    "role_halt": "needs-operator",
    "observer_halt": "needs-operator",
}


def classify_halt(code: str | None) -> HaltClass:
    """Map a `clo` error code to the action it needs from the operator.

    `transient_halt` is `retryable`; `role_halt` and `observer_halt` are `needs-operator`;
    any other code, and None for no error object, is `unclassified`.
    """
    return _HALT_CLASSES.get(code, "unclassified") if code is not None else "unclassified"
