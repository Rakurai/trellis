"""Every retained output of an external experiment, each verified alone (slice #244, S3.1 and S3.2, R4 and R6).

Real routes and real Git on a disposable target built in the producer's layout. The wire contract these tests fix,
in addition to `browse_support`'s; anything else is the implementor's choice:

- An experiment's detail gains `outputs`, one entry per output slot of its manifest, replica by replica in the
  manifest's order: `{"replica": int, "node": str, "index": int, "result": str, "image": <image>}`. `result` is the
  producer's status label as stated (`scored`, `render_failed`, `evaluator_failed_with_image`,
  `evaluator_failed_without_image`, `missing`) and `image` has the shape `browse_support` documents for the record's
  image, each available one with its own `url`. A slot the producer states as `missing`, or whose file is absent, is
  an entry with an unavailable image and the same words an unavailable record gets; it is not left out.
- Each slot is verified on its own: it must name a file inside the record's output directory whose digest is the
  manifest's. A slot that fails is unavailable and never changes another slot. Evaluator label, scores, checks and
  the evaluator-side status never decide a slot's availability.
- A record whose location, manifest or enclosing structure cannot be trusted at all (no recorded location, an
  unreadable or unsupported manifest, an output identity that disagrees with its manifest, a repeated replica index
  or identity) stays visible with its unavailable `image` and has no available output.
- A record with exactly one output slot keeps its `image` and the link in it unchanged, and its single `outputs`
  entry carries the same image. For a record with several slots, `image` is not read by these tests.
- The bytes behind an output's url are verified again on that read: a slot that no longer verifies answers 404
  `output_not_found` and never another slot's bytes.
"""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from browse_output_support import (
    IDENTITIES,
    OUTSIDE,
    identity_of,
    lay_out,
    manifest_of,
    multi_output_target,
    outputs_in,
    outputs_of,
    own_images,
    shown,
    slot_file,
    slot_image,
)
from browse_support import (
    RUNS,
    UNAVAILABLE_REASONS,
    available_image,
    error_kind,
    experiment_url,
    open_listed,
    open_target,
    read_experiment,
    unavailable_reason,
    whole_text,
)
from optimus_target_support import (
    NEWER,
    OLDER,
    RECORDED_NOTE,
    ExperimentSpec,
    OptimusTarget,
    build_target,
    observable_state,
    one_run,
    sha256,
)

MISSING = [{"kind": "not_judged", "target": "glow"}, {"kind": "analyst_not_configured", "target": None}]


def test_every_slot_shows_its_own_image_across_replicas_that_repeat_node_and_output_indices(
    client: TestClient, tmp_path: Path
) -> None:
    target = multi_output_target(tmp_path)

    outputs = outputs_of(client, target)

    assert [identity_of(output) for output in outputs] == IDENTITIES
    assert [output["result"] for output in outputs] == ["scored"] * 6
    assert shown(client, outputs) == own_images(OLDER, 1, {})
    assert len({url["image"]["url"] for url in outputs}) == 6


def test_a_missing_slot_stays_an_explained_entry_between_verified_neighbors(
    client: TestClient, tmp_path: Path
) -> None:
    target = multi_output_target(tmp_path)
    manifest = manifest_of(target, OLDER, 1)
    gap = manifest["replicas"][0]["outputs"][1]
    gap.update(status="missing", file=None, sha256=None, decoded=False, width=None, height=None, scores=None)
    target.write_manifest(OLDER, 1, manifest)

    outputs = outputs_of(client, target)

    assert [identity_of(output) for output in outputs] == IDENTITIES
    assert outputs[1]["result"] == "missing"
    assert shown(client, outputs) == own_images(OLDER, 1, {IDENTITIES[1]: None})


def test_a_render_failure_without_a_file_is_explained_and_an_evaluator_failure_with_an_image_still_shows_it(
    client: TestClient, tmp_path: Path
) -> None:
    target = multi_output_target(tmp_path)
    manifest = manifest_of(target, OLDER, 1)
    first, second, *_ = manifest["replicas"][0]["outputs"]
    first.update(status="render_failed", file=None, sha256=None, decoded=False, scores=None)
    second.update(status="evaluator_failed_with_image", scores=None)
    target.write_manifest(OLDER, 1, manifest)

    outputs = outputs_of(client, target)

    assert [output["result"] for output in outputs[:2]] == ["render_failed", "evaluator_failed_with_image"]
    assert shown(client, outputs) == own_images(OLDER, 1, {IDENTITIES[0]: None})


def test_a_new_evaluator_label_no_scores_a_failed_check_and_a_zero_score_never_hide_a_safe_slot(
    client: TestClient, tmp_path: Path
) -> None:
    target = multi_output_target(tmp_path, evaluator_kind="a-later-evaluator")
    manifest = manifest_of(target, OLDER, 1)
    slots = manifest["replicas"][0]["outputs"]
    slots[0].update(scores=None)
    slots[1].update(scores={"weighted_blend": 0.0}, checks=[{"name": "detail", "status": "failed"}])
    slots[2].update(checks=[{"name": "detail", "status": "unverified"}])
    manifest["aggregates"] = {}
    target.write_manifest(OLDER, 1, manifest)

    outputs = outputs_of(client, target)

    assert shown(client, outputs) == own_images(OLDER, 1, {})


def remove_file(target: OptimusTarget) -> None:
    (target.output_directory(OLDER, 1) / slot_file(*IDENTITIES[1])).unlink()


def climb_out(target: OptimusTarget) -> None:
    (target.path / "secret.png").write_bytes(OUTSIDE)
    change_slot(target, file="../../../../../../secret.png", sha256=sha256(OUTSIDE))


def name_absolutely(target: OptimusTarget) -> None:
    (target.path / "secret.png").write_bytes(OUTSIDE)
    change_slot(target, file=str(target.path / "secret.png"), sha256=sha256(OUTSIDE))


def link_to_outside(target: OptimusTarget) -> None:
    (target.path.parent / "outside.png").write_bytes(OUTSIDE)
    path = target.output_directory(OLDER, 1) / slot_file(*IDENTITIES[1])
    path.unlink()
    path.symlink_to(target.path.parent / "outside.png")
    change_slot(target, sha256=sha256(OUTSIDE))


def another_digest(target: OptimusTarget) -> None:
    change_slot(target, sha256=sha256(slot_image(OLDER, 1, IDENTITIES[0])))


def change_slot(target: OptimusTarget, **changes: Any) -> None:
    manifest = manifest_of(target, OLDER, 1)
    manifest["replicas"][0]["outputs"][1].update(changes)
    target.write_manifest(OLDER, 1, manifest)


@pytest.mark.parametrize(
    "arrange",
    [
        pytest.param(remove_file, id="a file that is gone"),
        pytest.param(climb_out, id="a path that climbs out of the output directory"),
        pytest.param(name_absolutely, id="an absolute path"),
        pytest.param(link_to_outside, id="a link to a file outside the target"),
        pytest.param(another_digest, id="a digest that is another slot's"),
    ],
)
def test_one_damaged_slot_is_isolated_without_hiding_or_changing_a_neighbor_and_nothing_outside_is_served(
    client: TestClient, tmp_path: Path, arrange: Callable[[OptimusTarget], None]
) -> None:
    target = multi_output_target(tmp_path)
    arrange(target)

    outputs = outputs_of(client, target)

    assert shown(client, outputs) == own_images(OLDER, 1, {IDENTITIES[1]: None})
    text = whole_text(outputs)
    assert all(name not in text for name in ("secret.png", "outside.png", str(tmp_path)))


def identity_of_another_run(manifest: dict[str, Any]) -> None:
    manifest["replicas"][0]["outputs"][1]["identity"]["run_id"] = "exp-002"


def identity_of_another_replica(manifest: dict[str, Any]) -> None:
    manifest["replicas"][0]["outputs"][1]["identity"]["replica_index"] = 1


def identity_stated_twice(manifest: dict[str, Any]) -> None:
    slots = manifest["replicas"][0]["outputs"]
    slots[1]["identity"] = dict(slots[0]["identity"])


def repeated_replica_index(manifest: dict[str, Any]) -> None:
    manifest["replicas"][1]["replica_index"] = 0


@pytest.mark.parametrize(
    "arrange",
    [
        pytest.param(identity_of_another_run, id="an output identity that disagrees with its manifest"),
        pytest.param(identity_of_another_replica, id="an output identity of another replica"),
        pytest.param(identity_stated_twice, id="one identity stated twice"),
        pytest.param(repeated_replica_index, id="a repeated replica index"),
    ],
)
def test_a_manifest_that_contradicts_itself_is_not_trusted_and_shows_no_output(
    client: TestClient, tmp_path: Path, arrange: Callable[[dict[str, Any]], None]
) -> None:
    target = multi_output_target(tmp_path)
    manifest = manifest_of(target, OLDER, 1)
    arrange(manifest)
    target.write_manifest(OLDER, 1, manifest)
    runs = open_listed(client, target)

    detail = read_experiment(client, runs, target.experiment(OLDER, 1), target).json()

    assert unavailable_reason(detail) in {"identity_mismatch", "unsupported_layout"}
    assert detail["outputs"] == []


def test_a_record_that_names_no_output_location_shows_no_output_and_no_neighbor_run_is_guessed(
    client: TestClient, tmp_path: Path
) -> None:
    target = build_target(
        tmp_path / "target", {OLDER: [ExperimentSpec(1, record_output=False)], NEWER: [ExperimentSpec(1)]}
    )
    lay_out(target, OLDER, 1)
    lay_out(target, NEWER, 1)
    runs = open_listed(client, target)

    detail = read_experiment(client, runs, target.experiment(OLDER, 1), target).json()

    assert unavailable_reason(detail) == "not_recorded"
    assert all(output["image"]["status"] == "unavailable" for output in detail["outputs"])


def test_two_runs_that_repeat_an_experiment_id_each_show_only_their_own_slots(
    client: TestClient, tmp_path: Path
) -> None:
    target = build_target(tmp_path / "target", {OLDER: [ExperimentSpec(1)], NEWER: [ExperimentSpec(1)]})
    lay_out(target, OLDER, 1)
    lay_out(target, NEWER, 1)

    runs = open_listed(client, target)
    older = shown(client, outputs_in(client, runs, target, OLDER, 1))
    newer = shown(client, outputs_in(client, runs, target, NEWER, 1))

    assert older == own_images(OLDER, 1, {})
    assert newer == own_images(NEWER, 1, {})
    assert set(older.values()).isdisjoint(newer.values())


def test_a_slot_that_stops_verifying_after_the_detail_was_read_answers_not_found_and_never_another_slots_bytes(
    client: TestClient, tmp_path: Path
) -> None:
    target = multi_output_target(tmp_path)
    outputs = outputs_of(client, target)
    path = target.output_directory(OLDER, 1) / slot_file(*IDENTITIES[1])
    path.write_bytes(slot_image(OLDER, 1, IDENTITIES[0]))

    stale = client.get(outputs[1]["image"]["url"])
    neighbor = client.get(outputs[0]["image"]["url"])

    assert stale.status_code == 404
    assert error_kind(stale) == "output_not_found"
    assert neighbor.content == slot_image(OLDER, 1, IDENTITIES[0])


def test_a_record_with_one_slot_keeps_its_image_and_link_and_carries_the_same_image_as_its_only_output(
    client: TestClient, tmp_path: Path
) -> None:
    target = one_run(tmp_path / "target", ExperimentSpec(1))
    runs = open_listed(client, target)

    detail = read_experiment(client, runs, target.experiment(OLDER, 1), target).json()

    assert available_image(client, detail) == target.experiment(OLDER, 1).image
    assert len(detail["outputs"]) == 1
    assert detail["outputs"][0]["image"] == detail["image"]
    assert (detail["outputs"][0]["replica"], detail["outputs"][0]["node"], detail["outputs"][0]["index"]) == (0, "9", 0)
    assert detail["outputs"][0]["result"] == "scored"


def test_browsing_every_slot_reads_only_and_carries_the_recorded_manifest_prose_and_output_error(
    client: TestClient, tmp_path: Path
) -> None:
    target = multi_output_target(tmp_path)
    manifest = manifest_of(target, OLDER, 1)
    manifest["prose"] = {
        "note": f"{RECORDED_NOTE}-prose",
        "diagnostic": {"detail": "recorded diagnostic for /home/model/unit"},
        "failure": {"message": "recorded failure message", "node_id": "7"},
        "outputs": {"replica-0/9-0": "recorded output error"},
    }
    manifest["state"] = "failed"
    manifest["failure"] = {"phase": "runtime", "code": "node_error"}
    target.write_manifest(OLDER, 1, manifest)
    before = observable_state(target.path)
    assert open_target(client, target).status_code == 200
    run = client.get(RUNS).json()["runs"][0]

    detail = client.get(experiment_url(run, target.experiment(OLDER, 1).commit)).json()
    shown(client, detail["outputs"])

    assert observable_state(target.path) == before
    text = json.dumps(detail)
    for recorded in (
        f"{RECORDED_NOTE}-prose",
        "recorded diagnostic for /home/model/unit",
        "recorded failure message",
        "recorded output error",
    ):
        assert recorded in text
    assert str(tmp_path) not in text
    assert set(UNAVAILABLE_REASONS) >= {
        output["image"].get("reason") for output in detail["outputs"] if output["image"]["status"] == "unavailable"
    }


def test_a_slot_with_no_image_still_carries_the_scores_checks_detections_and_error_the_manifest_records(
    client: TestClient, tmp_path: Path
) -> None:
    target = multi_output_target(tmp_path)
    manifest = manifest_of(target, OLDER, 1)
    first, second, *_ = manifest["replicas"][0]["outputs"]
    first.update(
        status="evaluator_failed_without_image",
        file=None,
        sha256=None,
        decoded=False,
        scores={"weighted_blend": 0.25},
        checks=[{"name": "detail check", "status": "unverified", "reason": "analyst_not_configured"}],
        detections={"hand <box>": "present", "face": "absent", "glow": "not_judged"},
        missing_evidence=MISSING,
    )
    second.update(scores=None, checks=[])
    manifest["prose"] = {"outputs": {"replica-0/9-0": "recorded output error"}}
    target.write_manifest(OLDER, 1, manifest)

    outputs = outputs_of(client, target)

    assert outputs[0]["image"]["status"] == "unavailable"
    assert outputs[0]["evidence"] == {
        "scores": {"weighted_blend": 0.25},
        "checks": [{"name": "detail check", "status": "unverified", "reason": "analyst_not_configured"}],
        "detections": {"hand <box>": "present", "face": "absent", "glow": "not_judged"},
        "missing_evidence": MISSING,
        "error": "recorded output error",
    }
    assert outputs[1]["evidence"] == {
        "scores": None,
        "checks": [],
        "detections": None,
        "missing_evidence": None,
        "error": None,
    }


def test_replicas_sharing_a_node_and_index_each_carry_their_own_recorded_error(
    client: TestClient, tmp_path: Path
) -> None:
    target = multi_output_target(tmp_path)
    manifest = manifest_of(target, OLDER, 1)
    manifest["prose"] = {
        "outputs": {
            "replica-0/9-0": "error of replica zero",
            "replica-1/9-0": "error of replica one",
            "9-0": "an entry keyed without its replica",
        }
    }
    target.write_manifest(OLDER, 1, manifest)

    errors = {identity_of(output): output["evidence"]["error"] for output in outputs_of(client, target)}

    assert errors == {
        (0, "9", 0): "error of replica zero",
        (0, "9", 1): None,
        (0, "12", 0): None,
        (1, "9", 0): "error of replica one",
        (1, "9", 1): None,
        (1, "12", 0): None,
    }
