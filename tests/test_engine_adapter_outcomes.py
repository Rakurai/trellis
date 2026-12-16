"""The engine adapter reads every per-output outcome and a run that ended without outputs (slice #96, R1, R3, R4, R6).

The assumption it reads (A5, PROVISIONAL, all of it kept in the adapter). Each manifest output has a `status`:
`scored`, `render_failed`, `evaluation_failed_with_image`, `evaluation_failed_without_image` or `missing`. Only
`scored` and `evaluation_failed_with_image` name a retained image in `file`, and only `scored` carries `scores`. A
status file in the terminal state `failed` with no manifest is a run that ended without usable outputs. A manifest
that exists decides the report, as before. Any other status is a malformed manifest. The engine's own `message` is
free text and is never read.

The interface these tests fix: `FinishedOutput` (scored, unchanged), `RenderFailed(replica_index)`,
`EvaluationFailed(replica_index, image_path)` where `image_path` is None for a failure without an image,
`MissingOutput(replica_index)`, `Finished.outputs` holding any of them, and the report variant
`EndedWithoutOutput()`. The adapter reports the outputs the manifest lists; which declared slots it does not list is
the caller's concern.
"""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from baseline_support import live_identity
from substitute_engine import DIAGNOSTIC
from trellis_studio.engine_adapter import (
    EndedWithoutOutput,
    EngineAdapter,
    EngineReport,
    LaunchedRun,
    MalformedReport,
)


def run_in(directory: Path) -> LaunchedRun:
    return LaunchedRun("run-1", directory, live_identity())


def read(directory: Path) -> EngineReport:
    return asyncio.run(EngineAdapter(["x"]).read(run_in(directory)))


def write_manifest(directory: Path, outputs: list[dict[str, Any]]) -> None:
    (directory / "outputs").mkdir(exist_ok=True)
    (directory / "outputs" / "kept.png").write_bytes(b"png")
    (directory / "manifest.json").write_text(json.dumps({"evaluation_version": "eval-3", "outputs": outputs}))


def entry(index: int, status: str, **more: Any) -> dict[str, Any]:
    return {"replica_index": index, "status": status, "message": DIAGNOSTIC, **more}


def test_a_failed_run_with_no_manifest_ended_without_output_even_when_its_recorded_outputs_are_malformed(
    tmp_path: Path,
) -> None:
    """Slice #120, R6: the terminal `failed` status decides, so the unused `outputs` entry is never converted."""
    (tmp_path / "status.json").write_text(
        json.dumps(
            {
                "state": "failed",
                "completed": 1,
                "total": 2,
                "message": DIAGNOSTIC,
                "outputs": [entry(0, f"exploded: {DIAGNOSTIC}")],
            }
        )
    )

    report = read(tmp_path)

    assert report == EndedWithoutOutput()
    assert "ENGINE-FREE-TEXT" not in repr(report)


@pytest.mark.parametrize(
    "outputs",
    [
        pytest.param([entry(0, f"exploded: {DIAGNOSTIC}")], id="an unknown status"),
        pytest.param([entry(0, "scored", file="outputs/kept.png")], id="scored without scores"),
        pytest.param([entry(0, "evaluation_failed_with_image")], id="a retained image that is not named"),
        pytest.param(
            [entry(0, "evaluation_failed_with_image", file="outputs/nothing.png")], id="an image that is not there"
        ),
        pytest.param([entry(0, "evaluation_failed_with_image", file="../outside.png")], id="an image outside the run"),
        pytest.param([entry(0, "render_failed"), entry(0, "missing")], id="the same output twice"),
        pytest.param([entry(-1, "missing")], id="a negative output index"),
    ],
)
def test_a_manifest_outside_the_assumed_shape_is_a_malformed_report_that_repeats_none_of_it(
    tmp_path: Path, outputs: list[dict[str, Any]]
) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (tmp_path / "outside.png").write_bytes(b"png")
    write_manifest(run_dir, outputs)

    with pytest.raises(MalformedReport) as raised:
        read(run_dir)

    assert str(raised.value) == "The engine's manifest.json is malformed."
