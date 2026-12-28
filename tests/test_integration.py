"""Approve on an integration branch: offered only with a card that has images and no run active, it squashes into Main
through `clo integrate` and removes the branch, and Optimus's refusals reach the client in its words. The branch and its
thread record are made by hand: only the earlier studio made them, and no route does now."""

from collections.abc import Callable
from pathlib import Path

from branch_support import branch_named, card_with_workflow, integration_branch, thread_directories
from card_support import agent_writes, draft_arguments, open_card, submit, wait_for_state
from clo_support import FakeClo, optimize
from conftest import git, make_project
from contract_documents import World, script
from fake_agent import FakeAgent
from studio_server import Studio

StartServer = Callable[..., Studio]
BRANCH = "integrate-red"


def started(start_server: StartServer, tmp_path: Path) -> tuple[Studio, FakeAgent, Path, str]:
    """Main with one card; `red` left Main with a card. The integration branch brings red's card into Main. Returns the
    studio, its agent, the project and the sha of red's card."""
    project = make_project(tmp_path / "project")
    card_with_workflow(project, "main", "base\n")
    git(project, "branch", "red", "main")
    source = card_with_workflow(project, "red", "base\nfirst\n")
    integration_branch(project, BRANCH, source)
    return start_server(project, FakeAgent()), FakeAgent(), project, source


def test_approve_is_offered_only_with_a_card_with_images_and_no_run_and_it_squashes_into_main_and_removes_the_branch(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    card_with_workflow(project, "main", "base\n")
    source = card_with_workflow(project, "main", "base\nfirst\n")
    integration_branch(project, BRANCH, source)
    agent = FakeAgent()
    studio = start_server(project, agent)
    early = studio.http.post(f"/api/project/branches/{BRANCH}/approve")
    optimize(project, BRANCH)
    fake_clo.script(change=[{"do": "hold"}])
    agent_writes(studio, agent, draft_arguments())
    submit(studio.http).raise_for_status()
    fake_clo.wait_until_holding()
    wait_for_state(studio.http, "running")
    running = branch_named(studio.http, BRANCH)["approvable"]
    fake_clo.release()
    wait_for_state(studio.http, None)
    offered = branch_named(studio.http, BRANCH)["approvable"]
    tree = git(project, "rev-parse", f"{BRANCH}^{{tree}}")

    approved = studio.http.post(f"/api/project/branches/{BRANCH}/approve")

    assert (early.status_code, early.json()["error"]["kind"]) == (409, "not_approvable")
    assert (running, offered) == (False, True)
    assert approved.status_code == 200 and approved.json()["commit"] == git(project, "rev-parse", "main")
    assert git(project, "rev-parse", "main^{tree}") == tree
    title = "Integrate: Render the workflow unchanged."
    assert git(project, "log", "-1", "--format=%s", "main") == f"clo-integrate: {title}"
    assert git(project, "branch", "--list", BRANCH) == ""
    assert f"thread-{BRANCH}" not in thread_directories(project)
    (call,) = fake_clo.calls("clo", "integrate")
    argv = call["argv"]
    assert isinstance(argv, list) and argv[argv.index("--into") + 1] == "main"
    assert argv[argv.index("--message") + 1] == title


def test_a_failed_history_read_names_its_cause_for_that_branch_and_for_approve_and_never_fails_the_branch_list(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, _, project, _ = started(start_server, tmp_path)
    optimize(project, BRANCH)
    offered = branch_named(studio.http, BRANCH)

    fake_clo.script(documents={"errors": {BRANCH: {"code": "NOT_FOUND", "message": "No such branch."}}})
    listed = studio.http.get("/api/project/branches")
    approved = studio.http.post(f"/api/project/branches/{BRANCH}/approve")

    assert offered["approvable"] is True and offered["approve_failure"] is None
    assert listed.status_code == 200
    names = {branch["name"]: branch for branch in listed.json()["branches"]}
    failure = names[BRANCH]["approve_failure"]
    assert (failure["kind"], failure["message"], failure["optimus"]["code"]) == (
        "record_refused",
        "No such branch.",
        "NOT_FOUND",
    )
    assert names[BRANCH]["approvable"] is False
    assert names["main"]["approve_failure"] is None and names["red"]["approve_failure"] is None
    error = approved.json()["error"]
    assert (approved.status_code, error["kind"], error["message"]) == (422, "record_refused", "No such branch.")


def test_a_main_that_moved_and_optimuss_other_refusals_reach_the_client_in_its_words(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, _, project, _ = started(start_server, tmp_path)
    optimize(project, BRANCH)
    optimize(project, "main")
    moved = studio.http.post(f"/api/project/branches/{BRANCH}/approve")
    fake_clo.script(integrate={"fail": {"code": "NOTHING_TO_INTEGRATE", "message": "Nothing differs from main."}})
    nothing = studio.http.post(f"/api/project/branches/{BRANCH}/approve")

    assert (moved.status_code, moved.json()["error"]["kind"]) == (409, "target_moved")
    assert "moved" in moved.json()["error"]["message"]
    assert (nothing.status_code, nothing.json()["error"]["kind"]) == (422, "integrate_refused")
    assert nothing.json()["error"]["message"] == "Nothing differs from main."
    assert git(project, "branch", "--list", BRANCH) != "" and open_card(studio.http, BRANCH) is None


def test_cards_a_branch_inherits_from_main_do_not_make_an_integration_branch_approvable(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, _, _, _ = started(start_server, tmp_path)
    inherited = World(tmp_path / "work").iteration("i1")
    assert inherited["branch"] == "main"
    fake_clo.script(documents=script({BRANCH: [inherited], "main": [inherited]}))

    assert branch_named(studio.http, BRANCH)["approvable"] is False
