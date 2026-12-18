"""The record-level `image` of a multi-slot record (slice #244 rework, S3.2, R4).

A multi-slot record's single `image` is unavailable (`unsupported_layout`) and its old singular route refuses, so
neither is an ambiguous first result. Each slot is read through its own link.
"""

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from browse_output_support import IDENTITIES, multi_output_target, slot_image
from browse_support import RUNS, error_kind, open_listed, read_experiment, unavailable_reason
from optimus_target_support import OLDER


def test_a_record_with_several_slots_has_no_single_image_and_its_singular_route_refuses(
    client: TestClient, tmp_path: Path
) -> None:
    target = multi_output_target(tmp_path)
    runs = open_listed(client, target)
    detail: dict[str, Any] = read_experiment(client, runs, target.experiment(OLDER, 1), target).json()

    singular = client.get(f"{RUNS}/{detail['run']['id']}/experiments/{detail['commit']}/image")

    assert unavailable_reason(detail) == "unsupported_layout"
    assert "url" not in detail["image"]
    assert singular.status_code == 404
    assert error_kind(singular) == "output_not_found"
    assert singular.content != slot_image(OLDER, 1, IDENTITIES[0])
