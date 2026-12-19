"""The Integration thread: sending, streaming, stopping and failing, observed through the real routes."""

import logging
from collections.abc import Callable
from pathlib import Path

import pytest

from conftest import make_project
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import attach, entries, repository_state, send, state_root, stop, thread

StartServer = Callable[..., Studio]

RAW = "RAW-PROVIDER-TEXT-91c2"


def test_a_sent_message_records_its_subject_and_the_reply_streams_to_the_end(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    before = repository_state(project)
    agent = FakeAgent()
    studio = start_server(project, agent)

    response = send(studio.http, "Draw a lighthouse")

    assert response.status_code == 202
    sent = response.json()
    reply = agent.reply()
    assert agent.requests[0].text == "Draw a lighthouse"
    assert agent.requests[0].branch == "main"
    assert agent.requests[0].state_dir.is_relative_to(state_root(project))
    with studio.events() as stream:
        reply.emit("Hel")
        stream.wait_for_revision("main", 3)
        streaming = entries(studio.http)
        reply.emit("lo")
        reply.complete()
        stream.wait_for_revision("main", 5)
    finished = entries(studio.http)
    assert [(e["kind"], e["id"]) for e in finished] == [("operator", sent["message_id"]), ("agent", sent["reply_id"])]
    assert finished[0]["text"] == "Draw a lighthouse"
    assert finished[0]["attachments"] == []
    assert (streaming[1]["state"], streaming[1]["text"]) == ("streaming", "Hel")
    assert (finished[1]["state"], finished[1]["text"], finished[1]["failure"]) == ("completed", "Hello", None)
    assert repository_state(project) == before


def test_a_blank_message_is_refused_and_a_second_message_waits_for_the_streaming_reply(
    start_server: StartServer, tmp_path: Path
) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)

    assert send(studio.http, "   ").status_code == 422
    assert thread(studio.http)["revision"] == 0
    assert send(studio.http, "first").status_code == 202
    agent.reply()
    second = send(studio.http, "second")

    assert (second.status_code, second.json()["error"]["kind"]) == (409, "reply_in_progress")
    assert [e["kind"] for e in entries(studio.http)] == ["operator", "agent"]


def test_stopping_a_reply_keeps_its_text_the_thread_and_the_attachments_and_the_next_message_continues(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    before = repository_state(project)
    agent = FakeAgent()
    studio = start_server(project, agent)
    attached = attach(studio.http).json()
    sent = send(studio.http, "Draw a lighthouse", attachments=[attached["id"]]).json()
    reply = agent.reply()
    with studio.events() as stream:
        reply.emit("Hel")
        stream.wait_for_revision("main", 3)

        response = stop(studio.http, sent["reply_id"])
        stream.wait_for_revision("main", 5)

    assert response.status_code == 202
    assert reply.interrupt_calls == 1
    agent_entry = entries(studio.http)[1]
    assert (agent_entry["state"], agent_entry["text"], agent_entry["failure"]) == ("stopped", "Hel", None)
    assert studio.http.get(f"/api/project/attachments/{attached['id']}").status_code == 200
    assert send(studio.http, "Try again").status_code == 202
    assert agent.reply(2).request.session_id == agent.requests[0].session_id
    assert agent.requests[1].resume is True
    assert repository_state(project) == before


def test_a_studio_with_no_agent_runtime_fails_each_reply_as_unavailable_without_blocking_the_thread(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio = start_server(make_project(tmp_path / "project"), None)

    with studio.events() as stream:
        send(studio.http, "Draw a lighthouse")
        stream.wait_for_revision("main", 3)

    failure = entries(studio.http)[1]["failure"]
    assert isinstance(failure, dict) and failure["kind"] == "runtime_unavailable"
    assert send(studio.http, "Again").status_code == 202


@pytest.mark.parametrize("where", ["start", "stream"])
def test_a_raw_runner_error_is_classified_and_never_shown_stored_or_logged(
    where: str, start_server: StartServer, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    project = make_project(tmp_path / "project")
    agent = FakeAgent()
    if where == "start":
        agent.refuse_with = RuntimeError(RAW)
    studio = start_server(project, agent)
    message = "A distinctive message CANARY-MESSAGE-TEXT"
    with studio.events() as stream:
        send(studio.http, message)
        if where == "stream":
            reply = agent.reply()
            reply.emit("partial CANARY-REPLY-TEXT")
            reply.crash(RuntimeError(RAW))
            stream.wait_for_revision("main", 4)
        else:
            stream.wait_for_revision("main", 3)

    agent_entry = entries(studio.http)[1]
    failure = agent_entry["failure"]
    assert agent_entry["state"] == "failed"
    assert isinstance(failure, dict) and failure["kind"] == "reply_failed"
    if where == "stream":
        assert agent_entry["text"] == "partial CANARY-REPLY-TEXT"
    surfaces = [str(thread(studio.http)), caplog.text]
    surfaces += [path.read_text(errors="replace") for path in state_root(project).rglob("*") if path.is_file()]
    for surface in surfaces:
        assert RAW not in surface
    assert "CANARY-MESSAGE-TEXT" not in caplog.text and "CANARY-REPLY-TEXT" not in caplog.text


def test_a_message_names_its_attachments_to_the_agent_and_refuses_one_that_does_not_exist(
    start_server: StartServer, tmp_path: Path
) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    attached = attach(studio.http).json()

    refused = send(studio.http, "Use this", attachments=["f" * 32])
    sent = send(studio.http, "Use this", attachments=[attached["id"]])

    assert (refused.status_code, refused.json()["error"]["kind"]) == (404, "attachment_not_found")
    assert sent.status_code == 202
    assert attached["id"] in agent.reply().request.text


def test_a_thread_of_a_branch_that_does_not_exist_is_not_found(start_server: StartServer, tmp_path: Path) -> None:
    studio = start_server(make_project(tmp_path / "project"), FakeAgent())

    missing = studio.http.get("/api/project/branches/nope/thread")

    assert (missing.status_code, missing.json()["error"]["kind"]) == (404, "branch_not_found")
