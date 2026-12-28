"""The event stream on a change card: it says `branches` changed when the card is written and when Approve & Go's call
ends, through the real routes with the fake `clo`."""

from collections.abc import Callable
from pathlib import Path

from card_support import agent_writes, card_arguments, open_card, submit
from clo_support import FakeClo, wait_until
from conftest import make_project
from fake_agent import FakeAgent
from studio_server import Studio

StartServer = Callable[..., Studio]


def test_the_event_stream_says_branches_changed_when_a_card_is_written_and_when_its_run_ends(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    fake_clo.script(change=[{"do": "hold"}, {"do": "commit"}])
    with studio.events() as stream:
        agent_writes(studio, agent, card_arguments())
        stream.wait_for("branches")
        submit(studio.http).raise_for_status()
        fake_clo.wait_until_holding()
        fake_clo.release()
        wait_until(lambda: open_card(studio.http) is None, "the run to finish")
        stream.wait_for("branches")
