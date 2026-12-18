"""The engine's optional per-output observations, carried as recorded (slice #276, task #278, revision 1), offline with
synthetic data.

Contract these tests fix:

- An output's optional `detections` (element to `present`, `absent` or `not_judged`), `missing_evidence`
  (`[{kind, target}]`) and `metrics` (name to number) reach the adapter's `observed` (`RecordedObservations`), the
  attempt record (`detections`, `missing_evidence`, `metrics` on each `RetainedOutput`) and the slot view under the same
  names. A record the engine did not state is None; a stated `[]` or `{}` stays stated. Studio keeps no found-element
  list of its own: `present`, `absent` and `not_judged` are shown as the engine stated them.
- An optional record stated in a form not known is named in `unreadable` (output) or `unreadable_evidence` (slot, run)
  and never refuses the manifest, an image or a score.
"""

from pathlib import Path
from typing import Any

import pytest

from attempt_store_support import create
from standalone_support import lay_out, manifest, output, read, replica
from trellis_studio.approval import result_view
from trellis_studio.attempt_store import (
    Attempt,
    AttemptStore,
    OutputToRetain,
    SlotStatus,
    UnscoredOutputToRetain,
)
from trellis_studio.engine_adapter import EvaluationFailed, Finished, FinishedOutput
from trellis_studio.recorded_evidence import RecordedMissingEvidence, RecordedObservations

IDENTITY = (0, "9", 0)
OBSERVATION = {"glasses": "present", "hat": "absent", "scarf": "not_judged"}
MISSING = [{"kind": "analyst_not_configured", "target": "glasses"}]
METRICS = {"sharpness": 0.25, "tiles": 4}


def finished(tmp_path: Path, **changes: Any) -> Finished:
    status = changes.pop("status", "scored")
    recorded = {key: changes.pop(key) for key in list(changes) if key in ("detections", "missing_evidence", "metrics")}
    body = manifest([replica(0, [output(*IDENTITY, status=status)])], **changes)
    body["replicas"][0]["outputs"][0].update(recorded)
    report = read(lay_out(tmp_path, body, [IDENTITY]), 1)
    assert isinstance(report, Finished), report
    return report


def test_the_observations_an_output_states_are_carried_as_stated(tmp_path: Path) -> None:
    report = finished(tmp_path, detections=OBSERVATION, missing_evidence=MISSING, metrics=METRICS)

    (only,) = report.outputs
    assert isinstance(only, FinishedOutput)
    assert only.observed == RecordedObservations(
        detections=OBSERVATION,  # type: ignore[arg-type]
        missing_evidence=(RecordedMissingEvidence(kind="analyst_not_configured", target="glasses"),),
        metrics={"sharpness": 0.25, "tiles": 4.0},
    )
    assert only.scores == {"aesthetic": 0.5}


def test_a_failed_unjudged_output_keeps_its_image_and_what_the_engine_observed_of_it(tmp_path: Path) -> None:
    unjudged = {"glasses": "not_judged", "hat": "not_judged"}

    report = finished(tmp_path, status="evaluator_failed_with_image", detections=unjudged, missing_evidence=MISSING)

    (only,) = report.outputs
    assert isinstance(only, EvaluationFailed) and only.image_path is not None
    assert only.observed is not None
    assert only.observed.detections == unjudged and only.observed.unreadable == ()
    assert [(m.kind, m.target) for m in only.observed.missing_evidence or ()] == [("analyst_not_configured", "glasses")]


def test_records_the_output_did_not_state_stay_absent_and_stated_empty_ones_stay_empty(tmp_path: Path) -> None:
    unstated = finished(tmp_path / "unstated").outputs[0]
    stated_empty = finished(tmp_path / "empty", detections={}, metrics={}).outputs[0]

    assert isinstance(unstated, FinishedOutput) and isinstance(stated_empty, FinishedOutput)
    assert unstated.observed == RecordedObservations(missing_evidence=())  # the fixture lists no missing evidence
    assert stated_empty.observed == RecordedObservations(detections={}, missing_evidence=(), metrics={})


@pytest.mark.parametrize(
    ("record", "stated"),
    [
        ("detections", {"glasses": "maybe"}),
        ("detections", ["glasses"]),
        ("missing_evidence", [{"target": "glasses"}]),
        ("missing_evidence", {"kind": "analyst_not_configured", "target": "glasses"}),
        ("metrics", {"sharpness": "high"}),
        ("metrics", {"sharpness": True}),
        ("metrics", ["sharpness"]),
    ],
)
def test_a_record_in_an_unknown_form_is_named_unreadable_and_costs_only_itself(
    tmp_path: Path, record: str, stated: Any
) -> None:
    states: dict[str, Any] = {"detections": OBSERVATION, "missing_evidence": MISSING, "metrics": METRICS}
    states[record] = stated

    report = finished(tmp_path, **states)

    (only,) = report.outputs
    assert isinstance(only, FinishedOutput) and only.observed is not None
    assert only.image_path is not None and only.scores == {"aesthetic": 0.5}
    assert only.observed.unreadable == (record,)
    kept = {name: getattr(only.observed, name) for name in states if name != record}
    assert all(value is not None for value in kept.values())
    assert getattr(only.observed, record) is None


def test_run_records_in_an_unknown_form_are_named_and_the_outputs_and_scores_stay(tmp_path: Path) -> None:
    report = finished(tmp_path, checks={"sharp": "failed"}, prose=["not", "an", "object"])

    assert report.unreadable == ("checks", "prose")
    assert report.checks is None and report.details is None
    (only,) = report.outputs
    assert isinstance(only, FinishedOutput) and only.image_path is not None


def retained(store: AttemptStore, tmp_path: Path, observed: RecordedObservations | None) -> Attempt:
    attempt, _ = create(store, "v1")
    source = tmp_path / "output.png"
    source.write_bytes(b"\x89PNG\r\n\x1a\nsynthetic")
    return store.retain(
        attempt.attempt_id,
        "e1",
        [
            OutputToRetain("output-1", 1, {"likeness": 0.5}, source, observed=observed),
            UnscoredOutputToRetain("output-2", 2, SlotStatus.RENDER_FAILED, observed=observed),
        ],
        unreadable_evidence=("prose",),
    )


def test_retention_keeps_the_observations_and_the_slot_view_states_them_as_recorded(
    tmp_path: Path,
) -> None:
    store = AttemptStore(tmp_path / ".git")
    observed = RecordedObservations(
        detections=OBSERVATION,  # type: ignore[arg-type]
        missing_evidence=(RecordedMissingEvidence(kind="analyst_not_configured", target="glasses"),),
        metrics={"sharpness": 0.25},
        unreadable=("checks",),
    )
    attempt = retained(store, tmp_path, observed)

    reopened = store.read(attempt.attempt_id)

    assert reopened is not None and reopened.result is not None
    first, second = reopened.result.outputs
    assert first.detections == OBSERVATION
    assert first.missing_evidence == [RecordedMissingEvidence(kind="analyst_not_configured", target="glasses")]
    assert (first.metrics, first.unreadable_evidence) == ({"sharpness": 0.25}, ["checks"])
    assert second.detections == OBSERVATION and second.metrics == {"sharpness": 0.25}
    assert reopened.result.unreadable_evidence == ["prose"]
    plain = retained(AttemptStore(tmp_path / "other" / ".git"), tmp_path, None)
    assert plain.result is not None
    unstated = plain.result.outputs[0]
    assert (unstated.detections, unstated.missing_evidence, unstated.metrics) == (None, None, None)
    view = result_view(reopened, {"output-1", "output-2"})
    assert [slot.detections for slot in view.slots] == [OBSERVATION, OBSERVATION]
