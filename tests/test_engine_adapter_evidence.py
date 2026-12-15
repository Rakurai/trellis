"""The engine adapter reads per-element detections and aggregates beside the per-axis scores (slice #86, R1, R3, R4).

All knowledge of the manifest stays in the adapter. The assumption it reads: each output may carry `detections`, a list
of `{"element", "evidence"}` where `evidence` is an opaque reference to the location in the output, and the manifest
may carry `aggregates`, a map from axis to number. A key that is absent means the engine reported no evidence of that
kind, which differs from a key reporting nothing found. The engine's own `check_results` are not read.
"""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from baseline_support import SubstituteEngine
from test_engine_adapter import request as launch_request
from test_engine_adapter import settled
from trellis_studio.engine_adapter import (
    Detection,
    EngineAdapter,
    Finished,
    FinishedOutput,
    LaunchedRun,
    MalformedReport,
    ProcessIdentity,
)


def write_manifest(directory: Path, output: dict[str, Any], **manifest: object) -> LaunchedRun:
    (directory / "outputs").mkdir(exist_ok=True)
    (directory / "outputs" / "00000.png").write_bytes(b"png")
    base = {"replica_index": 0, "file": "outputs/00000.png", "status": "scored", "scores": {"a": 1.0}}
    body = {"evaluation_version": "eval-3", "outputs": [{**base, **output}], **manifest}
    (directory / "manifest.json").write_text(json.dumps(body))
    return LaunchedRun("run-1", directory, ProcessIdentity(1, datetime.now(UTC)))


def read_finished(run: LaunchedRun) -> Finished:
    report = asyncio.run(EngineAdapter(["x"]).read(run))
    assert isinstance(report, Finished)
    return report


def test_detections_and_aggregates_are_read_with_their_evidence_references(tmp_path: Path) -> None:
    run = write_manifest(
        tmp_path,
        {
            "detections": [
                {"element": "watermark", "evidence": "region-3"},
                {"element": "logo", "evidence": "region-7"},
            ]
        },
        aggregates={"a": 0.75},
    )

    report = read_finished(run)

    (output,) = report.outputs
    assert isinstance(output, FinishedOutput)
    assert output.detections == (Detection("watermark", "region-3"), Detection("logo", "region-7"))
    assert report.aggregates == {"a": 0.75}


def test_no_detection_key_is_no_evidence_and_an_empty_list_is_a_report_that_nothing_was_found(tmp_path: Path) -> None:
    (tmp_path / "unreported").mkdir()
    (tmp_path / "reported").mkdir()

    unreported = read_finished(write_manifest(tmp_path / "unreported", {}))
    reported = read_finished(write_manifest(tmp_path / "reported", {"detections": []}))

    unreported_output, reported_output = unreported.outputs[0], reported.outputs[0]
    assert isinstance(unreported_output, FinishedOutput)
    assert isinstance(reported_output, FinishedOutput)
    assert unreported_output.detections is None
    assert reported_output.detections == ()
    assert unreported.aggregates is None


def test_the_engines_own_check_results_are_not_part_of_what_the_adapter_reports(tmp_path: Path) -> None:
    run = write_manifest(tmp_path, {"check_results": [{"id": "floor", "passed": True}]})

    (output,) = read_finished(run).outputs

    assert not hasattr(output, "check_results")
    assert not any("pass" in name for name in vars(output))


@pytest.mark.parametrize(
    "malformed",
    [
        pytest.param({"detections": [{"element": "watermark"}]}, id="a detection with no evidence reference"),
        pytest.param({"detections": [{"element": 3, "evidence": "r"}]}, id="an element that is not a name"),
        pytest.param({"detections": "watermark"}, id="detections that are not a list"),
    ],
)
def test_a_malformed_detection_is_a_typed_failure_not_a_dropped_item(tmp_path: Path, malformed: dict[str, Any]) -> None:
    run = write_manifest(tmp_path, malformed)

    with pytest.raises(MalformedReport):
        asyncio.run(EngineAdapter(["x"]).read(run))


def test_aggregates_that_are_not_numbers_are_a_typed_failure(tmp_path: Path) -> None:
    run = write_manifest(tmp_path, {}, aggregates={"a": "high"})

    with pytest.raises(MalformedReport):
        asyncio.run(EngineAdapter(["x"]).read(run))


def test_evidence_the_substitute_engine_writes_reaches_the_adapter(engine: SubstituteEngine, tmp_path: Path) -> None:
    engine.report(
        outputs=[{"scores": {"a": 0.25}, "detections": [{"element": "watermark", "evidence": "region-3"}]}],
        aggregates={"a": 0.25},
    )
    adapter = EngineAdapter(engine.command)

    async def scenario() -> Finished:
        run = await adapter.launch(launch_request(tmp_path / "run"))
        engine.release_render()
        report = await settled(adapter, run)
        assert isinstance(report, Finished)
        return report

    report = asyncio.run(scenario())

    (output,) = report.outputs
    assert isinstance(output, FinishedOutput)
    assert output.scores == {"a": 0.25}
    assert output.detections == (Detection("watermark", "region-3"),)
    assert report.aggregates == {"a": 0.25}
