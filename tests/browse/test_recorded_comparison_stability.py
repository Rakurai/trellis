"""A comparison shows the diff of the commit it was selected for, even when the run changes between the CLI calls.

`clo history` and `clo show` are separate calls. The stand-in answers each from its own file, so a `show` answer for a
commit other than the history's is exactly what the studio sees when the run moved in between. Offline, real routes.
"""

import copy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from browse_compare_support import comparison_url
from browse_support import RUNS, error_kind, experiment_url, open_target
from recorded_support import RecordedProject, recorded_project


@pytest.fixture
def project(tmp_path: Path) -> RecordedProject:
    return recorded_project(tmp_path / "lighthouse")


def _selected(client: TestClient, project: RecordedProject, experiment: str) -> tuple[dict[str, object], str]:
    assert open_target(client, project.target).status_code == 200
    run = next(item for item in client.get(RUNS).json()["runs"])
    commit = next(item["commit"] for item in run["experiments"] if item["experiment"] == experiment)
    return run, str(commit)


def test_a_show_answer_for_another_commit_is_never_displayed(client: TestClient, project: RecordedProject) -> None:
    run, commit = _selected(client, project, "exp-003")
    other = next(shown for name, shown in project.shows.items() if name != "exp-003" and shown.get("diff"))
    assert other["commit_sha"] != commit
    project.shows["exp-003"] = copy.deepcopy(other) | {"experiment_id": "exp-003"}
    project.publish()

    reply = client.get(comparison_url(run, commit, None))

    assert error_kind(reply) == "experiment_not_found"
    assert other["diff"] not in reply.text


def test_a_show_answer_measured_from_another_parent_is_never_displayed(
    client: TestClient, project: RecordedProject
) -> None:
    run, commit = _selected(client, project, "exp-003")
    project.shows["exp-003"] = copy.deepcopy(project.shows["exp-003"]) | {"measured_parent": project.commits["exp-002"]}
    project.publish()

    assert error_kind(client.get(comparison_url(run, commit, None))) == "experiment_not_found"


def test_a_show_answer_that_states_no_commit_cannot_be_matched_and_is_not_displayed(
    client: TestClient, project: RecordedProject
) -> None:
    run, commit = _selected(client, project, "exp-003")
    unattributed = copy.deepcopy(project.shows["exp-003"])
    del unattributed["commit_sha"]
    project.shows["exp-003"] = unattributed
    project.publish()

    assert error_kind(client.get(comparison_url(run, commit, None))) == "experiment_not_found"


def test_the_matching_show_answer_is_still_displayed(client: TestClient, project: RecordedProject) -> None:
    run, commit = _selected(client, project, "exp-003")

    reply = client.get(comparison_url(run, commit, None))

    assert reply.status_code == 200
    assert reply.json()["diff"] == {"status": "available", "text": project.shows["exp-003"]["diff"]}
    assert client.get(experiment_url(run, commit)).status_code == 200
