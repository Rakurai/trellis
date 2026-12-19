"""The project event stream converges a reconnecting client on stored state, whatever happened while it was away."""

from collections.abc import Callable
from pathlib import Path

from conftest import make_project
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import send, thread

StartServer = Callable[..., Studio]


def test_a_client_that_connects_after_a_change_reads_it_from_the_stored_thread_when_the_stream_says_ready(
    start_server: StartServer, tmp_path: Path
) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    send(studio.http, "Draw a lighthouse")
    reply = agent.reply()
    with studio.events() as stream:
        reply.emit("Hel")
        stream.wait_for_revision("main", 3)
    assert thread(studio.http)["revision"] == 3
    reply.emit("lo")

    with studio.events():
        refetched = thread(studio.http)["revision"]

    assert refetched == 4


def test_a_stream_released_by_its_client_stops_receiving_events(start_server: StartServer, tmp_path: Path) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    with studio.events():
        pass

    assert send(studio.http, "Draw a lighthouse").status_code == 202
    with studio.events() as stream:
        agent.reply().emit("Hel")
        assert stream.wait_for_revision("main", 3) == 3
