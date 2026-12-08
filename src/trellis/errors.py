"""Failures the lifecycle operations report to their callers."""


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
