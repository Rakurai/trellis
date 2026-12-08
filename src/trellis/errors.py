"""Failures the lifecycle operations report to their callers."""

from typing import Literal


class TrellisError(Exception):
    """Base class for failures a front end shows to the operator."""


class TargetError(TrellisError):
    """The experiment target is not usable, for example not a git repository."""


class LockHeldError(TrellisError):
    """The target already has a run holding its lock, live or left behind."""


class NothingToStopError(TrellisError):
    """The target has no run that is live or left behind in need of cleanup."""


class RestartRefusedError(TrellisError):
    """The target has no halted or stopped latest run to restart."""


class RecordError(TrellisError, ValueError):
    """A run record file exists but is malformed. The message names the file, never its content."""


class ScaffoldInvalidError(TrellisError):
    """`clo scaffold-check` reported the target is not a valid scaffold. The message names the errors."""


class SetupNotConfirmedError(TrellisError):
    """The engineer has not confirmed the target's setup, so a run may not start."""


class NothingToFollowError(TrellisError):
    """The target has no run whose progress could be followed."""


class ConfigError(TrellisError):
    """The Trellis config file is missing or malformed. The message names the file and field, never a value."""

    def __init__(self, reason: Literal["config-missing", "config-malformed"], message: str) -> None:
        super().__init__(message)
        self.reason = reason
