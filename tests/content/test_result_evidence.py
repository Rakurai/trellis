"""What an attempt's engine recorded about a failure or unscored output is kept with the attempt and read through the
agent, from the engine's status and manifest as the substitute writes them. Synthetic runs only; no real render.

The wire contract of `read_result` is in `evidence_support`. The operator's own views, scoring and approval do not
change; `tests/results/` keeps protecting them.
"""

import json
import shutil
from typing import Any

import pytest

from attempt_support import ATTEMPT, approve, record_of
from baseline_support import BaselineProject, SubstituteEngine, open_studio
from content_support import conversing, run_to_the_end
from evidence_support import judged_attempt
from fake_agent import FakeAgent
from fork_support import edit_record, interrupt_attempt
from substitute_engine import DIAGNOSTIC

NOT_RECORDED = {"state": "not_recorded"}


def details_of(baseline: BaselineProject, engine: SubstituteEngine, **report: Any) -> dict[str, Any]:
    """The `read_result` content of one run that ends as `report` says."""
    version = baseline.commit()
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        attempt_id = run_to_the_end(studio, engine, baseline, version, **report)
        result = reply.call("read_result", {"attempt_id": attempt_id})
    assert result.refused is False
    return result.content


def test_a_failed_status_is_read_with_its_phase_code_message_and_node_identifier(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    content = details_of(
        baseline, engine, ending="failed", failure={"phase": "runtime", "code": "node_error", "node_id": "12"}
    )

    assert content["explanation"] == "render_failed"
    assert content["error_details"] == {
        "state": "recorded",
        "phase": "runtime",
        "code": "node_error",
        "message": DIAGNOSTIC,
        "node_id": "12",
        "prose": None,
    }


def test_a_failed_manifest_is_read_with_its_failure_and_prose(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    rejected = {"phase": "submit", "code": "comfy_rejected"}

    content = details_of(baseline, engine, ending="manifest_failed", failure=rejected)

    assert content["explanation"] == "workflow_rejected"
    assert content["error_details"] == {
        "state": "recorded",
        "phase": "submit",
        "code": "comfy_rejected",
        "message": None,
        "node_id": None,
        "prose": {"failure": DIAGNOSTIC},
    }


def test_the_prose_of_a_manifest_with_an_unscored_output_is_read_though_the_run_did_not_fail(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    content = details_of(baseline, engine, outputs=[{"status": "render_failed"}])

    assert content["explanation"] is None and content["explanation_text"] is None
    assert content["error_details"] == {
        "state": "recorded",
        "phase": None,
        "code": None,
        "message": None,
        "node_id": None,
        "prose": {"failure": DIAGNOSTIC},
    }
    body: Any = content["result"]
    assert [output["status"] for output in body["outputs"]] == ["render_failed"]


def test_the_checks_the_engine_recorded_for_an_output_are_read_by_the_agent_and_the_operator_apart_from_the_verdicts(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    recorded = {
        "engine-sharp": False,
        "engine-framing": True,
        "engine-tone": {"status": "unverified", "reason": "analyst_not_configured"},
    }
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        plain = run_to_the_end(studio, engine, baseline, baseline.commit(), outputs=[{}])
        checked = run_to_the_end(studio, engine, baseline, baseline.commit(), outputs=[{"checks": recorded}])
        read = reply.call("read_result", {"attempt_id": checked}).content
        plain_read = reply.call("read_result", {"attempt_id": plain}).content
        operator = studio.get(f"{ATTEMPT}/{checked}").json()
        operator_plain = studio.get(f"{ATTEMPT}/{plain}").json()

    expected = [
        {"name": "engine-sharp", "status": "failed", "reason": None},
        {"name": "engine-framing", "status": "passed", "reason": None},
        {"name": "engine-tone", "status": "unverified", "reason": "analyst_not_configured"},
    ]
    counted = {
        "engine-sharp": {"status": "failed", "passed": 0, "failed": 1, "unverified": 0},
        "engine-framing": {"status": "passed", "passed": 1, "failed": 0, "unverified": 0},
        "engine-tone": {"status": "unverified", "passed": 0, "failed": 0, "unverified": 1},
    }
    body: Any = read["result"]
    plain_body: Any = plain_read["result"]
    assert body["outputs"][0]["checks"] == expected
    assert body["checks"] == counted
    assert plain_body["checks"] == {}
    assert operator["result"]["slots"][0]["checks"] == expected
    assert body["verdicts"] == plain_body["verdicts"]
    assert operator["result"]["verdicts"] == operator_plain["result"]["verdicts"]
    assert operator["result"]["qualification"] == operator_plain["result"]["qualification"]


def test_an_output_with_no_recorded_checks_is_read_as_null_apart_from_one_recorded_as_an_empty_list(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        listed = run_to_the_end(studio, engine, baseline, baseline.commit(), outputs=[{"checks": {}}])
        unstated = run_to_the_end(studio, engine, baseline, baseline.commit(), outputs=[{"checks": None}])
        listed_read = reply.call("read_result", {"attempt_id": listed}).content
        unstated_read = reply.call("read_result", {"attempt_id": unstated}).content

    listed_body: Any = listed_read["result"]
    unstated_body: Any = unstated_read["result"]
    assert listed_body["outputs"][0]["checks"] == []
    assert unstated_body["outputs"][0]["checks"] is None
    assert unstated_body["outputs"][0]["image"] == {
        "state": "available",
        "attempt_id": unstated,
        "slot_id": "output-1",
    }
    assert unstated_body["outputs"][0]["scores"] == listed_body["outputs"][0]["scores"]
    assert unstated_body["verdicts"] == listed_body["verdicts"]
    assert unstated_body["qualifies"] == listed_body["qualifies"]


@pytest.mark.parametrize(
    ("report", "recorded"),
    [
        pytest.param(
            {"ending": "failed", "failure": {"phase": "runtime", "code": "node_error", "node_id": "12"}},
            {"phase": "runtime", "code": "node_error", "message": DIAGNOSTIC, "node_id": "12", "prose": None},
            id="a failed status",
        ),
        pytest.param(
            {"outputs": [{"status": "render_failed"}]},
            {"phase": None, "code": None, "message": None, "node_id": None, "prose": {"failure": DIAGNOSTIC}},
            id="an unscored output",
        ),
    ],
)
def test_the_operator_reads_the_same_recorded_details_in_the_attempt_view_as_the_agent_does(
    baseline: BaselineProject, engine: SubstituteEngine, report: dict[str, Any], recorded: dict[str, Any]
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        attempt_id = run_to_the_end(studio, engine, baseline, baseline.commit(), **report)
        operator = studio.get(f"{ATTEMPT}/{attempt_id}").json()
        agents = reply.call("read_result", {"attempt_id": attempt_id}).content

    assert operator["error_details"] == {"state": "recorded", **recorded}
    assert operator["error_details"] == agents["error_details"]


def test_a_run_that_recorded_no_error_says_so(baseline: BaselineProject, engine: SubstituteEngine) -> None:
    content = details_of(baseline, engine)

    assert content["error_details"] == NOT_RECORDED
    assert content["explanation"] is None


def test_an_attempt_the_engine_never_finished_says_it_recorded_no_error_details(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        attempt_id = interrupt_attempt(studio, engine, version)

        result = reply.call("read_result", {"attempt_id": attempt_id})

    assert result.refused is False and result.content["state"] == "interrupted"
    assert result.content["error_details"] == NOT_RECORDED


def test_the_details_and_scores_survive_a_restart_and_the_removal_of_the_engines_files(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    first_agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=first_agent) as first:
        reply = conversing(first, first_agent)
        failure = {"phase": "runtime", "code": "node_error", "node_id": "12"}
        attempt_id = run_to_the_end(first, engine, baseline, version, ending="failed", failure=failure)
        before = reply.call("read_result", {"attempt_id": attempt_id}).content
    directory = record_of(baseline, attempt_id).parent
    shutil.rmtree(directory / "run")
    shutil.rmtree(directory / "target", ignore_errors=True)

    second_agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=second_agent) as second:
        after = conversing(second, second_agent).call("read_result", {"attempt_id": attempt_id}).content

    assert dict(before["error_details"])["state"] == "recorded"  # type: ignore[call-overload]
    assert after == before


def test_scores_detections_and_aggregates_survive_the_removal_of_the_engines_files(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        _, attempt_id = judged_attempt(studio, baseline, engine)
        before = reply.call("read_result", {"attempt_id": attempt_id}).content
        directory = record_of(baseline, attempt_id).parent
        shutil.rmtree(directory / "run")

        after = reply.call("read_result", {"attempt_id": attempt_id}).content

    body: Any = after["result"]
    assert body["outputs"][0]["scores"]["aesthetic"] == 0.8125
    assert body["aggregates"] is not None
    assert after == before


def test_a_record_written_before_details_were_kept_reopens_unchanged_and_says_none_were_recorded(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    older_result = {"evaluation_version", "outputs", "aggregates", "explanation", "evaluator_kind"}
    older_output = {"slot_id", "index", "status", "scores", "detections", "identity"}

    def as_written_before(record: dict[str, Any]) -> None:
        result = record["result"]
        for key in set(result) - older_result:
            del result[key]
        for output in result["outputs"]:
            for key in set(output) - older_output:
                del output[key]

    version = baseline.commit()
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        failed = run_to_the_end(studio, engine, baseline, version, ending="failed")
        scored = run_to_the_end(studio, engine, baseline, baseline.commit(), outputs=[{}])
        views = {attempt: studio.get(f"{ATTEMPT}/{attempt}").json() for attempt in (failed, scored)}
        for attempt in (failed, scored):
            edit_record(baseline, attempt, as_written_before)

        reread = {attempt: studio.get(f"{ATTEMPT}/{attempt}").json() for attempt in (failed, scored)}
        failed_read = reply.call("read_result", {"attempt_id": failed})
        scored_read = reply.call("read_result", {"attempt_id": scored})

    assert reread == {attempt: view | {"error_details": NOT_RECORDED} for attempt, view in views.items()}
    assert failed_read.refused is False and scored_read.refused is False
    assert failed_read.content["explanation"] == "comfyui_unreachable"
    assert failed_read.content["explanation_text"]
    for read in (failed_read, scored_read):
        assert read.content["error_details"] == NOT_RECORDED
    scored_body: Any = scored_read.content["result"]
    assert scored_body["outputs"][0]["status"] == "scored"
    assert scored_body["outputs"][0]["image"] == {"state": "available", "attempt_id": scored, "slot_id": "output-1"}


def test_an_engine_that_cannot_start_leaves_its_process_text_out_of_every_read_and_every_log(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    raw = "RAW-STREAM-6d1e: fatal bad credential sk-PLANT-6d1e at /home/secret/engine"
    engine.fail_import(raw)
    version = baseline.commit()
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        refused = approve(studio, version)
        reads = [
            reply.call("list_references"),
            reply.call("list_main_revisions"),
            reply.call("list_forks"),
            reply.call("read_proposal_version", {"version_id": version}),
        ]

    assert refused.status_code >= 400
    for text in [refused.text, caplog.text, *(json.dumps(read.content) for read in reads)]:
        assert "RAW-STREAM-6d1e" not in text and "sk-PLANT" not in text and "/home/secret" not in text
