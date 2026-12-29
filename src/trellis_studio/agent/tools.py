"""The agent's operations as an in-process tool server. SDK types stay in the agent module."""

import base64
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from claude_agent_sdk import McpSdkServerConfig, SdkMcpTool, create_sdk_mcp_server, tool

from trellis_studio.agent.arguments import (
    ListCardsArguments,
    ReadAttachmentArguments,
    ReadCardArguments,
    ReadFormArguments,
    ReadImageArguments,
    ReadWorkflowArguments,
    WriteCardArguments,
)
from trellis_studio.agent.operations import (
    LIST_CARDS,
    OPERATION_NAMES,
    READ_ATTACHMENT,
    READ_CARD,
    READ_FORM,
    READ_IMAGE,
    READ_WORKFLOW,
    WRITE_CARD,
    AgentOperations,
    OperationResult,
)

logger = logging.getLogger("trellis_studio")

SERVER = "trellis"
ALLOWED_TOOLS = [f"mcp__{SERVER}__{name}" for name in OPERATION_NAMES]

_LIST_DESCRIPTION = (
    "List project branches with current workflows and actions, plus latest cards newest first. "
    "Returns {branches, cards: [{id, kind, "
    "state, title}], has_older}. A card is an iteration or an exploration. A card the history cannot read is listed "
    "with its id and a message."
)
_READ_DESCRIPTION = "Read the recorded iteration or exploration by ID. Null returns the branch draft or kind none."
_WORKFLOW_DESCRIPTION = (
    "Read a card's workflow as Optimus recorded it, by the card's id, or this branch's current workflow when id is "
    "null. Returns {kind: 'workflow', id, text, offset, next_offset, total_characters}. When next_offset is not null "
    "the text goes on: call again with offset set to next_offset until it is null. A card or branch with no "
    "workflow yet is refused in words. The starting workflow has a null id."
)
_IMAGE_DESCRIPTION = (
    "Look at one file of an iteration or exploration, exactly as stored, counting from 0 across its runs and their "
    "samples in document order (an exploration lists its baseline run first, then each try's runs). Returns "
    "{kind: 'image', id, n, path, media_type, size_bytes} beside the image."
)
_FORM_DESCRIPTION = (
    "Read Optimus's change, explore or integrate form for this branch: defaults, limits, declared inputs and the "
    "rubric row kinds that questions and summaries may use. The integrate form also needs the source iteration's id "
    "and offers the merged questions and summaries. Read it before drafting a rubric, targets or an exploration."
)
_ATTACHMENT_DESCRIPTION = (
    "Read an uploaded file by id. An image returns {kind: 'image', ...} beside the picture. Text returns {kind: "
    "'text', name, text, offset, next_offset, total_characters}, paged like read_workflow."
)
_WRITE_DESCRIPTION = (
    "Prepare this branch's unsent draft: kind 'change' with an instruction, or kind 'explore' with goal, scope and "
    "max_tries (change left empty), or kind 'integrate' with the source iteration's id, goal, scope and max_tries. "
    "Targets go in conditions. Read the draft first and preserve operator edits, including source and conditions. "
    "Include every attachment with attachment_id and input. An omitted rubric preserves the form defaults. "
    "Only the operator can start the work."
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
        tool(LIST_CARDS, _LIST_DESCRIPTION, _schema(ListCardsArguments))(_handler(operations.list_cards)),
        tool(READ_CARD, _READ_DESCRIPTION, _schema(ReadCardArguments))(_handler(operations.read_card)),
        tool(READ_WORKFLOW, _WORKFLOW_DESCRIPTION, _schema(ReadWorkflowArguments))(_handler(operations.read_workflow)),
        tool(READ_IMAGE, _IMAGE_DESCRIPTION, _schema(ReadImageArguments))(_handler(operations.read_image)),
        tool(READ_ATTACHMENT, _ATTACHMENT_DESCRIPTION, _schema(ReadAttachmentArguments))(
            _handler(operations.read_attachment)
        ),
        tool(READ_FORM, _FORM_DESCRIPTION, _schema(ReadFormArguments))(_handler(operations.read_form)),
        tool(WRITE_CARD, _WRITE_DESCRIPTION, _schema(WriteCardArguments))(_handler(operations.write_card)),
    ]
    return create_sdk_mcp_server(SERVER, tools=tools)
