"""The studio's declared failure vocabulary and its wire shape."""

from enum import StrEnum

from pydantic import BaseModel


class ErrorKind(StrEnum):
    DIRECTORY_NOT_EMPTY = "directory_not_empty"
    INVALID_DIRECTORY = "invalid_directory"
    PROJECT_ALREADY_OPEN = "project_already_open"
    NO_PROJECT_OPEN = "no_project_open"
    PROJECT_CREATION_FAILED = "project_creation_failed"
    DIRECTORY_MISSING = "directory_missing"
    DIRECTORY_UNREADABLE = "directory_unreadable"
    NOT_A_TRELLIS_PROJECT = "not_a_trellis_project"
    PROJECT_MARKER_INVALID = "project_marker_invalid"
    PROJECT_OPEN_ELSEWHERE = "project_open_elsewhere"
    LOCATION_NOT_FOUND = "location_not_found"
    REFERENCE_INVALID = "reference_invalid"
    REFERENCE_TOO_LARGE = "reference_too_large"
    REFERENCE_NOT_FOUND = "reference_not_found"
    REFERENCE_UNREADABLE = "reference_unreadable"
    REPLY_IN_PROGRESS = "reply_in_progress"
    REPLY_NOT_FOUND = "reply_not_found"
    REPLY_NOT_ACTIVE = "reply_not_active"
    THREAD_UNREADABLE = "thread_unreadable"
    WORKFLOW_INVALID = "workflow_invalid"
    PROPOSAL_INVALID = "proposal_invalid"
    PROPOSAL_VERSION_NOT_FOUND = "proposal_version_not_found"
    PROPOSAL_UNREADABLE = "proposal_unreadable"


class ErrorBody(BaseModel):
    kind: ErrorKind
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody


class StudioError(Exception):
    """A declared failure; the route boundary maps its kind to a status."""

    def __init__(self, kind: ErrorKind, message: str) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
