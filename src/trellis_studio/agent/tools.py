"""The agent's operations as an in-process tool server. SDK types stay in the agent module."""

import base64
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from claude_agent_sdk import McpSdkServerConfig, SdkMcpTool, create_sdk_mcp_server, tool

from trellis_studio.agent.arguments import (
    ListChangesArguments,
    ListTabsArguments,
    ReadArtifactArguments,
    ReadAttachmentArguments,
    ReadChangeArguments,
    ReadDraftArguments,
    WriteDraftArguments,
)
from trellis_studio.agent.operations import (
    LIST_CHANGES,
    LIST_TABS,
    OPERATION_NAMES,
    READ_ARTIFACT,
    READ_ATTACHMENT,
    READ_CHANGE,
    READ_DRAFT,
    WRITE_DRAFT,
    AgentOperations,
    OperationResult,
)

logger = logging.getLogger("trellis_studio")

SERVER = "trellis"
ALLOWED_TOOLS = [f"mcp__{SERVER}__{name}" for name in OPERATION_NAMES]

_TABS_DESCRIPTION = (
    "List the operator's open tabs and which is this conversation's. Returns {tabs: [{id, title, tip, pending, "
    "has_draft, this_conversation}], active, this_tab}."
)
_CHANGES_DESCRIPTION = (
    "List the project's changes newest first, as summaries with run and observation counts. Returns {changes, "
    "has_older, next_page}. Follow next_page for older work."
)
_CHANGE_DESCRIPTION = (
    "Read one change with its settings, runs and their files, observations, combined results and diagnostics. "
    "Returns {kind: 'change', id, has_artifact, text, offset, next_offset, total_characters}; when next_offset is "
    "not null, call again with it."
)
_ARTIFACT_DESCRIPTION = (
    "Read a change's recorded artifact text, for example its workflow. Paged like read_change. A change with no "
    "artifact is refused in words."
)
_ATTACHMENT_DESCRIPTION = (
    "Read a file by its absolute path: an attachment, an input or a file a run reported. An image returns {kind: "
    "'image', ...} beside the picture. Text returns {kind: 'text', text, offset, next_offset, total_characters}. "
    "Other paths are refused."
)
_READ_DRAFT_DESCRIPTION = (
    "Read this tab's draft exactly as the operator sees it, or the fresh instruction basis when there is none."
)
_WRITE_DRAFT_DESCRIPTION = (
    "Edit this tab's unsent draft. Give the fields to replace, each whole; omitted fields keep their values. "
    "Read the draft first and preserve the operator's instruction, context, references, inputs and attachments. "
    "Returns the saved draft. Only the operator can submit it."
)


def _schema(model: type[Any]) -> dict[str, Any]:
    """The model's JSON Schema as guidance for the agent. Operations enforce which fields are required."""
    schema: dict[str, Any] = model.model_json_schema()
    schema.pop("required", None)
    schema.pop("title", None)
    return schema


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
    call: Callable[[Any], Awaitable[OperationResult]],
) -> Callable[[Any], Awaitable[dict[str, Any]]]:
    """The operations already refuse in words when they fail, so nothing is caught here."""

    async def handle(arguments: Any) -> dict[str, Any]:
        return _wire(await call(arguments))

    return handle


def tool_server(operations: AgentOperations) -> McpSdkServerConfig:
    """One server exposing exactly the reply's operations."""
    tools: list[SdkMcpTool[Any]] = [
        tool(LIST_TABS, _TABS_DESCRIPTION, _schema(ListTabsArguments))(_handler(operations.list_tabs)),
        tool(LIST_CHANGES, _CHANGES_DESCRIPTION, _schema(ListChangesArguments))(_handler(operations.list_changes)),
        tool(READ_CHANGE, _CHANGE_DESCRIPTION, _schema(ReadChangeArguments))(_handler(operations.read_change)),
        tool(READ_ARTIFACT, _ARTIFACT_DESCRIPTION, _schema(ReadArtifactArguments))(_handler(operations.read_artifact)),
        tool(READ_ATTACHMENT, _ATTACHMENT_DESCRIPTION, _schema(ReadAttachmentArguments))(
            _handler(operations.read_attachment)
        ),
        tool(READ_DRAFT, _READ_DRAFT_DESCRIPTION, _schema(ReadDraftArguments))(_handler(operations.read_draft)),
        tool(WRITE_DRAFT, _WRITE_DRAFT_DESCRIPTION, _schema(WriteDraftArguments))(_handler(operations.write_draft)),
    ]
    return create_sdk_mcp_server(SERVER, tools=tools)
