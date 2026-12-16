"""Qualifying a baseline result against its checks (slice #86, R1-R7), through real routes with the substitute engine
as a separate process. The substitute reports numbers and aggregates only, and no detections, as the engine does; every
verdict is Trellis's.

The engine's fixture default scores `aesthetic` 0.8125 and `adherence` 0.5 for its one output unless a test shapes the
report, and any other axis 0.0, as the engine's placeholder scorer does.
The engine supports one output per approval, so the outputs-versus-aggregate cases are in `test_qualification.py`.

Wire contract (Pydantic owns it). A complete attempt's `result` gains:

    verdicts: [{check_id, label, kind: required|optional, scope: per_output|aggregate,
                slot_id: "output-<n>" | null, verdict: passed|failed|unverified}]
    qualification: {qualifies: bool, reasons: [{check_id, label, slot_id | null, cause: failed|missing_evidence}]}

`verdicts` lists checks in declared order, a per-output check once per slot in slot order and an aggregate check once
with a null `slot_id`.
"""

import shutil
from typing import Any

import pytest
from fastapi.testclient import TestClient

from baseline_support import (
    EVALUATION_VERSION,
    BaselineProject,
    SubstituteEngine,
    as_retained_before_evaluator_kinds,
    complete_run_config,
    open_studio,
    wait_until,
)
from test_baseline_approval import approve

ATTEMPT = "/api/project/attempts"


def check(
    id_: str, measure: str, threshold: dict[str, object], *, kind: str = "required", scope: str = "per_output"
) -> dict[str, object]:
    label = id_.capitalize()
    kind = "optional_target" if kind == "optional" else kind
    evidence = "detection" if threshold["kind"] == "detection" else "axis_score"
    return {
        "id": id_,
        "label": label,
        "kind": kind,
        "scope": scope,
        "measure": measure,
        "threshold": threshold,
        "evidence": evidence,
    }


def config_with(*checks: dict[str, object]) -> dict[str, object]:
    return complete_run_config(evaluation={"version": EVALUATION_VERSION, "checks": list(checks)})


def at_least(value: float) -> dict[str, object]:
    return {"kind": "score", "direction": "at_least", "value": value}


def at_most(value: float) -> dict[str, object]:
    return {"kind": "score", "direction": "at_most", "value": value}


def run_to_result(
    studio: TestClient, engine: SubstituteEngine, version: str, baseline: BaselineProject
) -> dict[str, Any]:
    """Approve, let the run finish and read its result judged against the thresholds, as the result of a record written
    before the evaluator kind was retained is; the placeholder scorer's own result is in `test_baseline_placeholder`."""
    attempt_id = approve(studio, version).json()["attempt_id"]
    engine.await_launches(1)
    engine.release_render()
    wait_until(lambda: studio.get(f"{ATTEMPT}/{attempt_id}").json()["state"] == "complete", "the attempt to complete")
    as_retained_before_evaluator_kinds(baseline.path, attempt_id)
    body: dict[str, Any] = studio.get(f"{ATTEMPT}/{attempt_id}").json()["result"]
    return body


def verdict_of(result: dict[str, Any], check_id: str) -> tuple[str | None, str]:
    (found,) = [v for v in result["verdicts"] if v["check_id"] == check_id]
    return found["slot_id"], found["verdict"]


def test_each_check_shows_its_verdict_for_its_slot_or_for_the_aggregate_and_a_result_that_holds_qualifies(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(aggregates={"adherence": 0.5})
    version = baseline.commit(
        config_with(
            check("floor", "aesthetic", at_least(0.8)),
            check("cap", "adherence", at_most(0.6), scope="aggregate"),
        )
    )
    with open_studio(baseline.path, engine) as studio:
        result = run_to_result(studio, engine, version, baseline)

    assert result["evaluation_version"] == EVALUATION_VERSION
    assert result["verdicts"] == [
        {
            "check_id": "floor",
            "label": "Floor",
            "kind": "required",
            "scope": "per_output",
            "slot_id": "output-1",
            "verdict": "passed",
        },
        {
            "check_id": "cap",
            "label": "Cap",
            "kind": "required",
            "scope": "aggregate",
            "slot_id": None,
            "verdict": "passed",
        },
    ]
    assert result["qualification"] == {"qualifies": True, "reasons": []}


@pytest.mark.parametrize(
    ("threshold", "expected"),
    [(at_least(0.9), "failed"), (at_most(0.8), "failed"), (at_least(0.8125), "passed"), (at_most(0.9), "passed")],
)
def test_trellis_judges_the_threshold_itself_and_never_the_engines_own_pass_or_fail(
    baseline: BaselineProject, engine: SubstituteEngine, threshold: dict[str, object], expected: str
) -> None:
    # The engine claims the opposite of what the threshold says.
    claim = expected == "failed"
    engine.report(outputs=[{"check_results": {"floor": claim}}])
    version = baseline.commit(config_with(check("floor", "aesthetic", threshold)))
    with open_studio(baseline.path, engine) as studio:
        result = run_to_result(studio, engine, version, baseline)

    assert verdict_of(result, "floor") == ("output-1", expected)
    assert result["qualification"]["qualifies"] is (expected == "passed")


def test_an_aggregate_never_stands_in_for_a_per_output_check_nor_the_per_output_scores_for_an_aggregate_check(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(outputs=[{"scores": {"aesthetic": 0.8125}}], aggregates={"sharpness": 0.9})
    version = baseline.commit(
        config_with(
            check("each-sharp", "sharpness", at_least(0.1)),
            check("overall-aesthetic", "aesthetic", at_least(0.1), scope="aggregate"),
        )
    )
    with open_studio(baseline.path, engine) as studio:
        result = run_to_result(studio, engine, version, baseline)

    assert verdict_of(result, "each-sharp") == ("output-1", "unverified")
    assert verdict_of(result, "overall-aesthetic") == (None, "unverified")
    assert result["qualification"]["qualifies"] is False


@pytest.mark.parametrize("claim", [True, False])
def test_a_check_on_a_detection_is_unverified_because_the_engine_reports_no_detections_whatever_it_claims(
    baseline: BaselineProject, engine: SubstituteEngine, claim: bool
) -> None:
    engine.report(outputs=[{"checks": {"no-watermark": claim}}])
    absent: dict[str, object] = {"kind": "detection", "holds_when": "absent"}
    version = baseline.commit(config_with(check("no-watermark", "watermark", absent)))
    with open_studio(baseline.path, engine) as studio:
        assert studio.get("/api/project/run-config").json()["problems"] == []
        result = run_to_result(studio, engine, version, baseline)

    assert verdict_of(result, "no-watermark") == ("output-1", "unverified")
    assert result["qualification"]["qualifies"] is False


def test_verdicts_are_the_approved_checks_applied_to_retained_evidence_after_the_engine_files_are_gone_and_a_reopen(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(aggregates={"adherence": 0.5})
    version = baseline.commit(
        config_with(
            check("floor", "aesthetic", at_least(0.9)),
            check("no-watermark", "watermark", {"kind": "detection", "holds_when": "absent"}),
            check("cap", "adherence", at_most(0.6), scope="aggregate"),
        )
    )
    with open_studio(baseline.path, engine) as studio:
        attempt_id = approve(studio, version).json()["attempt_id"]
        (launch,) = engine.await_launches(1)
        engine.release_render()
        wait_until(
            lambda: studio.get(f"{ATTEMPT}/{attempt_id}").json()["state"] == "complete", "the attempt to complete"
        )
        as_retained_before_evaluator_kinds(baseline.path, attempt_id)
        before = studio.get(f"{ATTEMPT}/{attempt_id}").json()["result"]
        shutil.rmtree(launch.run_dir)
        # A later, more lenient version of the run config must not change what the approved one concluded.
        baseline.commit(config_with(check("floor", "aesthetic", at_least(0.1))))

    with open_studio(baseline.path, engine) as reopened:
        after = reopened.get(f"{ATTEMPT}/{attempt_id}").json()["result"]

    assert [v["verdict"] for v in before["verdicts"]] == ["failed", "unverified", "passed"]
    assert after == before
