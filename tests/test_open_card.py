"""The open card and its run, through the real routes with real Git and the fake `clo`: write, Submit, running,
done, failed, Stop, Cancel, and what a reopened studio finds."""

import json
import os
import signal
from collections.abc import Callable
from pathlib import Path

import yaml

from card_support import GOAL, agent_writes, card_arguments, cards, open_card, submit, wait_for_state
from clo_support import FakeClo, wait_until
from conftest import git, make_project
from fake_agent import FakeAgent
from fake_clo import PNG
from studio_server import Studio
from thread_support import attach, repository_state
from trellis_studio.optimus import Optimus
from trellis_studio.settings import Settings

StartServer = Callable[..., Studio]


def started(start_server: StartServer, tmp_path: Path) -> tuple[Studio, FakeAgent, Path]:
    agent = FakeAgent()
    project = make_project(tmp_path / "project")
    return start_server(project, agent), agent, project


def test_submit_runs_one_command_with_the_branch_instruction_goal_and_first_policy_and_the_commit_clears_the_card(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, project = started(start_server, tmp_path)
    agent_writes(studio, agent, card_arguments(change="Make it red"))
    assert fake_clo.calls("clo", "optimize") == []
    draft = open_card(studio.http)
    assert draft is not None and draft["state"] == "draft"

    assert submit(studio.http).status_code == 202
    wait_for_state(studio.http, None)

    (call,) = fake_clo.calls("clo", "optimize")
    argv = call["argv"]
    assert isinstance(argv, list) and argv[argv.index("--branch") + 1] == "main"
    assert argv[argv.index("--instruction") + 1] == "Make it red" and "--experiment" not in argv
    files = call["files"]
    assert isinstance(files, dict) and set(files) == {"goal.yaml", "clo/policy.yaml"}
    assert "name: red" in files["goal.yaml"] and "a lighthouse" in files["goal.yaml"]
    assert "max_iterations: 8" in files["clo/policy.yaml"]
    page = cards(studio.http)
    (card,) = page["cards"]
    assert card["title"] == "Make it red" and page["open"] is None
    assert page["last_run"]["stop_reason"] == "Reached the goal"
    image = studio.http.get(card["outputs"][0]["image"]["url"])
    assert (image.status_code, image.content) == (200, PNG)
    assert git(project, "status", "--porcelain") == ""


def test_the_first_policy_names_the_analyst_only_when_both_its_settings_are_set() -> None:
    complete = Settings(analyst_model="judge", analyst_base_url="http://localhost:1/v1")

    platform = yaml.safe_load(Optimus(complete).policy())["platform_policy"]

    assert platform["analyst"] == {"base_url": "http://localhost:1/v1", "model": "judge"}
    assert "analyst" not in yaml.safe_load(Optimus(Settings(analyst_model="judge")).policy())["platform_policy"]


def test_an_experiment_that_stops_without_a_card_says_why_in_the_words_of_optimus(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, project = started(start_server, tmp_path)
    git(project, "branch", "red", "main")
    fake_clo.script(optimize=[], stdout={"stop_reason": "max_iterations (8) reached"})
    agent_writes(studio, agent, card_arguments(kind="experiment", change=""), branch="red")

    submit(studio.http, "red").raise_for_status()

    card = wait_for_state(studio.http, "failed", "red")
    assert card is not None and card["error"] == {"code": "no_commit", "message": "max_iterations (8) reached"}


def test_the_policy_is_supplied_only_while_the_branch_has_none(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    for change, goal in (("First change", GOAL), ("Second change", None)):
        agent_writes(studio, agent, card_arguments(change=change, goal=goal))
        submit(studio.http).raise_for_status()
        wait_for_state(studio.http, None)

    first, second = fake_clo.calls("clo", "optimize")
    assert isinstance(first["files"], dict) and set(first["files"]) == {"goal.yaml", "clo/policy.yaml"}
    assert second["files"] == {}


def test_a_draft_card_changes_nothing_in_the_project_and_starts_no_run(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, project = started(start_server, tmp_path)
    before = repository_state(project)

    agent_writes(studio, agent, card_arguments())

    assert repository_state(project) == before and fake_clo.calls("clo", "optimize") == []


def test_submit_is_refused_while_a_run_holds_the_project_and_the_running_card_shows_its_progress(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    fake_clo.script(optimize=[{"do": "commit"}, {"do": "hold"}])
    agent_writes(studio, agent, card_arguments())
    submit(studio.http).raise_for_status()
    fake_clo.wait_until_holding()

    running = wait_for_state(studio.http, "running")
    again = submit(studio.http)

    assert running is not None and running["started_at"] is not None
    wait_until(lambda: (open_card(studio.http) or {}).get("new_cards") == 1, "the first card to land")
    assert (again.status_code, again.json()["error"]["kind"]) == (409, "run_active")
    assert "main" in again.json()["error"]["message"]
    assert len(fake_clo.calls("clo", "optimize")) == 1
    branches = studio.http.get("/api/project/branches").json()
    assert branches["run"]["branch"] == "main" and branches["branches"][0]["running"] is True
    fake_clo.release()
    wait_for_state(studio.http, None)


def test_a_run_that_ends_with_clos_error_leaves_a_failed_card_with_that_error_and_submit_again_runs_it_again(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    fake_clo.script(optimize=[{"do": "fail", "code": "ENDPOINT_UNCONFIGURED", "message": "No endpoint."}])
    agent_writes(studio, agent, card_arguments())
    submit(studio.http).raise_for_status()

    failed = wait_for_state(studio.http, "failed")

    assert failed is not None and failed["error"] == {"code": "ENDPOINT_UNCONFIGURED", "message": "No endpoint."}
    assert failed["change"] == "Make it red"
    fake_clo.script()
    submit(studio.http).raise_for_status()
    wait_for_state(studio.http, None)
    assert len(cards(studio.http)["cards"]) == 1 and len(fake_clo.calls("clo", "optimize")) == 2


def test_a_run_that_ends_without_a_commit_or_an_error_is_failed_in_words(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    fake_clo.script(optimize=[], stdout={})
    agent_writes(studio, agent, card_arguments())
    submit(studio.http).raise_for_status()

    failed = wait_for_state(studio.http, "failed")

    assert failed is not None and failed["error"]["message"] == "The run ended without a commit."


def test_stop_interrupts_the_run_and_keeps_the_cards_it_made(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    fake_clo.script(optimize=[{"do": "commit"}, {"do": "hold"}])
    agent_writes(studio, agent, card_arguments())
    submit(studio.http).raise_for_status()
    fake_clo.wait_until_holding()

    stopped = studio.http.post("/api/project/branches/main/card/stop")
    failed = wait_for_state(studio.http, "failed")

    assert stopped.status_code == 202
    assert failed is not None and failed["error"]["code"] == "interrupted" and failed["new_cards"] == 1
    assert len(cards(studio.http)["cards"]) == 1
    assert studio.http.post("/api/project/branches/main/card/stop").status_code == 409


def test_cancel_drops_a_draft_and_a_failed_card_but_not_a_running_one(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    fake_clo.script(optimize=[{"do": "hold"}])
    agent_writes(studio, agent, card_arguments())
    submit(studio.http).raise_for_status()
    fake_clo.wait_until_holding()

    refused = studio.http.delete("/api/project/branches/main/card")
    fake_clo.release()
    wait_for_state(studio.http, "failed")
    cancelled = studio.http.delete("/api/project/branches/main/card")

    assert (refused.status_code, refused.json()["error"]["kind"]) == (409, "card_running")
    assert cancelled.status_code == 204 and open_card(studio.http) is None


def test_submit_without_an_open_card_is_not_found(start_server: StartServer, tmp_path: Path) -> None:
    studio, _, _ = started(start_server, tmp_path)

    response = submit(studio.http)

    assert (response.status_code, response.json()["error"]["kind"]) == (404, "no_open_card")


def test_a_reopened_studio_finds_a_run_it_did_not_start_still_running_and_then_done(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    first, agent, project = started(start_server, tmp_path)
    fake_clo.script(optimize=[{"do": "hold"}, {"do": "commit"}])
    agent_writes(first, agent, card_arguments())
    submit(first.http).raise_for_status()
    fake_clo.wait_until_holding()
    first.stop()

    second = start_server(project, FakeAgent())

    running = open_card(second.http)
    assert running is not None and running["state"] == "running"
    assert second.http.get("/api/project/branches").json()["run"]["branch"] == "main"
    assert submit(second.http).status_code == 409
    fake_clo.release()
    wait_for_state(second.http, None)
    assert len(cards(second.http)["cards"]) == 1


def test_a_reopened_studio_after_a_crash_shows_the_card_failed_and_submit_runs_it_again(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    first, agent, project = started(start_server, tmp_path)
    fake_clo.script(optimize=[{"do": "hold"}])
    agent_writes(first, agent, card_arguments())
    submit(first.http).raise_for_status()
    fake_clo.wait_until_holding()
    stored = json.loads(next((project / ".git/trellis-studio/threads").glob("*/card.json")).read_text())
    os.killpg(stored["pid"], signal.SIGKILL)
    first.stop()

    second = start_server(project, FakeAgent())

    failed = open_card(second.http)
    assert failed is not None and failed["state"] == "failed"
    fake_clo.script()
    submit(second.http).raise_for_status()
    wait_for_state(second.http, None)
    assert len(cards(second.http)["cards"]) == 1


def test_an_experiment_runs_with_the_experiment_flag_and_the_unchanged_instruction_when_the_idea_is_empty(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, project = started(start_server, tmp_path)
    git(project, "branch", "red")

    agent_writes(studio, agent, card_arguments(kind="experiment", change=""), "red")
    submit(studio.http, "red").raise_for_status()
    wait_for_state(studio.http, None, "red")

    (call,) = fake_clo.calls("clo", "optimize")
    argv = call["argv"]
    assert isinstance(argv, list) and "--experiment" in argv
    assert argv[argv.index("--branch") + 1] == "red"
    assert argv[argv.index("--instruction") + 1] == "Render the workflow unchanged."
    assert [c["title"] for c in cards(studio.http, "red")["cards"]] == ["Render the workflow unchanged."]
    assert cards(studio.http, "main")["cards"] == []


def test_the_files_a_card_names_are_passed_by_destination_and_a_ui_export_arrives_converted(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    export = studio.http.post(
        "/api/project/branches/main/attachments",
        files={"file": ("lighthouse.json", b'{"nodes": [], "links": []}')},
    ).json()
    picture = attach(studio.http).json()
    named = [
        {"attachment_id": export["id"], "dest": "workflow.json"},
        {"attachment_id": picture["id"], "dest": "input/pose.png"},
    ]

    agent_writes(studio, agent, card_arguments(files=named))
    submit(studio.http).raise_for_status()
    wait_for_state(studio.http, None)

    (call,) = fake_clo.calls("clo", "optimize")
    files = call["files"]
    assert isinstance(files, dict) and set(files) == {"workflow.json", "input/pose.png", "goal.yaml", "clo/policy.yaml"}
    assert json.loads(files["workflow.json"]) == {"1": {"class_type": "ConvertedNode", "inputs": {}}}


def test_the_event_stream_says_branches_changed_when_a_card_is_written_and_when_its_run_ends(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    fake_clo.script(optimize=[{"do": "hold"}, {"do": "commit"}])
    with studio.events() as stream:
        agent_writes(studio, agent, card_arguments())
        stream.wait_for("branches")
        submit(studio.http).raise_for_status()
        fake_clo.wait_until_holding()
        fake_clo.release()
        wait_until(lambda: open_card(studio.http) is None, "the run to finish")
        stream.wait_for("branches")
