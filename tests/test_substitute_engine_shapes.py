"""The substitute engine writes the engine's record shapes (live baseline slice 1, R6).

The status and manifest the substitute emits for a default run, a failed run and a failure with a kind other than the
placeholder scorer have the same key structure and value types as the fixtures in `tests/engine_shapes/`, compared
recursively here and not by the substitute's own code, and the real `EngineAdapter.read` reads each as the expected
report. A recorded file replacing a fixture therefore keeps the routine suite honest about the engine.

Maps whose keys are data (scores, aggregates, seeds, prose) compare their value types only.
"""

import asyncio
import json
from pathlib import Path
from typing import Any

from adapter_support import reported, request
from baseline_support import SubstituteEngine
from trellis_studio.engine_adapter import (
    EndedWithoutOutput,
    EngineAdapter,
    EngineReport,
    Finished,
    FinishedOutput,
    LaunchedRun,
    MalformedReport,
    MissingOutput,
)
from trellis_studio.explanations import Explanation

SHAPES = Path(__file__).with_name("engine_shapes")
DATA_KEYED = {"scores", "aggregates", "seeds", "prose"}


def fixture(name: str) -> Any:
    return json.loads((SHAPES / name).read_text())


def same_shape(emitted: Any, expected: Any, where: str = "$") -> None:
    """Fail unless `emitted` has the key structure and value types of `expected`."""
    if isinstance(expected, dict):
        assert isinstance(emitted, dict), f"{where}: {type(emitted).__name__} is not an object"
        if where.rsplit(".", 1)[-1] in DATA_KEYED:
            kinds = {type(value) for value in expected.values()}
            assert {type(value) for value in emitted.values()} <= kinds or not kinds, f"{where}: value types differ"
            return
        assert set(emitted) == set(expected), f"{where}: keys {sorted(emitted)} differ from {sorted(expected)}"
        for key, value in expected.items():
            same_shape(emitted[key], value, f"{where}.{key}")
    elif isinstance(expected, list):
        assert isinstance(emitted, list), f"{where}: {type(emitted).__name__} is not a list"
        for index, item in enumerate(emitted):
            if expected:
                same_shape(item, expected[0], f"{where}[{index}]")
    else:
        assert type(emitted) is type(expected), f"{where}: {type(emitted).__name__} is not {type(expected).__name__}"


def run_substitute(
    engine: SubstituteEngine, tmp_path: Path, until: type
) -> tuple[Path, EngineReport]:
    adapter = EngineAdapter(engine.commands, "http://127.0.0.1:8188")
    found: list[Any] = []

    async def scenario() -> None:
        run = await adapter.launch(request(tmp_path))
        engine.release_render()
        found.extend([run, await reported_or_unrecognized(adapter, run, until)])

    asyncio.run(scenario())
    run, report = found
    return run.run_dir / "evaluations" / run.run_id, report


async def reported_or_unrecognized(adapter: EngineAdapter, run: LaunchedRun, until: type) -> EngineReport:
    """Read until the report has the given variant; an unrecognized shape is a failure only while the process lives."""
    for _ in range(1500):
        try:
            return await reported(adapter, run, until)
        except MalformedReport:
            await asyncio.sleep(0.02)
    raise AssertionError("the substitute never reached the expected report")


def test_a_default_run_has_the_shape_of_the_scored_fixtures_and_is_read_as_finished(
    engine: SubstituteEngine, tmp_path: Path
) -> None:
    directory, report = run_substitute(engine, tmp_path, Finished)

    same_shape(json.loads((directory / "manifest.json").read_text()), fixture("manifest.complete-scored-stub.json"))
    assert isinstance(report, Finished)
    (output,) = report.outputs
    assert isinstance(output, FinishedOutput)
    assert output.slot == 0 and output.scores == {"aesthetic": 0.8125}
    assert report.aggregates == {"aesthetic": 0.8125, "weighted_blend": 0.0}
    assert report.explanation is None
    same_shape(asyncio.run(_status_complete(directory)), fixture("status.complete.json"))


async def _status_complete(directory: Path) -> Any:
    for _ in range(1500):
        status = json.loads((directory / "status.json").read_text())
        if status["state"] == "complete":
            return status
        await asyncio.sleep(0.02)
    raise AssertionError("the status never completed")


def test_a_failed_manifest_and_a_failed_status_have_the_shapes_of_the_failed_fixtures_and_are_read_as_failures(
    engine: SubstituteEngine, tmp_path: Path
) -> None:
    engine.report(ending="manifest_failed", failure={"phase": "submit", "code": "comfy_rejected"})
    directory, report = run_substitute(engine, tmp_path / "manifest", Finished)

    same_shape(json.loads((directory / "manifest.json").read_text()), fixture("manifest.failed-submit-rejected.json"))
    assert report == Finished(outputs=(MissingOutput(0),), aggregates={}, explanation=Explanation.WORKFLOW_REJECTED)

    engine.report(ending="failed", failure={"phase": "unreachable", "code": "comfy_unreachable"})
    directory, report = run_substitute(engine, tmp_path / "status", EndedWithoutOutput)

    same_shape(json.loads((directory / "status.json").read_text()), fixture("status.failed-unreachable.json"))
    assert report == EndedWithoutOutput(explanation=Explanation.COMFYUI_UNREACHABLE)


def test_an_evaluator_of_another_kind_has_the_shape_of_the_scored_fixture_and_is_read_as_finished_with_its_kind(
    engine: SubstituteEngine, tmp_path: Path
) -> None:
    engine.report(evaluator_kind="clip-aesthetic")
    directory, report = run_substitute(engine, tmp_path, Finished)

    same_shape(json.loads((directory / "manifest.json").read_text()), fixture("manifest.complete-scored-stub.json"))
    assert isinstance(report, Finished)
    (output,) = report.outputs
    assert isinstance(output, FinishedOutput)
    assert output.image_path is not None and output.image_path.read_bytes()
    assert report.evaluator_kind == "clip-aesthetic"
