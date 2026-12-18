"""Partial and failed renders shown honestly (slice #96, R1-R4 and R6), through real routes with the substitute engine
as a separate process.

Wire contract (Pydantic owns it). Each entry of a complete attempt's `result.slots`, in slot order, has `slot_id`
(`output-<n>`), `index` (n) and a `status` from a closed vocabulary, and the rest of the entry depends on the status:

    scored                            scores {axis: number}, image
    evaluation_failed_with_image      image
    evaluation_failed_without_image   nothing more
    render_failed                     nothing more
    missing                           nothing more

`image` is `{kind: "available", url, download}` or `{kind: "unavailable"}`; a status that has no image has no `image`
key. Nothing absent is an empty object, zero or an empty list. The declared output count fixes the slots, so a slot
is never omitted or renumbered. The attempt's `error_details` carries what the engine recorded of a failure or of
unscored outputs (`{"state": "not_recorded"}` or
`{"state": "recorded", "phase", "code", "message", "node_id", "prose"}`), and a slot's `checks` are the engine's
per-output checks as recorded. An attempt whose run ended without usable outputs is `complete` and has a result
whose slots are all `missing`; its `evaluation_version` is the one the approved run config declared, because no
manifest reported one.

The substitute engine supports the batches below because the tests lift the adapter's one-output capacity.
"""

import json
import shutil
from typing import Any

import pytest
from fastapi.testclient import TestClient

from attempt_support import ATTEMPT, approve, check, engine_text_anywhere_trellis_wrote
from baseline_support import (
    EVALUATION_VERSION,
    BaselineProject,
    SubstituteEngine,
    allow_outputs,
    as_retained_before_evaluator_kinds,
    batch_config,
    open_studio,
    wait_until,
)
from download_support import available_image
from qualification_support import at_least
from substitute_engine import DIAGNOSTIC, fake_png

SEEDS = (11, 22, 33)


def run_to_attempt(
    studio: TestClient, engine: SubstituteEngine, version: str, baseline: BaselineProject
) -> tuple[str, dict[str, Any]]:
    """Approve, let the run finish and read the attempt with its result judged against the thresholds, as a record
    written before the evaluator kind was retained is; the placeholder scorer's own result is
    `test_placeholder`."""
    attempt_id = approve(studio, version).json()["attempt_id"]
    engine.await_launches(1)
    engine.release_render()
    wait_until(lambda: studio.get(f"{ATTEMPT}/{attempt_id}").json()["state"] == "complete", "the attempt to complete")
    as_retained_before_evaluator_kinds(baseline.path, attempt_id)
    body: dict[str, Any] = studio.get(f"{ATTEMPT}/{attempt_id}").json()
    return attempt_id, body


def verdicts_of(result: dict[str, Any], check_id: str) -> dict[str | None, str]:
    return {v["slot_id"]: v["verdict"] for v in result["verdicts"] if v["check_id"] == check_id}


def reasons_of(result: dict[str, Any]) -> list[tuple[str, str | None, str]]:
    return [(r["check_id"], r["slot_id"], r["cause"]) for r in result["qualification"]["reasons"]]


def test_every_failure_kind_and_a_low_score_are_distinct_and_an_evaluation_failure_with_an_image_keeps_it(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_outputs(5, monkeypatch, engine)
    engine.report(
        outputs=[
            {"scores": {"aesthetic": 0.1}},
            {"status": "render_failed"},
            {"status": "evaluator_failed_with_image"},
            {"status": "evaluator_failed_without_image"},
            {},
        ]
    )
    version = baseline.commit(batch_config(check("floor", "aesthetic", at_least(0.5)), seeds=(11, 22, 33, 44, 55)))
    with open_studio(baseline.path, engine) as studio:
        attempt_id, before = run_to_attempt(studio, engine, version, baseline)
        (launch,) = engine.invocations()
        shutil.rmtree(launch.run_dir)
        after = studio.get(f"{ATTEMPT}/{attempt_id}").json()
        kept = studio.get(after["result"]["slots"][2]["image"]["url"])

    slots = after["result"]["slots"]
    assert after == before
    assert [s["status"] for s in slots] == [
        "scored",
        "render_failed",
        "evaluation_failed_with_image",
        "evaluation_failed_without_image",
        "scored",
    ]
    assert slots[0]["scores"] == {"aesthetic": 0.1}
    assert slots[2] == {
        "slot_id": "output-3",
        "index": 3,
        "status": "evaluation_failed_with_image",
        "image": available_image(attempt_id, "output-3", fake_png(11, 2)),
    }
    assert slots[1] == {"slot_id": "output-2", "index": 2, "status": "render_failed"}
    assert slots[3] == {"slot_id": "output-4", "index": 4, "status": "evaluation_failed_without_image"}
    assert kept.content == fake_png(11, 2)
    assert verdicts_of(after["result"], "floor") == {
        "output-1": "failed",
        "output-2": "unverified",
        "output-3": "unverified",
        "output-4": "unverified",
        "output-5": "passed",
    }
    assert reasons_of(after["result"]) == [
        ("floor", "output-1", "failed"),
        ("floor", "output-2", "missing_evidence"),
        ("floor", "output-3", "missing_evidence"),
        ("floor", "output-4", "missing_evidence"),
    ]


@pytest.mark.parametrize(
    "ending",
    [
        pytest.param("failed", id="the engine ends without writing a manifest"),
        pytest.param("manifest_failed", id="the manifest is failed and every output is missing"),
    ],
)
def test_a_run_that_ends_without_usable_outputs_shows_every_declared_slot_as_missing_and_does_not_qualify(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    monkeypatch: pytest.MonkeyPatch,
    ending: str,
) -> None:
    allow_outputs(2, monkeypatch, engine)
    engine.report(ending=ending)
    version = baseline.commit(batch_config(check("floor", "aesthetic", at_least(0.5)), seeds=(11, 22)))
    with open_studio(baseline.path, engine) as studio:
        _, attempt = run_to_attempt(studio, engine, version, baseline)

    result = attempt["result"]
    assert attempt["state"] == "complete"
    assert attempt["progress"] is None
    assert result["slots"] == [
        {"slot_id": "output-1", "index": 1, "status": "missing"},
        {"slot_id": "output-2", "index": 2, "status": "missing"},
    ]
    assert result["evaluation_version"] == EVALUATION_VERSION
    assert verdicts_of(result, "floor") == {"output-1": "unverified", "output-2": "unverified"}
    assert result["qualification"]["qualifies"] is False
    assert reasons_of(result) == [("floor", "output-1", "missing_evidence"), ("floor", "output-2", "missing_evidence")]


@pytest.mark.parametrize(
    "report",
    [
        pytest.param(
            {"outputs": [{"status": "render_failed"}, {"status": "evaluator_failed_with_image"}]}, id="failures"
        ),
        pytest.param(
            {"outputs": [{"status": "missing"}, {"status": "evaluator_failed_without_image"}]}, id="absences"
        ),
        pytest.param({"ending": "failed"}, id="the run ended"),
        pytest.param({"ending": "manifest_failed"}, id="the manifest failed"),
    ],
)
def test_the_engines_text_about_a_failure_is_in_the_attempts_recorded_details_and_in_no_image_response_or_log(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    report: dict[str, Any],
) -> None:
    allow_outputs(2, monkeypatch, engine)
    engine.report(**report)
    caplog.set_level("DEBUG")
    version = baseline.commit(batch_config(check("floor", "aesthetic", at_least(0.5)), seeds=(11, 22)))
    with open_studio(baseline.path, engine) as studio:
        attempt_id, attempt = run_to_attempt(studio, engine, version, baseline)
        responses = [json.dumps(attempt), studio.get(f"{ATTEMPT}/{attempt_id}").text]
        responses += [studio.get(f"{ATTEMPT}/{attempt_id}/outputs/output-{n}/image").text for n in (1, 2)]

    details = attempt["error_details"]
    assert details["state"] == "recorded"
    assert DIAGNOSTIC in json.dumps(details)
    assert "ENGINE-FREE-TEXT" not in caplog.text and "CUDA" not in caplog.text


def test_a_manifest_with_an_unknown_output_status_is_a_malformed_report_that_repeats_none_of_it(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allow_outputs(2, monkeypatch, engine)
    engine.linger_after_finishing()  # the process stays alive, so the unreadable manifest is a failure and not a death
    engine.report(outputs=[{}, {"status": f"exploded: {DIAGNOSTIC}"}])
    caplog.set_level("DEBUG")
    version = baseline.commit(batch_config(check("floor", "aesthetic", at_least(0.5)), seeds=(11, 22)))
    with open_studio(baseline.path, engine) as studio:
        attempt_id = approve(studio, version).json()["attempt_id"]
        (launch,) = engine.await_launches(1)
        engine.release_render()
        wait_until(lambda: (launch.evaluation_dir / "manifest.json").exists(), "the engine's manifest")
        response = studio.get(f"{ATTEMPT}/{attempt_id}")
        recorded = engine_text_anywhere_trellis_wrote(baseline.path, attempt_id)
        engine.release_exit()

    assert response.status_code == 502
    assert response.json()["error"]["kind"] == "engine_report_malformed"
    for text in [response.text, *recorded, caplog.text]:
        assert "ENGINE-FREE-TEXT" not in text
        assert "exploded" not in text
        assert "CUDA" not in text
