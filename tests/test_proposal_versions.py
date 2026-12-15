"""Saving and reviewing versions of the baseline proposal, observed through the real routes and real Git."""

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pytest

from conftest import git, make_project
from fake_agent import FakeAgent
from proposal_support import (
    PROPOSAL_REF,
    RUN_CONFIG_FILE,
    VERSIONS,
    WORKFLOW_FILE,
    prompt_check,
    save,
    save_body,
    saved,
    stored_run_config,
    style_target,
    version_ids,
    workflow_text,
)
from studio_server import Studio
from thread_support import attach, repository_state

StartServer = Callable[..., Studio]


def test_saving_a_workflow_commits_the_first_version_with_the_workflow_and_a_baseline_only_change(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    before = repository_state(project)
    agent = FakeAgent()
    studio = start_server(project, agent)
    text = workflow_text()

    response = save(studio.http, save_body(text))

    assert response.status_code == 200
    created = response.json()
    version = created["version"]
    assert created["created"] is True
    assert git(project, "rev-parse", PROPOSAL_REF) == version["id"]
    assert git(project, "show", f"{version['id']}:{WORKFLOW_FILE}") == text
    config = stored_run_config(project, version["id"])
    assert config["workflow"] == {"path": WORKFLOW_FILE}
    assert config["intended_change"] == {"kind": "baseline_only"}
    assert git(project, "log", "-1", "--format=%an <%ae>", version["id"]) == "Trellis <trellis@localhost>"
    assert datetime.fromisoformat(version["saved_at"]).tzinfo is not None
    assert version_ids(studio.http) == [version["id"]]
    assert repository_state(project) == before
    assert agent.requests == []


@pytest.mark.parametrize(
    "text",
    ["not json {", "[]", '{"3": {"class_type": "KSampler", "inputs": {}}}'],
    ids=["not json", "not an object", "api format"],
)
def test_a_workflow_that_is_not_ui_format_json_is_refused_in_words_and_creates_no_version(
    start_server: StartServer, tmp_path: Path, text: str
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project)
    first = saved(studio.http, save_body(workflow_text()))
    before = repository_state(project)

    refused = save(studio.http, save_body(text))

    assert refused.status_code == 422
    assert refused.json()["error"]["kind"] == "workflow_invalid"
    assert refused.json()["error"]["message"].strip()
    assert version_ids(studio.http) == [first["id"]]
    assert git(project, "rev-parse", PROPOSAL_REF) == first["id"]
    assert repository_state(project) == before


def test_a_refused_first_save_creates_no_version_and_the_first_save_needs_a_workflow(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    before = repository_state(project)
    studio = start_server(project)

    invalid = save(studio.http, save_body("not json {"))
    missing = save(studio.http, save_body(None))

    assert (invalid.status_code, invalid.json()["error"]["kind"]) == (422, "workflow_invalid")
    assert (missing.status_code, missing.json()["error"]["kind"]) == (422, "proposal_invalid")
    assert version_ids(studio.http) == []
    assert git(project, "for-each-ref", "refs/trellis") == ""
    assert repository_state(project) == before


def test_bindings_take_the_reference_own_purpose_and_the_save_stores_checks_seeds_outputs_and_constraints(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project)
    reference = attach(studio.http, "structure").json()
    checks = [prompt_check(), style_target()]

    version = saved(
        studio.http,
        save_body(
            workflow_text(),
            bindings=[(reference["id"], "Structure")],
            checks=checks,
            seeds=[3, 4, 5],
            output_count=3,
            constraints=["no text in the image"],
        ),
    )

    config = stored_run_config(project, str(version["id"]))
    assert config["bindings"] == [{"reference_id": reference["id"], "purpose": "structure", "slot": "Structure"}]
    assert config["budget"] == {"seeds": [3, 4, 5], "output_count": 3}
    assert config["constraints"] == ["no text in the image"]
    evaluation = config["evaluation"]
    assert isinstance(evaluation, dict)
    assert evaluation["checks"] == checks
    assert isinstance(evaluation["version"], str) and evaluation["version"]


def test_a_version_with_changed_checks_has_a_different_evaluation_version_and_unchanged_checks_keep_theirs(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project)
    text = workflow_text()
    first = saved(studio.http, save_body(text, checks=[prompt_check()], seeds=[1], output_count=1))
    reseeded = saved(studio.http, save_body(None, checks=[prompt_check()], seeds=[2], output_count=1))
    rechecked = saved(studio.http, save_body(None, checks=[prompt_check(), style_target()], seeds=[2], output_count=1))

    def evaluation_version(version: dict[str, object]) -> object:
        evaluation = stored_run_config(project, str(version["id"]))["evaluation"]
        assert isinstance(evaluation, dict)
        return evaluation["version"]

    assert evaluation_version(first) == evaluation_version(reseeded)
    assert evaluation_version(rechecked) != evaluation_version(first)


@pytest.mark.parametrize(
    "refusal",
    ["unknown reference", "slot bound twice"],
)
def test_a_save_binding_an_unknown_reference_or_one_slot_twice_is_refused_and_changes_nothing(
    start_server: StartServer, tmp_path: Path, refusal: str
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project)
    first = saved(studio.http, save_body(workflow_text()))
    reference = attach(studio.http, "structure").json()["id"]
    before = repository_state(project)
    twice = [(reference, "Structure"), (reference, "Structure")]
    bindings = [("f" * 32, "Structure")] if refusal == "unknown reference" else twice

    refused = save(studio.http, save_body(None, bindings=bindings))

    assert (refused.status_code, refused.json()["error"]["kind"]) == (422, "proposal_invalid")
    assert version_ids(studio.http) == [first["id"]]
    assert repository_state(project) == before


def test_a_save_that_changes_nothing_creates_no_version_and_a_change_creates_the_next_one(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project)
    text = workflow_text()
    body = save_body(text, checks=[prompt_check()], seeds=[1], output_count=1)
    first = saved(studio.http, body)

    again = save(studio.http, body)
    kept = save(studio.http, save_body(None, checks=[prompt_check()], seeds=[1], output_count=1))
    changed = save(studio.http, save_body(None, checks=[prompt_check()], seeds=[1, 2], output_count=1))

    assert (again.json()["created"], again.json()["version"]["id"]) == (False, first["id"])
    assert (kept.json()["created"], kept.json()["version"]["id"]) == (False, first["id"])
    assert changed.json()["created"] is True
    second = changed.json()["version"]["id"]
    assert second != first["id"]
    assert version_ids(studio.http) == [second, first["id"]]
    assert git(project, "rev-parse", f"{second}^") == first["id"]
    assert git(project, "show", f"{second}:{WORKFLOW_FILE}") == text


def test_earlier_versions_stay_viewable_and_each_shows_its_own_content_and_identifier(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project)
    first = saved(studio.http, save_body(workflow_text(), seeds=[1], output_count=1))
    second = saved(studio.http, save_body(None, seeds=[2], output_count=1))

    shown_first = studio.http.get(f"{VERSIONS}/{first['id']}")
    shown_second = studio.http.get(f"{VERSIONS}/{second['id']}")
    other_commit = studio.http.get(f"{VERSIONS}/{git(project, 'rev-parse', 'HEAD')}")
    unknown = studio.http.get(f"{VERSIONS}/{'0' * 40}")

    assert shown_first.status_code == shown_second.status_code == 200
    assert shown_first.json()["id"] == first["id"] and shown_second.json()["id"] == second["id"]
    assert shown_first.json()["run_config"]["budget"]["seeds"] == [1]
    assert shown_second.json()["run_config"]["budget"]["seeds"] == [2]
    for refused in (other_commit, unknown):
        assert (refused.status_code, refused.json()["error"]["kind"]) == (404, "proposal_version_not_found")


def test_every_version_and_its_content_are_present_after_reopening_and_a_branch_rename(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    first_studio = start_server(project)
    reference = attach(first_studio.http, "structure").json()["id"]
    saved(first_studio.http, save_body(workflow_text(), bindings=[(reference, "Structure")], seeds=[1]))
    latest = saved(first_studio.http, save_body(None, bindings=[(reference, "Structure")], seeds=[2]))
    ids = version_ids(first_studio.http)
    views = [first_studio.http.get(f"{VERSIONS}/{version}").json() for version in ids]
    first_studio.stop()
    git(project, "branch", "-m", "main", "trunk")

    reopened = start_server(project)

    assert ids[0] == latest["id"] and len(ids) == 2
    assert version_ids(reopened.http) == ids
    assert [reopened.http.get(f"{VERSIONS}/{version}").json() for version in ids] == views


def test_saving_ignores_user_git_hooks_signing_and_identity(
    start_server: StartServer, tmp_path: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = make_project(tmp_path / "project")
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    for name in ("pre-commit", "commit-msg", "reference-transaction"):
        (hooks / name).write_text("#!/bin/sh\nexit 1\n")
        (hooks / name).chmod(0o755)
    config = home / "gitconfig"
    config.write_text(
        f"[user]\n\tname = Someone Else\n\temail = else@example.com\n[commit]\n\tgpgsign = true\n"
        f"[core]\n\thooksPath = {hooks}\n"
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    studio = start_server(project)

    version = saved(studio.http, save_body(workflow_text()))

    assert git(project, "log", "-1", "--format=%an <%ae>", str(version["id"])) == "Trellis <trellis@localhost>"
    assert git(project, "cat-file", "-p", str(version["id"])).count("gpgsig") == 0
    assert (project / RUN_CONFIG_FILE).exists() is False


def test_simultaneous_saves_each_become_a_version_in_one_line_of_history(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project)
    saved(studio.http, save_body(workflow_text(), seeds=[0], output_count=1))
    start = threading.Barrier(2)

    def attempt(seed: int) -> tuple[bool, str]:
        start.wait(timeout=30)
        body = save(studio.http, save_body(None, seeds=[seed], output_count=1)).json()
        return body["created"], body["version"]["id"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, [1, 2]))

    assert [created for created, _ in results] == [True, True]
    ids = version_ids(studio.http)
    assert len(set(ids)) == 3
    assert git(project, "rev-list", "--count", PROPOSAL_REF) == "3"
    assert {version for _, version in results} <= set(ids)


def test_the_proposal_routes_need_an_open_project(start_server: StartServer) -> None:
    studio = start_server(None)

    listed = studio.http.get(VERSIONS)
    refused = save(studio.http, save_body(workflow_text()))

    for response in (listed, refused):
        assert (response.status_code, response.json()["error"]["kind"]) == (409, "no_project_open")
