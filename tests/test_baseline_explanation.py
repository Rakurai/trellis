"""A run that fails or is not recognized explains itself in fixed plain words (live baseline slice 1, R4 and R5),
through real routes and real Git, with the substitute engine as a separate process. No real render.

Wire contract (Pydantic owns it). An attempt view has `explanation`, `null` or `{code, text}`: `code` is one of the
closed set of `trellis_studio.explanations.Explanation` and `text` is the fixed sentence the server chose for it, never
built from anything the engine wrote. The engine's free text (the substitute's `DIAGNOSTIC`) reaches no response, no
attempt record, no log and no error. The explanation is retained with the result, so it survives a restart and the
removal of the engine's files, and a record written before the field existed reads as no explanation.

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

from baseline_support import BaselineProject, SubstituteEngine, open_studio, wait_until
from test_baseline_approval import approve, await_complete
from test_baseline_partial import engine_text_anywhere_trellis_wrote
from test_baseline_restart import RUN_CONFIG, await_state, record_of, view
from test_baseline_run_again import error_kind, run_again
from test_baseline_trust import ATTEMPT, Surfaces

DIAGNOSTIC_MARKER = "ENGINE-FREE-TEXT"

FAILURES = [
    ("unreachable", "comfy_unreachable", "comfyui_unreachable"),
    ("submit", "comfy_rejected", "workflow_rejected"),
    ("runtime", "ValueError", "render_failed"),
    ("runtime", None, "render_failed"),
    ("decode", None, "output_unreadable"),
    ("mcp", "comfy_response_unrecognized", "comfyui_exchange_failed"),
    ("mcp", "run_timeout", "render_timed_out"),
    (None, "invalid_goal", "engine_setup_failed"),
    (None, "evaluator_failed", "scoring_failed"),
    ("a-phase-from-a-later-engine", "anything", "result_unrecognized"),
]
UNRECOGNIZED: dict[str, dict[str, Any]] = {
    "an evaluator that is not the placeholder scorer": {"evaluator_kind": "clip-aesthetic"},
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


@pytest.mark.parametrize("ending", ["failed", "manifest_failed"])
@pytest.mark.parametrize(("phase", "code", "expected"), FAILURES)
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


@pytest.mark.parametrize("flow", ["a failed status", "a failed manifest", "an unrecognized manifest"])
def test_the_engines_free_text_reaches_no_response_record_log_or_error(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture, flow: str
) -> None:
    caplog.set_level(logging.DEBUG)
    engine.linger_after_finishing()
    match flow:
        case "a failed status":
            engine.report(ending="failed", failure={"phase": "runtime", "code": "ValueError"})
        case "a failed manifest":
            engine.report(ending="manifest_failed", failure={"phase": "submit", "code": "comfy_rejected"})
        case _:
            engine.report(outputs=[{"status": "scored_partially"}])
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        seen = Surfaces(studio)
        attempt_id = str(seen.approve(version).json()["attempt_id"])
        (launch,) = engine.await_launches(1)
        engine.release_render()
        wait_until(
            lambda: any((launch.evaluation_dir / name).exists() for name in ("manifest.json", "status.json")),
            "the engine's report",
        )
        if flow == "an unrecognized manifest":
            wait_until(lambda: (launch.evaluation_dir / "manifest.json").exists(), "the engine's manifest")
            assert seen.get(f"{ATTEMPT}/{attempt_id}").status_code == 502
            engine.release_exit()
            assert engine.await_exit(attempt_id) == 0
        seen.await_state(attempt_id, "interrupted" if flow == "an unrecognized manifest" else "complete")
        seen.read_everything(attempt_id)
        seen.get(RUN_CONFIG)
        engine.release_exit()
        recorded = engine_text_anywhere_trellis_wrote(baseline.path, attempt_id)

    for label, text in seen.responses:
        assert DIAGNOSTIC_MARKER not in text, label
    for text in [*recorded, caplog.text]:
        assert DIAGNOSTIC_MARKER not in text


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
