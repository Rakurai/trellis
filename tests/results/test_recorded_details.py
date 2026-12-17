"""What the engine adapter carries of the engine's own checks, failure fields and prose (slice #276, task #278),
offline through `EngineAdapter.read` on a disposable run directory in the producer's layout (`standalone_support`).

Contract these tests fix, in `trellis_studio.engine_adapter` and `trellis_studio.recorded_evidence`:

- Every output record (`FinishedOutput`, `EvaluationFailed`, `RenderFailed`) has `checks`: a tuple of `RecordedCheck`
  (`name`, `status`, `reason`) in the manifest's order, `()` when the manifest lists none and `None` when the output
  states no `checks` at all. A `MissingOutput` has none.
- `Finished.checks` is the manifest's `checks` map, name to `CheckSummary` (`status`, `passed`, `failed`,
  `unverified`), and `None` when the manifest has no such map.
- `Finished.details` and `EndedWithoutOutput.details` are a `RecordedFailure` (`phase`, `code`, `message`, `node_id`,
  `prose`), each field None where the record states none, and `None` when the record states no field at all. A
  manifest contributes `failure.phase`, `failure.code` and its `prose` (a nested object, kept whole when it has
  entries); a status file contributes `failure.phase`, `code`, `message` and `node_id`.
- Details and checks sit beside `explanation`; they never change it, the outputs' scores or their statuses.
"""

import json
from pathlib import Path
from typing import Any

from pydantic import JsonValue

from standalone_support import DIAGNOSTIC, RUN_ID, SHAPES, lay_out, manifest, output, read, replica
from trellis_studio.engine_adapter import EndedWithoutOutput, Finished, FinishedOutput
from trellis_studio.explanations import Explanation
from trellis_studio.recorded_evidence import CheckSummary, RecordedCheck, RecordedFailure

IDENTITY = (0, "9", 0)
RECORDED = [
    {"name": "sharp", "status": "failed", "reason": None},
    {"name": "tone", "status": "unverified", "reason": "analyst_not_configured"},
]
COUNTS = {
    "sharp": {"status": "failed", "passed": 0, "failed": 1, "unverified": 0},
    "tone": {"status": "unverified", "passed": 0, "failed": 0, "unverified": 1},
}


def one_output(**changes: Any) -> dict[str, Any]:
    return manifest([replica(0, [output(*IDENTITY)])], **changes)


def finished(tmp_path: Path, body: dict[str, Any]) -> Finished:
    report = read(lay_out(tmp_path, body, [IDENTITY]), 1)
    assert isinstance(report, Finished), report
    return report


def test_an_outputs_recorded_checks_and_the_manifests_counts_are_carried_as_the_engine_wrote_them(
    tmp_path: Path,
) -> None:
    body = one_output(checks=COUNTS)
    body["replicas"][0]["outputs"][0]["checks"] = RECORDED

    report = finished(tmp_path, body)

    (only,) = report.outputs
    assert isinstance(only, FinishedOutput)
    assert only.checks == (
        RecordedCheck(name="sharp", status="failed", reason=None),
        RecordedCheck(name="tone", status="unverified", reason="analyst_not_configured"),
    )
    assert report.checks == {
        "sharp": CheckSummary(status="failed", passed=0, failed=1, unverified=0),
        "tone": CheckSummary(status="unverified", passed=0, failed=0, unverified=1),
    }


def test_checks_the_engine_did_not_state_stay_absent_and_listed_as_none_stay_empty(tmp_path: Path) -> None:
    unstated = one_output()
    del unstated["replicas"][0]["outputs"][0]["checks"]
    empty = one_output()

    absent = finished(tmp_path / "unstated", unstated)
    listed_none = finished(tmp_path / "empty", empty)

    assert [o.checks for o in absent.outputs if isinstance(o, FinishedOutput)] == [None]
    assert absent.checks is None
    assert [o.checks for o in listed_none.outputs if isinstance(o, FinishedOutput)] == [()]


def test_a_check_the_adapter_cannot_read_is_named_unreadable_and_the_output_keeps_its_image_and_scores(
    tmp_path: Path,
) -> None:
    body = one_output()
    body["replicas"][0]["outputs"][0]["checks"] = [{"id": "sharp", "passed": False}]

    report = finished(tmp_path, body)

    (only,) = report.outputs
    assert isinstance(only, FinishedOutput)
    assert only.checks is None and only.image_path is not None and only.scores == {"aesthetic": 0.5}
    assert only.observed is not None and only.observed.unreadable == ("checks",)


def test_a_failed_manifests_phase_code_and_nested_prose_are_carried_whole(tmp_path: Path) -> None:
    prose: dict[str, JsonValue] = {
        "failure": DIAGNOSTIC,
        "nodes": {"9": {"errors": ["first", {"detail": "second"}], "count": 2}},
    }
    body = one_output(state="failed", failure={"phase": "submit", "code": "comfy_rejected"}, prose=prose)

    report = finished(tmp_path, body)

    assert report.explanation is Explanation.WORKFLOW_REJECTED
    assert report.details == RecordedFailure(phase="submit", code="comfy_rejected", prose=prose)


def test_a_status_files_failure_fields_are_carried_with_its_message_and_node(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    evaluation = run_dir / "evaluations" / RUN_ID
    evaluation.mkdir(parents=True)
    status = json.loads((SHAPES / "status.failed-unreachable.json").read_text())
    status["run_id"] = RUN_ID
    status["failure"] = {"phase": "runtime", "code": "node_error", "message": DIAGNOSTIC, "node_id": 12}
    (evaluation / "status.json").write_text(json.dumps(status))

    report = read(run_dir, 1)

    assert isinstance(report, EndedWithoutOutput)
    assert report.explanation is Explanation.RENDER_FAILED
    assert report.details == RecordedFailure(phase="runtime", code="node_error", message=DIAGNOSTIC, node_id="12")


def test_a_manifest_that_states_no_failure_and_no_prose_has_no_details(tmp_path: Path) -> None:
    report = finished(tmp_path, one_output(prose={}))

    assert report.details is None and report.explanation is None
