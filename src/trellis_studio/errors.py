"""The studio's declared failure vocabulary and its wire shape."""

from enum import StrEnum

from pydantic import BaseModel


class ErrorKind(StrEnum):
    DIRECTORY_NOT_EMPTY = "directory_not_empty"
    INVALID_DIRECTORY = "invalid_directory"
    PROJECT_ALREADY_OPEN = "project_already_open"
    NO_PROJECT_OPEN = "no_project_open"
    PROJECT_READ_ONLY = "project_read_only"
    PROJECT_CREATION_FAILED = "project_creation_failed"
    DIRECTORY_MISSING = "directory_missing"
    DIRECTORY_UNREADABLE = "directory_unreadable"
    NOT_A_TRELLIS_PROJECT = "not_a_trellis_project"
    PROJECT_MARKER_INVALID = "project_marker_invalid"
    PROJECT_OPEN_ELSEWHERE = "project_open_elsewhere"
    LOCATION_NOT_FOUND = "location_not_found"
    RUN_CONFIG_MISSING = "run_config_missing"
    RUN_CONFIG_INVALID = "run_config_invalid"
    RUN_CONFIG_INCOMPLETE = "run_config_incomplete"
    OUTPUT_CAPACITY_EXCEEDED = "output_capacity_exceeded"
    REAL_RENDER_NOT_CONFIRMED = "real_render_not_confirmed"
    VERSION_NOT_CURRENT = "version_not_current"
    FORK_IS_IDLE = "fork_is_idle"
    BRANCH_HAS_ACTIVE_ATTEMPT = "branch_has_active_attempt"
    ATTEMPT_NOT_FOUND = "attempt_not_found"
    ATTEMPT_NOT_FAILED = "attempt_not_failed"
    ENGINE_UNAVAILABLE = "engine_unavailable"
    COMFYUI_UNREACHABLE = "comfyui_unreachable"
    ENGINE_REPORT_MALFORMED = "engine_report_malformed"
    OUTPUT_NOT_FOUND = "output_not_found"
    OUTPUT_CHANGED = "output_changed"
    OUTPUT_NOT_DOWNLOADABLE = "output_not_downloadable"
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
    FORK_SOURCE_RUNNING = "fork_source_running"
    FORK_RUN_CONFIG_UNREADABLE = "fork_run_config_unreadable"
    FORK_SOURCE_LOG_UNREADABLE = "fork_source_log_unreadable"
    FORK_WRITE_FAILED = "fork_write_failed"
    FORK_REQUEST_CONFLICT = "fork_request_conflict"
    FORK_NOT_FOUND = "fork_not_found"
    FORK_DAMAGED = "fork_damaged"
    FORK_TITLE_INVALID = "fork_title_invalid"
    REVISION_NOT_FOUND = "revision_not_found"
    MAIN_UNREADABLE = "main_unreadable"
    ACCEPTANCE_REFUSED = "acceptance_refused"
    ACCEPTANCE_SOURCE_CHANGED = "acceptance_source_changed"
    MAIN_CHANGED = "main_changed"
    WORKING_TREE_CONFLICT = "working_tree_conflict"
    MAIN_WRITE_FAILED = "main_write_failed"
    TRUSTED_ENTRY_INVALID = "trusted_entry_invalid"
    TRUSTED_STORE_UNAVAILABLE = "trusted_store_unavailable"
    TRUSTED_ENTRY_FAILED = "trusted_entry_failed"
    TRUSTED_VALUE_DETECTED = "trusted_value_detected"
    TRUSTED_HANDLE_NOT_FOUND = "trusted_handle_not_found"
    RUN_NOT_FOUND = "run_not_found"
    EXPERIMENT_NOT_FOUND = "experiment_not_found"
    BASELINE_NOT_FOUND = "baseline_not_found"
    BASE_NOT_FOUND = "base_not_found"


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
