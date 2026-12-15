"""What each stored proposal version shows: its content, its workflow graph and whether it is ready."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from conftest import git, make_project
from fake_agent import FakeAgent
from proposal_support import (
    PROPOSAL_REF,
    VERSIONS,
    FakeNodeTypes,
    commit_unreadable_version,
    complete_body,
    save_body,
    saved,
    stored_run_config,
    workflow_text,
)
from studio_server import Studio
from thread_support import attach, repository_state
from trellis_studio.completeness import NodeTypeAvailability, NodeTypesInstalled, NodeTypesUnavailable

StartServer = Callable[..., Studio]


def problems(version: dict[str, object]) -> set[tuple[str, str]]:
    readiness = version["readiness"]
    assert isinstance(readiness, dict) and readiness["kind"] == "incomplete"
    assert all(problem["message"].strip() for problem in readiness["problems"])
    return {(problem["code"], problem["subject"]) for problem in readiness["problems"]}


def test_only_a_complete_version_is_ready_and_an_incomplete_one_names_each_missing_piece(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    before = repository_state(project)
    agent = FakeAgent()
    studio = start_server(project, agent, FakeNodeTypes())
    reference = attach(studio.http, "structure").json()["id"]

    draft = saved(studio.http, save_body(workflow_text()))
    complete = saved(studio.http, complete_body(reference))

    assert problems(draft) == {
        ("slot_unbound", "Structure"),
        ("seeds_missing", "seeds"),
        ("output_count_invalid", "output count"),
        ("no_required_check", "evaluation"),
    }
    assert complete["readiness"] == {"kind": "ready"}
    listed = studio.http.get(VERSIONS).json()["versions"]
    assert [(entry["id"], entry["readiness"]["kind"]) for entry in listed] == [
        (complete["id"], "ready"),
        (draft["id"], "incomplete"),
    ]
    assert problems(studio.http.get(f"{VERSIONS}/{draft['id']}").json()) == problems(draft)
    assert repository_state(project) == before
    assert agent.requests == []


@pytest.mark.parametrize(
    ("availability", "named"),
    [
        (None, {("node_types_unavailable", "node types")}),
        (NodeTypesUnavailable(), {("node_types_unavailable", "node types")}),
        (NodeTypesInstalled(frozenset({"SaveImage"})), {("node_type_not_installed", "LoadImage")}),
    ],
    ids=["no source configured", "source cannot say", "a node type is not installed"],
)
def test_a_complete_version_is_not_ready_when_its_node_types_are_unavailable_or_not_installed(
    start_server: StartServer, tmp_path: Path, availability: NodeTypeAvailability | None, named: set[tuple[str, str]]
) -> None:
    studio = start_server(
        make_project(tmp_path / "project"), node_types=None if availability is None else FakeNodeTypes(availability)
    )
    reference = attach(studio.http, "structure").json()["id"]

    version = saved(studio.http, complete_body(reference))

    assert problems(version) == named


def test_a_stored_version_that_cannot_be_read_is_shown_as_unreadable_and_never_as_ready(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project, node_types=FakeNodeTypes())
    reference = attach(studio.http, "structure").json()["id"]
    good = saved(studio.http, complete_body(reference))
    broken = commit_unreadable_version(project, "this is not a run config")

    listed = studio.http.get(VERSIONS).json()["versions"]
    shown = studio.http.get(f"{VERSIONS}/{broken}").json()

    assert [(entry["id"], entry["readiness"]["kind"]) for entry in listed] == [
        (broken, "unreadable"),
        (good["id"], "ready"),
    ]
    assert shown["id"] == broken
    assert shown["readiness"]["kind"] == "unreadable" and shown["readiness"]["message"].strip()
    assert shown["run_config"] is None and shown["graph"] is None


def test_each_version_shows_its_own_stored_run_config_and_workflow_graph(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project, node_types=FakeNodeTypes())
    reference = attach(studio.http, "structure").json()["id"]
    first = saved(studio.http, complete_body(reference))
    second = saved(studio.http, save_body(workflow_text("Palette")))

    shown = [studio.http.get(f"{VERSIONS}/{version['id']}").json() for version in (first, second)]

    assert [view["run_config"] for view in shown] == [stored_run_config(project, str(v["id"])) for v in (first, second)]
    assert shown[0]["graph"] == {
        "nodes": [
            {"id": "4", "type": "LoadImage", "title": "Structure"},
            {"id": "8", "type": "SaveImage", "title": None},
        ],
        "links": [{"from_node": "4", "to_node": "8", "type": "IMAGE"}],
        "image_slots": ["Structure"],
    }
    assert shown[1]["graph"]["image_slots"] == ["Palette"]
    assert json.loads(git(project, "show", f"{second['id']}:run-config.json"))["bindings"] == []
    assert git(project, "rev-parse", PROPOSAL_REF) == second["id"]
