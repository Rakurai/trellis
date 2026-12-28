"""The open card and its run, through the real routes with real Git and the fake `clo`: write, Submit, running,
done, failed, Stop, Cancel, and what a reopened studio finds."""

import json
from collections.abc import Callable
from pathlib import Path

from card_support import agent_writes, card_arguments, new_commits, open_card, submit, wait_for_state
from clo_support import FakeClo, wait_until
from conftest import git, make_project
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import attach

StartServer = Callable[..., Studio]


def started(start_server: StartServer, tmp_path: Path) -> tuple[Studio, FakeAgent, Path]:
    agent = FakeAgent()
    project = make_project(tmp_path / "project")
    return start_server(project, agent), agent, project


def started_on_red(start_server: StartServer, tmp_path: Path) -> tuple[Studio, FakeAgent, Path]:
    """The run path belongs to an experiment, which runs on a branch other than Main."""
    studio, agent, project = started(start_server, tmp_path)
    git(project, "branch", "red", "main")
    return studio, agent, project


def experiment(**fields: object) -> dict[str, object]:
    return card_arguments(kind="experiment", **fields)


def test_submit_is_refused_while_a_run_holds_the_project_and_the_running_card_shows_its_progress(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, project = started_on_red(start_server, tmp_path)
    fake_clo.script(optimize=[{"do": "commit"}, {"do": "hold"}])
    agent_writes(studio, agent, experiment(), "red")
    submit(studio.http, "red").raise_for_status()
    fake_clo.wait_until_holding()

    running = wait_for_state(studio.http, "running", "red")
    again = submit(studio.http, "red")

    assert running is not None and running["started_at"] is not None
    wait_until(lambda: (open_card(studio.http, "red") or {}).get("new_cards") == 1, "the first card to land")
    assert (again.status_code, again.json()["error"]["kind"]) == (409, "run_active")
    assert "red" in again.json()["error"]["message"]
    assert len(fake_clo.calls("clo", "optimize")) == 1
    branches = studio.http.get("/api/project/branches").json()
    assert branches["run"]["branch"] == "red"
    assert [b["running"] for b in branches["branches"] if b["name"] == "red"] == [True]
    fake_clo.release()
    wait_for_state(studio.http, None, "red")


def test_stop_interrupts_the_run_and_keeps_the_cards_it_made(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, project = started_on_red(start_server, tmp_path)
    fake_clo.script(optimize=[{"do": "commit"}, {"do": "hold"}])
    agent_writes(studio, agent, experiment(), "red")
    submit(studio.http, "red").raise_for_status()
    fake_clo.wait_until_holding()

    stopped = studio.http.post("/api/project/branches/red/card/stop")
    failed = wait_for_state(studio.http, "failed", "red")

    assert stopped.status_code == 202
    assert failed is not None and failed["error"]["code"] == "interrupted" and failed["new_cards"] == 1
    assert new_commits(project, "red") == 1
    assert studio.http.post("/api/project/branches/red/card/stop").status_code == 409


def test_a_reopened_studio_finds_a_run_it_did_not_start_still_running_and_then_done(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    first, agent, project = started_on_red(start_server, tmp_path)
    fake_clo.script(optimize=[{"do": "hold"}, {"do": "commit"}])
    agent_writes(first, agent, experiment(), "red")
    submit(first.http, "red").raise_for_status()
    fake_clo.wait_until_holding()
    first.stop()

    second = start_server(project, FakeAgent())

    running = open_card(second.http, "red")
    assert running is not None and running["state"] == "running"
    assert second.http.get("/api/project/branches").json()["run"]["branch"] == "red"
    assert submit(second.http, "red").status_code == 409
    fake_clo.release()
    wait_for_state(second.http, None, "red")
    assert new_commits(project, "red") == 1


def test_the_files_a_card_names_are_passed_by_destination_and_a_ui_export_arrives_converted(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, _ = started_on_red(start_server, tmp_path)
    export = studio.http.post(
        "/api/project/branches/main/attachments",
        files={"file": ("lighthouse.json", b'{"nodes": [], "links": []}')},
    ).json()
    picture = attach(studio.http).json()
    named = [
        {"attachment_id": export["id"], "dest": "workflow.json"},
        {"attachment_id": picture["id"], "dest": "input/pose.png"},
    ]

    agent_writes(studio, agent, experiment(files=named), "red")
    submit(studio.http, "red").raise_for_status()
    wait_for_state(studio.http, None, "red")

    (call,) = fake_clo.calls("clo", "optimize")
    files = call["files"]
    assert isinstance(files, dict) and set(files) == {"workflow.json", "input/pose.png", "goal.yaml", "clo/policy.yaml"}
    assert json.loads(files["workflow.json"]) == {"1": {"class_type": "ConvertedNode", "inputs": {}}}
