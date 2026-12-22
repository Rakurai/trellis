"""Branching from a record card, an exploration card included: the card's commit is checked with `clo show`, not read
from the commit's message."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from branch_support import create_branch
from clo_support import FakeClo
from conftest import git, make_project
from fake_agent import FakeAgent
from studio_server import Studio

StartServer = Callable[..., Studio]

FIXTURES = Path(__file__).parent / "fixtures/caller"
CHANGE_TITLE = "Match the second-stage latent size to the first stage and use the supplied reference image."


def started(start_server: StartServer, tmp_path: Path) -> tuple[Studio, Path, str]:
    """A project whose last commit says nothing Optimus-like in its message, and that commit's sha."""
    project = make_project(tmp_path / "project")
    (project / "notes.txt").write_text("by hand")
    git(project, "add", "notes.txt")
    git(project, "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-m", "Add notes")
    return start_server(project, FakeAgent()), project, git(project, "rev-parse", "HEAD")


def record(name: str, commit: str) -> dict[str, Any]:
    document: dict[str, Any] = json.loads((FIXTURES / name).read_text())
    return {**document, "commit": commit}


def test_a_branch_and_an_integration_start_from_a_change_card_with_no_trailer_in_its_commit(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    studio, project, sha = started(start_server, tmp_path)
    fake_clo.script(show={sha: {"record": record("record-change.json", sha)}})

    branch = create_branch(studio.http, "red", sha)
    integration = create_branch(studio.http, "integrate-red", sha, integrates=sha)

    assert branch.status_code == 201 and git(project, "rev-parse", "red") == sha
    assert integration.status_code == 201
    assert integration.json()["integrates"] == {"sha": sha, "title": CHANGE_TITLE}
    asked = [call["argv"] for call in fake_clo.calls(command="show")]
    assert asked and all(argv[:2] == ["show", sha] for argv in asked)  # type: ignore[index]


def test_a_branch_and_an_integration_start_from_an_exploration_cards_commit(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    studio, project, sha = started(start_server, tmp_path)
    fake_clo.script(show={sha: {"record": record("record-adoption.json", sha)}})

    explore = create_branch(studio.http, "explore-opt-4", sha)
    integration = create_branch(studio.http, "integrate-opt-4", sha, integrates=sha)

    assert explore.status_code == 201 and git(project, "rev-parse", "explore-opt-4") == sha
    assert integration.status_code == 201
    assert integration.json()["integrates"] == {"sha": sha, "title": "Exploration opt-4"}


@pytest.mark.parametrize("source", ["--output=/tmp/x", "main", "5c7e9a1"])
def test_a_source_that_is_not_a_full_commit_id_is_refused_before_clo_is_asked(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo, source: str
) -> None:
    studio, project, _ = started(start_server, tmp_path)

    refused = create_branch(studio.http, "red", source)

    assert (refused.status_code, refused.json()["error"]["kind"]) == (404, "card_not_found")
    assert fake_clo.calls(command="show") == []
    assert git(project, "branch", "--list", "red") == ""
