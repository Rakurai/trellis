"""Raw runner and SDK diagnostic text is suppressed at its source (slice #205, R5).

The spike (`plans/trusted-entry/spike-results/exp3_runner_errors.py`) found that a runner that prints a malformed line
makes the SDK raise an exception whose text holds the line and log the same text at error level. These tests run the
real SDK client against a stub runner executable, so the SDK's own logging is exercised. They start no model and make
no network call.
"""

import asyncio
import dataclasses
import logging
import stat
from collections.abc import Callable
from pathlib import Path

import pytest
from claude_agent_sdk import ClaudeAgentOptions

from trellis_studio.agent import claude_runtime
from trellis_studio.agent.claude_runtime import ClaudeReply
from trellis_studio.agent.runtime import Failed, FailureKind, ReplyRequest
from trellis_studio.agent.studio_operations import NoOperations
from trusted_support import CANARY

MALFORMED_LINE = f"""#!/bin/sh
while read line; do echo '{{"type":"system","subtype":"init" {CANARY}'; sleep 1; done
"""
FAILING_RUNNER = f"""#!/bin/sh
echo "fatal: bad credential {CANARY}" 1>&2
exit 1
"""


def stub_runner(directory: Path, script: str) -> Path:
    runner = directory / "stub-runner.sh"
    runner.write_text(script)
    runner.chmod(runner.stat().st_mode | stat.S_IEXEC)
    return runner


async def collect(reply: ClaudeReply) -> list[object]:
    return [event async for event in reply.events()]


@pytest.mark.parametrize("script", [MALFORMED_LINE, FAILING_RUNNER], ids=["malformed-output", "stderr-and-exit"])
def test_a_runner_that_fails_puts_no_part_of_its_text_in_an_event_an_error_or_a_log(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture, script: str
) -> None:
    caplog.set_level(logging.DEBUG)
    runner = stub_runner(tmp_path, script)
    real = claude_runtime.build_options

    def with_stub_runner(request: ReplyRequest, stderr: Callable[[str], None]) -> ClaudeAgentOptions:
        return dataclasses.replace(real(request, stderr), cli_path=str(runner))

    monkeypatch.setattr(claude_runtime, "build_options", with_stub_runner)

    async def scenario() -> list[object]:
        return await asyncio.wait_for(collect(ClaudeReply(prepared(tmp_path / "state"))), 60)

    events = asyncio.run(scenario())

    assert isinstance(events[-1], Failed)
    assert events[-1].kind in set(FailureKind)
    assert CANARY not in repr(events)
    assert CANARY not in caplog.text


def prepared(state: Path) -> ReplyRequest:
    (state / "config").mkdir(parents=True)
    (state / "work").mkdir()
    return ReplyRequest(
        text="Draw a lighthouse",
        session_id="3f2b8c1e-0000-4000-8000-000000000001",
        resume=False,
        state_dir=state,
        operations=NoOperations(),
    )
