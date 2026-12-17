"""The agent's tool server and its allow-list, built by the SDK adapter and exercised in memory.

These tests construct the SDK's own in-process server and talk to it over an in-memory MCP client. They make no
call to Claude and start no runner.
"""

import asyncio
import base64
import json
import logging
import re
from pathlib import Path
from typing import Any, cast

import pytest
from claude_agent_sdk import McpSdkServerConfig
from mcp import Client
from mcp.types import CallToolResult

from trellis_studio.agent import operations as agent_operations
from trellis_studio.agent.claude_runtime import build_options
from trellis_studio.agent.operations import (
    DRAFT_RUN_CONFIG,
    LIST_REFERENCES,
    READ_PROPOSAL_VERSION,
    AgentOperations,
    OperationResult,
)
from trellis_studio.agent.runtime import ReplyRequest
from trellis_studio.agent.tools import ALLOWED_TOOLS

READ_RESULT = "read_result"
LIST_MAIN_REVISIONS = "list_main_revisions"
LIST_FORKS = "list_forks"
LIST_INSTALLED_RESOURCES = "list_installed_resources"
READ_WORKFLOW_TEXT = "read_workflow_text"
READ_MAIN_REVISION = "read_main_revision"
READ_IMAGE = "read_image"
STATE = Path("/projects/lighthouse/.git/trellis-studio/agent")
SAVED = OperationResult(refused=False, content={"kind": "saved", "version_id": "v" * 40})
IMAGE_BYTES = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) + b"synthetic image"


class RecordingOperations:
    """Stands in for the studio's operations and records what each call received."""

    def __init__(self, draft: OperationResult | Exception = SAVED) -> None:
        self.calls: list[tuple[str, object]] = []
        self._draft = draft

    async def list_references(self) -> OperationResult:
        self.calls.append((LIST_REFERENCES, None))
        return OperationResult(refused=False, content={"references": []})

    async def read_result(self, arguments: object) -> OperationResult:
        self.calls.append((READ_RESULT, arguments))
        return OperationResult(refused=False, content={"kind": "result", "attempt_id": "a" * 32})

    async def list_main_revisions(self) -> OperationResult:
        self.calls.append((LIST_MAIN_REVISIONS, None))
        return OperationResult(refused=False, content={"revisions": []})

    async def list_forks(self) -> OperationResult:
        self.calls.append((LIST_FORKS, None))
        return OperationResult(refused=False, content={"forks": []})

    async def list_installed_resources(self, arguments: object) -> OperationResult:
        self.calls.append((LIST_INSTALLED_RESOURCES, arguments))
        return OperationResult(refused=False, content={"kind": "installed_resources", "comfyui_version": None})

    async def read_workflow_text(self, arguments: object) -> OperationResult:
        self.calls.append((READ_WORKFLOW_TEXT, arguments))
        return OperationResult(refused=False, content={"kind": "workflow_text", "text": "{}"})

    async def read_main_revision(self, arguments: object) -> OperationResult:
        self.calls.append((READ_MAIN_REVISION, arguments))
        return OperationResult(refused=False, content={"kind": "revision", "number": 1})

    async def read_image(self, arguments: object) -> OperationResult:
        self.calls.append((READ_IMAGE, arguments))
        return OperationResult(
            refused=False,
            content={"kind": "image", "source": "reference", "media_type": "image/png"},
            image=agent_operations.ImageBlock(IMAGE_BYTES, "image/png"),
        )

    async def read_proposal_version(self, arguments: object) -> OperationResult:
        self.calls.append((READ_PROPOSAL_VERSION, arguments))
        refusal: dict[str, object] = {"kind": "refused", "reason": "not_found", "message": "No such version."}
        return OperationResult(refused=True, content=refusal)

    async def draft_run_config(self, arguments: object) -> OperationResult:
        self.calls.append((DRAFT_RUN_CONFIG, arguments))
        if isinstance(self._draft, Exception):
            raise self._draft
        return self._draft


def options_for(operations: AgentOperations) -> Any:
    request = ReplyRequest(
        text="Draw",
        session_id="3f2b8c1e-0000-4000-8000-000000000001",
        resume=False,
        state_dir=STATE,
        operations=operations,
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
        "based_on": None,
        "workflow": None,
        "bindings": [],
        "checks": [],
        "seeds": [3],
        "output_count": 1,
        "constraints": [],
    }

    saved, listed, refused = calls(
        operations,
        (DRAFT_RUN_CONFIG, arguments),
        (LIST_REFERENCES, {}),
        (READ_PROPOSAL_VERSION, {"version_id": "e" * 40}),
    )

    assert operations.calls == [
        (DRAFT_RUN_CONFIG, arguments),
        (LIST_REFERENCES, None),
        (READ_PROPOSAL_VERSION, {"version_id": "e" * 40}),
    ]
    assert saved.is_error is False and json.loads(text_of(saved)) == {"kind": "saved", "version_id": "v" * 40}
    assert json.loads(text_of(listed)) == {"references": []}
    assert refused.is_error is True
    assert json.loads(text_of(refused)) == {"kind": "refused", "reason": "not_found", "message": "No such version."}


def test_an_operation_that_raises_is_reported_without_its_text_and_logged_by_class_only(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    operations = RecordingOperations(draft=RuntimeError("RAW-RUNNER-TEXT /home/me/secret"))

    (result,) = calls(operations, (DRAFT_RUN_CONFIG, {"based_on": None, "constraints": ["CANARY-ARG-9"]}))

    assert result.is_error is True
    assert "RAW-RUNNER-TEXT" not in text_of(result) and "/home/me" not in text_of(result)
    assert "RAW-RUNNER-TEXT" not in caplog.text and "CANARY-ARG-9" not in caplog.text
    assert "RuntimeError" in caplog.text


def test_the_agent_can_call_each_evidence_operation_and_the_argument_free_ones_run_with_no_arguments() -> None:
    operations = RecordingOperations()

    result, revisions, forks = calls(
        operations,
        (READ_RESULT, {"attempt_id": "a" * 32}),
        (LIST_MAIN_REVISIONS, {}),
        (LIST_FORKS, {}),
    )

    assert operations.calls == [
        (READ_RESULT, {"attempt_id": "a" * 32}),
        (LIST_MAIN_REVISIONS, None),
        (LIST_FORKS, None),
    ]
    assert json.loads(text_of(result)) == {"kind": "result", "attempt_id": "a" * 32}
    assert json.loads(text_of(revisions)) == {"revisions": []}
    assert json.loads(text_of(forks)) == {"forks": []}


def test_the_agent_can_call_the_installed_resources_operation_with_the_kind_it_chose_and_with_null_for_both() -> None:
    operations = RecordingOperations()

    narrowed, both = calls(
        operations,
        (LIST_INSTALLED_RESOURCES, {"kind": "models"}),
        (LIST_INSTALLED_RESOURCES, {"kind": None}),
    )

    assert operations.calls == [
        (LIST_INSTALLED_RESOURCES, {"kind": "models"}),
        (LIST_INSTALLED_RESOURCES, {"kind": None}),
    ]
    assert narrowed.is_error is False and both.is_error is False


@pytest.mark.parametrize(
    "name",
    [
        "mcp__trellis__draft_run_config",
        "mcp__trellis__read_result",
        "mcp__trellis__list_main_revisions",
        "mcp__trellis__list_forks",
        "mcp__trellis__list_installed_resources",
        "mcp__trellis__read_workflow_text",
        "mcp__trellis__read_main_revision",
        "mcp__trellis__read_image",
    ],
)
def test_the_hook_lets_an_allowed_operation_through(name: str) -> None:
    decision = decide(name, {})

    assert decision.get("hookSpecificOutput", {}).get("permissionDecision") != "deny"


@pytest.mark.parametrize(
    "name",
    [
        "Bash",
        "mcp__trellis__approve",
        "mcp__other__draft_run_config",
        "draft_run_config",
    ],
)
def test_the_hook_denies_every_other_tool_by_name_and_logs_only_the_name(
    name: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    decision = decide(name, {"command": "cat CANARY-INPUT-5"})

    assert decision["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "CANARY-INPUT-5" not in caplog.text
    if name:
        assert name in caplog.text


def test_the_agent_is_told_the_listing_carries_each_references_purpose_and_file_name() -> None:
    async def run() -> str | None:
        async with Client(tool_server(RecordingOperations())) as client:
            listed = await client.list_tools()
        return next(item.description for item in listed.tools if item.name == LIST_REFERENCES)

    description = asyncio.run(run())

    assert description is not None
    for field in ("purpose", "filename", "media_type"):
        assert re.search(rf"\b{field}\b", description), field


def test_an_image_read_arrives_as_an_image_block_with_its_bytes_and_media_type_beside_its_text() -> None:
    operations = RecordingOperations()
    arguments: dict[str, object] = {"reference_id": "ab" * 16, "attempt_id": None, "slot_id": None}

    (read,) = calls(operations, (READ_IMAGE, arguments))

    assert operations.calls == [(READ_IMAGE, arguments)]
    assert read.is_error is False
    blocks = read.content
    assert [block.type for block in blocks] == ["text", "image"]
    assert json.loads(blocks[0].text) == {"kind": "image", "source": "reference", "media_type": "image/png"}  # type: ignore[union-attr]
    assert base64.b64decode(blocks[1].data) == IMAGE_BYTES  # type: ignore[union-attr]
    assert blocks[1].mime_type == "image/png"  # type: ignore[union-attr]


def test_an_operation_without_an_image_returns_one_text_block() -> None:
    operations = RecordingOperations()

    (read,) = calls(operations, (READ_WORKFLOW_TEXT, {"version_id": None, "offset": None}))

    assert [block.type for block in read.content] == ["text"]
    assert json.loads(text_of(read)) == {"kind": "workflow_text", "text": "{}"}


def test_the_agent_is_told_how_to_ask_for_the_rest_of_a_long_workflow_and_which_ids_name_an_image() -> None:
    async def run() -> dict[str, Any]:
        async with Client(tool_server(RecordingOperations())) as client:
            listed = await client.list_tools()
        return {item.name: item for item in listed.tools}

    described = asyncio.run(run())

    workflow = described[READ_WORKFLOW_TEXT]
    assert set(workflow.input_schema["properties"]) == {"version_id", "offset"}
    assert workflow.description is not None and "next_offset" in workflow.description
    image = described[READ_IMAGE]
    assert set(image.input_schema["properties"]) == {"reference_id", "attempt_id", "slot_id"}
    for field in image.input_schema["properties"].values():
        assert field["description"] and ("type" in field or "anyOf" in field)
    assert image.description is not None
    for word in ("reference_id", "attempt_id", "slot_id"):
        assert word in image.description
    revision = described[READ_MAIN_REVISION]
    assert set(revision.input_schema["properties"]) == {"number"}


def test_the_agent_is_allowed_exactly_the_readers_and_the_one_draft() -> None:
    operations = {
        "list_references",
        "read_proposal_version",
        "draft_run_config",
        "read_result",
        "list_main_revisions",
        "list_forks",
        "list_installed_resources",
        "read_workflow_text",
        "read_main_revision",
        "read_image",
    }

    assert set(ALLOWED_TOOLS) == {f"mcp__trellis__{name}" for name in operations}
    assert len(ALLOWED_TOOLS) == len(operations)
