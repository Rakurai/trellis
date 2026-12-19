"""The agent's tool server and its allow-list, built by the SDK adapter and exercised in memory.

These tests construct the SDK's own in-process server and talk to it over an in-memory MCP client. They make no
call to Claude and start no runner.
"""

import asyncio
import base64
import json
import logging
from pathlib import Path
from typing import Any, cast

import pytest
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
from trellis_studio.agent.tools import ALLOWED_TOOLS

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


def decide(name: str, tool_input: dict[str, object]) -> dict[str, Any]:
    hook = options_for(RecordingOperations()).hooks["PreToolUse"][0].hooks[0]
    event = {"hook_event_name": "PreToolUse", "tool_name": name, "tool_input": tool_input}
    decision = asyncio.run(hook(event, None, {"signal": None}))
    return cast(dict[str, Any], decision)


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


@pytest.mark.parametrize("name", [f"mcp__trellis__{operation}" for operation in agent_operations.OPERATION_NAMES])
def test_the_hook_lets_an_allowed_operation_through(name: str) -> None:
    decision = decide(name, {})

    assert decision.get("hookSpecificOutput", {}).get("permissionDecision") != "deny"


@pytest.mark.parametrize("name", ["Bash", "mcp__trellis__submit", "mcp__other__write_card", "write_card"])
def test_the_hook_denies_every_other_tool_by_name_and_logs_only_the_name(
    name: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    decision = decide(name, {"command": "cat CANARY-INPUT-5"})

    assert decision["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "CANARY-INPUT-5" not in caplog.text
    if name:
        assert name in caplog.text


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


def test_an_operation_without_an_image_returns_one_text_block() -> None:
    (read,) = calls(RecordingOperations(), (READ_FILE, {"rev": "main", "path": "goal.yaml", "offset": None}))

    assert [block.type for block in read.content] == ["text"]
    assert json.loads(text_of(read)) == {"kind": "file", "text": "{}"}


def test_the_agent_is_told_how_to_ask_for_the_rest_of_a_long_file_and_what_a_card_write_holds() -> None:
    async def run() -> dict[str, Any]:
        async with Client(tool_server(RecordingOperations())) as client:
            listed = await client.list_tools()
        return {item.name: item for item in listed.tools}

    described = asyncio.run(run())

    file = described[READ_FILE]
    assert set(file.input_schema["properties"]) == {"rev", "path", "offset"}
    assert file.description is not None and "next_offset" in file.description
    card = described[WRITE_CARD]
    assert set(card.input_schema["properties"]) == {"kind", "change", "goal", "files"}
    for field in card.input_schema["properties"].values():
        assert field["description"]
    assert "Nothing is submitted" in (card.description or "")


def test_the_agent_is_allowed_exactly_the_readers_and_the_one_card_write() -> None:
    operations = {"list_cards", "read_card", "read_file", "read_image", "read_attachment", "write_card"}

    assert set(ALLOWED_TOOLS) == {f"mcp__trellis__{name}" for name in operations}
    assert len(ALLOWED_TOOLS) == len(operations)
