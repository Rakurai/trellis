"""Every retained output of an external experiment, each verified alone (slice #244, S3.1 and S3.2, R4 and R6).

Real routes and real Git on a disposable target built in the producer's layout. The wire contract these tests fix,
in addition to `browse_support`'s; anything else is the implementor's choice:

- An experiment's detail gains `outputs`, one entry per output slot of its manifest, replica by replica in the
  manifest's order: `{"replica": int, "node": str, "index": int, "result": str, "image": <image>}`. `result` is the
  producer's status label as stated (`scored`, `render_failed`, `evaluator_failed_with_image`,
  `evaluator_failed_without_image`, `missing`) and `image` has the shape `browse_support` documents for the record's
  image, each available one with its own `url`. A slot the producer states as `missing`, or whose file is absent, is
  an entry with an unavailable image and the same words an unavailable record gets; it is not left out.
- Each slot is verified on its own: its identity must state this experiment and the replica it sits in, appear once
  in that replica, and name a file inside the experiment's directory whose digest is the manifest's and that is a
  PNG. A slot that fails is unavailable and never changes another slot. Evaluator label, scores, checks and the
  evaluator-side status never decide a slot's availability.
- A record whose location, manifest or enclosing structure cannot be trusted at all (no recorded location, an
  unreadable or unsupported manifest, a manifest of another experiment, a repeated replica index) stays visible with
  its unavailable `image` and has no available output.
- A record with exactly one output slot keeps its `image` and the link in it unchanged, and its single `outputs`
  entry carries the same image. For a record with several slots, `image` is not read by these tests.
- The bytes behind an output's url are verified again on that read: a slot that no longer verifies answers 404
  `output_not_found` and never another slot's bytes.
"""

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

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
    PRIVATE_NOTE,
    ExperimentSpec,
    OptimusTarget,
    build_target,
    observable_state,
    one_run,
    png_for,
    sha256,
)

IDENTITIES = [(0, "9", 0), (0, "9", 1), (0, "12", 0), (1, "9", 0), (1, "9", 1), (1, "12", 0)]
"""Two replicas that repeat the same node and output indices, as a producer's do."""
OUTSIDE = png_for("outside-the-output-directory", 0)


def slot_file(replica: int, node: str, index: int) -> str:
    return f"outputs/replica-{replica}/{node}-{index}/ComfyUI_00001_.png"


def slot_image(run: str, number: int, identity: tuple[int, str, int]) -> bytes:
    """A valid PNG for one slot of one experiment; its pixels differ for every (run, experiment, slot)."""
    replica, node, index = identity
    return png_for(f"{run}/exp-{number:03d}/{replica}/{node}", index)


def slot_record(run: str, number: int, identity: tuple[int, str, int], **changes: Any) -> dict[str, Any]:
    replica, node, index = identity
    image = slot_image(run, number, identity)
    record: dict[str, Any] = {
        "identity": {"run_id": f"exp-{number:03d}", "replica_index": replica, "node_id": node, "output_index": index},
        "status": "scored",
        "file": slot_file(*identity),
        "sha256": sha256(image),
        "decoded": True,
        "width": 8,
        "height": 8,
        "scores": {"weighted_blend": 0.5},
        "checks": [],
    }
    return record | changes


def lay_out(
    target: OptimusTarget, run: str, number: int, identities: list[tuple[int, str, int]] = IDENTITIES
) -> list[dict[str, Any]]:
    """Replace one experiment's single output with a slot per identity, each with its own file; returns the records."""
    directory = target.output_directory(run, number)
    shutil.rmtree(directory / "outputs")
    records = []
    for identity in identities:
        path = directory / slot_file(*identity)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(slot_image(run, number, identity))
        records.append(slot_record(run, number, identity))
    write_records(target, run, number, records)
    return records


def manifest_of(target: OptimusTarget, run: str, number: int) -> dict[str, Any]:
    manifest: dict[str, Any] = target.read_manifest(run, number)
    return manifest


def write_records(target: OptimusTarget, run: str, number: int, records: list[dict[str, Any]]) -> None:
    """Group `records` into replicas by the replica their identity states, in order."""
    manifest = manifest_of(target, run, number)
    replicas: dict[int, list[dict[str, Any]]] = {}
    for record in records:
        replicas.setdefault(record["identity"]["replica_index"], []).append(record)
    manifest["replicas"] = [
        {"replica_index": index, "seeds": {"3": index}, "outputs": outputs} for index, outputs in replicas.items()
    ]
    target.write_manifest(run, number, manifest)


def multi_output_target(tmp_path: Path, **spec: Any) -> OptimusTarget:
    target = one_run(tmp_path / "target", ExperimentSpec(1, **spec))
    lay_out(target, OLDER, 1)
    return target


def outputs_of(client: TestClient, target: OptimusTarget, run: str = OLDER, number: int = 1) -> list[dict[str, Any]]:
    return outputs_in(client, open_listed(client, target), target, run, number)


def outputs_in(
    client: TestClient, runs: dict[str, dict[str, object]], target: OptimusTarget, run: str, number: int
) -> list[dict[str, Any]]:
    """The outputs of one experiment on an already opened target (a target opens once per session)."""
    response = read_experiment(client, runs, target.experiment(run, number), target)
    assert response.status_code == 200, response.text
    return list(response.json()["outputs"])


def identity_of(output: dict[str, Any]) -> tuple[int, str, int]:
    return (output["replica"], output["node"], output["index"])


def served(client: TestClient, output: dict[str, Any]) -> bytes | None:
    """The bytes an output shows, or None when it is unavailable."""
    if output["image"]["status"] == "unavailable":
        unavailable_reason(output)
        return None
    return available_image(client, output)


def shown(client: TestClient, outputs: list[dict[str, Any]]) -> dict[tuple[int, str, int], bytes | None]:
    return {identity_of(output): served(client, output) for output in outputs}


def own_images(run: str, number: int, damaged: dict[tuple[int, str, int], bytes | None]) -> dict[Any, bytes | None]:
    return {i: damaged[i] if i in damaged else slot_image(run, number, i) for i in IDENTITIES}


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


def link_to_a_neighbor(target: OptimusTarget) -> None:
    """A link that stays inside the directory still tells the slot's file to be its neighbor's."""
    path = target.output_directory(OLDER, 1) / slot_file(*IDENTITIES[1])
    path.unlink()
    path.symlink_to(target.output_directory(OLDER, 1) / slot_file(*IDENTITIES[0]))


def another_digest(target: OptimusTarget) -> None:
    change_slot(target, sha256=sha256(slot_image(OLDER, 1, IDENTITIES[0])))


def another_experiment(target: OptimusTarget) -> None:
    manifest = manifest_of(target, OLDER, 1)
    manifest["replicas"][0]["outputs"][1]["identity"]["run_id"] = "exp-002"
    target.write_manifest(OLDER, 1, manifest)


def another_replica(target: OptimusTarget) -> None:
    manifest = manifest_of(target, OLDER, 1)
    manifest["replicas"][0]["outputs"][1]["identity"]["replica_index"] = 1
    target.write_manifest(OLDER, 1, manifest)


def not_a_png(target: OptimusTarget) -> None:
    content = b"CANARY-NOT-AN-IMAGE"
    (target.output_directory(OLDER, 1) / slot_file(*IDENTITIES[1])).write_bytes(content)
    change_slot(target, sha256=sha256(content))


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
        pytest.param(link_to_a_neighbor, id="a link to a neighbor's file, whose digest is not its own"),
        pytest.param(another_digest, id="a digest that is another slot's"),
        pytest.param(another_experiment, id="an identity of another experiment"),
        pytest.param(another_replica, id="an identity of another replica"),
        pytest.param(not_a_png, id="bytes that match the digest but are not an image"),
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
    assert all(name not in text for name in ("secret.png", "outside.png", "CANARY", str(tmp_path)))


def test_an_identity_stated_twice_in_a_replica_is_ambiguous_for_both_slots_and_leaves_the_others_alone(
    client: TestClient, tmp_path: Path
) -> None:
    """Supersedes `test_a_manifest_that_holds_other_than_one_output_is_an_unsupported_layout`, whose duplicated
    identity now isolates its slots instead of refusing the record."""
    target = multi_output_target(tmp_path)
    manifest = manifest_of(target, OLDER, 1)
    slots = manifest["replicas"][0]["outputs"]
    slots[1]["identity"] = dict(slots[0]["identity"])
    target.write_manifest(OLDER, 1, manifest)

    outputs = outputs_of(client, target)

    # Both entries state the same identity, so they are compared by position, not keyed by identity; an entry never
    # reports an identity the manifest does not state (R4: no inference from position or file name).
    assert [identity_of(output) for output in outputs] == [IDENTITIES[0], IDENTITIES[0], *IDENTITIES[2:]]
    assert [served(client, output) for output in outputs] == [
        None,
        None,
        *(slot_image(OLDER, 1, identity) for identity in IDENTITIES[2:]),
    ]


def test_a_manifest_that_repeats_a_replica_index_is_not_trusted_and_shows_no_output(
    client: TestClient, tmp_path: Path
) -> None:
    target = multi_output_target(tmp_path)
    manifest = manifest_of(target, OLDER, 1)
    manifest["replicas"][1]["replica_index"] = 0
    target.write_manifest(OLDER, 1, manifest)
    runs = open_listed(client, target)

    detail = read_experiment(client, runs, target.experiment(OLDER, 1), target).json()

    assert unavailable_reason(detail) == "unsupported_layout"
    assert all(output["image"]["status"] == "unavailable" for output in detail["outputs"])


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


def test_a_record_that_locates_the_other_runs_directory_shows_none_of_its_slots(
    client: TestClient, tmp_path: Path
) -> None:
    """Both manifests read `exp-001` with valid slots; only the recorded location tells the runs apart."""
    target = build_target(
        tmp_path / "target",
        {OLDER: [ExperimentSpec(1, output_subpath=f"{NEWER}/exp-001")], NEWER: [ExperimentSpec(1)]},
    )
    lay_out(target, OLDER, 1)
    lay_out(target, NEWER, 1)
    runs = open_listed(client, target)

    wrong = read_experiment(client, runs, target.experiment(OLDER, 1), target).json()
    right = read_experiment(client, runs, target.experiment(NEWER, 1), target).json()

    assert unavailable_reason(wrong) == "identity_mismatch"
    assert all(output["image"]["status"] == "unavailable" for output in wrong["outputs"])
    assert shown(client, right["outputs"]) == own_images(NEWER, 1, {})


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


def test_browsing_every_slot_reads_only_and_keeps_producer_text_out_of_the_projection(
    client: TestClient, tmp_path: Path
) -> None:
    target = multi_output_target(tmp_path)
    manifest = manifest_of(target, OLDER, 1)
    manifest["prose"] = {"note": f"{PRIVATE_NOTE}-prose", "diagnostic": "PRODUCER-FREE-TEXT-/home/secret/model"}
    manifest["replicas"][0]["outputs"][0]["error"] = "PRODUCER-FREE-TEXT-output-error"
    target.write_manifest(OLDER, 1, manifest)
    before = observable_state(target.path)
    assert open_target(client, target).status_code == 200
    run = client.get(RUNS).json()["runs"][0]

    detail = client.get(experiment_url(run, target.experiment(OLDER, 1).commit)).json()
    shown(client, detail["outputs"])

    assert observable_state(target.path) == before
    text = json.dumps(detail)
    assert "PRODUCER-FREE-TEXT" not in text and PRIVATE_NOTE not in text and str(tmp_path) not in text
    assert set(UNAVAILABLE_REASONS) >= {
        output["image"].get("reason") for output in detail["outputs"] if output["image"]["status"] == "unavailable"
    }
