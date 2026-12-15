"""Saving and reviewing versions of the baseline proposal, observed through the real routes and real Git."""

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from conftest import git, make_project
from proposal_support import (
    PROPOSAL_REF,
    VERSIONS,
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

