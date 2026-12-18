"""One recorded result reads the same through Studio's attempt path and external browsing.

The manifest is the producer's serialized unjudged pipeline run (`engine_shapes`): no analyst configured, so the image
is kept and the whole-output `missing_evidence` entry has a null target. It is read once as an attempt's evaluation
directory and once from the directory an experiment's recorded `output_subpath` names (a repair under `attempt-2`).
"""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from browse_support import available_image, open_listed, read_experiment
from optimus_target_support import OLDER, ExperimentSpec, one_run, sha256
from standalone_support import RUN_ID, SHAPES, read
from trellis_studio.engine_adapter import EvaluationFailed, Finished
from trellis_studio.recorded_evidence import RecordedMissingEvidence

IMAGE = b"\x89PNG\r\n\x1a\nunjudged-example"


def producer_manifest(run_id: str) -> dict[str, object]:
    body: dict[str, object] = json.loads((SHAPES / "manifest.complete-unjudged-pipeline.json").read_text())
    text = json.dumps(body).replace("attempt-0001", run_id)
    body = json.loads(text)
    body["replicas"][0]["outputs"][0]["sha256"] = sha256(IMAGE)  # type: ignore[index]
    return body


def test_an_unjudged_result_keeps_its_image_and_states_its_reason_the_same_way_through_both_readers(
    client: TestClient, tmp_path: Path
) -> None:
    attempt = tmp_path / "run" / "evaluations" / RUN_ID
    (attempt / "outputs/replica-0/9-0").mkdir(parents=True)
    (attempt / "outputs/replica-0/9-0/ComfyUI_00001_.png").write_bytes(IMAGE)
    (attempt / "manifest.json").write_text(json.dumps(producer_manifest(RUN_ID)))
    report = read(tmp_path / "run", 1)

    target = one_run(tmp_path / "target", ExperimentSpec(1, output_subpath=f"{OLDER}/exp-001/attempt-2"))
    directory = target.output_directory(OLDER, 1)
    directory.joinpath("outputs/replica-0/9-0/ComfyUI_00001_.png").write_bytes(IMAGE)
    target.write_manifest(OLDER, 1, producer_manifest("exp-001"))
    runs = open_listed(client, target)
    detail = read_experiment(client, runs, target.experiment(OLDER, 1), target).json()

    assert isinstance(report, Finished)
    (studio,) = report.outputs
    assert isinstance(studio, EvaluationFailed) and studio.image_path is not None
    assert studio.image_path.read_bytes() == available_image(client, detail) == IMAGE
    assert studio.observed is not None
    assert studio.observed.missing_evidence == (RecordedMissingEvidence(kind="analyst_not_configured", target=None),)
    (browsed,) = detail["outputs"]
    assert browsed["evidence"]["missing_evidence"] == [{"kind": "analyst_not_configured", "target": None}]
    assert browsed["evidence"]["checks"] == [
        {"name": "detail", "status": "unverified", "reason": "analyst_not_configured"}
    ]
    assert studio.checks is not None and studio.checks[0].reason == "analyst_not_configured"
