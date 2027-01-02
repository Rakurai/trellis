"""The Claude Agent SDK adapter: locked-down options, message translation and failure classification.

These tests construct SDK values and make no SDK call.
"""

import asyncio
import logging
import sys
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path

import pytest
from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, ResultMessage, ToolUseBlock

from trellis_studio.agent.claude_runtime import _SANITIZER, CORRELATION, ClaudeReply, activity, build_options
from trellis_studio.agent.operations import NoOperations
from trellis_studio.agent.runtime import (
    Failed,
    FailureKind,
    Interrupted,
    PriorOperatorMessage,
    ReplyRequest,
)

STATE = Path("/projects/lighthouse/.trellis/agent")


def request(*, resume: bool) -> ReplyRequest:
    return ReplyRequest(
        text="Draw",
        session_id="3f2b8c1e-0000-4000-8000-000000000001",
        resume=resume,
        state_dir=STATE,
        operations=NoOperations(),
        branch="main",
    )


def result(*, error: bool, terminal_reason: str | None, status: int | None = None) -> ResultMessage:
    return ResultMessage(
        subtype="error_during_execution" if error else "success",
        duration_ms=1,
        duration_api_ms=1,
        is_error=error,
        num_turns=1,
        session_id="s",
        terminal_reason=terminal_reason,
        api_error_status=status,
        result="RAW-RUNNER-TEXT" if error else None,
    )


def test_a_new_session_is_created_under_the_threads_id_and_a_later_one_resumed() -> None:
    created = build_options(request(resume=False), lambda _: None)
    resumed = build_options(request(resume=True), lambda _: None)

    assert (created.session_id, created.resume) == ("3f2b8c1e-0000-4000-8000-000000000001", None)
    assert (resumed.session_id, resumed.resume) == (None, "3f2b8c1e-0000-4000-8000-000000000001")


def test_the_agent_can_only_inspect_and_draft_through_trellis_tools_under_the_sdks_own_settings() -> None:
    options = build_options(request(resume=False), lambda _: None)

    assert options.tools == []
    assert options.allowed_tools
    assert "mcp__trellis__write_draft" not in options.allowed_tools
    assert {name.removeprefix("mcp__trellis__") for name in options.allowed_tools} == {
        "list_tabs",
        "list_changes",
        "read_change",
        "read_attachment",
        "read_artifact",
        "read_draft",
        "draft_context",
        "draft_edits",
        "withdraw_edit",
        "draft_instruction",
        "draft_seed",
        "draft_samples",
        "set_question",
        "remove_question",
        "add_reference",
        "use_input",
    }
    assert options.strict_mcp_config is True
    assert options.setting_sources == []
    assert options.skills == []
    assert options.permission_mode == "dontAsk"


def test_the_agents_state_is_project_local_and_unrelated_secrets_stay_out_of_sdk_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("UNRELATED_API_KEY", "credential-canary")
    options = build_options(request(resume=False), lambda _: None)

    assert Path(options.env["CLAUDE_CONFIG_DIR"]).is_relative_to(STATE)
    assert Path(str(options.cwd)).is_relative_to(STATE)
    assert "credential-canary" not in options.env.values()


class FakeClient:
    """Stands in for the SDK client and ends a reply the way the real one did when stopped during a tool call."""

    messages: list[ResultMessage] = []
    stderr_line: str | None = None

    def __init__(self, options: ClaudeAgentOptions) -> None:
        self.interrupted = False
        self._options = options

    async def connect(self) -> None:
        if self.stderr_line is not None and self._options.stderr is not None:
            self._options.stderr(self.stderr_line)

    async def disconnect(self) -> None: ...

    async def query(self, text: str) -> None: ...

    async def interrupt(self) -> None:
        self.interrupted = True

    async def receive_response(self) -> AsyncIterator[ResultMessage]:
        for message in self.messages:
            yield message


async def final_event(reply_after_stop: bool) -> object:
    reply = ClaudeReply(request(resume=False), None)
    if reply_after_stop:
        await reply.interrupt()
    return [event async for event in reply.events()][-1]


@pytest.mark.parametrize(
    ("messages", "after_stop", "unstopped"),
    [
        (
            [result(error=True, terminal_reason="aborted_tools")],
            Interrupted(),
            Failed(FailureKind.REPLY_FAILED, "RAW-RUNNER-TEXT"),
        ),
        ([], Interrupted(), Failed(FailureKind.REPLY_FAILED)),
        ([result(error=True, terminal_reason="aborted_streaming")], Interrupted(), Interrupted()),
        (
            [result(error=True, terminal_reason="model_error")],
            Interrupted(),
            Failed(FailureKind.REPLY_FAILED, "RAW-RUNNER-TEXT"),
        ),
    ],
)
def test_a_reply_stopped_during_a_tool_call_ends_as_stopped_whatever_the_runner_reports(
    monkeypatch: pytest.MonkeyPatch, messages: list[ResultMessage], after_stop: object, unstopped: object
) -> None:
    """A real SDK run ended a reply interrupted mid-tool-call as an error, not as an aborted stream."""
    monkeypatch.setattr("trellis_studio.agent.claude_runtime.ClaudeSDKClient", FakeClient)
    FakeClient.messages = messages

    assert asyncio.run(final_event(reply_after_stop=True)) == after_stop
    unstopped_event = asyncio.run(final_event(reply_after_stop=False))
    if isinstance(unstopped, Failed):
        assert isinstance(unstopped_event, Failed)
        assert unstopped_event.kind is unstopped.kind
        assert (unstopped_event.detail or "").startswith(unstopped.detail or "(reference ")
        assert "(reference " in (unstopped_event.detail or "")
    else:
        assert unstopped_event == unstopped


def test_sdk_log_records_keep_their_reply_reference_and_lose_credentials_and_tracebacks() -> None:
    """The SDK logs reader exceptions that can echo runner output; the record must survive without the secret."""
    CORRELATION.set("abc123")
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        record = logging.LogRecord(
            "claude_agent_sdk.query",
            logging.ERROR,
            __file__,
            1,
            "reader failed: token=sk-live-secret-value %s",
            ("x",),
            sys.exc_info(),
        )

    assert _SANITIZER.filter(record)
    assert "abc123" in record.getMessage() and "reader failed" in record.getMessage()
    assert "secret" not in record.getMessage()
    assert record.exc_info is None


def test_a_failed_reply_logs_its_sanitized_runner_stderr_under_the_reference_it_shows_the_operator(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr("trellis_studio.agent.claude_runtime.ClaudeSDKClient", FakeClient)
    FakeClient.messages = [result(error=True, terminal_reason="model_error")]
    FakeClient.stderr_line = "auth failed: api_key=sk-live-secret-value"
    try:
        with caplog.at_level(logging.WARNING, logger="trellis_studio.agent.claude_runtime"):
            final = asyncio.run(final_event(reply_after_stop=False))
    finally:
        FakeClient.stderr_line = None

    assert isinstance(final, Failed)
    reference = (final.detail or "").rsplit("(reference ", 1)[1].rstrip(")")
    logged = [r.getMessage() for r in caplog.records if reference in r.getMessage() and "stderr" in r.getMessage()]
    assert logged
    assert "secret" not in logged[0]


def test_only_read_equipment_and_current_draft_reach_a_resumed_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[tuple[ClaudeAgentOptions, str]] = []

    class Recorder(FakeClient):
        async def query(self, text: str) -> None:
            sent.append((self._options, text))

    monkeypatch.setattr("trellis_studio.agent.claude_runtime.ClaudeSDKClient", Recorder)

    server = {"command": "python", "args": ["-m", "lookups"], "env": {"EXAMPLE": "local"}}
    reply = replace(
        request(resume=True),
        equipment=(
            {"effect": "read", "name": "comfyui", "server": server},
            {"effect": "read", "name": "comparisons", "guidance": "compare seeds"},
            {"effect": "edit", "name": "builder", "guidance": "private edit note"},
            {"effect": "edit", "name": "unrelated", "server": server},
        ),
        briefing={
            "draft": {"context": "a fresh request"},
            "description": {"policies": ["increment"], "measurements": [{"measurement": "width", "scope": "output"}]},
            "pictures": {"p1": "Cobalt hillside"},
        },
    )

    async def run() -> None:
        async for _ in ClaudeReply(reply, None).events():
            pass

    asyncio.run(run())
    [(options, query)] = sent
    assert isinstance(options.mcp_servers, dict)
    assert set(options.mcp_servers) == {"trellis", "comfyui"}
    assert options.mcp_servers["comfyui"] == server
    assert [name for name in options.allowed_tools if name.startswith("mcp__comfyui__")] == [
        "mcp__comfyui__node_info",
        "mcp__comfyui__list_local_models",
    ]
    assert isinstance(options.system_prompt, str)
    assert "compare seeds" in options.system_prompt and "private edit note" not in options.system_prompt
    assert "a fresh request" in query and "Cobalt hillside" in query
    assert "private edit note" not in query


@pytest.mark.parametrize(
    ("session", "available"),
    [
        ("fresh", ["node_info", "list_local_models", "read_guide", "search_templates", "inspect_template"]),
        ("resume", ["node_info", "read_guide"]),
        ("rebuild", ["search_templates", "inspect_template"]),
        ("resume", []),
        ("offline", []),
    ],
)
def test_lookups_match_current_project_in_permissions_prompt_and_activity(session: str, available: list[str]) -> None:
    names = ["node_info", "list_local_models", "read_guide", "search_templates", "inspect_template", "run_workflow"]
    marker = ",".join([*available, "run_workflow"])
    server = {"command": "lookups", "env": {"COMFY_OPT_RESOURCE_TOOLS": marker}}
    reply = replace(
        request(resume=session == "resume"),
        history=(PriorOperatorMessage("Earlier request"),) if session == "rebuild" else (),
        equipment=()
        if session == "offline"
        else (
            {"effect": "read", "name": "comfyui", "server": server},
            {"effect": "read", "name": "other", "server": server, "guidance": "unavailable guidance"},
        ),
    )
    options = build_options(reply, lambda _: None)
    assert isinstance(options.mcp_servers, dict)
    assert set(options.mcp_servers) == ({"trellis", "comfyui"} if available else {"trellis"})
    assert isinstance(options.system_prompt, str)
    assert "unavailable guidance" not in options.system_prompt
    for name in names:
        tool = f"mcp__comfyui__{name}"
        assert (tool in options.allowed_tools) == (name in available)
        assert (name in options.system_prompt) == (name in available)
        message = AssistantMessage(content=[ToolUseBlock(id="t", name=tool, input={})], model="local")
        [event] = activity(message, options.allowed_tools)
        assert (name in event.label) == (name in available)


def test_studio_reasoning_settings_are_optional_and_passed_through(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TRELLIS_AGENT_THINKING", raising=False)
    monkeypatch.delenv("TRELLIS_AGENT_EFFORT", raising=False)
    default = build_options(request(resume=False), lambda _: None)
    assert default.thinking is None and default.effort is None

    monkeypatch.setenv("TRELLIS_AGENT_THINKING", '{"type":"enabled","budget_tokens":2048}')
    monkeypatch.setenv("TRELLIS_AGENT_EFFORT", "medium")
    options = build_options(request(resume=True), lambda _: None)
    assert options.thinking == {"type": "enabled", "budget_tokens": 2048}
    assert options.effort == "medium"


def test_sdk_publishes_argument_types_and_preserves_semantic_refusals() -> None:
    from typing import Any

    from mcp.client.client import Client

    from trellis_studio.agent.studio_operations import StudioOperations
    from trellis_studio.agent.tools import tool_server

    async def scenario() -> None:
        catalog = {
            "policies": ["fixed", "increment"],
            "methods": [
                dict(
                    name="dimensions",
                    parameters=[],
                    outputs=[dict(id="width", type="integer")],
                    scope="output",
                    description="Image dimensions",
                )
            ],
        }
        draft: dict[str, Any] = {
            "parent": "c1",
            "source": {"kind": "instruction"},
            "revision": 1,
            "controls": {"frozen": ["/seed"], "randomness": [{"path": "/seed", "policy": "fixed", "start": 1}]},
        }
        edits: list[dict[str, Any]] = []
        operations = StudioOperations(
            "tab",
            lambda: {"agent_draft": draft, "description": catalog, "changes": [{"id": "c1", "artifact": "original"}]},
            lambda patch, identifier, revision: edits.append(patch),
            lambda path: (b'{"seed": 1, "item": "old"}', "application/json"),
        )
        operations.briefing({})
        async with Client(tool_server(operations, catalog)["instance"]) as client:
            schemas = {tool.name: tool.input_schema for tool in (await client.list_tools()).tools}
            samples = schemas["draft_samples"]
            assert samples["properties"]["count"]["type"] == "integer"
            assert samples["required"] == ["count"]
            assert schemas["draft_seed"]["properties"]["policy"]["enum"] == catalog["policies"]
            assert "width" in schemas["set_question"]["properties"]["output"]["enum"]
            assert "diagnostics" in schemas["read_change"]["properties"]["part"]["enum"]
            assert (await client.call_tool("draft_samples", {"count": "two"})).is_error
            assert (await client.call_tool("draft_seed", {"policy": "random", "path": "/seed"})).is_error

            async def refusal(tool: str, args: dict[str, Any], prefix: str) -> None:
                result = await client.call_tool(tool, args)
                assert result.is_error
                message = result.content[0]
                assert message.type == "text" and message.text.startswith(prefix)

            summary = "Copy the seed and clear the item."
            await refusal("draft_edits", {"ops": [{"op": "add", "path": "/item"}], "summary": summary}, "Fix:")
            await refusal("draft_seed", {"path": "/seed", "policy": "increment"}, "Fix:")
            assert not edits
            patch = [
                {"op": "copy", "from": "/seed", "path": "/number"},
                {"op": "replace", "path": "/item", "value": None},
            ]
            assert (await client.call_tool("draft_edits", {"ops": patch})).is_error
            assert not (await client.call_tool("draft_edits", {"ops": patch, "summary": summary})).is_error
            assert edits == [{"source": {"kind": "edits", "edits": patch}, "summary": summary}]
            draft = {**draft, "revision": 2}
            await refusal("draft_samples", {"count": 2}, "Stale:")
            assert len(edits) == 1

    asyncio.run(scenario())


def test_artifact_wire_preserves_exact_json_and_raw_pages() -> None:
    import json
    from typing import Any

    from mcp.client.client import Client

    from trellis_studio.agent.studio_operations import PAGE_CHARACTERS, StudioOperations
    from trellis_studio.agent.tools import tool_server

    async def scenario() -> None:
        graph = '{"seed":9007199254740993}'
        large = graph + " " * PAGE_CHARACTERS
        draft = {"source": {"kind": "candidate"}, "review": {"artifact": "capture", "diff": ["seed"]}}
        operations = StudioOperations(
            "tab",
            lambda: {"agent_draft": draft, "changes": [{"id": "base", "artifact": "large"}]},
            lambda *args: None,
            lambda path: ((graph if path == "capture" else large).encode(), "application/json"),
        )
        operations.briefing({})
        async with Client(tool_server(operations)["instance"]) as client:

            async def read(**args: Any) -> dict[str, Any]:
                block = (await client.call_tool("read_artifact", args)).content[0]
                assert block.type == "text"
                value = json.loads(block.text)
                assert isinstance(value, dict)
                return value

            capture = await read()
            assert capture["workflow"] == {"seed": 9007199254740993} and capture["diff"] == ["seed"]
            assert "text" not in capture and capture["next_offset"] is None
            first = await read(id="base")
            second = await read(id="base", offset=first["next_offset"])
            assert first["text"] + second["text"] == large and second["next_offset"] is None

    asyncio.run(scenario())


def test_turn_limit_reports_incomplete_reply_and_can_be_overridden(monkeypatch: pytest.MonkeyPatch) -> None:
    from trellis_studio.agent.claude_runtime import map_message

    monkeypatch.delenv("TRELLIS_AGENT_MAX_TURNS", raising=False)
    assert build_options(request(resume=False), lambda _: None).max_turns == 32
    monkeypatch.setenv("TRELLIS_AGENT_MAX_TURNS", "5")
    assert build_options(request(resume=True), lambda _: None).max_turns == 5
    outcome = map_message(result(error=True, terminal_reason="max_turns"))
    assert isinstance(outcome, Failed) and outcome.detail and "turn limit" in outcome.detail
