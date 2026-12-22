"""The Studio Agent's operations over a real project: what it can read, and the one write, `write_card`, with the
refusals that tell it what to change. Calls arrive through the agent boundary's fake, as a tool call does."""

from collections.abc import Callable
from pathlib import Path

from branch_support import card_with_workflow, create_branch
from card_support import GOAL, card_arguments, open_card, submit, wait_for_state
from clo_support import FakeClo, optimize, wait_until
from conftest import git, make_project
from fake_agent import FakeAgent, FakeReply
from fake_clo import PNG
from studio_server import Studio
from thread_support import PNG as UPLOADED
from thread_support import attach, send

StartServer = Callable[..., Studio]

SETUP = "0a1b2c3d4e5f60718293a4b5c6d7e8f901234567"
CHANGE = "5c7e9a1b3d5f70829a4c6e8f0b2d4f6a8c0e1b3d"
ADOPTION = "2b4d6f8a0c2e4a6c8e0b1d3f5a7c9e1b3d5f7a9c"
TITLE = "Render the workflow unchanged."  # the instruction the card is recorded with; its title is the first line


def replying(start_server: StartServer, project: Path, branch: str = "main") -> tuple[Studio, FakeReply]:
    agent = FakeAgent()
    studio = start_server(project, agent)
    send(studio.http, "Hello", branch)
    return studio, agent.reply()


def replying_on_red(start_server: StartServer, tmp_path: Path) -> tuple[Studio, FakeReply]:
    """An experiment card, which carries a goal and runs on a branch other than Main."""
    project = make_project(tmp_path / "project")
    git(project, "branch", "red", "main")
    return replying(start_server, project, "red")


def experiment(**fields: object) -> dict[str, object]:
    return card_arguments(kind="experiment", **fields)


def test_the_agent_lists_and_reads_cards_files_and_images_as_optimus_recorded_them(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    goal = tmp_path / "goal.yaml"
    goal.write_text("axes: []\n")
    optimize(project, "main", "--instruction", "Make it red", "--file", f"goal.yaml={goal}")
    _, reply = replying(start_server, project)
    sha = git(project, "rev-parse", "HEAD")

    listed = reply.call("list_cards", {"branch": None}).content
    card = reply.call("read_card", {"sha": sha}).content
    file = reply.call("read_file", {"rev": "main", "path": "goal.yaml", "offset": None}).content
    image = reply.call("read_image", {"sha": sha, "n": 0})
    none = reply.call("read_card", {"sha": None}).content

    # `clo history` is the fake's fixture list, newest first; the commit `optimize` made is not in it.
    assert [(c["sha"], c["kind"]) for c in listed["cards"]] == [  # type: ignore[attr-defined]
        (ADOPTION, "adoption"),
        (CHANGE, "change"),
        (SETUP, "project_setup"),
    ]
    assert listed["has_older"] is False
    assert card["card"]["request"]["instruction"] == "Make it red"  # type: ignore[index]
    assert card["goal_yaml"] == "axes: []\n"
    assert (file["text"], file["next_offset"]) == ("axes: []\n", None)
    assert image.image is not None and image.image.data == PNG and image.content["media_type"] == "image/png"
    assert none == {"kind": "none"}


def test_the_agent_is_told_in_optimuss_words_when_clo_refuses_a_card(start_server: StartServer, tmp_path: Path) -> None:
    _, reply = replying(start_server, make_project(tmp_path / "project"))

    refused = reply.call("read_card", {"sha": "a" * 40})

    assert refused.refused and refused.content["message"] == f"{'a' * 40} is not a commit Optimus wrote."


def test_a_long_file_is_read_in_pages_the_agent_can_continue(start_server: StartServer, tmp_path: Path) -> None:
    project = make_project(tmp_path / "project")
    long = tmp_path / "workflow.json"
    long.write_text("x" * 120_000)
    optimize(project, "main", "--file", f"workflow.json={long}")
    _, reply = replying(start_server, project)

    first = reply.call("read_file", {"rev": "main", "path": "workflow.json", "offset": None}).content
    last = reply.call("read_file", {"rev": "main", "path": "workflow.json", "offset": 100_000}).content

    assert (len(str(first["text"])), first["next_offset"], first["total_characters"]) == (50_000, 50_000, 120_000)
    assert (len(str(last["text"])), last["next_offset"]) == (20_000, None)


def test_a_read_of_something_that_is_not_there_is_refused_in_words(start_server: StartServer, tmp_path: Path) -> None:
    _, reply = replying(start_server, make_project(tmp_path / "project"))

    refusals = [
        reply.call("read_card", {"sha": "a" * 40}),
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


def test_write_card_stores_a_draft_and_a_later_write_replaces_it_but_null_keeps_its_goal(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio, reply = replying_on_red(start_server, tmp_path)

    written = reply.call("write_card", experiment())
    replaced = reply.call("write_card", experiment(change="Make it blue", goal=None))

    assert not written.refused and written.content["kind"] == "written"
    card = open_card(studio.http, "red")
    assert card is not None
    assert (card["state"], card["kind"], card["change"]) == ("draft", "experiment", "Make it blue")
    assert not replaced.refused and card["goal"]["axes"] == GOAL["axes"]


def test_write_card_refuses_to_keep_a_goal_that_does_not_exist(start_server: StartServer, tmp_path: Path) -> None:
    studio, reply = replying_on_red(start_server, tmp_path)

    written = reply.call("write_card", experiment(goal=None))

    assert written.refused and "goal" in str(written.content["message"])
    assert open_card(studio.http, "red") is None


def test_write_card_stores_the_goal_in_words_for_the_operator(start_server: StartServer, tmp_path: Path) -> None:
    studio, reply = replying_on_red(start_server, tmp_path)

    reply.call("write_card", experiment())

    card = open_card(studio.http, "red")
    assert card is not None and card["goal_words"] == [
        "Score red: The image looks red (weight 1).",
        "Must show a lighthouse.",
    ]


def test_write_card_refuses_what_could_not_be_submitted_and_says_which_field_to_change(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio, reply = replying(start_server, make_project(tmp_path / "project"))
    attached = attach(studio.http).json()
    bad_weight = {"axes": [{"name": "red", "description": "Red", "weight": 0}]}
    twice = {"axes": [{"name": "a", "description": "A", "weight": 1}, {"name": "a", "description": "B", "weight": 1}]}
    unknown = [{"attachment_id": "f" * 32, "dest": "workflow.json"}]
    outside = [{"attachment_id": attached["id"], "dest": "../escape.png"}]

    refusals = {
        "goal.axes.0.weight": reply.call("write_card", card_arguments(goal=bad_weight)),
        "listed twice": reply.call("write_card", card_arguments(goal=twice)),
        "no attachment": reply.call("write_card", card_arguments(goal=None, files=unknown)),
        "not a place": reply.call("write_card", card_arguments(goal=None, files=outside)),
        "needs an instruction": reply.call("write_card", card_arguments(goal=None, change="  ")),
        "cannot run on Main": reply.call("write_card", experiment()),
        "not valid": reply.call("write_card", {"kind": "change"}),
    }

    for expected, result in refusals.items():
        assert result.refused and expected in str(result.content["message"]), expected
    assert open_card(studio.http) is None


def test_write_card_is_refused_on_a_running_card_and_re_drafts_a_failed_one(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, reply = replying_on_red(start_server, tmp_path)
    fake_clo.script(optimize=[{"do": "hold"}])
    reply.call("write_card", experiment())
    submit(studio.http, "red").raise_for_status()
    fake_clo.wait_until_holding()

    while_running = reply.call("write_card", experiment(change="Other"))
    fake_clo.release()
    wait_for_state(studio.http, "failed", "red")
    redrafted = reply.call("write_card", experiment(change="Other"))

    assert while_running.refused and "running" in str(while_running.content["message"])
    assert not redrafted.refused
    card = open_card(studio.http, "red")
    assert card is not None and (card["state"], card["change"], card["error"]) == ("draft", "Other", None)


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


def test_the_open_card_and_an_empty_branch_both_tell_the_agent_which_card_is_being_integrated(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    sha = card_with_workflow(project, "main", "line\n", TITLE)
    agent = FakeAgent()
    studio = start_server(project, agent)
    create_branch(studio.http, "integrate-red", sha, integrates=sha).raise_for_status()
    send(studio.http, "Integrate it", "integrate-red")
    reply = agent.reply()

    drafted = reply.call("read_card", {"sha": None}).content
    studio.http.delete("/api/project/branches/integrate-red/card").raise_for_status()
    emptied = reply.call("read_card", {"sha": None}).content

    source = {"sha": sha, "title": TITLE}
    assert drafted["card"]["integrates"] == source and drafted["card"]["kind"] == "experiment"  # type: ignore[index]
    assert emptied == {"kind": "none", "integrates": source}
