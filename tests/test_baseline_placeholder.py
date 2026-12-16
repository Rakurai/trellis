"""Placeholder evidence (live baseline slice 2, R3 to R5), through real routes with the substitute engine as a separate
process. The substitute reports the placeholder scorer's kind, `stub`, as the engine does.

Wire contract (Pydantic owns it; the generated OpenAPI document and TypeScript types are regenerated, never edited).

- A complete or interrupted attempt's `result` gains `evidence`, a discriminated value: `{"kind": "placeholder"}` when
  the retained evaluator kind is `stub`, else `{"kind": "unrecorded"}`, which is a result whose record holds no kind: an
  interrupted attempt, a run that failed with no manifest, or a record written before this slice. The placeholder
  scorer is the only kind that reaches a result (any other is unrecognized and ends the attempt with an explanation).
- The attempt record retains the manifest's evaluator kind as `result.evaluator_kind`, and it survives a restart.
- Placeholder evidence makes every check unverified for every slot and for the aggregate, whatever the scores and the
  threshold, so no check is passed or failed and the result does not qualify, with the reason `missing_evidence` for
  each required check. Its scores stay in the slots. An `unrecorded` result is judged as before.
"""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from baseline_support import BaselineProject, SubstituteEngine, open_studio
from substitute_engine import SCORES
from test_baseline_approval import approve, await_complete
from test_baseline_qualification import at_least, at_most, check, config_with
from test_baseline_restart import await_state, record_of, started_attempt, view

PLACEHOLDER = {"kind": "placeholder"}
UNRECORDED = {"kind": "unrecorded"}


def run_to_attempt(studio: TestClient, engine: SubstituteEngine, version: str) -> dict[str, Any]:
    attempt_id = approve(studio, version).json()["attempt_id"]
    engine.await_launches(1)
    engine.release_render()
    return await_complete(studio, attempt_id)


@pytest.mark.parametrize(
    "threshold",
    [
        pytest.param(at_least(0.5), id="a score that clears an at-least floor"),
        pytest.param(at_least(0.9), id="a score that misses an at-least floor"),
        pytest.param(at_most(0.9), id="a score that clears an at-most cap"),
        pytest.param(at_most(0.1), id="a score that misses an at-most cap"),
    ],
)
def test_no_check_reaches_a_verdict_from_placeholder_scores_and_the_scores_stay_visible(
    baseline: BaselineProject, engine: SubstituteEngine, threshold: dict[str, object]
) -> None:
    version = baseline.commit(
        config_with(check("floor", "aesthetic", threshold), check("nice", "adherence", threshold, kind="optional"))
    )
    with open_studio(baseline.path, engine) as studio:
        shown = run_to_attempt(studio, engine, version)

    result = shown["result"]
    assert [(v["check_id"], v["slot_id"], v["verdict"]) for v in result["verdicts"]] == [
        ("floor", "output-1", "unverified"),
        ("nice", "output-1", "unverified"),
    ]
    assert result["evidence"] == PLACEHOLDER
    assert result["qualification"]["qualifies"] is False
    assert [(r["check_id"], r["cause"]) for r in result["qualification"]["reasons"]] == [("floor", "missing_evidence")]
    assert result["slots"][0]["scores"] == SCORES


@pytest.mark.parametrize("threshold", [at_most(0.6), at_least(0.9)])
def test_an_aggregate_check_is_unverified_whatever_the_placeholder_aggregate_and_threshold_say(
    baseline: BaselineProject, engine: SubstituteEngine, threshold: dict[str, object]
) -> None:
    engine.report(aggregates={"adherence": 0.5})
    version = baseline.commit(
        config_with(check("floor", "aesthetic", at_least(0.5)), check("cap", "adherence", threshold, scope="aggregate"))
    )
    with open_studio(baseline.path, engine) as studio:
        result = run_to_attempt(studio, engine, version)["result"]

    assert [(v["check_id"], v["slot_id"], v["verdict"]) for v in result["verdicts"]] == [
        ("floor", "output-1", "unverified"),
        ("cap", None, "unverified"),
    ]
    assert result["qualification"]["qualifies"] is False
    assert [(r["check_id"], r["cause"]) for r in result["qualification"]["reasons"]] == [
        ("floor", "missing_evidence"),
        ("cap", "missing_evidence"),
    ]


def test_the_kind_is_retained_with_the_result_and_the_same_result_reads_after_a_restart(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit(config_with(check("floor", "aesthetic", at_least(0.5))))
    with open_studio(baseline.path, engine) as first:
        attempt_id, _, _ = started_attempt(first, engine, version)
        engine.release_render()
        before = await_state(first, attempt_id, "complete")

    with open_studio(baseline.path, engine) as reopened:
        after = view(reopened, attempt_id)

    assert json.loads(record_of(baseline, attempt_id).read_text())["result"]["evaluator_kind"] == "stub"
    assert before["result"]["evidence"] == PLACEHOLDER
    assert after == before


def test_a_record_with_no_retained_kind_reads_and_is_judged_as_it_is_today_and_is_not_labeled_placeholder(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit(config_with(check("floor", "aesthetic", at_least(0.5))))
    with open_studio(baseline.path, engine) as first:
        shown = run_to_attempt(first, engine, version)
    record = record_of(baseline, shown["attempt_id"])
    body = json.loads(record.read_text())
    del body["result"]["evaluator_kind"]  # fails here until the kind is retained, so the legacy read below is real
    record.write_text(json.dumps(body))

    with open_studio(baseline.path, engine) as reopened:
        legacy = view(reopened, shown["attempt_id"])

    assert legacy["result"]["evidence"] == UNRECORDED
    assert [(v["check_id"], v["verdict"]) for v in legacy["result"]["verdicts"]] == [("floor", "passed")]
    assert legacy["result"]["qualification"] == {"qualifies": True, "reasons": []}
    assert legacy["result"]["slots"] == shown["result"]["slots"]


def test_a_run_that_reported_no_manifest_has_no_kind_and_its_evidence_is_unrecorded(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id, _, run_id = started_attempt(studio, engine, version)
        engine.kill(run_id)
        interrupted = await_state(studio, attempt_id, "interrupted")

    assert interrupted["result"]["evidence"] == UNRECORDED
    assert json.loads(record_of(baseline, attempt_id).read_text())["result"].get("evaluator_kind") is None
