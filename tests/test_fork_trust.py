"""A trusted value reaches nothing a fork stores, sends or says (slice #184, R6), through real routes and real Git, with
the engine a substitute process and the Studio Agent runtime a fake. No real agent call.

A distinctive marker is planted in the engine's message text (the status file, the manifest and each output), in a
workflow widget value, in the reference media bytes, and in the raw text of a runtime error that fails a fork reply.
The flow forks the result, messages the fork, drives the agent's read tools and fails a reply. Surfaces read: every
fork route's body and headers, every file under the fork's directory, every request the agent runtime received
(message, prior turns and session id), every tool result the agent was given and every captured log line. Not read, as
in `test_baseline_trust`: the proposal routes and the agent's read of a version's run config, which return the
proposal itself by design, and the SDK's own session files, which the fake runtime has none of.
"""

import json
import logging

import pytest

from baseline_support import (
    PNG,
    REFERENCE,
    BaselineProject,
    SubstituteEngine,
    complete_run_config,
    open_studio,
    wait_until,
)
from fake_agent import FakeAgent
from fork_support import (
    FORKS,
    fork_directory,
    fork_entries,
    fork_send,
    history_of,
    last_reply,
)
from test_baseline_approval import approve
from test_baseline_restart import await_status
from test_baseline_trust import PREFIX, marked_workflow, marker, taint


def test_no_trusted_value_reaches_a_forks_records_responses_requests_tool_results_or_logs(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    (baseline.path / ".git" / "trellis-studio" / "references" / REFERENCE / "media").write_bytes(
        PNG + marker("reference-bytes").encode()
    )
    version = baseline.commit(complete_run_config(), marked_workflow())
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        attempt = str(approve(studio, version).json()["attempt_id"])
        (launch,) = engine.await_launches(1)
        engine.release_render()
        await_status(launch.run_dir, state="succeeded")
        taint(launch.run_dir, "manifest.json", "status.json")
        wait_until(lambda: studio.get(f"/api/project/attempts/{attempt}").json()["state"] == "complete", "the attempt")
        bodies: list[str] = []

        def read(path: str) -> None:
            response = studio.get(path)
            bodies.append(response.content.decode("latin-1") + str(dict(response.headers)))

        fork_id = str(studio.post(FORKS, json={"request_id": "request-0001", "attempt_id": attempt}).json()["fork_id"])
        assert fork_send(studio, fork_id, "Look at the result").status_code == 202
        reply = agent.reply(1)
        results = [
            reply.call("list_references"),
            reply.call("read_proposal_version", {"version_id": None}),
        ]
        reply.emit("Looked.")
        reply.complete()
        wait_until(lambda: last_reply(fork_entries(studio, fork_id))["state"] == "completed", "the reply")
        assert fork_send(studio, fork_id, "Now fail").status_code == 202
        agent.reply(2).crash(RuntimeError(marker("fork-raw-error")))
        wait_until(lambda: last_reply(fork_entries(studio, fork_id))["state"] == "failed", "the reply to fail")
        for path in (f"{FORKS}/{fork_id}", f"{FORKS}/{fork_id}/conversation", f"/api/project/attempts/{attempt}"):
            read(path)

    surfaces = {
        "a fork route": " ".join(bodies),
        "a tool result": json.dumps([result.content for result in results]),
        "a request to the agent": " ".join(
            f"{request.text} {request.session_id} {history_of(request)}" for request in agent.requests
        ),
        "a log line": caplog.text,
        **{
            f"fork file {path.name}": path.read_text(errors="replace")
            for path in fork_directory(baseline.path, fork_id).rglob("*")
            if path.is_file()
        },
    }
    for name, text in surfaces.items():
        assert PREFIX not in text, f"{name} carries a trusted value"
    assert surfaces["a fork route"].count("Look at the result") >= 1  # the surfaces were read and hold the conversation
