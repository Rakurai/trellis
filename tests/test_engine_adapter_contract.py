"""The engine adapter reads the engine's real status and manifest (live baseline slice 1, R3, R4, R5).

The files are the engine's shapes in `tests/engine_shapes/`. A run's files are
`<run dir>/evaluations/<run id>/status.json` and `manifest.json`, and its images are named relative to that directory.
The interface these tests fix, all in `trellis_studio.engine_adapter` unless stated:

- `EngineAdapter.read(run, expected_outputs)`: `expected_outputs` is the number of output slots the attempt approved.
- `Running(completed=0, total=1)` while the process lives and the status says `running`.
- `Finished(outputs, aggregates, explanation)`: `outputs` has one entry per approved slot in manifest order, each
  `FinishedOutput(slot, image_path, scores, detections)`, `RenderFailed(slot)`, `EvaluationFailed(slot, image_path)` or
  `MissingOutput(slot)`, with `slot` the zero-based position. The engine reports no detections, so they are `None`.
  `explanation` is `None` for a result that was not a failure.
- `EndedWithoutOutput(explanation)` for a terminal `failed` status with no manifest.
- `Interrupted(explanation)` for a gone process whose files are not terminal or are not in a shape the adapter knows.
  `explanation` is `None` for a plain death and `Explanation.RESULT_UNRECOGNIZED` for an unrecognized shape.
  While the process lives, an unrecognized shape raises `MalformedReport`.
- `Explanation`, in `trellis_studio.explanations`: the closed vocabulary of the fixed explanations. The engine's
  `message` and `prose` are never read, logged or carried by any report.
"""

import asyncio
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from baseline_support import live_identity
from trellis_studio.engine_adapter import (
    EndedWithoutOutput,
    EngineAdapter,
    EngineCommands,
    EngineReport,
    EvaluationFailed,
    Finished,
    FinishedOutput,
    Interrupted,
    LaunchedRun,
    MalformedReport,
    MissingOutput,
    ProcessIdentity,
    Running,
)
from trellis_studio.explanations import Explanation

SHAPES = Path(__file__).with_name("engine_shapes")
RUN_ID = "attempt-0001"
MESSAGE = "ENGINE-MESSAGE-91c4: out of memory in /home/secret/model.safetensors"
IMAGE = "outputs/replica-0/9-0/ComfyUI_00001_.png"
ADAPTER = EngineAdapter(EngineCommands(import_command=["unused"], evaluate_command=["unused"]), "http://127.0.0.1:8188")


def shape(name: str) -> dict[str, Any]:
    body: dict[str, Any] = json.loads((SHAPES / name).read_text())
    return body


def stub_manifest() -> dict[str, Any]:
    return shape("manifest.complete-scored-stub.json")


def lay_out(tmp_path: Path, *, status: dict[str, Any] | None, manifest: dict[str, Any] | None = None) -> Path:
    """A run directory in the engine's layout holding the given files and the scored output's image."""
    run_dir = tmp_path / "run"
    evaluation = run_dir / "evaluations" / RUN_ID
    (evaluation / "outputs" / "replica-0" / "9-0").mkdir(parents=True)
    (evaluation / IMAGE).write_bytes(b"\x89PNG\r\n\x1a\nrendered")
    (tmp_path / "outside.png").write_bytes(b"outside")
    if status is not None:
        (evaluation / "status.json").write_text(json.dumps(status))
    if manifest is not None:
        (evaluation / "manifest.json").write_text(json.dumps(manifest))
    return run_dir


def read(run_dir: Path, *, alive: bool, expected_outputs: int = 1) -> EngineReport:
    gone = ProcessIdentity(live_identity().pid, datetime(2000, 1, 1, tzinfo=UTC))
    run = LaunchedRun(RUN_ID, run_dir, live_identity() if alive else gone)
    return asyncio.run(ADAPTER.read(run, expected_outputs))


def test_a_running_status_with_a_live_process_reports_zero_of_one(tmp_path: Path) -> None:
    run_dir = lay_out(tmp_path, status=shape("status.running.json"))

    assert read(run_dir, alive=True) == Running(completed=0, total=1)


def test_a_complete_manifest_reports_the_scored_output_with_its_image_and_scores(tmp_path: Path) -> None:
    run_dir = lay_out(tmp_path, status=shape("status.complete.json"), manifest=stub_manifest())

    report = read(run_dir, alive=False)

    image = (run_dir / "evaluations" / RUN_ID / IMAGE).resolve()
    assert report == Finished(
        outputs=(FinishedOutput(slot=0, image_path=image, scores={"placeholder_axis": 0.0}, detections=None),),
        aggregates={"placeholder_axis": 0.0, "weighted_blend": 0.0},
        explanation=None,
    )


def test_a_manifest_decides_whether_the_process_lives_or_not(tmp_path: Path) -> None:
    run_dir = lay_out(tmp_path, status=shape("status.running.json"), manifest=stub_manifest())

    assert isinstance(read(run_dir, alive=True), Finished)
    assert isinstance(read(run_dir, alive=False), Finished)


def test_the_engine_status_value_evaluator_failed_with_image_is_a_failed_evaluation_that_keeps_its_image(
    tmp_path: Path,
) -> None:
    manifest = shape("manifest.complete-scored-stub.json")
    output = manifest["replicas"][0]["outputs"][0]
    output.update(status="evaluator_failed_with_image", scores=None)
    run_dir = lay_out(tmp_path, status=shape("status.complete.json"), manifest=manifest)

    report = read(run_dir, alive=False)

    assert isinstance(report, Finished)
    image = (run_dir / "evaluations" / RUN_ID / IMAGE).resolve()
    assert report.outputs == (EvaluationFailed(slot=0, image_path=image),)


def test_a_failed_manifest_reports_the_missing_slot_and_its_fixed_explanation_without_the_prose(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    manifest = shape("manifest.failed-submit-rejected.json")
    manifest["prose"] = {"failure": MESSAGE}
    run_dir = lay_out(tmp_path, status=shape("status.complete.json"), manifest=manifest)

    with caplog.at_level(logging.DEBUG):
        report = read(run_dir, alive=False)

    assert report == Finished(
        outputs=(MissingOutput(slot=0),), aggregates={}, explanation=Explanation.WORKFLOW_REJECTED
    )
    assert "ENGINE-MESSAGE" not in repr(report) + caplog.text


FAILURES = [
    ("unreachable", "comfy_unreachable", Explanation.COMFYUI_UNREACHABLE),
    ("submit", "comfy_rejected", Explanation.WORKFLOW_REJECTED),
    ("runtime", "ValueError", Explanation.RENDER_FAILED),
    ("runtime", None, Explanation.RENDER_FAILED),
    ("decode", None, Explanation.OUTPUT_UNREADABLE),
    ("mcp", "comfy_response_unrecognized", Explanation.COMFYUI_EXCHANGE_FAILED),
    ("mcp", "run_timeout", Explanation.RENDER_TIMED_OUT),
    (None, "invalid_goal", Explanation.ENGINE_SETUP_FAILED),
    (None, "evaluator_failed", Explanation.SCORING_FAILED),
    ("a-phase-from-a-later-engine", "anything", Explanation.RESULT_UNRECOGNIZED),
]


@pytest.mark.parametrize(("phase", "code", "expected"), FAILURES)
@pytest.mark.parametrize("alive", [True, False])
def test_a_terminal_failed_status_without_a_manifest_ends_the_run_with_the_explanation_its_phase_and_code_choose(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    phase: str | None,
    code: str | None,
    expected: Explanation,
    alive: bool,
) -> None:
    status = shape("status.failed-unreachable.json")
    status["failure"] = {"phase": phase, "code": code, "message": MESSAGE, "node_id": None}
    run_dir = lay_out(tmp_path, status=status)

    with caplog.at_level(logging.DEBUG):
        report = read(run_dir, alive=alive)

    assert report == EndedWithoutOutput(explanation=expected)
    assert "ENGINE-MESSAGE" not in repr(report) + caplog.text


def test_a_process_that_is_gone_with_a_running_status_and_no_manifest_is_interrupted_without_an_explanation(
    tmp_path: Path,
) -> None:
    run_dir = lay_out(tmp_path, status=shape("status.running.json"))

    assert read(run_dir, alive=False) == Interrupted(explanation=None)


def unrecognized(change: str) -> dict[str, Any]:
    manifest = shape("manifest.complete-scored-stub.json")
    output = manifest["replicas"][0]["outputs"][0]
    match change:
        case "evaluator kind other than the placeholder scorer":
            manifest["evaluator"]["kind"] = "clip-aesthetic"
        case "no evaluator kind":
            del manifest["evaluator"]["kind"]
        case "a layout version this adapter does not know":
            manifest["layout_version"] = 2
        case "an output status the adapter does not know":
            output["status"] = "scored_partially"
        case "a scored output with no scores":
            output["scores"] = None
        case "an image outside the run directory":
            output["file"] = "../../../outside.png"
        case "an image that is not there":
            output["file"] = "outputs/replica-0/9-0/gone.png"
        case "a second output the approval did not declare":
            manifest["replicas"][0]["outputs"].append({**output, "identity": {**output["identity"], "node_id": "11"}})
        case "no replica":
            manifest["replicas"] = []
        case "a manifest missing its required fields":
            return {"state": "complete"} | {"replicas": "none"}
        case _:
            raise AssertionError(change)
    return manifest


UNRECOGNIZED = [
    "evaluator kind other than the placeholder scorer",
    "no evaluator kind",
    "a layout version this adapter does not know",
    "an output status the adapter does not know",
    "a scored output with no scores",
    "an image outside the run directory",
    "an image that is not there",
    "a second output the approval did not declare",
    "no replica",
    "a manifest missing its required fields",
]


@pytest.mark.parametrize("change", UNRECOGNIZED)
def test_an_unrecognized_manifest_is_interrupted_with_the_unrecognized_explanation_once_the_process_is_gone(
    tmp_path: Path, change: str
) -> None:
    run_dir = lay_out(tmp_path, status=shape("status.complete.json"), manifest=unrecognized(change))

    assert read(run_dir, alive=False) == Interrupted(explanation=Explanation.RESULT_UNRECOGNIZED)


@pytest.mark.parametrize("change", UNRECOGNIZED)
def test_an_unrecognized_manifest_is_a_typed_failure_while_the_process_lives(tmp_path: Path, change: str) -> None:
    run_dir = lay_out(tmp_path, status=shape("status.complete.json"), manifest=unrecognized(change))

    with pytest.raises(MalformedReport):
        read(run_dir, alive=True)


def test_a_manifest_with_fewer_outputs_than_the_attempt_approved_is_unrecognized(tmp_path: Path) -> None:
    run_dir = lay_out(tmp_path, status=shape("status.complete.json"), manifest=stub_manifest())

    assert read(run_dir, alive=False, expected_outputs=2) == Interrupted(explanation=Explanation.RESULT_UNRECOGNIZED)


def test_files_in_the_run_directory_root_are_not_the_engines_report(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "status.json").write_text(json.dumps(shape("status.complete.json")))
    (run_dir / "manifest.json").write_text(json.dumps(shape("manifest.complete-scored-stub.json")))

    assert read(run_dir, alive=False) == Interrupted(explanation=None)
