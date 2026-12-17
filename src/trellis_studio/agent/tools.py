"""The agent's operations as an in-process tool server. SDK types stay in the agent module."""

import base64
import json
import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any

from claude_agent_sdk import HookContext, McpSdkServerConfig, SdkMcpTool, create_sdk_mcp_server, tool

from trellis_studio.agent.arguments import (
    DraftArguments,
    InstalledResourcesArguments,
    ReadArguments,
    ReadImageArguments,
    ReadMainRevisionArguments,
    ReadResultArguments,
    ReadWorkflowTextArguments,
)
from trellis_studio.agent.operations import (
    DRAFT_RUN_CONFIG,
    LIST_FORKS,
    LIST_INSTALLED_RESOURCES,
    LIST_MAIN_REVISIONS,
    LIST_REFERENCES,
    OPERATION_NAMES,
    READ_IMAGE,
    READ_MAIN_REVISION,
    READ_PROPOSAL_VERSION,
    READ_RESULT,
    READ_WORKFLOW_TEXT,
    AgentOperations,
    OperationResult,
)

logger = logging.getLogger("trellis_studio")

SERVER = "trellis"
ALLOWED_TOOLS = [f"mcp__{SERVER}__{name}" for name in OPERATION_NAMES]

_FAILED = (
    '{"kind": "refused", "reason": "unavailable", "message": "Trellis could not complete this operation because of '
    'an internal error. Read the proposal again to see whether anything changed before you continue."}'
)
_NAME_CHARACTERS = re.compile(r"[^A-Za-z0-9_.\-]")
_MAX_NAME = 80

_LIST_DESCRIPTION = (
    "List the project's references. Returns {references: [{id, purpose, filename, media_type}]} in the order they were "
    "attached. The purpose is the operator's own words on what the reference is for, and filename and media_type "
    "describe its file. Use them to tell references apart; when they do not settle which reference to use, ask the "
    "operator. read_image returns a reference's image."
)
_READ_DESCRIPTION = (
    "Read one version of the proposal. Returns {kind: 'version', id, source ('agent' or 'operator'), readiness, "
    "run_config, workflow} where workflow summarizes nodes, links, image_slots, every widget value in stored order and "
    "original_characters, the length of the stored text that read_workflow_text returns exactly, or {kind: 'none'} "
    "when no version exists yet. Refused when the id is unknown."
)
_DRAFT_DESCRIPTION = (
    "Save a new version of the proposal from the whole state given. The only operation that changes anything. "
    "Returns {kind: 'saved', created, version_id, readiness}, where readiness lists every missing piece, or a "
    "refusal with a reason and a message saying what to change. A refusal saves nothing."
)
_RESULT_DESCRIPTION = (
    "Read one recorded attempt by its identifier. Returns {kind: 'result', attempt_id, state ('running', 'complete' "
    "or 'interrupted'), run_config_version, explanation (the code of a failed run, or null), explanation_text (its "
    "words, or null), error_details, result}. error_details is {state: 'recorded', phase, code, message, node_id, "
    "prose} with each field the engine did not state null, or {state: 'not_recorded'}. result is null while the "
    "attempt has none, else {evidence ('placeholder', 'unrecorded', 'measured', 'unjudged' or 'unfamiliar'), "
    "qualifies, aggregates (axis to number, or null), checks (the engine's counts by check name: {status, passed, "
    "failed, unverified}), outputs, verdicts}. Each output is {slot_id, index, status, scores, detections "
    "([{element, evidence}] or null), checks ([{name, status, reason}] the engine recorded for the output, or null), "
    "image}, where image is {state: 'available', attempt_id, slot_id} for read_image or {state: 'unavailable'}. An "
    "output also carries recorded_detections (element to 'present', 'absent' or 'not_judged'), missing_evidence "
    "([{kind, target}]), metrics and unreadable_evidence when the engine recorded them. Each verdict is {check_id, "
    "label, kind, scope, measure, threshold, slot_id, verdict, score}, where score is the number measured when the "
    "check is judged on a score. The engine's checks and observations are evidence beside the verdicts and change "
    "none of them. Refused when no attempt has the identifier."
)
_MAIN_DESCRIPTION = (
    "List the revisions on Main, oldest first. Returns {revisions: [{number, source_attempt, run_config_version}]}, "
    "empty while Main has none. read_main_revision reads one in detail."
)
_FORKS_DESCRIPTION = (
    "List the forks. Returns {forks: [...]} where a readable fork is {state: 'ready', fork_id, title (as the operator "
    "sees it), origin_attempt_id, run_config_version, created_at} and a damaged one is {state: 'damaged', fork_id}."
)
_INSTALLED_DESCRIPTION = (
    "List what ComfyUI has installed, by name. kind is 'node_types', 'models' or null for both. Returns "
    "{kind: 'installed_resources', comfyui_version (as ComfyUI reports it, or null), node_types: {state: 'listed', "
    "names} or {state: 'unavailable', message}, models: {state: 'listed', models: [{folder, name}]} or {state: "
    "'unavailable', message}}. A name is exactly as ComfyUI reports it, so a model name keeps its subdirectory. "
    "Unavailable means ComfyUI could not say, which is not an empty list."
)
_WORKFLOW_TEXT_DESCRIPTION = (
    "Read the stored text of one version's workflow exactly as saved, with its formatting and Unicode. Returns "
    "{kind: 'workflow_text', version_id, text, offset, next_offset, total_characters}: text is one page starting at "
    "the character offset (null starts at the beginning). When next_offset is not null the text goes on, so call "
    "again with offset set to next_offset until it is null. Returns {kind: 'none'} when no version exists yet. "
    "Refused when the id is unknown or the offset is not a position in the text."
)
_MAIN_REVISION_DESCRIPTION = (
    "Read one revision on Main by its number, as list_main_revisions gives it. Returns {kind: 'revision', number, "
    "source_attempt, run_config_version, evaluation_version, verdicts: [{check_id, label, kind, scope, slot_id, "
    "verdict}], outputs: [{slot_id, index, status, scores, detections, image}], aggregates}, where image is "
    "{state: 'available', attempt_id, slot_id} for read_image or {state: 'unavailable'}. Refused when Main has no "
    "such revision."
)
_IMAGE_DESCRIPTION = (
    "Read one stored image. Pass reference_id alone (with attempt_id and slot_id null) for a reference, or attempt_id "
    "with slot_id (and reference_id null) for one retained output of an attempt. Returns {kind: 'image', source, "
    "media_type, size_bytes} beside the image itself, exactly as stored. Refused when the identifiers name no stored "
    "image."
)


def _schema(model: type[Any]) -> dict[str, Any]:
    """The model's JSON Schema as guidance for the agent. Operations enforce which fields are required."""
    schema: dict[str, Any] = model.model_json_schema()
    schema.pop("required", None)
    schema.pop("title", None)
    return schema


def _described_fields(model: type[Any]) -> dict[str, Any]:
    """The model's field names and descriptions without types or limits, for an operation that checks the whole request
    itself and refuses in words, since the SDK's own schema check would quote what the agent sent."""
    properties: dict[str, dict[str, Any]] = model.model_json_schema()["properties"]
    return {
        "type": "object",
        "properties": {name: {"description": field.get("description", "")} for name, field in properties.items()},
    }


def _wire(result: OperationResult) -> dict[str, Any]:
    content: list[dict[str, Any]] = [{"type": "text", "text": json.dumps(result.content)}]
    if result.image is not None:
        content.append(
            {
                "type": "image",
                "data": base64.b64encode(result.image.data).decode("ascii"),
                "mimeType": result.image.media_type,
            }
        )
    return {"content": content, "is_error": result.refused}


def _handler(
    name: str, call: Callable[[Any], Awaitable[OperationResult]]
) -> Callable[[Any], Awaitable[dict[str, Any]]]:
    async def handle(arguments: Any) -> dict[str, Any]:
        try:
            return _wire(await call(arguments))
        except Exception as error:
            logger.error("agent tool %s failed: %s", name, type(error).__name__)
            return {"content": [{"type": "text", "text": _FAILED}], "is_error": True}

    return handle


def tool_server(operations: AgentOperations) -> McpSdkServerConfig:
    """One server exposing exactly the reply's operations."""

    async def list_references(_: Any) -> OperationResult:
        return await operations.list_references()

    async def list_main_revisions(_: Any) -> OperationResult:
        return await operations.list_main_revisions()

    async def list_forks(_: Any) -> OperationResult:
        return await operations.list_forks()

    tools: list[SdkMcpTool[Any]] = [
        tool(LIST_REFERENCES, _LIST_DESCRIPTION, {"type": "object", "properties": {}})(
            _handler(LIST_REFERENCES, list_references)
        ),
        tool(READ_PROPOSAL_VERSION, _READ_DESCRIPTION, _schema(ReadArguments))(
            _handler(READ_PROPOSAL_VERSION, operations.read_proposal_version)
        ),
        tool(DRAFT_RUN_CONFIG, _DRAFT_DESCRIPTION, _schema(DraftArguments))(
            _handler(DRAFT_RUN_CONFIG, operations.draft_run_config)
        ),
        tool(READ_RESULT, _RESULT_DESCRIPTION, _schema(ReadResultArguments))(
            _handler(READ_RESULT, operations.read_result)
        ),
        tool(LIST_MAIN_REVISIONS, _MAIN_DESCRIPTION, {"type": "object", "properties": {}})(
            _handler(LIST_MAIN_REVISIONS, list_main_revisions)
        ),
        tool(LIST_FORKS, _FORKS_DESCRIPTION, {"type": "object", "properties": {}})(
            _handler(LIST_FORKS, list_forks)
        ),
        tool(LIST_INSTALLED_RESOURCES, _INSTALLED_DESCRIPTION, _schema(InstalledResourcesArguments))(
            _handler(LIST_INSTALLED_RESOURCES, operations.list_installed_resources)
        ),
        tool(READ_WORKFLOW_TEXT, _WORKFLOW_TEXT_DESCRIPTION, _schema(ReadWorkflowTextArguments))(
            _handler(READ_WORKFLOW_TEXT, operations.read_workflow_text)
        ),
        tool(READ_MAIN_REVISION, _MAIN_REVISION_DESCRIPTION, _schema(ReadMainRevisionArguments))(
            _handler(READ_MAIN_REVISION, operations.read_main_revision)
        ),
        tool(READ_IMAGE, _IMAGE_DESCRIPTION, _described_fields(ReadImageArguments))(
            _handler(READ_IMAGE, operations.read_image)
        ),
    ]
    return create_sdk_mcp_server(SERVER, tools=tools)


def _loggable(name: object) -> str:
    """A tool name the model chose, cut and cleaned so it cannot carry content into a log."""
    return _NAME_CHARACTERS.sub("?", name[:_MAX_NAME]) if isinstance(name, str) else type(name).__name__


async def allow_only_trellis_tools(hook_input: Any, _tool_use_id: str | None, _context: HookContext) -> Any:
    """Let the operations through and deny every other tool by name, logging the name only."""
    name = hook_input.get("tool_name")
    if name in ALLOWED_TOOLS:
        return {}
    logger.warning("agent tool use denied: %s", _loggable(name))
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": "The Studio Agent can call only its Trellis operations.",
        }
    }
