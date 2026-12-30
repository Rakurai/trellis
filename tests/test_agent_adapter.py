"""The Claude Agent SDK adapter: locked-down options, message translation and failure classification.

These tests construct SDK values and make no SDK call.
"""

import asyncio
import logging
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from claude_agent_sdk import ClaudeAgentOptions, ResultMessage

from trellis_studio.agent.claude_runtime import CORRELATION, _SANITIZER, ClaudeReply, build_options
from trellis_studio.agent.operations import NoOperations
from trellis_studio.agent.runtime import (
    Failed,
    FailureKind,
    Interrupted,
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
    assert "mcp__trellis__write_draft" in options.allowed_tools
    assert all(
        tool.startswith(("mcp__trellis__read_", "mcp__trellis__list_")) or tool == "mcp__trellis__write_draft"
        for tool in options.allowed_tools
    )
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
    assert record.getMessage().startswith("[reply abc123] reader failed:")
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
