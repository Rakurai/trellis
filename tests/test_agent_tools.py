"""The agent's tool server and its allow-list, built by the SDK adapter and exercised in memory.

These tests construct the SDK's own in-process server and talk to it over an in-memory MCP client. They make no
call to Claude and start no runner.
"""

import asyncio
import base64
import json
from pathlib import Path
from typing import Any, cast

from claude_agent_sdk import McpSdkServerConfig
from mcp import Client
from mcp.types import CallToolResult

from trellis_studio.agent import operations as agent_operations
from trellis_studio.agent.claude_runtime import build_options
from trellis_studio.agent.operations import (
    LIST_CARDS,
    READ_ATTACHMENT,
    READ_CARD,
    READ_FILE,
    READ_IMAGE,
    WRITE_CARD,
    AgentOperations,
    OperationResult,
)
from trellis_studio.agent.runtime import ReplyRequest

STATE = Path("/projects/lighthouse/.git/trellis-studio/agent")
WRITTEN = OperationResult(refused=False, content={"kind": "written", "state": "draft"})
IMAGE_BYTES = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) + b"synthetic image"


class RecordingOperations:
    """Stands in for the studio's operations and records what each call received."""

    def __init__(self, write: OperationResult = WRITTEN) -> None:
        self.calls: list[tuple[str, object]] = []
        self._write = write

    async def _answer(self, name: str, arguments: object, content: dict[str, object]) -> OperationResult:
        self.calls.append((name, arguments))
        return OperationResult(refused=False, content=content)

    async def list_cards(self, arguments: object) -> OperationResult:
        return await self._answer(LIST_CARDS, arguments, {"cards": []})

    async def read_card(self, arguments: object) -> OperationResult:
        return await self._answer(READ_CARD, arguments, {"kind": "none"})

    async def read_file(self, arguments: object) -> OperationResult:
        return await self._answer(READ_FILE, arguments, {"kind": "file", "text": "{}"})

    async def read_attachment(self, arguments: object) -> OperationResult:
        self.calls.append((READ_ATTACHMENT, arguments))
        refusal: dict[str, object] = {"kind": "refused", "reason": "not_found", "message": "No such attachment."}
        return OperationResult(refused=True, content=refusal)

    async def read_image(self, arguments: object) -> OperationResult:
        self.calls.append((READ_IMAGE, arguments))
        return OperationResult(
            refused=False,
            content={"kind": "image", "media_type": "image/png"},
            image=agent_operations.ImageBlock(IMAGE_BYTES, "image/png"),
        )

    async def write_card(self, arguments: object) -> OperationResult:
        self.calls.append((WRITE_CARD, arguments))
        return self._write


def options_for(operations: AgentOperations) -> Any:
    request = ReplyRequest(
        text="Draw",
        session_id="3f2b8c1e-0000-4000-8000-000000000001",
        resume=False,
        state_dir=STATE,
        operations=operations,
        branch="main",
    )
    return build_options(request, lambda _: None)


def tool_server(operations: AgentOperations) -> Any:
    """The in-process MCP server the adapter hands the SDK."""
    servers = options_for(operations).mcp_servers
    assert set(servers) == {"trellis"} and servers["trellis"]["type"] == "sdk"
    return cast(McpSdkServerConfig, servers["trellis"])["instance"]


def calls(operations: AgentOperations, *requests: tuple[str, dict[str, object]]) -> list[CallToolResult]:
    """Each tool call, made in order by an MCP client of the in-process server."""

    async def run() -> list[CallToolResult]:
        async with Client(tool_server(operations)) as client:
            return [await client.call_tool(name, arguments) for name, arguments in requests]

    return asyncio.run(run())


def text_of(result: CallToolResult) -> str:
    return str(result.content[0].text)  # type: ignore[union-attr]  # every result here is one text block


def test_a_tool_call_runs_the_operation_with_the_agents_arguments_and_returns_its_content() -> None:
    operations = RecordingOperations()
    arguments: dict[str, object] = {
        "kind": "change",
        "change": "Make it red",
        "goal": {"axes": [{"name": "red", "description": "Looks red", "weight": 1}]},
        "files": [{"attachment_id": "a" * 32, "dest": "workflow.json"}],
    }

    written, listed, read = calls(
        operations,
        (WRITE_CARD, arguments),
        (LIST_CARDS, {"branch": None}),
        (READ_ATTACHMENT, {"id": "b" * 32, "offset": None}),
    )

    assert operations.calls == [
        (WRITE_CARD, {**arguments, "goal": {"axes": [{"name": "red", "description": "Looks red", "weight": 1}]}}),
        (LIST_CARDS, {"branch": None}),
        (READ_ATTACHMENT, {"id": "b" * 32, "offset": None}),
    ]
    assert written.is_error is False and json.loads(text_of(written)) == {"kind": "written", "state": "draft"}
    assert json.loads(text_of(listed)) == {"cards": []}
    assert read.is_error is True
    assert json.loads(text_of(read)) == {"kind": "refused", "reason": "not_found", "message": "No such attachment."}


def test_an_image_read_arrives_as_an_image_block_with_its_bytes_and_media_type_beside_its_text() -> None:
    operations = RecordingOperations()
    arguments: dict[str, object] = {"sha": "a" * 40, "n": 0}

    (read,) = calls(operations, (READ_IMAGE, arguments))

    assert operations.calls == [(READ_IMAGE, arguments)]
    assert read.is_error is False
    blocks = read.content
    assert [block.type for block in blocks] == ["text", "image"]
    assert json.loads(blocks[0].text) == {"kind": "image", "media_type": "image/png"}  # type: ignore[union-attr]
    assert base64.b64decode(blocks[1].data) == IMAGE_BYTES  # type: ignore[union-attr]
    assert blocks[1].mime_type == "image/png"  # type: ignore[union-attr]




def test_write_cards_description_tells_the_agent_a_changes_rows_have_no_value_and_names_them_how_to_judge_it() -> None:
    async def listed() -> Any:
        async with Client(tool_server(RecordingOperations())) as client:
            return {tool.name: tool for tool in (await client.list_tools()).tools}

    write = asyncio.run(listed())[WRITE_CARD]
    rows = write.input_schema["$defs"]["CardRow"]["properties"]
    rows_description = write.input_schema["properties"]["rows"]["description"]

    assert "value" not in rows
    assert "how to judge it" in rows_description and "scores" not in rows_description
    assert "no value" in write.description.lower()
