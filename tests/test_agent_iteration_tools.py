"""The Studio Agent reads iterations and explorations through the same reader as the cards (AC9): `list_cards` and
`read_card` take an item `id`, `read_image` takes an `id` and the number of a file counting across the runs' samples in
the order the document lists them. No tool reads the earlier shapes or calls `clo evidence`."""

import os
from collections.abc import Callable
from pathlib import Path

from clo_support import FakeClo
from conftest import make_project
from contract_documents import World, script
from fake_agent import FakeAgent, FakeReply
from fake_clo import PNG
from studio_server import Studio
from thread_support import send

StartServer = Callable[..., Studio]


def replying(start_server: StartServer, tmp_path: Path, fake_clo: FakeClo, **more: object) -> tuple[FakeReply, World]:
    world = World(tmp_path / "work")
    tries = [world.iteration("t1"), world.failed("t2", "executing", "No candidate ran")]
    items = [world.exploration("x1", tries), world.partial("i2"), world.running("i1")]
    fake_clo.script(documents=script({"main": items}, **more))
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    send(studio.http, "Hello", "main")
    return agent.reply(), world


def test_the_agent_lists_the_branchs_items_as_optimus_supplied_them_and_says_when_older_ones_remain(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    reply, _ = replying(start_server, tmp_path, fake_clo, page_size=2)

    listed = reply.call("list_cards", {"branch": None}).content

    assert listed["kind"] == "cards" and listed["branch"] == "main" and listed["has_older"] is True
    assert [(c["id"], c["kind"], c["state"], c["title"]) for c in listed["cards"]] == [  # type: ignore[attr-defined]
        ("x1", "exploration", "finished", "Exploration x1"),
        ("i2", "iteration", "finished", "Change i2"),
    ]


def test_the_agent_reads_an_iteration_and_an_exploration_as_the_documents_stand(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    reply, _ = replying(start_server, tmp_path, fake_clo)

    iteration = reply.call("read_card", {"id": "i2"}).content
    exploration = reply.call("read_card", {"id": "x1"}).content
    running = reply.call("read_card", {"id": "i1"}).content
    none = reply.call("read_card", {"id": None}).content

    assert iteration["kind"] == "card" and iteration["card"]["id"] == "i2"  # type: ignore[index]
    assert iteration["card"]["runs"][0]["answers"][3]["unavailable"] == "Mask"  # type: ignore[index]
    assert [t["id"] for t in exploration["card"]["tries"]] == ["t1", "t2"]  # type: ignore[index]
    assert (running["card"]["state"], running["card"]["phase"]) == ("running", "executing")  # type: ignore[index]
    assert none == {"kind": "none"}
    assert "goal_yaml" not in iteration


def test_the_agent_is_told_in_optimuss_words_when_an_item_is_not_there_or_the_branch_is_not(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    reply, _ = replying(start_server, tmp_path, fake_clo)

    unknown = reply.call("read_card", {"id": "i9"})
    nowhere = reply.call("list_cards", {"branch": "nowhere"})
    image = reply.call("read_image", {"id": "i9", "n": 0})

    assert unknown.refused and unknown.content["message"] == "No item i9."
    assert nowhere.refused and image.refused


def test_the_agent_sees_a_file_by_its_number_across_the_runs_and_only_through_the_guarded_reader(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    reply, world = replying(start_server, tmp_path, fake_clo)

    first = reply.call("read_image", {"id": "i2", "n": 0})
    second = reply.call("read_image", {"id": "i2", "n": 1})
    past = reply.call("read_image", {"id": "i2", "n": 2})

    assert first.image is not None and first.image.data == PNG and first.content["media_type"] == "image/png"
    assert first.content["path"] == str(world.root / "outputs" / "i2" / "r1" / "image.png")
    assert second.image is not None and second.content["path"].endswith("mask.png")  # type: ignore[attr-defined]
    assert past.refused


def test_a_file_that_leads_out_of_the_output_dir_is_refused_to_the_agent_as_to_the_route(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    reply, world = replying(start_server, tmp_path, fake_clo)
    secret = tmp_path / "secret.png"
    secret.write_bytes(b"secret")
    image = world.root / "outputs" / "i2" / "r1" / "image.png"
    image.unlink()
    os.symlink(secret, image)

    refused = reply.call("read_image", {"id": "i2", "n": 0})
    mask = reply.call("read_image", {"id": "i2", "n": 1})

    assert refused.refused and refused.image is None
    assert mask.image is not None and mask.image.data == PNG


def test_reading_items_asks_clo_only_for_history_and_show_by_request(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    reply, _ = replying(start_server, tmp_path, fake_clo)

    reply.call("list_cards", {"branch": None})
    reply.call("read_card", {"id": "i2"})
    reply.call("read_image", {"id": "i2", "n": 0})

    reads = [call for call in fake_clo.calls("clo") if call["argv"][0] not in {"start", "status"}]  # type: ignore[index]
    assert {str(call["argv"][0]) for call in reads} == {"history", "show"}  # type: ignore[index]
    assert all("--request" in call["argv"] for call in reads)  # type: ignore[operator]


def test_a_document_that_breaks_the_contract_is_refused_to_the_agent_with_its_cause(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    world = World(tmp_path / "work")
    broken = world.iteration("i2")
    del broken["started_at"]
    fake_clo.script(documents=script({"main": [world.iteration("i3"), broken]}))
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    send(studio.http, "Hello", "main")
    reply = agent.reply()

    read = reply.call("read_card", {"id": "i2"})
    listed = reply.call("list_cards", {"branch": None})

    assert read.refused and "started_at" in read.content["message"]  # type: ignore[operator]
    assert listed.refused and "started_at" in listed.content["message"]  # type: ignore[operator]
