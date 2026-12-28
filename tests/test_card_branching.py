"""Branching from a card's commit, and integrating it, reads the commit from Git alone: its time and its first line
without the `clo-<kind>: ` Optimus puts there. `clo` is not asked. Branch selection moves onto the new documents with
roadmap item `s-project`; until then a branch still starts at a commit."""

from collections.abc import Callable
from pathlib import Path

import pytest

from branch_support import create_branch
from clo_support import FakeClo
from conftest import git, make_project
from fake_agent import FakeAgent
from studio_server import Studio

StartServer = Callable[..., Studio]


def started(start_server: StartServer, tmp_path: Path, subject: str) -> tuple[Studio, Path, str]:
    project = make_project(tmp_path / "project")
    (project / "notes.txt").write_text("by hand")
    git(project, "add", "notes.txt")
    git(project, "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-m", subject)
    return start_server(project, FakeAgent()), project, git(project, "rev-parse", "HEAD")


@pytest.mark.parametrize(
    ("subject", "title"),
    [("clo-change: Match the latent size", "Match the latent size"), ("Add notes", "Add notes")],
)
def test_a_branch_and_an_integration_start_from_a_commit_and_take_its_title_from_git_without_asking_clo(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo, subject: str, title: str
) -> None:
    studio, project, sha = started(start_server, tmp_path, subject)

    branch = create_branch(studio.http, "red", sha)
    integration = create_branch(studio.http, "integrate-red", sha, integrates=sha)

    assert branch.status_code == 201 and git(project, "rev-parse", "red") == sha
    assert integration.status_code == 201
    assert integration.json()["integrates"] == {"sha": sha, "title": title}
    assert fake_clo.calls("clo", "show") == [] and fake_clo.calls("clo", "evidence") == []


@pytest.mark.parametrize("source", ["--output=/tmp/x", "main", "5c7e9a1"])
def test_a_source_that_is_not_a_full_commit_id_is_refused_before_anything_is_asked(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo, source: str
) -> None:
    studio, project, _ = started(start_server, tmp_path, "Add notes")

    refused = create_branch(studio.http, "red", source)

    assert (refused.status_code, refused.json()["error"]["kind"]) == (404, "card_not_found")
    assert [call for call in fake_clo.calls("clo") if call["argv"][0] != "start"] == []  # type: ignore[index]
    assert git(project, "branch", "--list", "red") == ""
