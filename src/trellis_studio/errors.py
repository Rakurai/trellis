"""The studio's declared failure vocabulary and its wire shape."""

from enum import StrEnum

from pydantic import BaseModel


class ErrorKind(StrEnum):
    DIRECTORY_NOT_EMPTY = "directory_not_empty"
    INVALID_DIRECTORY = "invalid_directory"
    PROJECT_ALREADY_OPEN = "project_already_open"
    NO_PROJECT_OPEN = "no_project_open"
    DIRECTORY_MISSING = "directory_missing"
    DIRECTORY_UNREADABLE = "directory_unreadable"
    NOT_A_TRELLIS_PROJECT = "not_a_trellis_project"
    PROJECT_OPEN_ELSEWHERE = "project_open_elsewhere"
    START_REFUSED = "start_refused"
    OPTIMUS_UNAVAILABLE = "optimus_unavailable"
    OUTPUT_NOT_FOUND = "output_not_found"
    OUTPUT_UNREADABLE = "output_unreadable"
    REPLY_IN_PROGRESS = "reply_in_progress"
    REPLY_NOT_FOUND = "reply_not_found"
    REPLY_NOT_ACTIVE = "reply_not_active"
    THREAD_UNREADABLE = "thread_unreadable"
    BRANCH_NOT_FOUND = "branch_not_found"
    CARD_NOT_FOUND = "card_not_found"
    NO_OPEN_CARD = "no_open_card"
    RUN_ACTIVE = "run_active"
    CARD_RUNNING = "card_running"
    NOT_RUNNING = "not_running"
    ATTACHMENT_INVALID = "attachment_invalid"
    ATTACHMENT_NOT_FOUND = "attachment_not_found"
    INVALID_BRANCH_NAME = "invalid_branch_name"
    BRANCH_EXISTS = "branch_exists"
    BRANCH_PROTECTED = "branch_protected"
    NOT_APPROVABLE = "not_approvable"
    TARGET_MOVED = "target_moved"
    INTEGRATE_REFUSED = "integrate_refused"
    RECORD_REFUSED = "record_refused"
    REPLY_RUNNING = "reply_running"
    DRAFT_INVALID = "draft_invalid"


class OptimusFailure(BaseModel):
    """What Optimus's own error document said besides its message, which stays the error's message. The vocabularies
    are open strings: Optimus may add to them. The caller contract's Error has a code and the item and run it names, and
    no category, stage or guidance: those stay empty."""

    code: str
    category: str = ""
    stage: str = ""
    guidance: str = ""
    iteration: str | None = None
    exploration: str | None = None
    run: str | None = None


class ErrorBody(BaseModel):
    kind: ErrorKind
    message: str
    optimus: OptimusFailure | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class StudioError(Exception):
    """A declared failure; the route boundary maps its kind to a status."""

    def __init__(self, kind: ErrorKind, message: str, optimus: OptimusFailure | None = None) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.optimus = optimus
