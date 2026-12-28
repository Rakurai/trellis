"""Operations are offered only where Optimus's `status` lists them (PRD B2). Approve & Go needs `change` on its branch
and Approve needs `integrate` on the default branch it integrates into; a branch without them can still be selected,
inspected, talked to and have its draft edited, and a refusal says which operation was not listed and where."""

from collections.abc import Callable
from pathlib import Path

import pytest

from branch_support import branch_named, card_with_workflow, integration_branch
from card_support import agent_writes, draft_arguments, edit_draft, form_of, open_card, submit, wait_for_state
from clo_support import FakeClo, optimize
from conftest import git, make_project
from contract_documents import branch_document, project_document
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import entries

StartServer = Callable[..., Studio]
BRANCH = "integrate-red"


def test_approve_and_go_is_offered_only_on_a_branch_that_lists_change_and_the_rest_of_the_branch_stays_open(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    git(project, "branch", "locked", "main")
    fake_clo.script(
        status=project_document(
            project,
            [
                branch_document("main", actions=("change", "integrate")),
                branch_document("locked", actions=("explore", "discard")),
            ],
        )
    )
    agent = FakeAgent()
    studio = start_server(project, agent)
    listed = {branch["name"]: branch for branch in studio.http.get("/api/project/branches").json()["branches"]}
    agent_writes(studio, agent, draft_arguments(change="Make it red"), "locked")
    card = open_card(studio.http, "locked")
    assert card is not None

    edited = edit_draft(studio.http, form_of(card, change="Make it blue"), "locked")
    refused = submit(studio.http, "locked")

    assert listed["main"]["actions"] == ["change", "integrate"]
    assert listed["locked"]["actions"] == ["explore", "discard"]
    assert edited.status_code == 200
    assert studio.http.get("/api/project/branches/locked/history").status_code == 200
    assert entries(studio.http, "locked")
    error = refused.json()["error"]
    assert (refused.status_code, error["kind"]) == (409, "operation_not_offered")
    assert "locked" in error["message"] and "change" in error["message"]
    assert fake_clo.calls("clo", "validate") == [] and fake_clo.calls("clo", "change") == []
    kept = open_card(studio.http, "locked")
    assert kept is not None and (kept["state"], kept["change"]) == ("draft", "Make it blue")

    agent_writes(studio, agent, draft_arguments(change="Make it green"))
    assert submit(studio.http).status_code == 202
    wait_for_state(studio.http, None)
    assert len(fake_clo.calls("clo", "change")) == 1


@pytest.mark.parametrize("listed", [True, False])
def test_approve_is_offered_only_when_the_default_branch_lists_integrate(
    listed: bool, start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    card_with_workflow(project, "main", "base\n")
    source = card_with_workflow(project, "main", "base\nfirst\n")
    integration_branch(project, BRANCH, source)
    optimize(project, BRANCH)
    on_main = ("change", "integrate") if listed else ("change", "explore")
    fake_clo.script(
        status=project_document(
            project,
            [branch_document("main", actions=on_main), branch_document(BRANCH)],
        )
    )
    studio = start_server(project, FakeAgent())

    offered = branch_named(studio.http, BRANCH)["approvable"]
    approved = studio.http.post(f"/api/project/branches/{BRANCH}/approve")

    assert offered is listed
    if listed:
        assert approved.status_code == 200
    else:
        error = approved.json()["error"]
        assert (approved.status_code, error["kind"]) == (409, "operation_not_offered")
        assert "main" in error["message"] and "integrate" in error["message"]
        assert fake_clo.calls("clo", "integrate") == []
        assert git(project, "branch", "--list", BRANCH) != ""
