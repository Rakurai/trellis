"""The Studio Agent's operations over a real project: what it can read, and the one write, `write_card`, with the
refusals that tell it what to change. Calls arrive through the agent boundary's fake, as a tool call does."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from card_support import agent_writes, card_arguments, edit_draft, form_of, open_card, submit, wait_for_state
from clo_support import FakeClo, wait_until
from conftest import make_project
from contract_documents import World, branch_document, project_document, script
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


def replying_over(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path, items: list[dict[str, Any]], current: str | None
) -> tuple[Studio, FakeReply]:
    """A reply on Main, whose current card is `current` and whose history is `items`, as Optimus reports them."""
    project = make_project(tmp_path / "project")
    main = branch_document("main", current=current, actions=("change", "integrate"))
    fake_clo.script(status=project_document(project, [main]), documents=script({"main": items}))
    return replying(start_server, project)


def workflow_of(world: World, identifier: str, text: str, **fields: Any) -> dict[str, Any]:
    """A card whose `artifact` file holds `text`."""
    item = world.iteration(identifier, **fields)
    if item["artifact"] is not None:
        Path(item["artifact"]).write_text(text)
    return item


def test_the_agent_reads_a_cards_workflow_by_id_and_the_current_one_of_its_branch_from_status(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    world = World(tmp_path / "work")
    older, newer = workflow_of(world, "i1", '{"1": "older"}'), workflow_of(world, "i2", '{"1": "newer"}')
    # Status names the older card as current although the history lists a newer one first.
    _, reply = replying_over(start_server, fake_clo, tmp_path, [newer, older], current="i1")

    by_id = reply.call("read_workflow", {"id": "i2", "offset": None}).content
    current = reply.call("read_workflow", {"id": None, "offset": None}).content

    assert (by_id["id"], by_id["text"]) == ("i2", '{"1": "newer"}')
    assert (current["id"], current["text"]) == ("i1", '{"1": "older"}')


@pytest.mark.parametrize("has_card", [True, False], ids=["a card with no workflow", "a branch with no card"])
def test_a_read_of_something_that_is_not_there_is_refused_in_words(
    has_card: bool, start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    world = World(tmp_path / "work")
    items = [world.iteration("i1", artifact=None)] if has_card else []
    _, reply = replying_over(start_server, fake_clo, tmp_path, items, current="i1" if has_card else None)

    refusals = [reply.call("read_workflow", {"id": None, "offset": None})]
    if has_card:
        refusals += [
            reply.call("read_workflow", {"id": "i1", "offset": None}),
            reply.call("read_attachment", {"id": "f" * 32, "offset": None}),
            reply.call("list_cards", {"branch": "nope"}),
        ]

    assert all(r.refused and r.content["kind"] == "refused" and r.content["message"] for r in refusals)


def test_the_agent_is_told_a_messages_attachments_and_reads_each_as_an_image_or_as_pages_of_text(
    start_server: StartServer, tmp_path: Path
) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    picture = attach(studio.http).json()
    notes = attach(studio.http, b"line one", "notes.txt").json()

    assert send(studio.http, "Use these", "main", [picture["id"], notes["id"]]).status_code == 202
    reply = agent.reply()
    image = reply.call("read_attachment", {"id": picture["id"], "offset": None})
    text = reply.call("read_attachment", {"id": notes["id"], "offset": None})

    assert picture["id"] in reply.request.text and notes["id"] in reply.request.text
    assert image.image is not None and image.image.data == UPLOADED
    assert (text.content["name"], text.content["text"], text.content["next_offset"]) == ("notes.txt", "line one", None)


def test_a_write_card_the_agent_gets_wrong_is_refused_and_leaves_the_operators_draft_as_it_was(
    start_server: StartServer, tmp_path: Path
) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    agent_writes(studio, agent, card_arguments())
    drafted = open_card(studio.http)
    assert drafted is not None
    assert edit_draft(studio.http, form_of(drafted, change="Make it blue")).status_code == 200
    kept = open_card(studio.http)
    send(studio.http, "Try again", "main")
    reply = agent.reply(2)
    unknown = [{"attachment_id": "f" * 32, "input": None}]

    refusals = [
        reply.call("write_card", card_arguments(files=unknown, change="Other")),
        reply.call("write_card", card_arguments(change="  ")),
        reply.call("write_card", {"kind": "change"}),
    ]

    assert all(r.refused and r.content["kind"] == "refused" and r.content["message"] for r in refusals)
    after = open_card(studio.http)
    assert kept is not None and after is not None
    assert kept["change"] == "Make it blue"
    assert {**after, "replying": False} == {**kept, "replying": False}


def test_write_card_is_refused_on_a_running_card_which_stays_as_it_was_accepted(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    fake_clo.script(change=[{"do": "hold"}, {"do": "commit"}])
    agent_writes(studio, agent, card_arguments())
    submit(studio.http).raise_for_status()
    fake_clo.wait_until_holding()
    send(studio.http, "Again", "main")
    reply = agent.reply(2)

    while_running = reply.call("write_card", card_arguments(change="Other"))

    assert while_running.refused
    card = open_card(studio.http)
    assert card is not None and (card["state"], card["change"]) == ("running", "Make it red")
    fake_clo.release()
    wait_for_state(studio.http, None)


def test_a_card_whose_change_came_back_refused_is_drafted_again_by_a_later_write_card(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    fake_clo.script(change=[{"do": "hold"}, {"do": "fail", "code": "CHANGE_ABANDONED", "message": "No."}])
    agent_writes(studio, agent, card_arguments())
    submit(studio.http).raise_for_status()
    fake_clo.wait_until_holding()
    fake_clo.release()
    wait_until(lambda: (open_card(studio.http) or {}).get("refusal") is not None, "the refusal to reach the card")
    send(studio.http, "Again", "main")
    reply = agent.reply(2)

    redrafted = reply.call("write_card", card_arguments(change="Other"))

    assert not redrafted.refused
    card = open_card(studio.http)
    assert card is not None and (card["state"], card["change"], card["refusal"]) == ("draft", "Other", None)


def test_the_agent_has_no_tool_that_submits_and_its_calls_end_with_its_reply(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, reply = replying(start_server, make_project(tmp_path / "project"))
    reply.call("write_card", card_arguments())
    reply.complete()
    wait_until(lambda: open_card(studio.http) is not None, "the card")

    wait_until(lambda: not studio.agent or len(studio.agent.requests) == 1, "the reply")
    after = reply.call("write_card", card_arguments(change="Late"))

    assert fake_clo.calls("clo", "change") == []
    assert after.refused and after.content["reason"] == "unavailable"
    card = open_card(studio.http)
    assert card is not None and card["change"] == "Make it red"


def test_before_the_first_card_the_current_workflow_is_the_starting_artifact(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    artifact = project / "seed.json"
    artifact.write_text('{"seed": 1}')
    fake_clo.script(status=project_document(project, [branch_document("main")], initial_artifact=str(artifact)))
    _, reply = replying(start_server, project)

    current = reply.call("read_workflow", {"id": None, "offset": None}).content

    assert current["id"] is None and current["text"] == '{"seed": 1}'
