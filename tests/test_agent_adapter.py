"""The Claude Agent SDK adapter: locked-down options, message translation and failure classification.

These tests construct SDK values and make no SDK call.
"""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from claude_agent_sdk import CLINotFoundError, ProcessError, ResultMessage, StreamEvent, SystemMessage

from trellis_studio.agent.claude_runtime import ClaudeReply, build_options, classify_exception, map_message
from trellis_studio.agent.runtime import (
    Completed,
    Failed,
    FailureKind,
    Interrupted,
    ReplyRequest,
    SessionStarted,
    TextDelta,
)
from trellis_studio.agent.studio_operations import NoOperations

STATE = Path("/projects/lighthouse/.git/trellis-studio/agent")


def request(*, resume: bool) -> ReplyRequest:
    return ReplyRequest(
        text="Draw",
        session_id="3f2b8c1e-0000-4000-8000-000000000001",
        resume=resume,
        state_dir=STATE,
        operations=NoOperations(),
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


def test_the_agent_has_no_built_in_tools_settings_or_skills_and_runs_unprompted_in_dont_ask_mode() -> None:
    options = build_options(request(resume=False), lambda _: None)

    assert options.tools == []
    assert options.strict_mcp_config is True
    assert options.setting_sources == []
    assert options.skills == []
    assert options.permission_mode == "dontAsk"
    assert options.verbatim_prompts is True
    assert options.include_partial_messages is True


def test_the_agents_state_lives_inside_the_project_and_it_receives_only_trellis_chosen_variables() -> None:
    options = build_options(request(resume=False), lambda _: None)

    assert Path(options.env["CLAUDE_CONFIG_DIR"]).is_relative_to(STATE)
    assert Path(str(options.cwd)).is_relative_to(STATE)
    assert set(options.env) == {
        "CLAUDE_CONFIG_DIR",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC",
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY",
        "DISABLE_TELEMETRY",
    }


def test_runner_stderr_goes_to_the_registered_callback_and_any_tool_use_is_denied_by_name() -> None:
    seen: list[str] = []
    options = build_options(request(resume=False), seen.append)

    assert options.stderr is not None
    options.stderr("runner line")
    hooks = (options.hooks or {})["PreToolUse"]
    hook_input = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {}}
    decision = asyncio.run(hooks[0].hooks[0](hook_input, None, {"signal": None}))  # type: ignore[arg-type]
    assert seen == ["runner line"]
    assert decision["hookSpecificOutput"]["permissionDecision"] == "deny"  # type: ignore[typeddict-item]


def test_stream_messages_become_reply_events() -> None:
    delta = StreamEvent(
        uuid="u", session_id="s", event={"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hi"}}
    )
    other = StreamEvent(uuid="u", session_id="s", event={"type": "message_start"})
    init = SystemMessage(subtype="init", data={"session_id": "s"})

    assert map_message(delta) == TextDelta("Hi")
    assert map_message(other) is None
    assert map_message(init) == SessionStarted()
    assert map_message(result(error=False, terminal_reason="completed")) == Completed()


def test_an_interrupt_is_keyed_on_the_terminal_reason_not_the_error_flag() -> None:
    assert map_message(result(error=True, terminal_reason="aborted_streaming")) == Interrupted()
    assert map_message(result(error=True, terminal_reason="model_error")) == Failed(FailureKind.REPLY_FAILED)
    assert map_message(result(error=True, terminal_reason=None, status=401)) == Failed(FailureKind.RUNTIME_UNAVAILABLE)


class FakeClient:
    """Stands in for the SDK client and ends a reply the way the real one did when stopped during a tool call."""

    messages: list[ResultMessage] = []

    def __init__(self, options: object) -> None:
        self.interrupted = False

    async def connect(self) -> None: ...

    async def disconnect(self) -> None: ...

    async def query(self, text: str) -> None: ...

    async def interrupt(self) -> None:
        self.interrupted = True

    async def receive_response(self) -> AsyncIterator[ResultMessage]:
        for message in self.messages:
            yield message


async def final_event(reply_after_stop: bool) -> object:
    reply = ClaudeReply(request(resume=False))
    if reply_after_stop:
        await reply.interrupt()
    return [event async for event in reply.events()][-1]


@pytest.mark.parametrize("messages", [[result(error=True, terminal_reason="aborted_tools")], []])
def test_a_reply_stopped_during_a_tool_call_ends_as_stopped_whatever_the_runner_reports(
    monkeypatch: pytest.MonkeyPatch, messages: list[ResultMessage]
) -> None:
    """A real SDK run ended a reply interrupted mid-tool-call as an error, not as an aborted stream."""
    monkeypatch.setattr("trellis_studio.agent.claude_runtime.ClaudeSDKClient", FakeClient)
    FakeClient.messages = messages

    assert asyncio.run(final_event(reply_after_stop=True)) == Interrupted()
    assert asyncio.run(final_event(reply_after_stop=False)) == Failed(FailureKind.REPLY_FAILED)


def test_a_reply_that_completed_before_the_stop_arrived_stays_completed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("trellis_studio.agent.claude_runtime.ClaudeSDKClient", FakeClient)
    FakeClient.messages = [result(error=False, terminal_reason="completed")]

    assert asyncio.run(final_event(reply_after_stop=True)) == Completed()


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (CLINotFoundError("RAW-RUNNER-TEXT"), FailureKind.RUNTIME_UNAVAILABLE),
        (ProcessError("RAW-RUNNER-TEXT", exit_code=1, stderr="RAW-RUNNER-TEXT"), FailureKind.REPLY_FAILED),
        (ValueError("RAW-RUNNER-TEXT"), FailureKind.REPLY_FAILED),
    ],
)
def test_exceptions_are_classified_without_their_text(error: BaseException, kind: FailureKind) -> None:
    assert classify_exception(error) is kind
