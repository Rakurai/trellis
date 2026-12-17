"""Shared builders and readers for the external experiment output slot tests (slice #244)."""

import shutil
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from browse_support import available_image, open_listed, read_experiment, unavailable_reason
from optimus_target_support import OLDER, ExperimentSpec, OptimusTarget, one_run, png_for, sha256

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
