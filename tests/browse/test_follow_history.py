"""A selection follows its commit while history advances, and a run's baseline and abandonments are told apart
(slice #248, S4.1 to S4.4, R1, R2 and R6).

Wire contract added to the browse routes, in addition to `browse_support`'s:

- Each run in `GET /api/project/runs` has `baseline`: `{"status": "measured", "commit", "primary_metric",
  "primary_value"}` for a commit stating `CLO-Baseline: measured` and this run, `{"status": "unmeasured_start",
  "commit"}` for the pinned producer's trailer-free `clo: start run <run>` commit, and `{"status": "not_recorded"}`
  otherwise. The baseline is never an entry of `experiments`.
- `GET /api/project/runs/{run id}/baseline` is the measured baseline: `{"run", "commit", "primary_metric",
  "primary_value", "image", "outputs"}` shaped as an experiment's, with the same image and output-slot unions. A run
  without a measured baseline answers 404 `baseline_not_found`. The location is `clo/output/<run>/baseline`, accepted
  only for a commit that states the measured marker and this run, and only when the manifest and every output identity
  state `baseline`.
- An experiment detail has `abandonment`: `{"reason"}` as the record's `CLO-Abandoned` line states it for an abandoned
  record, `null` otherwise. It is separate from `image`, so an abandoned record with no media is not read as a missing
  file alone.

Real routes and real Git. Nothing is launched and nothing is written to the target.
"""

from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from browse_history_support import (
    BASELINE_VALUE,
    advance,
    baseline_directory,
    baseline_image,
    begin_measured,
    begin_unmeasured,
    empty_target,
    rewind,
    run_with_start,
)
from browse_support import (
    RUNS,
    available_image,
    error_kind,
    experiment_url,
    listed_experiments,
    open_listed,
    open_target,
)
from conftest import git
from optimus_target_support import (
    NEWER,
    OLDER,
    PRIMARY_METRIC,
    PRIVATE_NOTE,
    ExperimentSpec,
    OptimusTarget,
    observable_state,
)

ABSENT = {"status": "not_recorded"}


def _listed(client: TestClient, target: OptimusTarget) -> dict[str, dict[str, object]]:
    """The run threads, opening the target only the first time: a studio holds one project, so a test that reads
    several baselines through one client must not open it again."""
    listed = client.get(RUNS)
    if listed.status_code == 200:
        return {run["branch"]: run for run in listed.json()["runs"]}
    return open_listed(client, target)


def _baseline(client: TestClient, target: OptimusTarget, run: str) -> dict[str, object]:
    runs = _listed(client, target)
    baseline = runs[target.branch(run)]["baseline"]
    assert isinstance(baseline, dict)
    return baseline


def _baseline_detail(client: TestClient, target: OptimusTarget, run: str) -> dict[str, object]:
    runs = _listed(client, target)
    response = client.get(f"{RUNS}/{runs[target.branch(run)]['id']}/baseline")
    assert response.status_code == 200, response.text
    detail: dict[str, object] = response.json()
    return detail


# --- Selection follows its commit while history advances (S4.1; passes today) ---------------------------------------


def test_an_earlier_selection_keeps_its_commit_outputs_and_subject_when_the_branch_gains_a_commit(
    client: TestClient, tmp_path: Path
) -> None:
    target = empty_target(tmp_path / "target")
    run_with_start(target, OLDER, [ExperimentSpec(1), ExperimentSpec(2)], measured=True)
    run_with_start(target, NEWER, [ExperimentSpec(1), ExperimentSpec(2)], measured=True)
    runs = open_listed(client, target)
    chosen = target.experiment(OLDER, 1)
    before = client.get(experiment_url(runs[target.branch(OLDER)], chosen.commit)).json()
    before_bytes = available_image(client, before)

    appended = advance(target, OLDER, ExperimentSpec(3))
    refreshed = client.get(RUNS).json()["runs"]
    older = next(run for run in refreshed if run["branch"] == target.branch(OLDER))
    newer = next(run for run in refreshed if run["branch"] == target.branch(NEWER))

    assert [item["experiment"] for item in older["experiments"]] == ["exp-001", "exp-002", "exp-003"]
    assert listed_experiments(older)["exp-003"]["commit"] == appended
    assert older["id"] == runs[target.branch(OLDER)]["id"]
    after = client.get(experiment_url(older, chosen.commit)).json()
    assert after == before and after["commit"] == chosen.commit
    assert available_image(client, after) == before_bytes == chosen.image
    assert [item["commit"] for item in newer["experiments"]] == [
        target.experiment(NEWER, 1).commit,
        target.experiment(NEWER, 2).commit,
    ]


def test_the_same_link_resolves_after_a_restart_with_a_clean_viewer_home_and_new_history(
    make_client: Callable[..., TestClient], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = empty_target(tmp_path / "target")
    run_with_start(target, OLDER, [ExperimentSpec(1), ExperimentSpec(2)], measured=True)
    run_with_start(target, NEWER, [ExperimentSpec(1)], measured=True)
    first = make_client()
    runs = open_listed(first, target)
    chosen = target.experiment(OLDER, 1)
    link = experiment_url(runs[target.branch(OLDER)], chosen.commit)
    before = first.get(link).json()
    first.__exit__(None, None, None)
    advance(target, OLDER, ExperimentSpec(3))
    fresh_home = tmp_path / "clean-viewer-home"
    fresh_home.mkdir()
    monkeypatch.setenv("HOME", str(fresh_home))
    git_state = observable_state(target.path)

    second = make_client(project=target.path)
    after = second.get(link)

    assert after.status_code == 200, after.text
    assert after.json() == before
    assert available_image(second, after.json()) == chosen.image
    assert observable_state(target.path) == git_state


def test_a_commit_the_branch_no_longer_reaches_is_unavailable_and_never_replaced_by_another_record(
    client: TestClient, tmp_path: Path
) -> None:
    target = empty_target(tmp_path / "target")
    run_with_start(target, OLDER, [ExperimentSpec(1), ExperimentSpec(2), ExperimentSpec(3)], measured=True)
    run_with_start(target, NEWER, [ExperimentSpec(1), ExperimentSpec(2)], measured=True)
    runs = open_listed(client, target)
    lost = target.experiment(OLDER, 3)
    link = experiment_url(runs[target.branch(OLDER)], lost.commit)
    assert client.get(link).status_code == 200

    rewind(target, OLDER, target.experiment(OLDER, 1).commit)
    reply = client.get(link)
    elsewhere = client.get(experiment_url(runs[target.branch(NEWER)], lost.commit))
    git(target.path, "branch", "-D", target.branch(OLDER))

    assert reply.status_code == 404 and error_kind(reply) == "experiment_not_found"
    assert elsewhere.status_code == 404 and error_kind(elsewhere) == "experiment_not_found"
    gone = client.get(link)
    assert gone.status_code == 404 and error_kind(gone) == "run_not_found"
    assert PRIVATE_NOTE not in reply.text + gone.text


# --- A measured baseline is shown separately, from the producer's own marker (S4.3) -----------------------------------


def test_a_measured_baseline_is_listed_beside_its_run_with_its_primary_measure_and_not_as_an_experiment(
    client: TestClient, tmp_path: Path
) -> None:
    target = empty_target(tmp_path / "target")
    commit = begin_measured(target, OLDER)
    advance(target, OLDER, ExperimentSpec(1))

    runs = open_listed(client, target)
    run = runs[target.branch(OLDER)]

    assert run["baseline"] == {
        "status": "measured",
        "commit": commit,
        "primary_metric": PRIMARY_METRIC,
        "primary_value": BASELINE_VALUE,
    }
    assert [item["experiment"] for item in run["experiments"]] == ["exp-001"]  # type: ignore[attr-defined]


def test_a_run_that_has_only_its_measured_baseline_is_a_thread_with_no_experiments(
    client: TestClient, tmp_path: Path
) -> None:
    target = empty_target(tmp_path / "target")
    commit = begin_measured(target, OLDER)

    run = open_listed(client, target)[target.branch(OLDER)]

    assert run["experiments"] == []
    assert run["baseline"]["commit"] == commit  # type: ignore[index]


def test_the_baseline_shows_its_own_verified_image_and_not_an_experiments(client: TestClient, tmp_path: Path) -> None:
    target = empty_target(tmp_path / "target")
    begin_measured(target, OLDER)
    advance(target, OLDER, ExperimentSpec(1))
    begin_measured(target, NEWER)
    advance(target, NEWER, ExperimentSpec(1))

    older = _baseline_detail(client, target, OLDER)
    newer = _baseline_detail(client, target, NEWER)

    assert available_image(client, older) == baseline_image(OLDER)
    assert available_image(client, newer) == baseline_image(NEWER)
    assert baseline_image(OLDER) != target.experiment(OLDER, 1).image
    assert older["commit"] == _baseline(client, target, OLDER)["commit"]
    assert older["primary_value"] == BASELINE_VALUE and older["primary_metric"] == PRIMARY_METRIC


def test_a_measured_baseline_keeps_its_measure_when_its_media_is_missing_and_says_why(
    client: TestClient, tmp_path: Path
) -> None:
    target = empty_target(tmp_path / "target")
    begin_measured(target, OLDER, artifacts=False)
    advance(target, OLDER, ExperimentSpec(1))

    detail = _baseline_detail(client, target, OLDER)

    assert detail["primary_value"] == BASELINE_VALUE
    image = detail["image"]
    assert isinstance(image, dict) and image["status"] == "unavailable" and image["reason"] == "missing_file"
    assert image["message"]


@pytest.mark.parametrize("manifest_run_id", ["exp-001", "run-20261201-101500", "other-baseline"])
def test_a_baseline_manifest_that_does_not_state_baseline_is_not_attributed_to_the_run(
    client: TestClient, tmp_path: Path, manifest_run_id: str
) -> None:
    target = empty_target(tmp_path / "target")
    begin_measured(target, OLDER, manifest_run_id=manifest_run_id)
    advance(target, OLDER, ExperimentSpec(1))

    detail = _baseline_detail(client, target, OLDER)

    image = detail["image"]
    assert isinstance(image, dict) and image["status"] == "unavailable" and image["reason"] == "identity_mismatch"


def test_a_baseline_directory_that_escapes_the_output_root_is_unsafe_and_serves_nothing(
    client: TestClient, tmp_path: Path
) -> None:
    target = empty_target(tmp_path / "target")
    begin_measured(target, OLDER, artifacts=False)
    advance(target, OLDER, ExperimentSpec(1))
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    baseline_directory(target, OLDER).symlink_to(outside, target_is_directory=True)

    detail = _baseline_detail(client, target, OLDER)

    image = detail["image"]
    assert isinstance(image, dict) and image["status"] == "unavailable"
    assert image["reason"] in {"unsafe_path", "identity_mismatch"}


@pytest.mark.parametrize("marker", ["", "estimated", "Measured"])
def test_a_commit_without_the_exact_measured_marker_is_no_baseline_even_with_artifacts(
    client: TestClient, tmp_path: Path, marker: str
) -> None:
    target = empty_target(tmp_path / "target")
    begin_measured(target, OLDER, marker=marker)
    advance(target, OLDER, ExperimentSpec(1))

    run = open_listed(client, target)[target.branch(OLDER)]
    reply = client.get(f"{RUNS}/{run['id']}/baseline")

    assert run["baseline"] == ABSENT
    assert reply.status_code == 404 and error_kind(reply) == "baseline_not_found"


def test_a_baseline_inherited_from_the_run_this_one_branched_from_is_not_this_runs_baseline(
    client: TestClient, tmp_path: Path
) -> None:
    target = empty_target(tmp_path / "target")
    begin_measured(target, OLDER)
    advance(target, OLDER, ExperimentSpec(1))
    git(target.path, "branch", target.branch(NEWER), target.branch(OLDER))
    advance(target, NEWER, ExperimentSpec(2))

    runs = open_listed(client, target)

    assert runs[target.branch(OLDER)]["baseline"]["status"] == "measured"  # type: ignore[index]
    assert runs[target.branch(NEWER)]["baseline"] == ABSENT
    reply = client.get(f"{RUNS}/{runs[target.branch(NEWER)]['id']}/baseline")
    assert reply.status_code == 404 and error_kind(reply) == "baseline_not_found"
    assert [item["experiment"] for item in runs[target.branch(NEWER)]["experiments"]] == ["exp-002"]  # type: ignore[attr-defined]


def test_the_pinned_producers_trailer_free_run_start_is_an_unmeasured_start_with_no_measure_or_image(
    client: TestClient, tmp_path: Path
) -> None:
    target = empty_target(tmp_path / "target")
    start = begin_unmeasured(target, OLDER)
    advance(target, OLDER, ExperimentSpec(1))

    runs = open_listed(client, target)
    run = runs[target.branch(OLDER)]
    reply = client.get(f"{RUNS}/{run['id']}/baseline")

    assert run["baseline"] == {"status": "unmeasured_start", "commit": start}
    assert reply.status_code == 404 and error_kind(reply) == "baseline_not_found"


def test_a_run_with_neither_record_has_an_absent_baseline_and_still_lists_its_experiments_across_runs_that_repeat_ids(
    client: TestClient, tmp_path: Path
) -> None:
    target = empty_target(tmp_path / "target")
    advance(target, OLDER, ExperimentSpec(1))
    run_with_start(target, NEWER, [ExperimentSpec(1), ExperimentSpec(2)], measured=True)

    runs = open_listed(client, target)

    assert runs[target.branch(OLDER)]["baseline"] == ABSENT
    assert runs[target.branch(NEWER)]["baseline"]["status"] == "measured"  # type: ignore[index]
    assert target.experiment(OLDER, 1).identifier == target.experiment(NEWER, 1).identifier
    assert target.experiment(OLDER, 1).commit != target.experiment(NEWER, 1).commit
    for run, number in ((OLDER, 1), (NEWER, 1)):
        chosen = target.experiment(run, number)
        detail = client.get(experiment_url(runs[target.branch(run)], chosen.commit)).json()
        assert available_image(client, detail) == chosen.image


# --- Abandonment is distinct from missing media (S4.3) ---------------------------------------------------------------


def test_an_abandoned_record_states_its_recorded_reason_apart_from_the_missing_media(
    client: TestClient, tmp_path: Path
) -> None:
    target = empty_target(tmp_path / "target")
    begin_measured(target, OLDER)
    advance(target, OLDER, ExperimentSpec(1))
    abandoned = advance(target, OLDER, ExperimentSpec(2, "abandoned", write_artifacts=False))
    missing = advance(target, OLDER, ExperimentSpec(3, write_artifacts=False))
    run = open_listed(client, target)[target.branch(OLDER)]

    gave_up = client.get(experiment_url(run, abandoned)).json()
    lost_files = client.get(experiment_url(run, missing)).json()
    kept = client.get(experiment_url(run, target.experiment(OLDER, 1).commit)).json()

    assert gave_up["abandonment"] == {"reason": "no_viable_change"}
    assert gave_up["outcome"] == "abandoned"
    assert lost_files["abandonment"] is None and lost_files["outcome"] == "success"
    assert lost_files["image"]["reason"] == gave_up["image"]["reason"] == "missing_file"
    assert kept["abandonment"] is None
    assert PRIVATE_NOTE not in client.get(experiment_url(run, abandoned)).text


def test_an_experiment_in_a_run_with_a_baseline_keeps_its_own_commit_identity_when_ids_repeat(
    client: TestClient, tmp_path: Path
) -> None:
    target = empty_target(tmp_path / "target")
    run_with_start(target, OLDER, [ExperimentSpec(1)], measured=True)
    run_with_start(target, NEWER, [ExperimentSpec(1)], measured=False)

    runs = open_listed(client, target)
    older = client.get(experiment_url(runs[target.branch(OLDER)], target.experiment(OLDER, 1).commit)).json()
    crossed = client.get(experiment_url(runs[target.branch(NEWER)], target.experiment(OLDER, 1).commit))

    assert older["run"]["branch"] == target.branch(OLDER)
    assert crossed.status_code == 404 and error_kind(crossed) == "experiment_not_found"


# --- Browsing the baseline stays passive (S4.4, R6) ---------------------------------------------------------------


def test_browsing_the_baseline_and_an_advance_change_nothing_in_the_target_and_launch_nothing(
    client: TestClient, tmp_path: Path
) -> None:
    target = empty_target(tmp_path / "target")
    abandoned = ExperimentSpec(2, "abandoned", write_artifacts=False)
    run_with_start(target, OLDER, [ExperimentSpec(1), abandoned], measured=True)
    run_with_start(target, NEWER, [ExperimentSpec(1)], measured=False)
    before = observable_state(target.path)

    assert open_target(client, target).status_code == 200
    runs = client.get(RUNS).json()["runs"]
    for run in runs:
        client.get(f"{RUNS}/{run['id']}/baseline")
        for item in run["experiments"]:
            client.get(experiment_url(run, item["commit"]))
    paths = client.app.openapi()["paths"]  # type: ignore[attr-defined]
    verbs = {path: set(item) for path, item in paths.items() if path.startswith(RUNS)}

    assert observable_state(target.path) == before
    assert any(path.endswith("/baseline") for path in verbs)
    assert all(item == {"get"} for item in verbs.values())
