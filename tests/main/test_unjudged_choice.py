"""A retained result the evaluator did not judge, or judged on a scale Trellis does not know, may still be chosen
(slice #256, S6.1), through real routes and real Git. The engine's own unverified checks are warnings beside the
retained image and slot status, never a reason to refuse. No real render.
"""

import json
from typing import Any

import pytest

from attempt_support import approve, await_complete, check, config_with
from baseline_support import BaselineProject, SubstituteEngine, open_studio
from conftest import git
from main_support import EVIDENCE_RECORD, accept, attempt_image, blob, review_of, revision_commits, sha256

REVISIONS = "/api/project/main/revisions"
CASES = [
    pytest.param(
        [{"status": "evaluator_failed_with_image"}], {}, "pipeline", "evaluation_failed_with_image", id="unjudged"
    ),
    pytest.param(
        [{"status": "scored", "scores": {"aesthetic": 0.9}}], None, "clip-aesthetic-9", "scored", id="unfamiliar"
    ),
]


@pytest.mark.parametrize(("outputs", "aggregates", "kind", "status"), CASES)
def test_an_unjudged_or_unfamiliar_result_is_acceptable_with_its_retained_image_and_the_engines_unverified_checks(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    outputs: list[dict[str, Any]],
    aggregates: dict[str, float] | None,
    kind: str,
    status: str,
) -> None:
    outputs = [{**output, "checks": {"required.hat": "unverified"}} for output in outputs]
    engine.report(outputs=outputs, aggregates=aggregates, evaluator_kind=kind)
    version = baseline.commit(config_with(check("floor", "aesthetic")))
    with open_studio(baseline.path, engine) as studio:
        attempt_id = str(approve(studio, version).json()["attempt_id"])
        engine.await_launches(1)
        engine.release_render()
        await_complete(studio, attempt_id)
        retained = attempt_image(baseline.path, attempt_id).read_bytes()

        review = review_of(studio, attempt_id).json()

        assert review["offer"] == {"kind": "acceptable"}
        evidence = review["evidence"]
        (warning,) = evidence["warnings"]
        assert (warning["kind"], warning["check"], warning["slot_id"]) == (
            "check_unverified",
            "required.hat",
            "output-1",
        )
        assert "required.hat" in warning["message"] and "Output 1" in warning["message"]
        assert evidence["slots"][0]["status"] == status and evidence["slots"][0]["image"]["kind"] == "available"

        response = accept(studio, attempt_id, str(evidence["review_token"]))

        assert response.status_code == 200
        revision = response.json()
        assert studio.get(f"{REVISIONS}/1").json() == revision
    tip = git(baseline.path, "rev-parse", "refs/heads/main")
    (output,) = json.loads(blob(baseline.path, tip, EVIDENCE_RECORD))["outputs"]
    assert output["status"] == status and output["image"]["sha256"] == sha256(retained)
    assert [c["status"] for c in revision["outputs"][0]["checks"]] == ["unverified"]
    assert len(revision_commits(baseline.path)) == 1
    assert engine.launch_count() == 1
