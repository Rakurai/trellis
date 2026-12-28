"""When the studio asks Optimus's `status` again: once for a branch the last answer lacks, keeping the last answer when
that read fails, and after Approve and after Approve & Go starts."""

from collections.abc import Callable
from pathlib import Path

from branch_support import card_with_workflow, integration_branch
from card_support import agent_writes, draft_arguments, open_card, submit, wait_for_state
from clo_support import FakeClo, optimize
from conftest import git, make_project
from fake_agent import FakeAgent
from studio_server import Studio

StartServer = Callable[..., Studio]
BRANCH = "integrate-red"


def names(studio: Studio) -> list[str]:
    return [branch["name"] for branch in studio.http.get("/api/project/branches").json()["branches"]]


def test_a_branch_optimus_gained_since_the_project_opened_is_found_after_one_read_of_status(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project)
    assert names(studio) == ["main"] and len(fake_clo.calls("clo", "status")) == 1
    git(project, "branch", "newer", "main")

    first = studio.http.get("/api/project/branches/newer/card")
    second = studio.http.get("/api/project/branches/newer/thread")

    assert (first.status_code, second.status_code) == (200, 200)
    assert names(studio) == ["main", "newer"]
    assert len(fake_clo.calls("clo", "status")) == 2


def test_a_failed_read_of_status_reports_the_cause_until_the_list_recovers(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    agent_writes(studio, agent, draft_arguments())
    fake_clo.script(status={"fail": {"code": "BUSY", "message": "Another run holds the project."}})

    missing = studio.http.get("/api/project/branches/newer/card")

    assert missing.status_code == 422
    assert missing.json()["error"]["optimus"]["code"] == "BUSY"
    assert studio.http.get("/api/project/branches").json()["error"]["optimus"]["code"] == "BUSY"
    assert submit(studio.http).json()["error"]["optimus"]["code"] == "BUSY"
    assert not fake_clo.calls("clo", "change")
    fake_clo.script()
    assert names(studio) == ["main"]
    assert studio.http.get("/api/project/branches/main/card").status_code == 200


def test_status_is_read_again_after_approve(start_server: StartServer, fake_clo: FakeClo, tmp_path: Path) -> None:
    project = make_project(tmp_path / "project")
    card_with_workflow(project, "main", "base\n")
    source = card_with_workflow(project, "main", "base\nfirst\n")
    integration_branch(project, BRANCH, source)
    optimize(project, BRANCH)
    studio = start_server(project)
    assert names(studio) == ["main", BRANCH]
    before = len(fake_clo.calls("clo", "status"))

    approved = studio.http.post(f"/api/project/branches/{BRANCH}/approve")

    assert approved.status_code == 200
    assert len(fake_clo.calls("clo", "status")) == before + 1
    assert names(studio) == ["main"]


def test_status_is_read_again_once_approve_and_go_has_started_the_change(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    fake_clo.script(change=[{"do": "hold"}, {"do": "commit"}])
    agent_writes(studio, agent, draft_arguments())
    before = len(fake_clo.calls("clo", "status"))

    started = submit(studio.http)
    fake_clo.wait_until_holding()

    assert started.status_code == 202
    assert len(fake_clo.calls("clo", "status")) == before + 1
    assert open_card(studio.http) is not None
    fake_clo.release()
    wait_for_state(studio.http, None)
