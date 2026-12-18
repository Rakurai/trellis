"""Placeholder evidence (live baseline slice 2, R3 to R5), through real routes with the substitute engine as a separate
process. The substitute reports the placeholder scorer's kind, `stub`, as the engine does.

Wire contract (Pydantic owns it; the generated OpenAPI document and TypeScript types are regenerated, never edited).

- A complete or interrupted attempt's `result` has `evidence`, a discriminated value: `{"kind": "placeholder"}` when
  the retained evaluator kind is `stub`, else `{"kind": "unrecorded"}`, which is a result whose record holds no kind: an
  interrupted attempt or a run that failed with no manifest.
- The attempt record retains the manifest's evaluator kind as `result.evaluator_kind`, and it survives a restart.
- Studio computes no verdict: a placeholder result shows its scores and nothing judges them.
"""

import json
from typing import Any

from fastapi.testclient import TestClient

from attempt_support import approve, await_complete, await_state, check, config_with, record_of, started_attempt, view
from baseline_support import BaselineProject, SubstituteEngine, open_studio
from substitute_engine import SCORES

PLACEHOLDER = {"kind": "placeholder"}
UNRECORDED = {"kind": "unrecorded"}


def run_to_attempt(studio: TestClient, engine: SubstituteEngine, version: str) -> dict[str, Any]:
    attempt_id = approve(studio, version).json()["attempt_id"]
    engine.await_launches(1)
    engine.release_render()
    return await_complete(studio, attempt_id)


def test_a_placeholder_result_is_labelled_and_its_scores_stay_visible_with_no_verdict(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit(config_with(check("floor", "aesthetic"), check("nice", "adherence")))
    with open_studio(baseline.path, engine) as studio:
        shown = run_to_attempt(studio, engine, version)

    result = shown["result"]
    assert result["evidence"] == PLACEHOLDER
    assert result["slots"][0]["scores"] == SCORES
    assert "verdicts" not in result and "qualification" not in result


def test_the_kind_is_retained_with_the_result_and_the_same_result_reads_after_a_restart(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit(config_with(check("floor", "aesthetic")))
    with open_studio(baseline.path, engine) as first:
        attempt_id, _, _ = started_attempt(first, engine, version)
        engine.release_render()
        before = await_state(first, attempt_id, "complete")

    with open_studio(baseline.path, engine) as reopened:
        after = view(reopened, attempt_id)

    assert json.loads(record_of(baseline, attempt_id).read_text())["result"]["evaluator_kind"] == "stub"
    assert before["result"]["evidence"] == PLACEHOLDER
    assert after == before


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
