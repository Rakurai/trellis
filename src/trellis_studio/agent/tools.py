"""The agent's eight operations as an in-process tool server. SDK types stay in the agent module."""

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
    ReadResultArguments,
)
from trellis_studio.agent.operations import (
    DRAFT_RUN_CONFIG,
    LIST_FORKS,
    LIST_INSTALLED_RESOURCES,
    LIST_MAIN_REVISIONS,
    LIST_REFERENCES,
    LIST_TRUSTED_HANDLES,
    OPERATION_NAMES,
    READ_PROPOSAL_VERSION,
    READ_RESULT,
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
    "List the project's references. Returns {references: [{id, media_type, role}]} in the order they were attached. "
    "The role is what the operator said the reference is for: subject, structure, pose, palette, style, texture or "
    "other, or unassigned for a reference attached before roles existed. The role tells references apart. A reference "
    "has no purpose, filename or size here. When the roles do not settle which reference to use, ask the operator. "
    "Never returns image content."
)
_READ_DESCRIPTION = (
    "Read one version of the proposal. Returns {kind: 'version', id, source ('agent' or 'operator'), readiness, "
    "run_config, workflow} where workflow summarizes nodes, links, image_slots and numeric or boolean widget values "
    "with text values withheld, or {kind: 'none'} when no version exists yet. Refused when the id is unknown."
)
_DRAFT_DESCRIPTION = (
    "Save a new version of the proposal from the whole state given. The only operation that changes anything. "
    "Returns {kind: 'saved', created, version_id, readiness}, where readiness lists every missing piece, or a "
    "refusal with a reason and a message saying what to change. A refusal saves nothing."
)
_HANDLES_DESCRIPTION = (
    "List the handles of the trusted values the operator registered. Returns {handles: [name]}. A handle is a public "
    "name you may discuss and refer to; the value behind it is never available to you."
)
_RESULT_DESCRIPTION = (
    "Read one recorded attempt by its identifier. Returns {kind: 'result', attempt_id, state ('running', 'complete' "
    "or 'interrupted'), run_config_version, explanation (the code of a failed run, or null), result} where result is "
    "null while the attempt has none, else {evidence ('placeholder', 'unrecorded', 'measured', 'unjudged' "
    "or 'unfamiliar'), qualifies, outputs: [{slot_id, "
    "index, status}], verdicts: [{check_id, slot_id, verdict, score}]}. Verdicts are by check id, and score is the "
    "number measured when the check is judged on a score. Never returns an image, a label, a path or the engine's "
    "own words. Refused when no attempt has the identifier."
)
_MAIN_DESCRIPTION = (
    "List the revisions on Main, oldest first. Returns {revisions: [{number, source_attempt, run_config_version}]}, "
    "empty while Main has none."
)
_FORKS_DESCRIPTION = (
    "List the forks. Returns {forks: [...]} where a readable fork is {state: 'ready', fork_id, origin_attempt_id, "
    "run_config_version, created_at} and a damaged one is {state: 'damaged', fork_id}. A fork has no title here."
)
_INSTALLED_DESCRIPTION = (
    "List what ComfyUI has installed, by name only. kind is 'node_types', 'models' or null for both. Returns "
    "{kind: 'installed_resources', comfyui_version (ComfyUI's own, or null), node_types: {state: 'listed', names, "
    "unlisted} or {state: 'unavailable', message}, models: {state: 'listed', models: [{folder, name}], unlisted} or "
    "{state: 'unavailable', message}}. Unavailable means ComfyUI could not say, which is not an empty list. A name "
    "that is not a plain file name is counted in unlisted and never shown. There is no version for a node type or a "
    "model, and no path or description."
)


def _schema(model: type[Any]) -> dict[str, Any]:
    """The model's JSON Schema as guidance for the agent. Operations enforce which fields are required."""
    schema: dict[str, Any] = model.model_json_schema()
    schema.pop("required", None)
    schema.pop("title", None)
    return schema


def _wire(result: OperationResult) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": json.dumps(result.content)}], "is_error": result.refused}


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
    """One server exposing exactly the reply's eight operations."""

    async def list_references(_: Any) -> OperationResult:
        return await operations.list_references()

    async def list_trusted_handles(_: Any) -> OperationResult:
        return await operations.list_trusted_handles()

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
        tool(LIST_TRUSTED_HANDLES, _HANDLES_DESCRIPTION, {"type": "object", "properties": {}})(
            _handler(LIST_TRUSTED_HANDLES, list_trusted_handles)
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
    ]
    return create_sdk_mcp_server(SERVER, tools=tools)


def _loggable(name: object) -> str:
    """A tool name the model chose, cut and cleaned so it cannot carry content into a log."""
    return _NAME_CHARACTERS.sub("?", name[:_MAX_NAME]) if isinstance(name, str) else type(name).__name__


async def allow_only_trellis_tools(hook_input: Any, _tool_use_id: str | None, _context: HookContext) -> Any:
    """Let the eight operations through and deny every other tool by name, logging the name only."""
    name = hook_input.get("tool_name")
    if name in ALLOWED_TOOLS:
        return {}
    logger.warning("agent tool use denied: %s", _loggable(name))
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": "The Studio Agent can call only its eight Trellis operations.",
        }
    }
