"""Support for the standalone-result replay tests: producer-faithful manifests and run directories, built offline.

The manifest shapes follow comfy-opt's `core/run_record.py` and `evaluator.py` at 1444acb: layout version 1, an
evaluator `kind` of `stub` or `pipeline` with optional `components`, and per-output `detections`, `dedupe_group`,
`metrics` and `missing_evidence`. An unjudged pipeline run (`analyst_skipped`, no analyst) is `complete` with empty
aggregates and every decoded output `evaluator_failed_with_image` carrying `analyst_not_configured` missing evidence.
Nothing here imports comfy-opt or reads a retained sample; every image is a few synthetic bytes.
"""

import asyncio
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from baseline_support import live_identity
from trellis_studio.engine_adapter import EngineAdapter, EngineCommands, EngineReport, LaunchedRun, ProcessIdentity

RUN_ID = "replay-0001"
SHAPES = Path(__file__).with_name("engine_shapes")
ADAPTER = EngineAdapter(EngineCommands(import_command=["unused"], evaluate_command=["unused"]), "http://127.0.0.1:8188")
DIAGNOSTIC = "PRODUCER-FREE-TEXT-5e2b: out of memory at /home/secret/private-model.safetensors"
COMPONENTS = {"analyst": "none", "analyst_model": None, "analyst_prompt_version": None, "metrics": "metrics-1"}


def png(replica: int, node: str, index: int) -> bytes:
    """The bytes of the image retained for one identity; distinct for every (replica, node, output index)."""
    return b"\x89PNG\r\n\x1a\n" + f"replay-{replica}-{node}-{index}".encode()


def file_of(replica: int, node: str, index: int) -> str:
    return f"outputs/replica-{replica}/{node}-{index}/ComfyUI_00001_.png"


def output(
    replica: int,
    node: str,
    index: int,
    *,
    status: str = "scored",
    scores: dict[str, float] | None = None,
    run_id: str = RUN_ID,
    file: str | None = "",
    missing: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """One output record as the pipeline evaluator writes it. `file=""` means the identity's own conventional file. A
    `scored` output always carries scores, as the producer writes it; `scores` left out gives it a placeholder."""
    if status == "scored" and scores is None:
        scores = {"aesthetic": 0.5}
    path = file_of(replica, node, index) if file == "" else file
    return {
        "identity": {"run_id": run_id, "replica_index": replica, "node_id": node, "output_index": index},
        "status": status,
        "file": path,
        "sha256": hashlib.sha256(png(replica, node, index)).hexdigest() if path else None,
        "decoded": path is not None,
        "width": 512 if path else None,
        "height": 512 if path else None,
        "scores": scores,
        "detections": None,
        "checks": [],
        "dedupe_group": 0 if path else None,
        "metrics": None,
        "missing_evidence": missing or [],
    }


def replica(index: int, outputs: list[dict[str, Any]]) -> dict[str, Any]:
    seeds = {"3.seed": 100 + index}
    return {"replica_index": index, "seeds": seeds, "outputs": outputs, "graph_sha256": None, "failure": None}


def manifest(replicas: list[dict[str, Any]], *, kind: str = "pipeline", **changes: Any) -> dict[str, Any]:
    """A complete manifest. `kind="stub"` is the old placeholder evaluator; any other label is as written."""
    body: dict[str, Any] = {
        "layout_version": 1,
        "run_id": RUN_ID,
        "state": "complete",
        "graph_sha256": None,
        "evaluator": {"version": "ev-9", "kind": kind, "components": COMPONENTS},
        "replicas": replicas,
        "aggregates": {"aesthetic": 0.4, "weighted_blend": 0.4},
        "references": [],
        "failure": None,
        "prose": {"outputs": {}, "diagnostic": DIAGNOSTIC},
        "seed_strategy": None,
        "seed_detection": None,
        "metrics": None,
        "missing_evidence": {},
        "analyst_skipped": None,
    }
    body.update(changes)
    return body


def lay_out(tmp_path: Path, body: dict[str, Any], files: list[tuple[int, str, int]]) -> Path:
    """A disposable run directory in the producer's layout: `status.json`, `manifest.json` and one retained image for
    each listed identity. Returns the run directory the adapter is pointed at."""
    run_dir = tmp_path / "run"
    evaluation = run_dir / "evaluations" / RUN_ID
    for replica_index, node, index in files:
        target = evaluation / file_of(replica_index, node, index)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(png(replica_index, node, index))
    evaluation.mkdir(parents=True, exist_ok=True)
    status = json.loads((SHAPES / "status.complete.json").read_text()) | {"run_id": RUN_ID}
    (evaluation / "status.json").write_text(json.dumps(status))
    (evaluation / "manifest.json").write_text(json.dumps(body))
    return run_dir


def read(run_dir: Path, expected_outputs: int, *, alive: bool = False, run_id: str = RUN_ID) -> EngineReport:
    gone = ProcessIdentity(live_identity().pid, datetime(2000, 1, 1, tzinfo=UTC))
    run = LaunchedRun(run_id, run_dir, live_identity() if alive else gone)
    return asyncio.run(ADAPTER.read(run, expected_outputs))
