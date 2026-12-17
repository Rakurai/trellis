"""Regression coverage for corrupt neighbors that report a verified slot's own replica, node and output index, and for
the record-level `image` of a multi-slot record (slice #244 rework, S3.2, R4).

A slot whose identity names another experiment or replica is unavailable, yet the entry is listed under the replica it
sits in and the node and output index it states, so it can share all three with a sound sibling. The sibling stays
available and its link serves its own bytes; the corrupt entry stays unavailable and never serves anything. A multi-slot
record's single `image` is unavailable (`unsupported_layout`) and its old singular route refuses, so neither is an
ambiguous first result.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_experiment_outputs import (
    IDENTITIES,
    identity_of,
    manifest_of,
    multi_output_target,
    served,
    slot_image,
)

from browse_support import RUNS, error_kind, open_listed, read_experiment, unavailable_reason
from optimus_target_support import OLDER, OptimusTarget


def collide_with_other_experiment(target: OptimusTarget) -> None:
    manifest = manifest_of(target, OLDER, 1)
    manifest["replicas"][0]["outputs"][1]["identity"] = {
        "run_id": "exp-002",
        "replica_index": 0,
        "node_id": "9",
        "output_index": 0,
    }
    target.write_manifest(OLDER, 1, manifest)


def collide_with_other_replica(target: OptimusTarget) -> None:
    manifest = manifest_of(target, OLDER, 1)
    manifest["replicas"][0]["outputs"][1]["identity"] = {
        "run_id": "exp-001",
        "replica_index": 1,
        "node_id": "9",
        "output_index": 0,
    }
    target.write_manifest(OLDER, 1, manifest)


def corrupt_first_of_the_pair(target: OptimusTarget) -> None:
    """The corrupt slot comes before its sound sibling, so the order of the two decides nothing."""
    manifest = manifest_of(target, OLDER, 1)
    manifest["replicas"][0]["outputs"][0]["identity"] = {
        "run_id": "exp-002",
        "replica_index": 0,
        "node_id": "9",
        "output_index": 1,
    }
    target.write_manifest(OLDER, 1, manifest)


@pytest.mark.parametrize(
    "arrange",
    [
        pytest.param(collide_with_other_experiment, id="a neighbor that states another experiment"),
        pytest.param(collide_with_other_replica, id="a neighbor that states another replica"),
    ],
)
def test_a_verified_slot_keeps_its_link_and_bytes_beside_a_corrupt_neighbor_that_reports_the_same_key(
    client: TestClient, tmp_path: Path, arrange: Callable[[OptimusTarget], None]
) -> None:
    target = multi_output_target(tmp_path)
    arrange(target)
    runs = open_listed(client, target)

    outputs = read_experiment(client, runs, target.experiment(OLDER, 1), target).json()["outputs"]

    sound, corrupt = outputs[0], outputs[1]
    assert identity_of(sound) == identity_of(corrupt) == IDENTITIES[0]
    assert served(client, sound) == slot_image(OLDER, 1, IDENTITIES[0])
    assert served(client, corrupt) is None
    assert unavailable_reason(corrupt) == "identity_mismatch"
    assert [served(client, output) for output in outputs[2:]] == [slot_image(OLDER, 1, i) for i in IDENTITIES[2:]]


def test_the_order_of_a_sound_slot_and_its_corrupt_namesake_does_not_decide_which_is_served(
    client: TestClient, tmp_path: Path
) -> None:
    target = multi_output_target(tmp_path)
    corrupt_first_of_the_pair(target)
    runs = open_listed(client, target)

    outputs = read_experiment(client, runs, target.experiment(OLDER, 1), target).json()["outputs"]

    assert [served(client, output) for output in outputs[:2]] == [None, slot_image(OLDER, 1, IDENTITIES[1])]


def test_a_link_that_only_corrupt_slots_share_answers_not_found_and_serves_no_neighbor(
    client: TestClient, tmp_path: Path
) -> None:
    target = multi_output_target(tmp_path)
    manifest = manifest_of(target, OLDER, 1)
    slots = manifest["replicas"][0]["outputs"]
    slots[1]["identity"] = dict(slots[0]["identity"])
    target.write_manifest(OLDER, 1, manifest)
    runs = open_listed(client, target)
    detail = read_experiment(client, runs, target.experiment(OLDER, 1), target).json()
    base = f"{RUNS}/{detail['run']['id']}/experiments/{detail['commit']}"

    stated_twice = client.get(f"{base}/outputs/0/9/0/image")

    assert stated_twice.status_code == 404
    assert error_kind(stated_twice) == "output_not_found"
    assert client.get(f"{base}/outputs/0/12/0/image").content == slot_image(OLDER, 1, IDENTITIES[2])


@pytest.mark.parametrize(
    "arrange",
    [
        pytest.param(lambda target: None, id="sound slots"),
        pytest.param(collide_with_other_experiment, id="a corrupt slot that shares a sound slot's key"),
    ],
)
def test_a_record_with_several_slots_has_no_single_image_and_its_singular_route_refuses(
    client: TestClient, tmp_path: Path, arrange: Callable[[OptimusTarget], None]
) -> None:
    target = multi_output_target(tmp_path)
    arrange(target)
    runs = open_listed(client, target)
    detail: dict[str, Any] = read_experiment(client, runs, target.experiment(OLDER, 1), target).json()

    singular = client.get(f"{RUNS}/{detail['run']['id']}/experiments/{detail['commit']}/image")

    assert unavailable_reason(detail) == "unsupported_layout"
    assert "url" not in detail["image"]
    assert singular.status_code == 404
    assert error_kind(singular) == "output_not_found"
    assert singular.content != slot_image(OLDER, 1, IDENTITIES[0])
