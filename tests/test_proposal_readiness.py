"""Whether each stored proposal version is shown as ready, incomplete or unreadable."""

from collections.abc import Callable
from pathlib import Path

import pytest

from conftest import make_project
from proposal_support import (
    VERSIONS,
    FakeNodeTypes,
    commit_unreadable_version,
    complete_body,
    saved,
)
from studio_server import Studio
from thread_support import attach
from trellis_studio.completeness import NodeTypeAvailability, NodeTypesInstalled

StartServer = Callable[..., Studio]


def problems(version: dict[str, object]) -> set[tuple[str, str]]:
    readiness = version["readiness"]
    assert isinstance(readiness, dict) and readiness["kind"] == "incomplete"
    assert all(problem["message"].strip() for problem in readiness["problems"])
    return {(problem["code"], problem["subject"]) for problem in readiness["problems"]}


@pytest.mark.parametrize(
    ("availability", "named"),
    [
        (None, {("node_types_unavailable", "node types")}),
        (NodeTypesInstalled(frozenset({"SaveImage"})), {("node_type_not_installed", "LoadImage")}),
    ],
    ids=["no source configured", "a node type is not installed"],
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

