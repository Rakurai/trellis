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

Restart and interruption (slice #109, assumption A10, PROVISIONAL like the rest of the status shape). While it runs, the
engine records every output it has finished in `status.json` as `outputs`: a list of manifest output entries in the
shape below, in the order they finished, with `completed` counting them. The manifest is still written once, at the
end. A run that dies before then has no manifest, and `status.json` is the only durable evidence of what it finished.
Its invocation record also carries the engine's own `pid`, so a test can end the process itself.

A test makes the process end without a terminal report through `report.json`:

- `crash_after`: a count n. After the nth output is recorded it waits for `release-exit` and then exits at once with
  status 1, writing neither a manifest nor a terminal status;
- `ending` set to `manifest_then_crash`: it writes the manifest, leaves `status.json` saying `running`, waits for
  `release-exit` and then exits at once with status 1.

Evidence is the default `SCORES` for every output and nothing else, which is a manifest that reports no detections
and no aggregates. A test shapes what the manifest reports with `report.json` in the control directory, a JSON object:

- `outputs`: a list, one entry per output in order, each with optional `scores` (axis to number), optional
  `detections` (a list of `{"element", "evidence"}`; an empty list reports that nothing was detected, and leaving the
  key out reports no detection evidence at all) and optional `check_results` (check id to the engine's own pass or
  fail, which Trellis must never use);
- `aggregates`: optional, axis to number, reported once for the set of outputs.

The manifest then carries, per output, `scores`, `detections` and `check_results` as given, and `aggregates`.

Outcomes other than a scored output (slice #96, assumption A5, PROVISIONAL like the rest of the manifest). An output
entry may set `status` to one of the strings below; leaving it out is `scored`. The manifest's output `status` is one
of `scored`, `render_failed`, `evaluation_failed_with_image`, `evaluation_failed_without_image` and `missing`:

- `scored`: an image is written, with `file` and `scores`;
- `evaluation_failed_with_image`: an image is written and `file` names it, with no `scores`;
- `render_failed`, `evaluation_failed_without_image`, `missing`: no image and no `file`, with no `scores`;
- `absent` (this harness only, never a manifest value): the manifest has no entry for that replica index at all;
- any other string is written to the manifest unchanged, with an image, so a test can offer an unknown status.

Every entry that is not scored carries `message`, the engine's own free text (`DIAGNOSTIC`). Trellis must never
read it. The report key `ending` set to `failed` makes the run end without usable outputs: it writes a terminal
`status.json` with state `failed` and `message` (`DIAGNOSTIC`), no manifest and no images.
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
DIAGNOSTIC = "ENGINE-FREE-TEXT-7f3a: CUDA out of memory loading /home/secret/private-model.safetensors"
WITHOUT_IMAGE = {"render_failed", "evaluation_failed_without_image", "missing"}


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
            "pid": os.getpid(),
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

    report = _report(control)
    if report.get("ending") == "failed":
        _write_atomically(
            status,
            {"run_id": args.run_id, "state": "failed", "completed": 0, "total": total, "message": DIAGNOSTIC},
        )
        if (control / "linger").exists():
            _wait_for(control / "release-exit")
        return

    (args.run_dir / "outputs").mkdir(exist_ok=True)
    shaped = report.get("outputs", [])
    crash_after = report.get("crash_after")
    outputs: list[dict[str, Any]] = []
    for index, seed in enumerate(goal["seeds"][:total]):
        if crash_after is not None and len(outputs) >= crash_after:
            break
        wanted = shaped[index] if index < len(shaped) else {}
        kind = wanted.get("status", "scored")
        if kind == "absent":
            continue
        output: dict[str, Any] = {"replica_index": index, "output_node": "9", "output_index": 0, "status": kind}
        if kind not in WITHOUT_IMAGE:
            relative = f"outputs/{index:05d}.png"
            (args.run_dir / relative).write_bytes(fake_png(seed))
            output["file"] = relative
        if kind == "scored":
            output["scores"] = wanted.get("scores", SCORES)
        else:
            output["message"] = DIAGNOSTIC
        if "detections" in wanted:
            output["detections"] = wanted["detections"]
        if "check_results" in wanted:
            output["check_results"] = [{"id": id_, "passed": passed} for id_, passed in wanted["check_results"].items()]
        outputs.append(output)
        _write_atomically(
            status,
            {"run_id": args.run_id, "state": "running", "completed": len(outputs), "total": total, "outputs": outputs},
        )
    if crash_after is not None:
        _wait_for(control / "release-exit")
        os._exit(1)
    manifest = {
        "run_id": args.run_id,
        "evaluation_version": goal["evaluation_version"],
        "bindings": goal["bindings"],
        "outputs": outputs,
    }
    if "aggregates" in report:
        manifest["aggregates"] = report["aggregates"]
    _write_atomically(args.run_dir / "manifest.json", manifest)
    if report.get("ending") == "manifest_then_crash":
        _wait_for(control / "release-exit")
        os._exit(1)
    _write_atomically(status, {"run_id": args.run_id, "state": "succeeded", "completed": total, "total": total})

    if (control / "linger").exists():
        _wait_for(control / "release-exit")


if __name__ == "__main__":
    main()
