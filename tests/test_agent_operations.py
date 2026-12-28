"""The Studio Agent's operations over a real project: what it can read, and the one write, `write_card`, with the
refusals that tell it what to change. Calls arrive through the agent boundary's fake, as a tool call does."""

from collections.abc import Callable
from pathlib import Path

from card_support import agent_writes, card_arguments, draft_arguments, open_card, submit
from clo_support import FakeClo, optimize, wait_until
from conftest import make_project
from fake_agent import FakeAgent, FakeReply
from studio_server import Studio
from thread_support import PNG as UPLOADED
from thread_support import attach, send

StartServer = Callable[..., Studio]


def replying(start_server: StartServer, project: Path, branch: str = "main") -> tuple[Studio, FakeReply]:
    agent = FakeAgent()
    studio = start_server(project, agent)
    send(studio.http, "Hello", branch)
    return studio, agent.reply()


def test_the_agent_reads_a_file_at_a_revision_as_git_holds_it(start_server: StartServer, tmp_path: Path) -> None:
    project = make_project(tmp_path / "project")
    goal = tmp_path / "goal.yaml"
    goal.write_text("axes: []\n")
    optimize(project, "main", "--instruction", "Make it red", "--file", f"goal.yaml={goal}")
    _, reply = replying(start_server, project)

    file = reply.call("read_file", {"rev": "main", "path": "goal.yaml", "offset": None}).content

    assert (file["text"], file["next_offset"]) == ("axes: []\n", None)
    assert reply.call("read_card", {"id": None}).content == {"kind": "none"}


def test_a_read_of_something_that_is_not_there_is_refused_in_words(start_server: StartServer, tmp_path: Path) -> None:
    _, reply = replying(start_server, make_project(tmp_path / "project"))

    refusals = [
        reply.call("read_file", {"rev": "main", "path": "goal.yaml", "offset": None}),
        reply.call("read_file", {"rev": "nope", "path": "goal.yaml", "offset": None}),
        reply.call("read_attachment", {"id": "f" * 32, "offset": None}),
        reply.call("list_cards", {"branch": "nope"}),
    ]

    assert all(r.refused and r.content["kind"] == "refused" and r.content["message"] for r in refusals)


def test_the_agent_reads_an_attachment_as_an_image_or_as_pages_of_text(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio, reply = replying(start_server, make_project(tmp_path / "project"))
    picture = attach(studio.http).json()
    notes = attach(studio.http, b"line one", "notes.txt").json()

    image = reply.call("read_attachment", {"id": picture["id"], "offset": None})
    text = reply.call("read_attachment", {"id": notes["id"], "offset": None})

    assert image.image is not None and image.image.data == UPLOADED
    assert text.content == {
        "kind": "text", "name": "notes.txt", "text": "line one", "offset": 0, "next_offset": None,
        "total_characters": 8,
    }


def test_write_card_replaces_the_operators_draft_while_it_is_a_draft(start_server: StartServer, tmp_path: Path) -> None:
    studio, reply = replying(start_server, make_project(tmp_path / "project"))

    reply.call("write_card", card_arguments(goal=None))
    replaced = reply.call("write_card", card_arguments(goal=None, change="Make it blue"))

    assert not replaced.refused
    card = open_card(studio.http)
    assert card is not None and (card["state"], card["change"]) == ("draft", "Make it blue")


def test_write_card_refuses_a_bad_argument_and_leaves_the_operators_draft_as_it_was(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio, reply = replying(start_server, make_project(tmp_path / "project"))
    attached = attach(studio.http).json()
    reply.call("write_card", card_arguments(goal=None))
    kept = open_card(studio.http)
    unknown = [{"attachment_id": "f" * 32, "dest": "workflow.json"}]
    outside = [{"attachment_id": attached["id"], "dest": "../escape.png"}]

    refusals = [
        reply.call("write_card", card_arguments(goal=None, files=unknown)),
        reply.call("write_card", card_arguments(goal=None, files=outside)),
        reply.call("write_card", card_arguments(goal=None, change="  ")),
        reply.call("write_card", {"kind": "change"}),
    ]

    assert all(result.refused and result.content["message"] for result in refusals)
    assert open_card(studio.http) == kept


def test_write_card_is_refused_on_a_card_that_is_running(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    fake_clo.script(change=[{"do": "hold"}])
    agent_writes(studio, agent, draft_arguments())
    submit(studio.http).raise_for_status()
    fake_clo.wait_until_holding()
    send(studio.http, "Change it")
    reply = agent.reply(2)

    while_running = reply.call("write_card", draft_arguments(change="Other"))
    fake_clo.release()

    assert while_running.refused


def test_the_agent_has_no_tool_that_submits_and_its_calls_end_with_its_reply(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, reply = replying(start_server, make_project(tmp_path / "project"))
    reply.call("write_card", card_arguments(goal=None))
    reply.complete()
    wait_until(lambda: open_card(studio.http) is not None, "the card")

    wait_until(lambda: not studio.agent or len(studio.agent.requests) == 1, "the reply")
    after = reply.call("write_card", card_arguments(goal=None, change="Late"))

    assert fake_clo.calls("clo", "optimize") == []
    assert after.refused and after.content["reason"] == "unavailable"
    card = open_card(studio.http)
    assert card is not None and card["change"] == "Make it red"
