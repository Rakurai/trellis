"""A run that fails or is not recognized explains itself in fixed plain words (live baseline slice 1, R4 and R5),
through real routes and real Git, with the substitute engine as a separate process. No real render.

Wire contract (Pydantic owns it). An attempt view has `explanation`, `null` or `{code, text}`: `code` is one of the
closed set of `trellis_studio.explanations.Explanation` and `text` is the fixed sentence the server chose for it, never
built from anything the engine wrote. The engine's free text (the substitute's `DIAGNOSTIC`) is retained with the
attempt as its recorded error details: the attempt view's `error_details` (`{"state": "not_recorded"}` or
`{"state": "recorded", "phase", "code", "message", "node_id", "prose"}`, each field null where the record states none)
and the Studio Agent's reads (`tests/content/test_result_evidence.py`) carry them. It reaches no log and no error, and
the fixed `explanation` text is never built from it. The explanation is retained with the result, so it survives a
restart and the removal of the engine's files, and a record written before the field existed reads as no explanation.

State mapping (no new attempt state). A failed manifest or a terminal failed status is a `complete` attempt with every
slot `missing` and `failed` true. A shape the adapter does not recognize is a typed `engine_report_malformed` error
while the engine process lives and an `interrupted` attempt with the explanation `result_unrecognized` once it has
gone. Run again is offered in each case.
"""

import json
import logging
import shutil
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from attempt_support import (
    ATTEMPT,
    RUN_CONFIG,
    approve,
    await_complete,
    await_state,
    error_kind,
    record_of,
    run_again,
    view,
)
from baseline_support import BaselineProject, SubstituteEngine, open_studio, wait_until
from substitute_engine import DIAGNOSTIC
from surface_support import Surfaces

DIAGNOSTIC_MARKER = "ENGINE-FREE-TEXT"

# The adapter's contract test owns the table from phase and code to explanation; these are the two ways a run can end
# in failure, one for each file the engine writes.
FAILURES = [
    pytest.param("failed", "unreachable", "comfy_unreachable", "comfyui_unreachable", id="a failed status"),
    pytest.param("manifest_failed", "submit", "comfy_rejected", "workflow_rejected", id="a failed manifest"),
]
UNRECOGNIZED: dict[str, dict[str, Any]] = {
    "an output status the adapter does not know": {"outputs": [{"status": "scored_partially"}]},
    "a manifest with fewer outputs than the attempt approved": {"outputs": [{"status": "absent"}]},
}


def explanation_of(attempt: dict[str, Any]) -> dict[str, str] | None:
    body: dict[str, str] | None = attempt["explanation"]
    return body


def fail_with(
    studio: TestClient, engine: SubstituteEngine, version: str, ending: str, phase: str | None, code: str | None
) -> dict[str, Any]:
    engine.report(ending=ending, failure={"phase": phase, "code": code})
    attempt_id = str(approve(studio, version).json()["attempt_id"])
    engine.await_launches(1)
    engine.release_render()
    return await_complete(studio, attempt_id)


@pytest.mark.parametrize(("ending", "phase", "code", "expected"), FAILURES)
def test_a_failed_run_is_complete_with_the_fixed_explanation_its_phase_and_code_choose_and_can_run_again(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    ending: str,
    phase: str | None,
    code: str | None,
    expected: str,
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        shown = fail_with(studio, engine, version, ending, phase, code)
        config = studio.get(RUN_CONFIG).json()

    explanation = explanation_of(shown)
    assert explanation is not None
    assert explanation["code"] == expected
    assert explanation["text"].strip()
    assert DIAGNOSTIC_MARKER not in explanation["text"]
    assert shown["state"] == "complete"
    assert shown["failed"] is True
    assert [slot["status"] for slot in shown["result"]["slots"]] == ["missing"]
    assert config["can_run_again"] is True


@pytest.mark.parametrize("change", UNRECOGNIZED)
def test_an_unrecognized_result_is_a_typed_error_while_the_engine_lives_and_interrupted_once_it_is_gone(
    baseline: BaselineProject, engine: SubstituteEngine, change: str
) -> None:
    engine.linger_after_finishing()  # the process stays alive, so the unrecognized shape is an error and not a death
    engine.report(**UNRECOGNIZED[change])
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = str(approve(studio, version).json()["attempt_id"])
        (launch,) = engine.await_launches(1)
        engine.release_render()
        wait_until(lambda: (launch.evaluation_dir / "manifest.json").exists(), "the engine's manifest")
        while_alive = studio.get(f"{ATTEMPT}/{attempt_id}")
        engine.release_exit()
        assert engine.await_exit(attempt_id) == 0
        interrupted = await_state(studio, attempt_id, "interrupted")
        config = studio.get(RUN_CONFIG).json()

        engine.report()
        again = run_again(studio, attempt_id)
        second = await_complete(studio, again.json()["attempt_id"])

    assert (while_alive.status_code, error_kind(while_alive)) == (502, "engine_report_malformed")
    explanation = explanation_of(interrupted)
    assert explanation is not None and explanation["code"] == "result_unrecognized" and explanation["text"].strip()
    assert interrupted["failed"] is False
    assert [slot["status"] for slot in interrupted["result"]["slots"]] == ["missing"]
    assert config["can_run_again"] is True
    assert again.status_code == 200
    assert second["attempt_id"] != attempt_id
    assert [slot["status"] for slot in second["result"]["slots"]] == ["scored"]
    assert explanation_of(second) is None


RECORDED = [
    pytest.param(
        {"ending": "failed", "failure": {"phase": "runtime", "code": "node_error", "node_id": "12"}},
        {"phase": "runtime", "code": "node_error", "message": DIAGNOSTIC, "node_id": "12", "prose": None},
        id="a failed status",
    ),
    pytest.param(
        {"ending": "manifest_failed", "failure": {"phase": "submit", "code": "comfy_rejected"}},
        {
            "phase": "submit",
            "code": "comfy_rejected",
            "message": None,
            "node_id": None,
            "prose": {"failure": DIAGNOSTIC},
        },
        id="a failed manifest",
    ),
]


@pytest.mark.parametrize(("report", "recorded"), RECORDED)
def test_what_the_engine_recorded_of_a_failure_is_in_the_attempt_view_beside_the_fixed_explanation_and_not_in_the_log(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    caplog: pytest.LogCaptureFixture,
    report: dict[str, Any],
    recorded: dict[str, Any],
) -> None:
    caplog.set_level(logging.DEBUG)
    engine.report(**report)
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = str(approve(studio, version).json()["attempt_id"])
        engine.await_launches(1)
        engine.release_render()
        await_complete(studio, attempt_id)
        shown = studio.get(f"{ATTEMPT}/{attempt_id}").json()

    assert shown["error_details"] == {"state": "recorded", **recorded}
    assert shown["explanation"]["text"] and DIAGNOSTIC_MARKER not in shown["explanation"]["text"]
    assert DIAGNOSTIC_MARKER not in caplog.text


def test_an_attempt_that_recorded_no_failure_details_says_so_in_its_view(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = str(approve(studio, version).json()["attempt_id"])
        engine.await_launches(1)
        engine.release_render()
        shown = await_complete(studio, attempt_id)

    assert shown["error_details"] == {"state": "not_recorded"}


def test_a_manifest_the_adapter_does_not_recognize_is_a_typed_error_and_none_of_its_text_is_used_or_logged(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    engine.linger_after_finishing()
    engine.report(outputs=[{"status": "scored_partially"}])
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        seen = Surfaces(studio)
        attempt_id = str(seen.approve(version).json()["attempt_id"])
        (launch,) = engine.await_launches(1)
        engine.release_render()
        wait_until(lambda: (launch.evaluation_dir / "manifest.json").exists(), "the engine's manifest")
        assert seen.get(f"{ATTEMPT}/{attempt_id}").status_code == 502
        engine.release_exit()
        assert engine.await_exit(attempt_id) == 0
        seen.await_state(attempt_id, "interrupted")
        seen.read_everything(attempt_id)
        seen.get(RUN_CONFIG)

    for label, text in seen.responses:
        assert DIAGNOSTIC_MARKER not in text, label
    assert DIAGNOSTIC_MARKER not in caplog.text


def test_the_explanation_survives_a_restart_and_the_removal_of_the_engine_files_and_an_old_record_has_none(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as first:
        before = fail_with(first, engine, version, "manifest_failed", "submit", "comfy_rejected")
    attempt_directory = record_of(baseline, before["attempt_id"]).parent
    shutil.rmtree(attempt_directory / "run")
    shutil.rmtree(attempt_directory / "target")

    with open_studio(baseline.path, engine) as reopened:
        after = view(reopened, before["attempt_id"])

    kept = explanation_of(before)
    assert kept is not None and kept["code"] == "workflow_rejected"
    assert after == before

    record = json.loads(record_of(baseline, before["attempt_id"]).read_text())
    del record["result"]["explanation"]
    record_path: Path = record_of(baseline, before["attempt_id"])
    record_path.write_text(json.dumps(record))

    with open_studio(baseline.path, engine) as reopened:
        old = view(reopened, before["attempt_id"])

    assert old["explanation"] is None
    assert old["state"] == "complete" and old["failed"] is True


def test_a_successful_run_has_no_explanation(baseline: BaselineProject, engine: SubstituteEngine) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = str(approve(studio, version).json()["attempt_id"])
        engine.await_launches(1)
        engine.release_render()
        finished = await_complete(studio, attempt_id)

    assert finished["explanation"] is None
    assert [slot["status"] for slot in finished["result"]["slots"]] == ["scored"]
