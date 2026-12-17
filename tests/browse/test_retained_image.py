"""One attributable retained image per record, or an explained absence (slice #234, S1.3, R4), on real routes and Git.

The image comes only from the output location the record names, inside the target's output directory, and only when
the manifest found there carries the record's identity. A similar filename, an evaluator label or a low score
decides nothing. The producer's manifest and output identities carry the experiment id, which repeats in every run,
so the run is told apart by where the record locates the output.
"""

import json
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from browse_support import (
    available_image,
    open_listed,
    read_experiment,
    unavailable_reason,
    whole_text,
)
from optimus_target_support import (
    IMAGE_FILE,
    NEWER,
    OLDER,
    ExperimentSpec,
    OptimusTarget,
    build_target,
    one_run,
    png_for,
    sha256,
    two_runs,
)

OUTSIDE = png_for("outside-the-output-directory", 0)


def detail_of(
    client: TestClient,
    target: OptimusTarget,
    run: str = OLDER,
    number: int = 1,
    runs: dict[str, dict[str, object]] | None = None,
) -> dict[str, object]:
    """One experiment's detail. Pass `runs` from `open_listed` to read several without opening the target again."""
    runs = open_listed(client, target) if runs is None else runs
    response = read_experiment(client, runs, target.experiment(run, number), target)
    assert response.status_code == 200, response.text
    body: dict[str, object] = response.json()
    assert body["commit"] == target.experiment(run, number).commit
    assert body["experiment"] == f"exp-{number:03d}"
    assert body["outcome"] == target.experiment(run, number).outcome
    return body


@pytest.mark.parametrize(
    "spec",
    [
        ExperimentSpec(1, evaluator_kind="stub"),
        ExperimentSpec(1, evaluator_kind="pipeline"),
        ExperimentSpec(
            1,
            evaluator_kind="pipeline",
            scores={"weighted_blend": 0.0},
            checks=[{"name": "detail", "status": "failed"}],
        ),
        ExperimentSpec(1, "revise", checks=[{"name": "detail", "status": "unverified"}]),
    ],
    ids=[
        "the pinned stub evaluator",
        "a later evaluator label",
        "a later evaluator label, zero score and a failed check",
        "a revise outcome with an unverified check",
    ],
)
def test_the_evaluator_label_a_low_score_and_a_failed_check_do_not_hide_a_valid_image(
    client: TestClient, tmp_path: Path, spec: ExperimentSpec
) -> None:
    target = one_run(tmp_path / "target", spec)

    detail = detail_of(client, target)

    assert available_image(client, detail) == target.experiment(OLDER, 1).image


def test_a_record_that_names_no_output_location_explains_the_absence_and_stays_visible_without_guessing(
    client: TestClient, tmp_path: Path
) -> None:
    target = one_run(tmp_path / "target", ExperimentSpec(1, record_output=False))
    assert target.image_file(OLDER, 1).read_bytes() == target.experiment(OLDER, 1).image  # a tempting match exists

    detail = detail_of(client, target)

    assert unavailable_reason(detail) == "not_recorded"


def test_a_missing_image_file_explains_the_absence_and_keeps_the_record_visible(
    client: TestClient, tmp_path: Path
) -> None:
    target = one_run(tmp_path / "target", ExperimentSpec(1))
    target.image_file(OLDER, 1).unlink()

    detail = detail_of(client, target)

    assert unavailable_reason(detail) == "missing_file"


def test_a_missing_manifest_is_unavailable_and_a_similar_filename_beside_it_is_not_adopted(
    client: TestClient, tmp_path: Path
) -> None:
    target = one_run(tmp_path / "target", ExperimentSpec(1))
    target.manifest_file(OLDER, 1).unlink()
    (target.output_directory(OLDER, 1) / "best.png").write_bytes(png_for(OLDER, 1))

    detail = detail_of(client, target)

    assert unavailable_reason(detail) == "missing_file"
    assert "best.png" not in whole_text(detail)


def point_manifest_at(relative: str) -> Callable[[OptimusTarget], None]:
    def change(target: OptimusTarget) -> None:
        manifest = target.read_manifest(OLDER, 1)
        manifest["replicas"][0]["outputs"][0]["file"] = relative  # type: ignore[index]
        target.write_manifest(OLDER, 1, manifest)

    return change


def link_image_to_outside(target: OptimusTarget) -> None:
    outside = target.path.parent / "outside.png"
    outside.write_bytes(OUTSIDE)
    target.image_file(OLDER, 1).unlink()
    target.image_file(OLDER, 1).symlink_to(outside)


def link_output_directory_to_outside(target: OptimusTarget) -> None:
    outside = target.path.parent / "outside-directory"
    shutil.copytree(target.output_directory(OLDER, 1), outside)
    (outside / IMAGE_FILE).write_bytes(OUTSIDE)
    manifest = json.loads((outside / "manifest.json").read_text())
    manifest["replicas"][0]["outputs"][0]["sha256"] = sha256(OUTSIDE)
    (outside / "manifest.json").write_text(json.dumps(manifest))
    shutil.rmtree(target.output_directory(OLDER, 1))
    target.output_directory(OLDER, 1).symlink_to(outside, target_is_directory=True)


def climb_to_a_file_beside_the_target(target: OptimusTarget) -> None:
    (target.path / "secret.png").write_bytes(OUTSIDE)
    point_manifest_at("../../../../secret.png")(target)


def name_a_file_in_the_target_absolutely(target: OptimusTarget) -> None:
    (target.path / "secret.png").write_bytes(OUTSIDE)
    point_manifest_at(str(target.path / "secret.png"))(target)


@pytest.mark.parametrize(
    "arrange",
    [
        pytest.param(climb_to_a_file_beside_the_target, id="a relative path that climbs out of the output directory"),
        pytest.param(name_a_file_in_the_target_absolutely, id="an absolute path"),
        pytest.param(link_image_to_outside, id="an image that is a link to a file outside"),
        pytest.param(link_output_directory_to_outside, id="an output directory that is a link to one outside"),
    ],
)
def test_a_path_that_leaves_the_output_directory_is_isolated_and_nothing_outside_is_served(
    client: TestClient, tmp_path: Path, arrange: Callable[[OptimusTarget], None]
) -> None:
    target = one_run(tmp_path / "target", ExperimentSpec(1))
    arrange(target)

    detail = detail_of(client, target)

    assert unavailable_reason(detail) == "unsafe_path"
    shown = whole_text(detail)
    assert all(name not in shown for name in ("secret.png", "outside.png", "outside-directory", str(tmp_path)))


def manifest_of_another_experiment(target: OptimusTarget) -> None:
    manifest = target.read_manifest(OLDER, 1)
    manifest["run_id"] = "exp-002"
    target.write_manifest(OLDER, 1, manifest)


def output_identity_of_another_experiment(target: OptimusTarget) -> None:
    manifest = target.read_manifest(OLDER, 1)
    manifest["replicas"][0]["outputs"][0]["identity"]["run_id"] = "exp-002"  # type: ignore[index]
    target.write_manifest(OLDER, 1, manifest)


def image_replaced_after_the_manifest(target: OptimusTarget) -> None:
    target.image_file(OLDER, 1).write_bytes(png_for(NEWER, 9))


@pytest.mark.parametrize(
    "arrange",
    [
        pytest.param(manifest_of_another_experiment, id="a manifest that states another experiment"),
        pytest.param(output_identity_of_another_experiment, id="an output identity that states another experiment"),
        pytest.param(image_replaced_after_the_manifest, id="an image whose digest is not the manifest's"),
    ],
)
def test_an_image_whose_identity_does_not_match_the_record_is_isolated(
    client: TestClient, tmp_path: Path, arrange: Callable[[OptimusTarget], None]
) -> None:
    target = one_run(tmp_path / "target", ExperimentSpec(1))
    arrange(target)

    detail = detail_of(client, target)

    assert unavailable_reason(detail) == "identity_mismatch"


def test_a_manifest_and_image_that_are_valid_for_the_same_experiment_id_of_another_run_are_not_adopted(
    client: TestClient, tmp_path: Path
) -> None:
    """Both runs hold exp-001 with a manifest and identities that read `exp-001`. Only the location tells them apart."""
    target = build_target(
        tmp_path / "target",
        {
            OLDER: [ExperimentSpec(1, output_subpath=f"{NEWER}/exp-001")],
            NEWER: [ExperimentSpec(1)],
        },
    )

    runs = open_listed(client, target)
    wrongly_located = detail_of(client, target, OLDER, 1, runs)
    own = detail_of(client, target, NEWER, 1, runs)

    assert unavailable_reason(wrongly_located) == "identity_mismatch"
    assert available_image(client, own) == target.experiment(NEWER, 1).image


def test_a_layout_this_studio_does_not_support_is_isolated_and_the_record_stays_visible(
    client: TestClient, tmp_path: Path
) -> None:
    target = one_run(tmp_path / "target", ExperimentSpec(1))
    manifest = target.read_manifest(OLDER, 1)
    manifest["layout_version"] = 99
    target.write_manifest(OLDER, 1, manifest)

    detail = detail_of(client, target)

    assert unavailable_reason(detail) == "unsupported_layout"


def test_an_experiment_never_shows_the_image_of_another_run_even_when_its_output_directory_points_there(
    client: TestClient, tmp_path: Path
) -> None:
    target = two_runs(tmp_path / "target")
    shutil.rmtree(target.output_directory(OLDER, 1))
    target.output_directory(OLDER, 1).symlink_to(target.output_directory(NEWER, 1), target_is_directory=True)

    runs = open_listed(client, target)
    detail = detail_of(client, target, OLDER, 1, runs)

    unavailable_reason(detail)
    other = detail_of(client, target, NEWER, 1, runs)
    assert available_image(client, other) == target.experiment(NEWER, 1).image


def test_a_damaged_experiment_does_not_affect_the_others_in_its_run(client: TestClient, tmp_path: Path) -> None:
    target = build_target(tmp_path / "target", {OLDER: [ExperimentSpec(1), ExperimentSpec(2), ExperimentSpec(3)]})
    target.image_file(OLDER, 2).unlink()
    runs = open_listed(client, target)

    shown = {}
    for number in (1, 2, 3):
        detail = read_experiment(client, runs, target.experiment(OLDER, number), target).json()
        shown[number] = detail["image"]["status"]

    assert shown == {1: "available", 2: "unavailable", 3: "available"}
