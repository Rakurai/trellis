"""The agent's tool server and its allow-list, built by the SDK adapter and exercised in memory.

These tests construct the SDK's own in-process server and talk to it over an in-memory MCP client. They make no
call to Claude and start no runner.
"""

import asyncio
import json
import logging
import re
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
    READ_PROPOSAL_VERSION,
    AgentOperations,
    OperationResult,
)
from trellis_studio.agent.prompt import render
from trellis_studio.agent.runtime import ReplyRequest
from trellis_studio.agent.tools import ALLOWED_TOOLS

LIST_TRUSTED_HANDLES = "list_trusted_handles"
READ_RESULT = "read_result"
LIST_MAIN_REVISIONS = "list_main_revisions"
LIST_FORKS = "list_forks"
LIST_INSTALLED_RESOURCES = "list_installed_resources"
STATE = Path("/projects/lighthouse/.git/trellis-studio/agent")
SAVED = OperationResult(refused=False, content={"kind": "saved", "version_id": "v" * 40})


class RecordingOperations:
    """Stands in for the studio's operations and records what each call received."""

    def __init__(self, draft: OperationResult | Exception = SAVED) -> None:
        self.calls: list[tuple[str, object]] = []
        self._draft = draft

    async def list_references(self) -> OperationResult:
        self.calls.append((LIST_REFERENCES, None))
        return OperationResult(refused=False, content={"references": []})

    async def list_trusted_handles(self) -> OperationResult:
        self.calls.append((LIST_TRUSTED_HANDLES, None))
        return OperationResult(refused=False, content={"handles": ["codename"]})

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


def test_the_agent_can_call_list_trusted_handles_and_it_runs_the_operation_with_no_arguments() -> None:
    operations = RecordingOperations()

    (result,) = calls(operations, (LIST_TRUSTED_HANDLES, {}))

    assert operations.calls == [(LIST_TRUSTED_HANDLES, None)]
    assert result.is_error is False and json.loads(text_of(result)) == {"handles": ["codename"]}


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
        "mcp__trellis__list_trusted_handles",
        "mcp__trellis__read_result",
        "mcp__trellis__list_main_revisions",
        "mcp__trellis__list_forks",
        "mcp__trellis__list_installed_resources",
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
        "mcp__trellis__set_reference_role",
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


ROLES = ("subject", "structure", "pose", "palette", "style", "texture", "other", "unassigned")


def test_the_agent_is_told_that_roles_tell_references_apart_and_to_ask_when_they_do_not_settle_which_to_use() -> None:
    """Slice #223, R5: the listing's description names every role, and nothing still says references are alike."""

    async def run() -> str | None:
        async with Client(tool_server(RecordingOperations())) as client:
            listed = await client.list_tools()
        return next(item.description for item in listed.tools if item.name == LIST_REFERENCES)

    description = asyncio.run(run())
    instructions = render()

    assert description is not None
    for role in ROLES:
        assert re.search(rf"\b{role}\b", description), role
    assert "ask the operator" in description
    assert "cannot tell references apart" not in description
    assert re.search(r"\brole\b", instructions)
    assert "cannot tell references apart" not in instructions


def test_the_agent_still_has_eight_operations_and_none_of_them_changes_a_reference_role() -> None:
    """Slice #228, R4: changing a role is an operator route only, so the allow-list is exactly the eight readers and
    the one draft."""
    eight = {
        "list_references",
        "read_proposal_version",
        "draft_run_config",
        "list_trusted_handles",
        "read_result",
        "list_main_revisions",
        "list_forks",
        "list_installed_resources",
    }

    assert set(ALLOWED_TOOLS) == {f"mcp__trellis__{name}" for name in eight}
    assert len(ALLOWED_TOOLS) == 8
