"""The agent's tool server and its allow-list, built by the SDK adapter and exercised in memory.

These tests construct the SDK's own in-process server and talk to it over an in-memory MCP client. They make no
call to Claude and start no runner.
"""

import asyncio
import json
import logging
from pathlib import Path
from typing import Any, cast

import pytest
from claude_agent_sdk import McpSdkServerConfig
from mcp import Client
from mcp.types import CallToolResult

from trellis_studio.agent.claude_runtime import build_options
from trellis_studio.agent.operations import (
    DRAFT_RUN_CONFIG,
    LIST_REFERENCES,
    OPERATION_NAMES,
    READ_PROPOSAL_VERSION,
    AgentOperations,
    OperationResult,
)
from trellis_studio.agent.runtime import ReplyRequest

STATE = Path("/projects/lighthouse/.git/trellis-studio/agent")
ALLOWED = [f"mcp__trellis__{name}" for name in OPERATION_NAMES]
SAVED = OperationResult(refused=False, content={"kind": "saved", "version_id": "v" * 40})


class RecordingOperations:
    """Stands in for the studio's operations and records what each call received."""

    def __init__(self, draft: OperationResult | Exception = SAVED) -> None:
        self.calls: list[tuple[str, object]] = []
        self._draft = draft

    async def list_references(self) -> OperationResult:
        self.calls.append((LIST_REFERENCES, None))
        return OperationResult(refused=False, content={"references": []})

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


def test_the_agent_is_allowed_exactly_the_three_operations_through_one_in_process_server() -> None:
    options = options_for(RecordingOperations())

    assert options.tools == []
    assert options.allowed_tools == ALLOWED
    assert set(options.mcp_servers) == {"trellis"} and options.mcp_servers["trellis"]["type"] == "sdk"
    assert options.strict_mcp_config is True and options.permission_mode == "dontAsk"
    assert options.setting_sources == [] and options.skills == []


def test_the_server_offers_the_three_operations_and_nothing_else() -> None:
    async def list_tools() -> Any:
        async with Client(tool_server(RecordingOperations())) as client:
            return (await client.list_tools()).tools

    tools = asyncio.run(list_tools())

    assert sorted(tool.name for tool in tools) == sorted(OPERATION_NAMES)
    draft = next(tool for tool in tools if tool.name == DRAFT_RUN_CONFIG)
    assert set(draft.input_schema["properties"]) == {
        "based_on",
        "workflow",
        "bindings",
        "checks",
        "seeds",
        "output_count",
        "constraints",
    }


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

    saved, listed = calls(operations, (DRAFT_RUN_CONFIG, arguments), (LIST_REFERENCES, {}))

    assert operations.calls == [(DRAFT_RUN_CONFIG, arguments), (LIST_REFERENCES, None)]
    assert saved.is_error is False and json.loads(text_of(saved)) == {"kind": "saved", "version_id": "v" * 40}
    assert json.loads(text_of(listed)) == {"references": []}


def test_a_refused_operation_is_an_error_result_the_agent_can_read() -> None:
    (result,) = calls(RecordingOperations(), (READ_PROPOSAL_VERSION, {"version_id": "e" * 40}))

    assert result.is_error is True
    assert json.loads(text_of(result)) == {"kind": "refused", "reason": "not_found", "message": "No such version."}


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


def test_each_reply_has_its_own_operations() -> None:
    first, second = RecordingOperations(), RecordingOperations()

    calls(first, (LIST_REFERENCES, {}))
    calls(second, (LIST_REFERENCES, {}), (LIST_REFERENCES, {}))

    assert (len(first.calls), len(second.calls)) == (1, 2)


@pytest.mark.parametrize("name", ALLOWED)
def test_the_hook_lets_an_allowed_operation_through(name: str) -> None:
    decision = decide(name, {})

    assert decision.get("hookSpecificOutput", {}).get("permissionDecision") != "deny"


@pytest.mark.parametrize(
    "name",
    [
        "Bash",
        "Read",
        "Write",
        "WebFetch",
        "Task",
        "mcp__trellis__launch_render",
        "mcp__trellis__approve",
        "mcp__trellis__run_again",
        "mcp__trellis__rerun",
        "mcp__other__draft_run_config",
        "draft_run_config",
        "",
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


def test_the_agent_is_told_its_role_the_operations_and_that_trellis_alone_decides_readiness() -> None:
    prompt = options_for(RecordingOperations()).system_prompt

    assert isinstance(prompt, str) and prompt.strip()
    for name in OPERATION_NAMES:
        assert name in prompt
    assert "UI format" in prompt and "based_on" in prompt and "readiness" in prompt.lower()

