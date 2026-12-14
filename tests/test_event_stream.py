"""The project event stream converges a reconnecting client on stored state, whatever happened while it was away."""

from collections.abc import Callable
from pathlib import Path

from conftest import make_project
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import entries, send, thread

StartServer = Callable[..., Studio]


def test_the_stream_needs_an_open_project(start_server: StartServer) -> None:
    studio = start_server(None)

    response = studio.http.get("/api/project/events")

    assert (response.status_code, response.json()["error"]["kind"]) == (409, "no_project_open")


def test_a_client_that_reconnects_during_a_reply_converges_on_the_stored_thread(
    start_server: StartServer, tmp_path: Path
) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    send(studio.http, "Draw a lighthouse")
    reply = agent.reply()
    with studio.events() as stream:
        reply.emit("Hel")
        stream.wait_for_revision(3)
    reply.emit("lo")
    reply.emit(" wor")
    reply.emit("ld")
    reply.complete()

    with studio.events() as reconnected:
        reconnected.wait_for_revision(7)

    final = thread(studio.http)
    assert final["revision"] == 7
    assert [(e["kind"], e.get("state"), e["text"]) for e in entries(studio.http)] == [
        ("operator", None, "Draw a lighthouse"),
        ("agent", "completed", "Hello world"),
    ]


def test_the_stream_announces_a_change_made_between_a_client_fetching_and_connecting(
    start_server: StartServer, tmp_path: Path
) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    send(studio.http, "Draw a lighthouse")
    reply = agent.reply()
    with studio.events() as stream:
        reply.emit("Hel")
        stream.wait_for_revision(3)
    fetched = thread(studio.http)["revision"]
    assert fetched == 3
    reply.emit("lo")

    with studio.events() as stream:
        reported = stream.wait_for_revision(4)

    assert reported == 4
    assert thread(studio.http)["revision"] == 4
