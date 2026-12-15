"""A substitute comfy-opt engine for routine tests. It runs as its own process and renders nothing.

It stands in for `clo evaluate` under the manifest assumption in plans/baseline-execution/spec.md and is invoked as

    <engine command> evaluate --run-dir DIR --run-id ID --workflow FILE --goal-spec FILE

The goal spec is a JSON object: `evaluation_version`, `seeds` (list of int), `output_count`, `bindings`
(list of `{"slot", "reference_file"}`) and `checks` (list of `{"id", "measure"}`).

It writes `status.json` and `manifest.json` into the run directory, each replaced atomically, and one image per
declared output under `outputs/`. Its pace is set by marker files in the directory named by
SUBSTITUTE_ENGINE_CONTROL, so a test orders it without sleeping:

- it records the invocation under `invocations/` and reports `running` before anything else;
- it renders only once `release-render` exists;
- when `linger` exists it stays alive after the terminal status until `release-exit` exists.

Evidence is the default `SCORES` for every output and nothing else, which is a manifest that reports no detections
and no aggregates. A test shapes what the manifest reports with `report.json` in the control directory, a JSON object:

- `outputs`: a list, one entry per output in order, each with optional `scores` (axis to number), optional
  `detections` (a list of `{"element", "evidence"}`; an empty list reports that nothing was detected, and leaving the
  key out reports no detection evidence at all) and optional `check_results` (check id to the engine's own pass or
  fail, which Trellis must never use);
- `aggregates`: optional, axis to number, reported once for the set of outputs.

The manifest then carries, per output, `scores`, `detections` and `check_results` as given, and `aggregates`.
"""

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

POLL_SECONDS = 0.02
GIVE_UP_SECONDS = 60
SCORES = {"aesthetic": 0.8125, "adherence": 0.5}


def fake_png(seed: int) -> bytes:
    """The bytes this engine writes as the image rendered for `seed`."""
    return b"\x89PNG\r\n\x1a\n" + f"substitute-image-{seed}".encode()


def _report(control: Path) -> dict[str, Any]:
    path = control / "report.json"
    return json.loads(path.read_text()) if path.exists() else {}


def _write_atomically(path: Path, content: object) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(json.dumps(content))
    os.replace(temporary, path)


def _wait_for(marker: Path) -> None:
    deadline = time.monotonic() + GIVE_UP_SECONDS
    while not marker.exists():
        if time.monotonic() > deadline:
            sys.exit(f"substitute engine gave up waiting for {marker.name}")
        time.sleep(POLL_SECONDS)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["evaluate"])
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--workflow", type=Path, required=True)
    parser.add_argument("--goal-spec", type=Path, required=True)
    args = parser.parse_args()
    control = Path(os.environ["SUBSTITUTE_ENGINE_CONTROL"])
    goal = json.loads(args.goal_spec.read_text())
    total = goal["output_count"]

    (control / "invocations").mkdir(exist_ok=True)
    workflow = args.workflow.read_bytes()
    (control / "invocations" / f"{args.run_id}.workflow").write_bytes(workflow)
    _write_atomically(
        control / "invocations" / f"{args.run_id}.json",
        {
            "run_id": args.run_id,
            "run_dir": str(args.run_dir),
            "workflow_sha256": hashlib.sha256(workflow).hexdigest(),
            "seeds": goal["seeds"],
            "output_count": total,
            "bindings": goal["bindings"],
            "evaluation_version": goal["evaluation_version"],
        },
    )

    args.run_dir.mkdir(parents=True, exist_ok=True)
    status = args.run_dir / "status.json"
    _write_atomically(status, {"run_id": args.run_id, "state": "running", "completed": 0, "total": total})
    _wait_for(control / "release-render")

    (args.run_dir / "outputs").mkdir(exist_ok=True)
    report = _report(control)
    shaped = report.get("outputs", [])
    outputs = []
    for index, seed in enumerate(goal["seeds"][:total]):
        relative = f"outputs/{index:05d}.png"
        (args.run_dir / relative).write_bytes(fake_png(seed))
        wanted = shaped[index] if index < len(shaped) else {}
        output = {
            "replica_index": index,
            "output_node": "9",
            "output_index": 0,
            "file": relative,
            "status": "scored",
            "scores": wanted.get("scores", SCORES),
        }
        if "detections" in wanted:
            output["detections"] = wanted["detections"]
        if "check_results" in wanted:
            output["check_results"] = [{"id": id_, "passed": passed} for id_, passed in wanted["check_results"].items()]
        outputs.append(output)
    manifest = {
        "run_id": args.run_id,
        "evaluation_version": goal["evaluation_version"],
        "bindings": goal["bindings"],
        "outputs": outputs,
    }
    if "aggregates" in report:
        manifest["aggregates"] = report["aggregates"]
    _write_atomically(args.run_dir / "manifest.json", manifest)
    _write_atomically(status, {"run_id": args.run_id, "state": "succeeded", "completed": total, "total": total})

    if (control / "linger").exists():
        _wait_for(control / "release-exit")


if __name__ == "__main__":
    main()
