"""Studio thread and attachment failures."""

from enum import StrEnum


class ErrorKind(StrEnum):
    REPLY_IN_PROGRESS = "reply_in_progress"
    REPLY_NOT_FOUND = "reply_not_found"
    REPLY_NOT_ACTIVE = "reply_not_active"
    THREAD_UNREADABLE = "thread_unreadable"
    BRANCH_NOT_FOUND = "branch_not_found"
    ATTACHMENT_INVALID = "attachment_invalid"
    ATTACHMENT_NOT_FOUND = "attachment_not_found"


class StudioError(Exception):
    def __init__(self, kind: ErrorKind, message: str) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message


class InvalidAction(ValueError):
    """A recoverable correction for the operator."""
