"""Qualifying a baseline result against its checks (slice #86, R1-R7), through real routes with the substitute engine
as a separate process. The substitute reports numbers, detections and aggregates only; every verdict is Trellis's.

The substitute reports `aesthetic` 0.8125 and `adherence` 0.5 for its one output unless a test shapes the report.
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
    complete_run_config,
    open_studio,
    wait_until,
)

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
    studio: TestClient, engine: SubstituteEngine, version: str
) -> dict[str, Any]:
    attempt_id = studio.post("/api/project/approvals", json={"version": version}).json()["attempt_id"]
    engine.await_launches(1)
    engine.release_render()
    wait_until(lambda: studio.get(f"{ATTEMPT}/{attempt_id}").json()["state"] == "complete", "the attempt to complete")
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
        result = run_to_result(studio, engine, version)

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
        result = run_to_result(studio, engine, version)

    assert verdict_of(result, "floor") == ("output-1", expected)
    assert result["qualification"]["qualifies"] is (expected == "passed")


def test_a_failed_required_check_disqualifies_and_the_reason_names_the_check_the_slot_and_the_failure(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit(config_with(check("floor", "aesthetic", at_least(0.9))))
    with open_studio(baseline.path, engine) as studio:
        result = run_to_result(studio, engine, version)

    assert result["qualification"] == {
        "qualifies": False,
        "reasons": [{"check_id": "floor", "label": "Floor", "slot_id": "output-1", "cause": "failed"}],
    }


def test_a_check_with_no_evidence_is_unverified_and_the_reason_says_the_evidence_is_missing_not_that_it_failed(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit(config_with(check("sharp", "sharpness", at_least(0.1))))
    with open_studio(baseline.path, engine) as studio:
        result = run_to_result(studio, engine, version)

    assert verdict_of(result, "sharp") == ("output-1", "unverified")
    assert result["qualification"] == {
        "qualifies": False,
        "reasons": [{"check_id": "sharp", "label": "Sharp", "slot_id": "output-1", "cause": "missing_evidence"}],
    }


def test_an_aggregate_never_stands_in_for_a_per_output_check_nor_the_per_output_scores_for_an_aggregate_check(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(aggregates={"sharpness": 0.9})
    version = baseline.commit(
        config_with(
            check("each-sharp", "sharpness", at_least(0.1)),
            check("overall-aesthetic", "aesthetic", at_least(0.1), scope="aggregate"),
        )
    )
    with open_studio(baseline.path, engine) as studio:
        result = run_to_result(studio, engine, version)

    assert verdict_of(result, "each-sharp") == ("output-1", "unverified")
    assert verdict_of(result, "overall-aesthetic") == (None, "unverified")
    assert result["qualification"]["qualifies"] is False


@pytest.mark.parametrize(
    ("detections", "expected"),
    [
        pytest.param([], "passed", id="looked and found nothing"),
        pytest.param([{"element": "watermark", "evidence": "region-3"}], "failed", id="found"),
        pytest.param(None, "unverified", id="no detection report"),
    ],
)
def test_a_required_check_that_an_element_is_absent_holds_only_when_the_engine_reports_no_such_detection(
    baseline: BaselineProject, engine: SubstituteEngine, detections: list[dict[str, str]] | None, expected: str
) -> None:
    output: dict[str, object] = {} if detections is None else {"detections": detections}
    engine.report(outputs=[output])
    absent: dict[str, object] = {"kind": "detection", "holds_when": "absent"}
    version = baseline.commit(config_with(check("no-watermark", "watermark", absent)))
    with open_studio(baseline.path, engine) as studio:
        assert studio.get("/api/project/run-config").json()["problems"] == []
        result = run_to_result(studio, engine, version)

    assert verdict_of(result, "no-watermark") == ("output-1", expected)
    assert result["qualification"]["qualifies"] is (expected == "passed")


def test_a_missed_optional_target_stays_visible_with_its_outcome_and_the_result_still_qualifies(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit(
        config_with(
            check("floor", "aesthetic", at_least(0.5)),
            check("stretch", "aesthetic", at_least(0.99), kind="optional"),
            check("unknowable", "sharpness", at_least(0.5), kind="optional"),
        )
    )
    with open_studio(baseline.path, engine) as studio:
        result = run_to_result(studio, engine, version)

    shown = {v["check_id"]: (v["kind"], v["verdict"]) for v in result["verdicts"]}
    assert shown == {
        "floor": ("required", "passed"),
        "stretch": ("optional", "failed"),
        "unknowable": ("optional", "unverified"),
    }
    assert result["qualification"] == {"qualifies": True, "reasons": []}


def test_verdicts_are_the_approved_checks_applied_to_retained_evidence_after_the_engine_files_are_gone_and_a_reopen(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(
        outputs=[{"detections": [{"element": "watermark", "evidence": "region-3"}]}], aggregates={"adherence": 0.5}
    )
    version = baseline.commit(
        config_with(
            check("floor", "aesthetic", at_least(0.9)),
            check("no-watermark", "watermark", {"kind": "detection", "holds_when": "absent"}),
            check("cap", "adherence", at_most(0.6), scope="aggregate"),
        )
    )
    with open_studio(baseline.path, engine) as studio:
        attempt_id = studio.post("/api/project/approvals", json={"version": version}).json()["attempt_id"]
        (launch,) = engine.await_launches(1)
        engine.release_render()
        wait_until(
            lambda: studio.get(f"{ATTEMPT}/{attempt_id}").json()["state"] == "complete", "the attempt to complete"
        )
        before = studio.get(f"{ATTEMPT}/{attempt_id}").json()["result"]
        shutil.rmtree(launch.run_dir)
        # A later, more lenient version of the run config must not change what the approved one concluded.
        baseline.commit(config_with(check("floor", "aesthetic", at_least(0.1))))

    with open_studio(baseline.path, engine) as reopened:
        after = reopened.get(f"{ATTEMPT}/{attempt_id}").json()["result"]

    assert [v["verdict"] for v in before["verdicts"]] == ["failed", "failed", "passed"]
    assert after == before
