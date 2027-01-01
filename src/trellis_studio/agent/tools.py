"""The agent's operations as an in-process tool server. SDK types stay in the agent module."""

import base64
import json
from collections.abc import Awaitable, Callable
from functools import partial
from typing import Any

from claude_agent_sdk import McpSdkServerConfig, SdkMcpTool, create_sdk_mcp_server, tool
from loam.catalog import authoring_description, authoring_schema

from trellis_studio.agent.arguments import (
    ListChangesArguments,
    ListTabsArguments,
    ReadArtifactArguments,
    ReadAttachmentArguments,
    ReadChangeArguments,
    ReadDraftArguments,
)
from trellis_studio.agent.draft_tools import TOOLS, Seed, SetQuestion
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
_ARTIFACT_DESCRIPTION = (
    "Read the reviewed capture and publication diff, current workflow with edits, or recorded workflow by ID. "
    "First page may include adapter inspection and render overrides. "
    "Complete JSON is in workflow. Otherwise follow next_offset for text."
)
_ATTACHMENT_DESCRIPTION = (
    "Inspect a shared label (a1, p1, c1/2) or a reported file path. Listing inputs does not share their contents. "
    "Follow next_offset for more text. For a clip omit time_seconds for facts or supply a clip-relative "
    "time_seconds for one frame (four distinct frames per reply). Cite actual instants only. "
    "Never infer continuous motion, unseen events, pacing or sound from frames."
)
_READ_DRAFT_DESCRIPTION = "Refresh the draft or find existing project media for use_input with uploads_from=0."


def _schema(model: type[Any], catalog: dict[str, Any] | None = None) -> dict[str, Any]:
    """Publish the same types that handlers validate, including project-specific choices."""
    schema: dict[str, Any] = model.model_json_schema()
    schema.pop("description", None)
    schema.pop("title", None)
    if catalog:
        if model is Seed and catalog.get("policies"):
            schema["properties"]["policy"]["enum"] = catalog["policies"]
        if model is SetQuestion and catalog.get("methods"):
            schema["properties"].update(authoring_schema(catalog["methods"]))
    return schema


def _wire(result: OperationResult) -> dict[str, Any]:
    text = str(result.content["message"]) if result.refused else json.dumps(result.content, separators=(",", ":"))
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


def tool_server(operations: AgentOperations, catalog: dict[str, Any] | None = None) -> McpSdkServerConfig:
    """One server exposing exactly the reply's operations."""

    def description(model: type[Any]) -> str:
        text = model.__doc__ or model.__name__
        if model is SetQuestion and catalog and catalog.get("methods"):
            text += "\n" + authoring_description(catalog["methods"])
        return text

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
            tool(name, description(model), _schema(model, catalog))(_handler(partial(operations.edit, name)))
            for name, model in TOOLS.items()
        ),
    ]
    return create_sdk_mcp_server(SERVER, tools=tools)
