"""Integrating a card into Main: the branch that starts at Main's tip, the source's workflow difference added at Submit,
Approve, and Optimus's refusals reaching the client."""

from collections.abc import Callable
from pathlib import Path

from branch_support import branch_named, card_with_workflow, create_branch, thread_directories
from card_support import GOAL, agent_writes, card_arguments, open_card, submit, wait_for_state
from clo_support import FakeClo, optimize
from conftest import git, make_project
from contract_documents import World, script
from fake_agent import FakeAgent
from studio_server import Studio

StartServer = Callable[..., Studio]
BRANCH = "integrate-red"


def started(start_server: StartServer, tmp_path: Path, instruction: str = "") -> tuple[Studio, FakeAgent, Path, str]:
    """Main with one card; `red` left Main with two cards, each adding a line to `workflow.json`, the last recorded
    with `instruction` when given. Returns the studio, its agent, the project and the sha of red's last card."""
    project = make_project(tmp_path / "project")
    card_with_workflow(project, "main", "base\n")
    git(project, "branch", "red", "main")
    card_with_workflow(project, "red", "base\nfirst\n")
    source = card_with_workflow(project, "red", "base\nfirst\nsecond\n", instruction)
    agent = FakeAgent()
    return start_server(project, agent), agent, project, source


def integrate(studio: Studio, agent: FakeAgent, source: str, **arguments: object) -> None:
    create_branch(studio.http, BRANCH, "0" * 40, integrates=source).raise_for_status()
    agent_writes(studio, agent, card_arguments(kind="experiment", change="Keep both", **arguments), BRANCH)


def test_an_integration_starts_at_mains_tip_and_submit_adds_the_whole_branchs_workflow_difference(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, project, source = started(start_server, tmp_path)

    made = create_branch(studio.http, BRANCH, source, integrates=source)
    agent_writes(studio, agent, card_arguments(kind="experiment", change="Keep both", goal=GOAL), BRANCH)
    refused = agent_writes(studio, agent, card_arguments(kind="change"), BRANCH)
    submit(studio.http, BRANCH).raise_for_status()
    wait_for_state(studio.http, None, BRANCH)

    assert made.status_code == 201 and git(project, "rev-parse", BRANCH) != source
    assert git(project, "merge-base", BRANCH, "main") == git(project, "rev-parse", "main")
    assert made.json()["integrates"]["sha"] == source and refused.refused
    call = fake_clo.calls("clo", "optimize")[-1]
    argv = call["argv"]
    assert isinstance(argv, list) and "--experiment" in argv and argv[argv.index("--branch") + 1] == BRANCH
    instruction = str(argv[argv.index("--instruction") + 1])
    assert instruction.startswith("Keep both") and "Render the workflow unchanged." in instruction
    assert "+first" in instruction and "+second" in instruction and "-" + "base" not in instruction


def test_approve_is_offered_only_with_a_card_with_images_and_no_run_and_it_squashes_into_main_and_removes_the_branch(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, project, source = started(start_server, tmp_path, "Render the workflow unchanged.")
    integrate(studio, agent, source)
    early = studio.http.post(f"/api/project/branches/{BRANCH}/approve")
    fake_clo.script(optimize=[{"do": "commit"}, {"do": "hold"}])
    submit(studio.http, BRANCH).raise_for_status()
    fake_clo.wait_until_holding()
    wait_for_state(studio.http, "running", BRANCH)
    running = branch_named(studio.http, BRANCH)["approvable"]
    fake_clo.release()
    wait_for_state(studio.http, None, BRANCH)
    offered = branch_named(studio.http, BRANCH)["approvable"]
    tree = git(project, "rev-parse", f"{BRANCH}^{{tree}}")

    approved = studio.http.post(f"/api/project/branches/{BRANCH}/approve")

    assert (early.status_code, early.json()["error"]["kind"]) == (409, "not_approvable")
    assert (running, offered) == (False, True)
    assert approved.status_code == 200 and approved.json()["commit"] == git(project, "rev-parse", "main")
    assert git(project, "rev-parse", "main^{tree}") == tree
    title = "Integrate: Render the workflow unchanged."
    assert git(project, "log", "-1", "--format=%s", "main") == f"clo-integrate: {title}"
    assert git(project, "branch", "--list", BRANCH) == "" and thread_directories(project) == []
    (call,) = fake_clo.calls("clo", "integrate")
    argv = call["argv"]
    assert isinstance(argv, list) and argv[argv.index("--into") + 1] == "main"
    assert argv[argv.index("--message") + 1] == title


def test_a_failed_history_read_names_its_cause_for_that_branch_and_for_approve_and_never_fails_the_branch_list(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, _, source = started(start_server, tmp_path)
    integrate(studio, agent, source)
    fake_clo.script(optimize=[{"do": "commit"}])
    submit(studio.http, BRANCH).raise_for_status()
    wait_for_state(studio.http, None, BRANCH)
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
    studio, agent, project, source = started(start_server, tmp_path)
    integrate(studio, agent, source)
    submit(studio.http, BRANCH).raise_for_status()
    wait_for_state(studio.http, None, BRANCH)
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
    studio, agent, _, source = started(start_server, tmp_path)
    integrate(studio, agent, source)
    inherited = World(tmp_path / "work").iteration("i1")
    assert inherited["branch"] == "main"
    fake_clo.script(documents=script({BRANCH: [inherited], "main": [inherited]}))

    assert branch_named(studio.http, BRANCH)["approvable"] is False
