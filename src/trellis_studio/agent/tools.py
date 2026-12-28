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
    ReadImageArguments,
    ReadWorkflowArguments,
    WriteCardArguments,
)
from trellis_studio.agent.operations import (
    LIST_CARDS,
    OPERATION_NAMES,
    READ_ATTACHMENT,
    READ_CARD,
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
    "List the latest cards of a branch, newest first, as Optimus's history returns them. Returns {cards: [{id, kind, "
    "state, title}], has_older}. A card is an iteration or an exploration. A card the history cannot read is listed "
    "with its id and a message."
)
_READ_DESCRIPTION = (
    "Read one card by id, or this branch's open card when id is null. A card returns {kind: 'card', card: the "
    "iteration or exploration document as Optimus gave it (state, phase, request, change, runs with samples, answers "
    "and summaries, assessments, error, and for an exploration its tries)}. Everything is as Optimus recorded it; "
    "Trellis judges nothing. An id Optimus refuses is refused in its words. The open card returns {kind: "
    "'open_card', card: {kind ('change'), change, context, sample_count (or null), files, rows: "
    "[{question_id, kind_id, text, every_image}] (the change's questions, which the operator may edit; a row has "
    "no value), replying, integrates ({sha, title} of the card this branch brings into Main, or null), state "
    "('draft' or 'running'), refusal}} or {kind: 'none'} with integrates when this is an integration branch."
)
_WORKFLOW_DESCRIPTION = (
    "Read a card's workflow as Optimus recorded it, by the card's id, or this branch's current workflow when id is "
    "null. Returns {kind: 'workflow', id, text, offset, next_offset, total_characters}. When next_offset is not null "
    "the text goes on: call again with offset set to next_offset until it is null. A card or branch with no "
    "workflow yet is refused in words. The starting workflow has a null id."
)
_IMAGE_DESCRIPTION = (
    "Look at one file of an iteration, exactly as stored, counting from 0 across its runs and their samples in "
    "document order. Returns {kind: 'image', id, n, path, media_type, size_bytes} beside the image."
)
_ATTACHMENT_DESCRIPTION = (
    "Read an uploaded file by id. An image returns {kind: 'image', ...} beside the picture. Text returns {kind: "
    "'text', name, text, offset, next_offset, total_characters}, paged like read_workflow."
)
_WRITE_DESCRIPTION = (
    "Write this branch's open card: the one thing the operator will review and approve. A write replaces the whole "
    "card, so state everything it should hold, and read the card first so the operator's edits of the context, "
    "sample count and rows are kept. The card takes change, context, sample_count, files and rows: rows null "
    "seeds the questions of the branch's rubric the first time and keeps the draft's own afterwards. A row has no "
    "value: a row with a value is refused. Returns {kind: 'written', card} or a refusal that says what to change. "
    "Nothing is submitted: only the operator's action does."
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
        tool(READ_WORKFLOW, _WORKFLOW_DESCRIPTION, _schema(ReadWorkflowArguments))(
            _handler(operations.read_workflow)
        ),
        tool(READ_IMAGE, _IMAGE_DESCRIPTION, _schema(ReadImageArguments))(_handler(operations.read_image)),
        tool(READ_ATTACHMENT, _ATTACHMENT_DESCRIPTION, _schema(ReadAttachmentArguments))(
            _handler(operations.read_attachment)
        ),
        tool(WRITE_CARD, _WRITE_DESCRIPTION, _schema(WriteCardArguments))(_handler(operations.write_card)),
    ]
    return create_sdk_mcp_server(SERVER, tools=tools)
