"""A retained result the evaluator did not judge, or judged on a scale Trellis does not know, may still be chosen
(slice #256, S6.1), through real routes and real Git. Every required check is unverified there, and each is a warning
beside the retained image and slot status, never a reason to refuse. No real render.
"""

import json
from typing import Any

import pytest

from attempt_support import approve, await_complete, check, config_with
from baseline_support import BaselineProject, SubstituteEngine, open_studio
from conftest import git
from main_support import EVIDENCE_RECORD, accept, attempt_image, blob, review_of, revision_commits, sha256
from qualification_support import at_least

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
def test_an_unjudged_or_unfamiliar_result_is_acceptable_with_its_retained_image_and_unverified_warnings(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    outputs: list[dict[str, Any]],
    aggregates: dict[str, float] | None,
    kind: str,
    status: str,
) -> None:
    engine.report(outputs=outputs, aggregates=aggregates, evaluator_kind=kind)
    version = baseline.commit(config_with(check("floor", "aesthetic", at_least(0.5))))
    with open_studio(baseline.path, engine) as studio:
        attempt_id = str(approve(studio, version).json()["attempt_id"])
        engine.await_launches(1)
        engine.release_render()
        await_complete(studio, attempt_id)
        retained = attempt_image(baseline.path, attempt_id).read_bytes()

        review = review_of(studio, attempt_id).json()

        assert review["offer"] == {"kind": "acceptable"}
        evidence = review["evidence"]
        assert [v["verdict"] for v in evidence["verdicts"]] == ["unverified"]
        (warning,) = evidence["warnings"]
        assert (warning["kind"], warning["check_id"], warning["slot_id"], warning["cause"]) == (
            "check_unverified",
            "floor",
            "output-1",
            "missing_evidence",
        )
        assert "Floor" in warning["message"] and "Output 1" in warning["message"]
        assert evidence["slots"][0]["status"] == status and evidence["slots"][0]["image"]["kind"] == "available"

        response = accept(studio, attempt_id, str(evidence["review_token"]))

        assert response.status_code == 200
        revision = response.json()
        assert studio.get(f"{REVISIONS}/1").json() == revision
    tip = git(baseline.path, "rev-parse", "refs/heads/main")
    (output,) = json.loads(blob(baseline.path, tip, EVIDENCE_RECORD))["outputs"]
    assert output["status"] == status and output["image"]["sha256"] == sha256(retained)
    assert revision["verdicts"] == evidence["verdicts"]
    assert len(revision_commits(baseline.path)) == 1
    assert engine.launch_count() == 1
