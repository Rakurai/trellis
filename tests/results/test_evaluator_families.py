"""Standalone results across evaluator versions, through real routes with the substitute engine as a separate process
(slice #239, S2.1 and S2.3, R4 and R6).

Wire contract (Pydantic owns it; the generated OpenAPI document and TypeScript types are regenerated, never edited).
A complete result's `evidence` is a discriminated value on `kind`:

- `placeholder` (unchanged): the manifest's evaluator kind is `stub`. Every check is unverified.
- `unrecorded` (unchanged): the record holds no evaluator kind.
- `measured`: the kind is `pipeline` and at least one output is `scored`. Checks are judged as they are for any scores,
  so a low score or a failed check is a verdict beside the image, never a reason to hide it.
- `unjudged`: the kind is `pipeline` and no output is `scored`. Each retained image stays with the slot status
  `evaluation_failed_with_image`; nothing is scored and no check passes. It is distinct from `placeholder`.
- `unfamiliar`: any other kind. Scores and images are shown; the scale is unknown, so every check is unverified.
  (A design choice within the approved revision, flagged for the lead in the handoff.)

A result with any of these ends `complete`, never `interrupted`. The producer's recorded prose and failure message are
the attempt's `error_details`, in the attempt view and in what the project keeps; its host paths are in neither.
"""

import hashlib
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from attempt_support import (
    approve,
    check,
    config_with,
    record_of,
    view,
)
from baseline_support import BaselineProject, SubstituteEngine, open_studio, wait_until
from fork_support import finish_attempt, post_fork
from qualification_support import at_least
from substitute_engine import DIAGNOSTIC


def complete(studio: TestClient, engine: SubstituteEngine, version: str) -> dict[str, Any]:
    attempt_id = approve(studio, version).json()["attempt_id"]
    engine.await_launches(1)
    engine.release_render()
    # Wait for any end, so a result the reader refuses fails the state assertion at once instead of timing out.
    wait_until(lambda: view(studio, attempt_id).get("state") != "running", "the attempt to end")
    return view(studio, attempt_id)


def image_bytes(studio: TestClient, shown: dict[str, Any], position: int = 0) -> bytes:
    response = studio.get(shown["result"]["slots"][position]["image"]["url"])
    assert response.status_code == 200
    return response.content


def test_a_scored_pipeline_result_keeps_its_image_and_a_low_score_is_a_failed_verdict_beside_it(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(outputs=[{"status": "scored", "scores": {"aesthetic": 0.1}}], evaluator_kind="pipeline")
    version = baseline.commit(config_with(check("floor", "aesthetic", at_least(0.5))))
    with open_studio(baseline.path, engine) as studio:
        shown = complete(studio, engine, version)
        assert shown.get("state") == "complete"
        kept = image_bytes(studio, shown)

    result = shown["result"]
    assert result["evidence"] == {"kind": "measured"}
    assert result["slots"][0]["status"] == "scored"
    assert result["slots"][0]["scores"] == {"aesthetic": 0.1}
    assert [(v["check_id"], v["verdict"]) for v in result["verdicts"]] == [("floor", "failed")]
    assert kept.startswith(b"\x89PNG")


def test_an_unfamiliar_evaluator_shows_its_scores_and_image_and_claims_no_verdict(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(outputs=[{"status": "scored", "scores": {"aesthetic": 0.9}}], evaluator_kind="clip-aesthetic-9")
    version = baseline.commit(config_with(check("floor", "aesthetic", at_least(0.5))))
    with open_studio(baseline.path, engine) as studio:
        shown = complete(studio, engine, version)
        assert shown.get("state") == "complete"
        kept = image_bytes(studio, shown)

    result = shown["result"]
    assert result["evidence"] == {"kind": "unfamiliar"}
    assert result["slots"][0]["scores"] == {"aesthetic": 0.9}
    assert [(v["check_id"], v["verdict"]) for v in result["verdicts"]] == [("floor", "unverified")]
    assert kept.startswith(b"\x89PNG")


def test_an_unjudged_pipeline_result_keeps_its_image_apart_from_both_scored_and_placeholder_evidence(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(outputs=[{"status": "evaluator_failed_with_image"}], aggregates={}, evaluator_kind="pipeline")
    version = baseline.commit(config_with(check("floor", "aesthetic", at_least(0.5))))
    with open_studio(baseline.path, engine) as studio:
        shown = complete(studio, engine, version)
        assert shown.get("state") == "complete"
        kept = image_bytes(studio, shown)
        text = json.dumps(shown)

    result = shown["result"]
    assert result["evidence"] == {"kind": "unjudged"}
    assert result["slots"][0]["status"] == "evaluation_failed_with_image"
    assert [(v["check_id"], v["verdict"]) for v in result["verdicts"]] == [("floor", "unverified")]
    assert kept.startswith(b"\x89PNG")
    assert shown["error_details"] == {
        "state": "recorded",
        "phase": None,
        "code": None,
        "message": None,
        "node_id": None,
        "prose": {"failure": DIAGNOSTIC},
    }
    assert str(baseline.path) not in text


def test_a_reopened_prior_project_serves_the_same_result_image_and_fork_without_rewriting_or_launching(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    """Protection: passes before the slice and must keep passing (S2.3). The prior result is the old stub kind."""
    version = baseline.commit(config_with(check("floor", "aesthetic", at_least(0.5))))
    with open_studio(baseline.path, engine) as first:
        attempt_id = finish_attempt(first, engine, version)
        before = view(first, attempt_id)
        original = image_bytes(first, before)
    record = record_of(baseline, attempt_id)
    stored = record.read_bytes()
    launches = engine.launch_count()

    with open_studio(baseline.path, engine) as reopened:
        after = view(reopened, attempt_id)
        reopened_image = image_bytes(reopened, after)
        forked = post_fork(reopened, "request-replay-0001", attempt_id)

    assert after == before
    assert hashlib.sha256(reopened_image).digest() == hashlib.sha256(original).digest()
    assert record.read_bytes() == stored
    assert engine.launch_count() == launches
    assert after["result"]["evidence"] == {"kind": "placeholder"}
    assert forked.status_code == 200
    assert forked.json()["origin"]["attempt_id"] == attempt_id


@pytest.mark.parametrize("kind", ["pipeline", "clip-aesthetic-9"])
def test_a_new_kind_is_retained_with_the_result_and_reads_the_same_after_a_restart(
    baseline: BaselineProject, engine: SubstituteEngine, kind: str
) -> None:
    engine.report(outputs=[{"status": "scored", "scores": {"aesthetic": 0.7}}], evaluator_kind=kind)
    version = baseline.commit(config_with(check("floor", "aesthetic", at_least(0.5))))
    with open_studio(baseline.path, engine) as first:
        before = complete(first, engine, version)
        assert before.get("state") == "complete"
    with open_studio(baseline.path, engine) as reopened:
        after = view(reopened, before["attempt_id"])

    assert before["state"] == "complete"
    assert json.loads(record_of(baseline, before["attempt_id"]).read_text())["result"]["evaluator_kind"] == kind
    assert after == before
