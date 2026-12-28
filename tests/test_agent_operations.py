"""The Studio Agent's operations over a real project: what it can read, and the one write, `write_card`, with the
refusals that tell it what to change. Calls arrive through the agent boundary's fake, as a tool call does."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from branch_support import card_with_workflow, integration_branch
from card_support import agent_writes, card_arguments, open_card, submit
from clo_support import FakeClo, wait_until
from conftest import make_project
from contract_documents import World, branch_document, project_document, script
from fake_agent import FakeAgent, FakeReply
from studio_server import Studio
from thread_support import PNG as UPLOADED
from thread_support import attach, send

StartServer = Callable[..., Studio]

TITLE = "Render the workflow unchanged."  # the instruction the card is recorded with; its title is the first line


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
    _, reply = replying_over(start_server, fake_clo, tmp_path, [newer, older], current="i2")

    by_id = reply.call("read_workflow", {"id": "i1", "offset": None}).content
    current = reply.call("read_workflow", {"id": None, "offset": None}).content

    assert (by_id["id"], by_id["text"], by_id["next_offset"]) == ("i1", '{"1": "older"}', None)
    assert (current["id"], current["text"], current["next_offset"]) == ("i2", '{"1": "newer"}', None)
    assert reply.call("read_card", {"id": None}).content == {"kind": "none"}


def test_a_long_workflow_is_read_in_pages_the_agent_can_continue(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    world = World(tmp_path / "work")
    _, reply = replying_over(
        start_server, fake_clo, tmp_path, [workflow_of(world, "i1", "x" * 120_000)], current="i1"
    )

    first = reply.call("read_workflow", {"id": "i1", "offset": None}).content
    last = reply.call("read_workflow", {"id": "i1", "offset": 100_000}).content

    assert (len(str(first["text"])), first["next_offset"], first["total_characters"]) == (50_000, 50_000, 120_000)
    assert (len(str(last["text"])), last["next_offset"]) == (20_000, None)


def test_a_read_of_something_that_is_not_there_is_refused_in_words(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    world = World(tmp_path / "work")
    bare = world.iteration("i1", artifact=None)
    _, reply = replying_over(start_server, fake_clo, tmp_path, [bare], current="i1")

    no_artifact = reply.call("read_workflow", {"id": "i1", "offset": None})
    refusals = [
        no_artifact,
        reply.call("read_workflow", {"id": None, "offset": None}),
        reply.call("read_workflow", {"id": "i1", "offset": 1}),
        reply.call("read_attachment", {"id": "f" * 32, "offset": None}),
        reply.call("list_cards", {"branch": "nope"}),
    ]

    assert all(r.refused and r.content["kind"] == "refused" and r.content["message"] for r in refusals)
    assert "no workflow yet" in str(no_artifact.content["message"])


def test_a_branch_with_no_card_has_no_current_workflow_and_the_agent_is_told_so(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    _, reply = replying_over(start_server, fake_clo, tmp_path, [], current=None)

    read = reply.call("read_workflow", {"id": None, "offset": None})

    assert read.refused and "no workflow yet" in str(read.content["message"])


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


def test_write_card_stores_a_draft_and_a_later_write_replaces_it(start_server: StartServer, tmp_path: Path) -> None:
    studio, reply = replying(start_server, make_project(tmp_path / "project"))

    written = reply.call("write_card", card_arguments())
    replaced = reply.call("write_card", card_arguments(change="Make it blue"))

    assert not written.refused and written.content["kind"] == "written"
    card = open_card(studio.http)
    assert card is not None
    assert (card["state"], card["kind"], card["change"]) == ("draft", "change", "Make it blue")
    assert not replaced.refused and "goal" not in card


def test_write_card_refuses_what_could_not_be_submitted_and_says_which_field_to_change(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio, reply = replying(start_server, make_project(tmp_path / "project"))
    attached = attach(studio.http).json()
    unknown = [{"attachment_id": "f" * 32, "input": None}]
    placed = [{"attachment_id": attached["id"], "dest": "workflow.json"}]
    goal = {"axes": [{"name": "red", "description": "Red", "weight": 1}]}

    refusals = {
        "no attachment": reply.call("write_card", card_arguments(files=unknown)),
        "needs an instruction": reply.call("write_card", card_arguments(change="  ")),
        "goal: ": reply.call("write_card", card_arguments(goal=goal)),
        "dest: ": reply.call("write_card", card_arguments(files=placed)),
        "kind: ": reply.call("write_card", card_arguments(kind="experiment")),
        "not valid": reply.call("write_card", {"kind": "change"}),
    }

    for expected, result in refusals.items():
        assert result.refused and expected in str(result.content["message"]), expected
    assert open_card(studio.http) is None


def test_write_card_is_refused_on_a_running_card_and_re_drafts_a_refused_one(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    fake_clo.script(change=[{"do": "hold"}, {"do": "fail", "code": "CHANGE_ABANDONED", "message": "No."}])
    agent_writes(studio, agent, card_arguments())
    submit(studio.http).raise_for_status()
    fake_clo.wait_until_holding()
    send(studio.http, "Again", "main")
    reply = agent.reply(2)

    while_running = reply.call("write_card", card_arguments(change="Other"))
    fake_clo.release()
    wait_until(lambda: (open_card(studio.http) or {}).get("refusal") is not None, "the refusal to reach the card")
    redrafted = reply.call("write_card", card_arguments(change="Other"))

    assert while_running.refused and "running" in str(while_running.content["message"])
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


def test_an_integration_branch_takes_no_card_and_its_empty_card_tells_the_agent_which_card_is_integrated(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    sha = card_with_workflow(project, "main", "line\n", TITLE)
    integration_branch(project, "integrate-red", sha, TITLE)
    agent = FakeAgent()
    studio = start_server(project, agent)
    send(studio.http, "Integrate it", "integrate-red")
    reply = agent.reply()

    written = reply.call("write_card", card_arguments())
    read = reply.call("read_card", {"id": None}).content

    assert written.refused and "integration branch" in str(written.content["message"])
    assert read == {"kind": "none", "integrates": {"sha": sha, "title": TITLE}}
    assert open_card(studio.http, "integrate-red") is None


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
