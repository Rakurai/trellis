"""The image route and the attribution guards beyond the designer's cases (slice #234, task #236, S1.3, R4).

Real routes and real Git. A commit message is prose an optimizer authored, so a line in it that looks like a trailer
must not move an image from one record to another, and a record whose identity lines disagree attributes nothing.
"""

from pathlib import Path

from fastapi.testclient import TestClient

from browse_support import RUNS, error_kind, listed_experiments, open_listed, unavailable_reason
from conftest import git
from optimus_target_support import COMMIT_IDENTITY, NEWER, OLDER, ExperimentSpec, OptimusTarget, build_target, one_run


def reword_tip(target: OptimusTarget, run: str, change: str) -> None:
    """Replace the tip commit's message with `change` applied to it, leaving the branch checked out again as main."""
    git(target.path, "checkout", target.branch(run))
    message = git(target.path, "log", "-1", "--format=%B")
    git(target.path, *COMMIT_IDENTITY, "commit", "--amend", "-m", change.replace("{message}", message))
    git(target.path, "checkout", "main")


def detail_of_only_experiment(client: TestClient, target: OptimusTarget, run: str = OLDER) -> dict[str, object]:
    runs = open_listed(client, target)
    (experiment,) = listed_experiments(runs[target.branch(run)]).values()
    response = client.get(f"{RUNS}/{runs[target.branch(run)]['id']}/experiments/{experiment['commit']}")
    assert response.status_code == 200, response.text
    body: dict[str, object] = response.json()
    return body


def test_prose_that_repeats_a_trailer_line_with_another_location_attributes_nothing(
    client: TestClient, tmp_path: Path
) -> None:
    target = one_run(tmp_path / "target", ExperimentSpec(1))
    reword_tip(target, OLDER, f"Prose first.\n\nCLO-Output-Dir: {NEWER}/exp-001\n\n{{message}}")

    detail = detail_of_only_experiment(client, target)

    assert unavailable_reason(detail) == "identity_mismatch"


def test_prose_that_names_an_output_location_when_the_trailer_is_absent_is_not_a_record_of_one(
    client: TestClient, tmp_path: Path
) -> None:
    target = one_run(tmp_path / "target", ExperimentSpec(1, record_output=False))
    reword_tip(target, OLDER, f"{{message}}\n\nCLO-Output-Dir: {OLDER}/exp-001\nCLO-Output-Dir: elsewhere/exp-001")

    detail = detail_of_only_experiment(client, target)

    assert unavailable_reason(detail) == "identity_mismatch"


def test_a_trailer_that_climbs_out_of_the_output_directory_is_never_followed(
    client: TestClient, tmp_path: Path
) -> None:
    target = one_run(tmp_path / "target", ExperimentSpec(1, output_subpath=f"{OLDER}/../../../exp-001"))
    (target.path / "exp-001").mkdir()

    detail = detail_of_only_experiment(client, target)

    assert unavailable_reason(detail) == "identity_mismatch"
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


def test_a_manifest_that_holds_other_than_one_output_is_an_unsupported_layout(
    client: TestClient, tmp_path: Path
) -> None:
    target = one_run(tmp_path / "target", ExperimentSpec(1))
    manifest = target.read_manifest(OLDER, 1)
    manifest["replicas"][0]["outputs"] *= 2  # type: ignore[index]
    target.write_manifest(OLDER, 1, manifest)

    detail = detail_of_only_experiment(client, target)

    assert unavailable_reason(detail) == "unsupported_layout"


def test_a_manifest_that_cannot_be_read_is_unavailable_without_echoing_its_text(
    client: TestClient, tmp_path: Path
) -> None:
    target = one_run(tmp_path / "target", ExperimentSpec(1))
    target.manifest_file(OLDER, 1).write_text("{ CANARY-NOT-JSON")

    detail = detail_of_only_experiment(client, target)

    assert unavailable_reason(detail) == "unsupported_layout"
    assert "CANARY" not in str(detail)
