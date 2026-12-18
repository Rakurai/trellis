"""The image route and the attribution guards beyond the designer's cases.

Real routes and real Git. An experiment's image is where its own record's `output_subpath` says, whatever commit
history surrounds it.
"""

from pathlib import Path

from fastapi.testclient import TestClient

from browse_support import RUNS, error_kind, listed_experiments, open_listed, unavailable_reason
from optimus_target_support import NEWER, OLDER, ExperimentSpec, OptimusTarget, build_target, one_run


def detail_of_only_experiment(client: TestClient, target: OptimusTarget, run: str = OLDER) -> dict[str, object]:
    runs = open_listed(client, target)
    (experiment,) = listed_experiments(runs[target.branch(run)]).values()
    response = client.get(f"{RUNS}/{runs[target.branch(run)]['id']}/experiments/{experiment['commit']}")
    assert response.status_code == 200, response.text
    body: dict[str, object] = response.json()
    return body


def test_a_trailer_that_climbs_out_of_the_output_directory_is_never_followed(
    client: TestClient, tmp_path: Path
) -> None:
    climbing = ExperimentSpec(1, output_subpath=f"{OLDER}/../../../exp-001", write_artifacts=False)
    target = one_run(tmp_path / "target", climbing)
    (target.path / "exp-001").mkdir()

    detail = detail_of_only_experiment(client, target)

    assert unavailable_reason(detail) == "unsafe_path"
    assert str(tmp_path) not in str(detail)


def test_the_image_route_serves_png_bytes_for_a_resolved_image_and_not_found_otherwise(
    client: TestClient, tmp_path: Path
) -> None:
    target = build_target(tmp_path / "target", {OLDER: [ExperimentSpec(1), ExperimentSpec(2)]})
    target.image_file(OLDER, 2).unlink()
    runs = open_listed(client, target)
    run = runs[target.branch(OLDER)]

    served = client.get(f"{RUNS}/{run['id']}/experiments/{target.experiment(OLDER, 1).commit}/image")
    missing = client.get(f"{RUNS}/{run['id']}/experiments/{target.experiment(OLDER, 2).commit}/image")

    assert (served.status_code, served.headers["content-type"], served.content) == (
        200,
        "image/png",
        target.experiment(OLDER, 1).image,
    )
    assert missing.status_code == 404
    assert error_kind(missing) == "output_not_found"
    assert str(tmp_path) not in missing.text


def test_the_image_route_does_not_serve_an_inherited_experiment_through_the_run_that_started_from_it(
    client: TestClient, tmp_path: Path
) -> None:
    target = build_target(
        tmp_path / "target",
        {OLDER: [ExperimentSpec(1), ExperimentSpec(2)], NEWER: [ExperimentSpec(1)]},
        branch_from={NEWER: OLDER},
    )
    runs = open_listed(client, target)
    newer = runs[target.branch(NEWER)]

    inherited = client.get(f"{RUNS}/{newer['id']}/experiments/{target.experiment(OLDER, 2).commit}/image")
    own = client.get(f"{RUNS}/{newer['id']}/experiments/{target.experiment(NEWER, 1).commit}/image")

    assert inherited.status_code == 404
    assert error_kind(inherited) == "experiment_not_found"
    assert own.status_code == 200
    assert own.content == target.experiment(NEWER, 1).image


def test_a_manifest_that_cannot_be_read_is_unavailable_without_echoing_its_text(
    client: TestClient, tmp_path: Path
) -> None:
    target = one_run(tmp_path / "target", ExperimentSpec(1))
    target.manifest_file(OLDER, 1).write_text("{ CANARY-NOT-JSON")

    detail = detail_of_only_experiment(client, target)

    assert unavailable_reason(detail) == "unsupported_layout"
    assert "CANARY-NOT-JSON" not in str(detail)
