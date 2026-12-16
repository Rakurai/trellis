"""The engine adapter reads per-element detections and aggregates beside the per-axis scores (slice #86, R1, R3, R4).

All knowledge of the manifest stays in the adapter. The assumption it reads: each output may carry `detections`, a list
of `{"element", "evidence"}` where `evidence` is an opaque reference to the location in the output, and the manifest
may carry `aggregates`, a map from axis to number. A key that is absent means the engine reported no evidence of that
kind, which differs from a key reporting nothing found. The engine's own `check_results` are not read.
"""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from baseline_support import live_identity
from trellis_studio.engine_adapter import EngineAdapter, LaunchedRun, MalformedReport


def write_manifest(directory: Path, output: dict[str, Any]) -> LaunchedRun:
    (directory / "outputs").mkdir(exist_ok=True)
    (directory / "outputs" / "00000.png").write_bytes(b"png")
    base = {"replica_index": 0, "file": "outputs/00000.png", "status": "scored", "scores": {"a": 1.0}}
    body = {"evaluation_version": "eval-3", "outputs": [{**base, **output}]}
    (directory / "manifest.json").write_text(json.dumps(body))
    return LaunchedRun("run-1", directory, live_identity())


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
