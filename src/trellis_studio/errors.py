"""The studio's declared failure vocabulary and its wire shape."""

from enum import StrEnum

from pydantic import BaseModel


class ErrorKind(StrEnum):
    DIRECTORY_NOT_EMPTY = "directory_not_empty"
    INVALID_DIRECTORY = "invalid_directory"
    PROJECT_ALREADY_OPEN = "project_already_open"
    NO_PROJECT_OPEN = "no_project_open"
    PROJECT_CREATION_FAILED = "project_creation_failed"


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
