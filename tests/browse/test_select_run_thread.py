"""Run branches are selectable threads, and a selection names one immutable experiment (slice #234, S1.2, R2)."""

from pathlib import Path

from fastapi.testclient import TestClient

from browse_support import (
    RUNS,
    available_image,
    error_kind,
    experiment_url,
    listed_experiments,
    open_listed,
    read_experiment,
    unavailable_reason,
)
from conftest import git
from optimus_target_support import NEWER, OLDER, ExperimentSpec, build_target, two_runs


def test_each_recorded_run_branch_is_a_thread_and_ordinary_branches_are_not(
    client: TestClient, tmp_path: Path
) -> None:
    target = two_runs(tmp_path / "target")
    git(target.path, "branch", "feature/unrelated", "main")

    runs = open_listed(client, target)

    assert set(runs) == {target.branch(OLDER), target.branch(NEWER)}
    assert runs[target.branch(OLDER)]["id"] != runs[target.branch(NEWER)]["id"]


def test_a_thread_lists_its_experiments_by_commit_experiment_id_and_recorded_outcome(
    client: TestClient, tmp_path: Path
) -> None:
    target = two_runs(tmp_path / "target")

    runs = open_listed(client, target)

    older = listed_experiments(runs[target.branch(OLDER)])
    assert {name: (item["commit"], item["outcome"]) for name, item in older.items()} == {
        "exp-001": (target.experiment(OLDER, 1).commit, "success"),
        "exp-002": (target.experiment(OLDER, 2).commit, "revise"),
        "exp-003": (target.experiment(OLDER, 3).commit, "success"),
    }
    newer = listed_experiments(runs[target.branch(NEWER)])
    assert {name: (item["commit"], item["outcome"]) for name, item in newer.items()} == {
        "exp-001": (target.experiment(NEWER, 1).commit, "revise"),
        "exp-002": (target.experiment(NEWER, 2).commit, "success"),
    }


def test_an_abandoned_record_is_listed_with_the_outcome_it_states_and_its_missing_image_is_explained(
    client: TestClient, tmp_path: Path
) -> None:
    target = build_target(
        tmp_path / "target",
        {OLDER: [ExperimentSpec(1), ExperimentSpec(2, "abandoned", write_artifacts=False)]},
    )
    runs = open_listed(client, target)

    listed = listed_experiments(runs[target.branch(OLDER)])
    detail = read_experiment(client, runs, target.experiment(OLDER, 2), target)

    assert listed["exp-002"]["outcome"] == "abandoned"
    assert detail.status_code == 200, detail.text
    assert detail.json()["outcome"] == "abandoned"
    assert unavailable_reason(detail.json()) == "missing_file"


def test_selecting_an_earlier_experiment_on_the_older_run_shows_that_commit_outcome_and_image_not_the_newest_run(
    client: TestClient, tmp_path: Path
) -> None:
    target = two_runs(tmp_path / "target")
    runs = open_listed(client, target)
    chosen = target.experiment(OLDER, 1)
    same_id_on_newer_run = target.experiment(NEWER, 1)
    assert chosen.identifier == same_id_on_newer_run.identifier and chosen.commit != same_id_on_newer_run.commit

    response = read_experiment(client, runs, chosen, target)

    assert response.status_code == 200, response.text
    detail = response.json()
    assert detail["commit"] == chosen.commit
    assert detail["experiment"] == "exp-001"
    assert detail["outcome"] == "success"
    assert detail["run"] == {"id": runs[target.branch(OLDER)]["id"], "branch": target.branch(OLDER)}
    served = available_image(client, detail)
    assert served == chosen.image
    assert served != same_id_on_newer_run.image


def test_the_same_experiment_id_resolves_per_run_with_its_own_outcome_and_image(
    client: TestClient, tmp_path: Path
) -> None:
    target = two_runs(tmp_path / "target")
    runs = open_listed(client, target)

    shown = {}
    for run, number in ((OLDER, 2), (NEWER, 2), (OLDER, 1), (NEWER, 1)):
        experiment = target.experiment(run, number)
        detail = read_experiment(client, runs, experiment, target).json()
        shown[(run, number)] = (detail["commit"], detail["outcome"], available_image(client, detail))

    assert shown == {
        (run, number): (
            target.experiment(run, number).commit,
            outcome,
            target.experiment(run, number).image,
        )
        for run, number, outcome in (
            (OLDER, 1, "success"),
            (NEWER, 1, "revise"),
            (OLDER, 2, "revise"),
            (NEWER, 2, "success"),
        )
    }


def test_a_commit_from_another_run_is_not_found_in_the_selected_run(client: TestClient, tmp_path: Path) -> None:
    target = two_runs(tmp_path / "target")
    runs = open_listed(client, target)
    other_run_commit = target.experiment(NEWER, 1).commit

    response = client.get(experiment_url(runs[target.branch(OLDER)], other_run_commit))

    assert response.status_code == 404
    assert error_kind(response) == "experiment_not_found"
    assert NEWER not in response.text


def test_a_run_started_from_another_runs_branch_owns_only_the_experiments_it_recorded(
    client: TestClient, tmp_path: Path
) -> None:
    target = build_target(
        tmp_path / "target",
        {OLDER: [ExperimentSpec(1), ExperimentSpec(2)], NEWER: [ExperimentSpec(1)]},
        branch_from={NEWER: OLDER},
    )
    runs = open_listed(client, target)

    listed = listed_experiments(runs[target.branch(NEWER)])
    inherited = client.get(experiment_url(runs[target.branch(NEWER)], target.experiment(OLDER, 2).commit))
    own = read_experiment(client, runs, target.experiment(NEWER, 1), target)

    assert {name: item["commit"] for name, item in listed.items()} == {"exp-001": target.experiment(NEWER, 1).commit}
    assert inherited.status_code == 404
    assert error_kind(inherited) == "experiment_not_found"
    assert available_image(client, own.json()) == target.experiment(NEWER, 1).image
    older = listed_experiments(runs[target.branch(OLDER)])
    assert set(older) == {"exp-001", "exp-002"}


def test_the_checked_out_commit_that_is_no_experiment_and_a_malformed_identifier_are_not_found(
    client: TestClient, tmp_path: Path
) -> None:
    target = two_runs(tmp_path / "target")
    runs = open_listed(client, target)
    plain_commit = git(target.path, "rev-parse", "main")
    start_commit = git(target.path, "rev-parse", f"{target.branch(OLDER)}~3")

    for identifier in (
        plain_commit,
        start_commit,
        "not-a-commit",
        "0" * 40,
        target.experiment(OLDER, 1).commit[:7],
    ):
        response = client.get(experiment_url(runs[target.branch(OLDER)], identifier))

        assert response.status_code == 404, identifier
        assert error_kind(response) == "experiment_not_found", identifier


def test_an_unknown_run_is_reported_and_never_falls_back_to_another_run(client: TestClient, tmp_path: Path) -> None:
    target = two_runs(tmp_path / "target")
    open_listed(client, target)
    known_commit = target.experiment(NEWER, 2).commit

    response = client.get(f"{RUNS}/no-such-run/experiments/{known_commit}")

    assert response.status_code == 404
    assert error_kind(response) == "run_not_found"
