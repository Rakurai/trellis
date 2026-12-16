"""The project event stream converges a reconnecting client on stored state, whatever happened while it was away."""

from collections.abc import Callable
from pathlib import Path

from conftest import make_project
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import send, thread

StartServer = Callable[..., Studio]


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
