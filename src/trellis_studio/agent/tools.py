"""The agent's operations as an in-process tool server. SDK types stay in the agent module."""

import base64
import json
import logging
from collections.abc import Awaitable, Callable
from functools import partial
from typing import Any

from claude_agent_sdk import McpSdkServerConfig, SdkMcpTool, create_sdk_mcp_server, tool

from trellis_studio.agent.arguments import (
    ListChangesArguments,
    ListTabsArguments,
    ReadArtifactArguments,
    ReadAttachmentArguments,
    ReadChangeArguments,
    ReadDraftArguments,
)
from trellis_studio.agent.draft_tools import TOOLS
from trellis_studio.agent.operations import (
    LIST_CHANGES,
    LIST_TABS,
    OPERATION_NAMES,
    READ_ARTIFACT,
    READ_ATTACHMENT,
    READ_CHANGE,
    READ_DRAFT,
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
_CHANGES_DESCRIPTION = "Ten changes per page, newest first. IDs, titles, status and image and answer counts."
_CHANGE_DESCRIPTION = (
    "Read a change by ID. Choose summary, answers, diagnostics, files or diff. Follow next_offset for more."
)
_ARTIFACT_DESCRIPTION = "Read a recorded workflow by change ID, 6000 characters at a time. Follow next_offset."
_ATTACHMENT_DESCRIPTION = "Read an image or text by label (a1, c1/2) or path. Follow next_offset for more text."
_READ_DRAFT_DESCRIPTION = "Read this tab's draft again after Stale: or to find question IDs."


def _schema(model: type[Any]) -> dict[str, Any]:
    """Publish argument hints. SDK schema rejections bypass the field-specific Fix: responses.

    The Pydantic model enforces all constraints in the handler, even on missing and unknown keys.
    """
    schema = model.model_json_schema()
    properties = {}
    for name, field in schema["properties"].items():
        choices = field.get("anyOf", [field])
        types = " or ".join(
            " | ".join(item["enum"]) if "enum" in item else item["type"]
            for item in choices
            if item.get("type") != "null"
        )
        required = "required" if name in schema.get("required", []) else "optional"
        hint = field.get("description", "")
        properties[name] = {"description": f"{required} {types}. {hint}".strip()}
    return {"type": "object", "properties": properties}


def _wire(result: OperationResult) -> dict[str, Any]:
    text = (
        str(result.content["message"])
        if result.refused
        else ("ok" if result.content == {"ok": True} else json.dumps(result.content))
    )
    content: list[dict[str, Any]] = [{"type": "text", "text": text}]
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
        *(
            tool(name, model.__doc__ or name, _schema(model))(_handler(partial(operations.edit, name)))
            for name, model in TOOLS.items()
        ),
    ]
    return create_sdk_mcp_server(SERVER, tools=tools)
