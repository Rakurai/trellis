"""Closing and reopening: the thread and its attachments return from stored files, with no agent process or replay."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from conftest import make_project
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import attach, entries, send, thread

StartServer = Callable[..., Studio]


def test_reopening_restores_turns_and_attachments_without_starting_an_agent_and_resumes_the_same_session(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    first_agent = FakeAgent()
    first = start_server(project, first_agent)
    attached = attach(first.http).json()
    send(first.http, "Draw a lighthouse", attachments=[attached["id"]])
    with first.events() as stream:
        reply = first_agent.reply()
        reply.emit("Hello")
        reply.complete()
        stream.wait_for_revision("main", 4)
    stored = thread(first.http)
    first.stop()

    session_id = first_agent.requests[0].session_id
    index = project / ".trellis" / "agent" / "index" / f"{session_id}.json"
    entry = json.loads(index.read_text())
    assert entry == {
        "thread_id": next((project / ".trellis" / "threads").iterdir()).name,
        "session_id": session_id,
        "branch": "main",
        "parent": None,
    }

    second_agent = FakeAgent()
    second = start_server(project, second_agent)

    assert thread(second.http) == stored
    assert entries(second.http)[0]["attachments"] == [attached["id"]]
    assert second.http.get(f"/api/project/attachments/{attached['id']}").status_code == 200
    assert second_agent.requests == []
    assert send(second.http, "Now add a moon").status_code == 202
    assert second_agent.reply().request.session_id == first_agent.requests[0].session_id
    assert second_agent.requests[0].resume is True


@pytest.mark.parametrize("session_started", [True, False])
def test_a_reply_in_flight_when_the_studio_stopped_is_shown_as_partial_and_the_thread_continues(
    start_server: StartServer, tmp_path: Path, session_started: bool
) -> None:
    project = make_project(tmp_path / "project")
    first_agent = FakeAgent(announce_session=session_started)
    first = start_server(project, first_agent)
    send(first.http, "Draw a lighthouse")
    with first.events() as stream:
        first_agent.reply().emit("Hel")
        stream.wait_for_revision("main", 3)
    first.stop()

    second_agent = FakeAgent()
    second = start_server(project, second_agent)

    interrupted = entries(second.http)[1]
    assert (interrupted["state"], interrupted["text"], interrupted["failure"]) == ("partial", "Hel", None)
    assert second_agent.requests == []
    assert send(second.http, "Continue").status_code == 202
    assert second_agent.reply().request.session_id == first_agent.requests[0].session_id
    assert second_agent.requests[0].resume is session_started
