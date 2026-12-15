"""The Integration thread: sending, streaming, stopping and failing, observed through the real routes."""

import logging
from collections.abc import Callable
from pathlib import Path

import pytest

from conftest import make_project
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import THREAD, attach, entries, references, repository_state, send, state_root, stop, thread
from trellis_studio.agent.runtime import FailureKind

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
    assert agent.requests[0].state_dir.is_relative_to(state_root(project))
    with studio.events() as stream:
        reply.emit("Hel")
        stream.wait_for_revision(3)
        streaming = entries(studio.http)
        reply.emit("lo")
        reply.complete()
        stream.wait_for_revision(5)
    finished = entries(studio.http)
    assert [(e["kind"], e["id"]) for e in finished] == [("operator", sent["message_id"]), ("agent", sent["reply_id"])]
    assert finished[0]["text"] == "Draw a lighthouse"
    assert finished[0]["subject"] == {"kind": "integration"}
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


def test_stopping_a_reply_keeps_its_text_the_thread_and_the_references_and_the_next_message_continues(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    before = repository_state(project)
    agent = FakeAgent()
    studio = start_server(project, agent)
    attached = attach(studio.http, "structure").json()
    sent = send(studio.http, "Draw a lighthouse").json()
    reply = agent.reply()
    with studio.events() as stream:
        reply.emit("Hel")
        stream.wait_for_revision(3)

        response = stop(studio.http, sent["reply_id"])
        stream.wait_for_revision(5)

    assert response.status_code == 202
    assert reply.interrupt_calls == 1
    agent_entry = entries(studio.http)[1]
    assert (agent_entry["state"], agent_entry["text"], agent_entry["failure"]) == ("stopped", "Hel", None)
    assert references(studio.http) == [attached]
    assert send(studio.http, "Try again").status_code == 202
    assert agent.reply(2).request.session_id == agent.requests[0].session_id
    assert agent.requests[1].resume is True
    assert repository_state(project) == before


def test_a_stop_is_shown_as_stopping_until_it_takes_effect_and_a_reply_that_finishes_first_is_completed(
    start_server: StartServer, tmp_path: Path
) -> None:
    agent = FakeAgent(honor_interrupt=False)
    studio = start_server(make_project(tmp_path / "project"), agent)
    sent = send(studio.http, "Draw a lighthouse").json()
    reply = agent.reply()
    with studio.events() as stream:
        reply.emit("Hel")
        stream.wait_for_revision(3)

        stop(studio.http, sent["reply_id"])
        stream.wait_for_revision(4)
        stopping = entries(studio.http)[1]["state"]
        reply.complete()
        stream.wait_for_revision(5)

    assert stopping == "stopping"
    assert entries(studio.http)[1]["state"] == "completed"


def test_stopping_an_unknown_or_finished_reply_is_refused(start_server: StartServer, tmp_path: Path) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    sent = send(studio.http, "Draw a lighthouse").json()
    with studio.events() as stream:
        agent.reply().complete()
        stream.wait_for_revision(3)

    unknown = stop(studio.http, "no-such-reply")
    finished = stop(studio.http, sent["reply_id"])

    assert (unknown.status_code, unknown.json()["error"]["kind"]) == (404, "reply_not_found")
    assert (finished.status_code, finished.json()["error"]["kind"]) == (409, "reply_not_active")


def test_an_unavailable_runtime_is_explained_in_the_thread_and_the_project_stays_usable(
    start_server: StartServer, tmp_path: Path
) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    send(studio.http, "Draw a lighthouse")
    with studio.events() as stream:
        agent.reply().fail(FailureKind.RUNTIME_UNAVAILABLE)
        stream.wait_for_revision(3)

    failed = entries(studio.http)[1]
    assert failed["state"] == "failed"
    failure = failed["failure"]
    assert isinstance(failure, dict)
    assert failure["kind"] == "runtime_unavailable"
    assert failure["what_failed"] and failure["what_still_works"]
    assert attach(studio.http, "structure").status_code == 201
    assert send(studio.http, "Try again").status_code == 202


def test_a_studio_with_no_agent_runtime_fails_each_reply_as_unavailable_without_blocking_the_thread(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio = start_server(make_project(tmp_path / "project"), None)

    with studio.events() as stream:
        send(studio.http, "Draw a lighthouse")
        stream.wait_for_revision(3)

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
    send(studio.http, message)
    with studio.events() as stream:
        if where == "stream":
            reply = agent.reply()
            reply.emit("partial CANARY-REPLY-TEXT")
            reply.crash(RuntimeError(RAW))
            stream.wait_for_revision(4)
        else:
            stream.wait_for_revision(3)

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


def test_with_no_project_open_the_thread_cannot_be_written(start_server: StartServer) -> None:
    studio = start_server(None)

    response = studio.http.post(f"{THREAD}/messages", json={"text": "hello"})

    assert (response.status_code, response.json()["error"]["kind"]) == (409, "no_project_open")
