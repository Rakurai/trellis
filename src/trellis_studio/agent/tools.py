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
    ReadFileArguments,
    ReadImageArguments,
    WriteCardArguments,
)
from trellis_studio.agent.operations import (
    LIST_CARDS,
    OPERATION_NAMES,
    READ_ATTACHMENT,
    READ_CARD,
    READ_FILE,
    READ_IMAGE,
    WRITE_CARD,
    AgentOperations,
    OperationResult,
)

logger = logging.getLogger("trellis_studio")

SERVER = "trellis"
ALLOWED_TOOLS = [f"mcp__{SERVER}__{name}" for name in OPERATION_NAMES]

_LIST_DESCRIPTION = (
    "List the latest 20 cards of a branch, newest first, as Optimus's history returns them. Returns {cards: [{sha, "
    "title, kind, time, measurement_status}], has_older}. A card the history cannot read is listed with its sha and "
    "a message. A card is one commit Optimus wrote: a change, a project setup or an exploration's start, end or "
    "adoption."
)
_READ_DESCRIPTION = (
    "Read one card by sha, or this branch's open card when sha is null. A card returns {kind: 'card', card: the "
    "record as Optimus gave it (kind, time, request, hypothesis, intervention, observations, summaries, "
    "measurement_status, lesson, diff, rubric, outputs: [{output_id, sample_id, media_type, image: {status: "
    "'available', 'unavailable' or 'unresolved', ...}}]), goal_yaml}. Everything is as Optimus recorded it; Trellis "
    "judges nothing. A card Optimus refuses is refused in its words. The open card returns {kind: "
    "'open_card', card: {kind ('change' or 'experiment'), change, context, sample_count (or null), goal "
    "(experiment only), files, rows: [{question_id, kind_id, text, every_image}] (a change's questions, which the "
    "operator may edit; a row has no value), "
    "replying, integrates ({sha, title} of the card this branch brings into Main, or null), state ('draft', "
    "'running' or 'failed'), error}} or {kind: 'none'} "
    "with integrates when this is an integration branch."
)
_FILE_DESCRIPTION = (
    "Read workflow.json, goal.yaml or clo/policy.yaml as stored at a branch or card. Returns {kind: 'file', rev, "
    "path, text, offset, next_offset, total_characters}. When next_offset is not null the text goes on: call again "
    "with offset set to next_offset until it is null."
)
_IMAGE_DESCRIPTION = (
    "Look at one output image of a card, exactly as stored. Returns {kind: 'image', sha, n, media_type, size_bytes} "
    "beside the image."
)
_ATTACHMENT_DESCRIPTION = (
    "Read an uploaded file by id. An image returns {kind: 'image', ...} beside the picture. Text returns {kind: "
    "'text', name, text, offset, next_offset, total_characters}, paged like read_file."
)
_WRITE_DESCRIPTION = (
    "Write this branch's open card: the one thing the operator will review and approve. A write replaces the whole "
    "card, so state everything it should hold, and read the card first so the operator's edits of the context, "
    "sample count and rows are kept. A change takes change, context, sample_count, files and rows, and no goal: "
    "rows null seeds the questions of the branch's rubric the first time and keeps the draft's own afterwards. A "
    "change's rows have no value: a row with a value is refused. An "
    "experiment takes the goal. Returns {kind: 'written', card} or a refusal that says what to change. Nothing is "
    "submitted: only the operator's action does."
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
        tool(READ_FILE, _FILE_DESCRIPTION, _schema(ReadFileArguments))(_handler(operations.read_file)),
        tool(READ_IMAGE, _IMAGE_DESCRIPTION, _schema(ReadImageArguments))(_handler(operations.read_image)),
        tool(READ_ATTACHMENT, _ATTACHMENT_DESCRIPTION, _schema(ReadAttachmentArguments))(
            _handler(operations.read_attachment)
        ),
        tool(WRITE_CARD, _WRITE_DESCRIPTION, _schema(WriteCardArguments))(_handler(operations.write_card)),
    ]
    return create_sdk_mcp_server(SERVER, tools=tools)
