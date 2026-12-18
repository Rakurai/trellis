"""A substitute for `comfy-opt import` and `clo evaluate`, for routine tests. It runs as its own process and renders
nothing.

One script, two subcommands, so one command prefix stands in for both engine commands:

    <command> import SOURCE TARGET
    <command> evaluate -d TARGET -o json

`import` creates TARGET as comfy-opt does: an API-format `template.json` (a seed input, one `LoadImage` node per image
slot of SOURCE and one `SaveImage` node per output), a scaffold `goal.yaml`, `clo/manifest.json` with no platform
config, `source.json` (SOURCE byte for byte) and an empty `input/`. It refuses an existing TARGET and records its
invocation under `imports/`. A successful import prints the recorded stdout object with `target`, `nodes` and
`seed_inputs`: the `{"node_id", "key"}` location of every template input that is an integer under a conventional seed
key (`seed`, `noise_seed`, `rand_seed`, compared without regard to case) or a catalog-detected seed input (`noise_value`
of a `RandomNoise` node), in template order. A linked input and a boolean are not integers.
`evaluate` reads TARGET's `goal.yaml` (axes and pinned seed), `bindings.yaml` and
`clo/manifest.json` (`platform_config.output_root`), takes the run id from `COMFY_OPT_RUN_ID` and writes
`evaluations/<run id>/status.json`, `manifest.json` and `outputs/replica-0/<node>-<index>/<file>` under the output
root, the manifest before a complete status as the engine does. Every record's shape is a file of
`tests/engine_shapes/` loaded and adjusted, never retyped, so a recorded file can replace it.

The pace and the evidence are set by marker files in the directory named by SUBSTITUTE_ENGINE_CONTROL, so a test orders
the process without sleeping:

- `evaluate` records its invocation under `invocations/` (with its own `pid`) and reports `running` first;
- it renders only once `release-render` exists;
- when `linger` exists it stays alive after the terminal report until `release-exit` exists;
- `fail-import`, whose text is printed to stderr, makes `import` exit 1 before creating anything;
- `output-count` holds the number of `SaveImage` outputs `import` creates (default 1);
- `template.json` replaces the template `import` writes;
- `seed-inputs.json` holds the JSON value `import` reports as `seed_inputs` in place of the derived list, so a test
  reports a location, or a malformed value, the template does not show;
- `omit-seed-inputs` makes `import` print no `seed_inputs` key and `import-stdout.txt` makes it print that text, as is,
  in place of the JSON object;
- `platform-config.json`, when present, holds the JSON value written as the manifest's `platform_config`, `null`
  included (omitted when absent);
- `default-scores.json` maps an axis to the score it gets unless a test says otherwise (an axis not listed scores 0.0,
  as the engine's placeholder scorer does).

A test shapes what the run reports with `report.json`, a JSON object:

- `outputs`: a list, one entry per output in order, each with optional `png` (`metadata` writes `metadata_png`, a valid
  PNG carrying prompt and workflow text, in place of the default signature-only bytes), optional `status`
  (`scored`, `render_failed`,
  `evaluator_failed_with_image`, `evaluator_failed_without_image`, `missing`, `absent` for an output the manifest
  omits entirely, or any other string, written unchanged with an image so a test can offer an unknown status), optional
  `scores` (axis to number) and optional `checks` (check name to `true` or `false`, to a status `passed`, `failed` or
  `unverified`, or to `{"status", "reason"}`; recorded with the output as the engine's per-output checks
  `[{"name", "status", "reason"}]`, `{}` recording an empty list and `null` recording none; counted per name in the
  manifest's `checks` map, neither of which decides a Studio verdict), and optional `detections`, `missing_evidence`
  and `metrics`, each written to the output unchanged;
- `aggregates`: axis to number, replacing the default;
- `evaluator_kind`: default `stub`;
- `failure`: `{"phase", "code"}` for a failed ending (a failed status adds `node_id`);
- `ending`: `failed` (a terminal failed status, no manifest), `manifest_failed` (a failed manifest carrying `failure`),
  `crash` (it waits for `release-exit`, then exits at once with status 1, leaving the status `running`) or
  `manifest_then_crash` (the manifest is written, the status stays `running`, then as `crash`). The engine reports no
  progress, so there is no control for it.

The engine's own free text (`DIAGNOSTIC`) is in a failed status's `failure.message` and in the manifest's `prose`, which
Trellis records as the attempt's error details.
"""

import hashlib
import json
import os
import shutil
import struct
import sys
import time
import zlib
from pathlib import Path
from typing import Any

POLL_SECONDS = 0.02
GIVE_UP_SECONDS = 60
SCORES = {"aesthetic": 0.8125, "adherence": 0.5}
DIAGNOSTIC = "ENGINE-FREE-TEXT-7f3a: CUDA out of memory loading /home/secret/private-model.safetensors"
SHAPES = Path(__file__).with_name("engine_shapes")
WITHOUT_IMAGE = {"render_failed", "evaluator_failed_without_image", "missing"}
IMAGE_SLOT_TYPES = {"LoadImage", "LoadImageMask"}
SEED_KEYS = {"seed", "noise_seed", "rand_seed"}
CATALOG_SEED_INPUTS = {("RandomNoise", "noise_value")}
SEED_NODE = "800"
FIRST_SAVE_NODE = 900
IMAGE_NAME = "ComfyUI_00001_.png"


def fake_png(seed: int, index: int = 0) -> bytes:
    """The bytes this engine writes as the image rendered for `seed` at output `index`."""
    return b"\x89PNG\r\n\x1a\n" + f"substitute-image-{seed}-{index}".encode()


PROMPT_TEXT = '{"3": {"class_type": "KSampler", "inputs": {"seed": 11}}} SYNTHETIC-PROMPT-5d2b'
WORKFLOW_TEXT = '{"nodes": [{"id": 3, "type": "KSampler"}], "note": "SYNTHETIC-WORKFLOW-9c41"}'


def _chunk(kind: bytes, data: bytes = b"") -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def metadata_png(seed: int, index: int = 0) -> bytes:
    """A valid one-pixel PNG, different per `seed` and `index`, whose tEXt chunks carry a synthetic `prompt` and
    `workflow` as an engine embeds them. A report output asks for it with `"png": "metadata"`."""
    header = _chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
    texts = _chunk(b"tEXt", b"prompt\x00" + PROMPT_TEXT.encode())
    texts += _chunk(b"tEXt", b"workflow\x00" + WORKFLOW_TEXT.encode())
    pixel = _chunk(b"IDAT", zlib.compress(bytes([0, (seed * 7 + index * 31) % 256])))
    return b"\x89PNG\r\n\x1a\n" + header + texts + pixel + _chunk(b"IEND")


def shape(name: str) -> dict[str, Any]:
    body: dict[str, Any] = json.loads((SHAPES / name).read_text())
    return body


def _control() -> Path:
    return Path(os.environ["SUBSTITUTE_ENGINE_CONTROL"])


def _json_if_present(path: Path, default: Any) -> Any:
    return json.loads(path.read_text()) if path.exists() else default


def _write_atomically(path: Path, content: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(json.dumps(content))
    os.replace(temporary, path)


def _wait_for(marker: Path) -> None:
    deadline = time.monotonic() + GIVE_UP_SECONDS
    while not marker.exists():
        if time.monotonic() > deadline:
            sys.exit(f"substitute engine gave up waiting for {marker.name}")
        time.sleep(POLL_SECONDS)


def _output_count() -> int:
    return int((_control() / "output-count").read_text()) if (_control() / "output-count").exists() else 1


def run_import(source: Path, target: Path) -> None:
    control = _control()
    (control / "imports").mkdir(exist_ok=True)
    _write_atomically(
        control / "imports" / f"{time.monotonic_ns()}-{os.getpid()}.json",
        {"argv": sys.argv[1:], "target": str(target), "comfyui_url": os.environ.get("COMFYUI_URL")},
    )
    if (control / "fail-import").exists():
        sys.exit((control / "fail-import").read_text())
    if target.exists():
        sys.exit("target exists")
    (target / "clo").mkdir(parents=True)
    (target / "input").mkdir()
    shutil.copyfile(source, target / "source.json")
    template = _json_if_present(control / "template.json", None)
    if template is None:
        template = {SEED_NODE: {"class_type": "KSampler", "inputs": {"seed": 5, "steps": 20, "denoise": 1.0}}}
        for node in json.loads(source.read_text()).get("nodes", []):
            if node.get("type") in IMAGE_SLOT_TYPES:
                template[str(node["id"])] = {"class_type": node["type"], "inputs": {"image": "x.png"}}
        for index in range(_output_count()):
            template[str(FIRST_SAVE_NODE + index)] = {"class_type": "SaveImage", "inputs": {"images": [SEED_NODE, 0]}}
    (target / "template.json").write_text(json.dumps(template))
    (target / "goal.yaml").write_text("task_type: text_to_image\naxes: []\n")
    manifest: dict[str, Any] = {"id": target.name, "platform": "comfy-opt"}
    if (control / "platform-config.json").exists():
        manifest["platform_config"] = json.loads((control / "platform-config.json").read_text())
    (target / "clo" / "manifest.json").write_text(json.dumps(manifest))
    if (control / "import-stdout.txt").exists():
        print((control / "import-stdout.txt").read_text())
        return
    stdout = shape("import.stdout.json") | {"target": str(target), "nodes": len(template)}
    stdout["seed_inputs"] = _json_if_present(control / "seed-inputs.json", _seed_inputs(template))
    if (control / "omit-seed-inputs").exists():
        del stdout["seed_inputs"]
    print(json.dumps(stdout))


def _seed_inputs(template: dict[str, Any]) -> list[dict[str, str]]:
    """Where the importer finds a seed: an integer under a conventional key or a catalog-detected input."""
    found = []
    for node_id, node in template.items():
        for key, value in node.get("inputs", {}).items():
            integer = isinstance(value, int) and not isinstance(value, bool)
            if integer and (key.lower() in SEED_KEYS or (node["class_type"], key) in CATALOG_SEED_INPUTS):
                found.append({"node_id": node_id, "key": key})
    return found


def _manifest_output(run_id: str, node_id: str, status: str, scores: dict[str, float] | None, file: str | None) -> Any:
    output = shape("manifest.complete-scored-stub.json")["replicas"][0]["outputs"][0]
    output["identity"] = {"run_id": run_id, "replica_index": 0, "node_id": node_id, "output_index": 0}
    output.update(status=status, scores=scores, file=file, decoded=file is not None)
    if file is None:
        output.update(sha256=None, width=None, height=None)
    return output


def _recorded_check(name: str, wanted: Any) -> dict[str, Any]:
    """One per-output check as the engine records it: `{"name", "status", "reason"}`, `reason` null unless stated."""
    if isinstance(wanted, bool):
        return {"name": name, "status": "passed" if wanted else "failed", "reason": None}
    if isinstance(wanted, str):
        return {"name": name, "status": wanted, "reason": None}
    return {"name": name, "status": wanted["status"], "reason": wanted.get("reason")}


def _aggregate_checks(outputs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The manifest's `checks`: each check name to `{"status", "passed", "failed", "unverified"}`, the last three the
    number of outputs with that status, the status `failed` when any failed, else `unverified` when any is, else
    `passed`."""
    counts: dict[str, dict[str, int]] = {}
    for output in outputs:
        for check in output.get("checks", ()):
            tally = counts.setdefault(check["name"], {"passed": 0, "failed": 0, "unverified": 0})
            tally[check["status"]] += 1
    return {
        name: {"status": "failed" if tally["failed"] else "unverified" if tally["unverified"] else "passed", **tally}
        for name, tally in counts.items()
    }


def run_evaluate(target: Path) -> None:
    control = _control()
    run_id = os.environ["COMFY_OPT_RUN_ID"]
    try:
        goal = json.loads((target / "goal.yaml").read_text())
    except ValueError:  # the scaffold import leaves is YAML that is not JSON: no axes, nothing pinned
        goal = {"axes": []}
    bindings = json.loads((target / "bindings.yaml").read_text())["bindings"]
    root = Path(json.loads((target / "clo" / "manifest.json").read_text())["platform_config"]["output_root"])
    template = json.loads((target / "template.json").read_text())
    if any(not axis.get("description") for axis in goal["axes"]):  # comfy-opt's loader raises invalid_goal
        raise SystemExit(1)
    axes = [axis["name"] for axis in goal["axes"]]
    pinned = goal.get("pinned_inputs", [])
    seed = pinned[0]["value"] if pinned else 0

    (control / "invocations").mkdir(exist_ok=True)
    (control / "invocations" / f"{run_id}.workflow").write_bytes((target / "source.json").read_bytes())
    _write_atomically(
        control / "invocations" / f"{run_id}.json",
        {
            "run_id": run_id,
            "run_dir": str(root),
            "target": str(target),
            "argv": sys.argv[1:],
            "pid": os.getpid(),
            "comfyui_url": os.environ.get("COMFYUI_URL"),
            "has_import_record": any((control / "imports").glob("*.json")),
            "axes": axes,
            "pinned_inputs": pinned,
            "bindings": bindings,
        },
    )

    evaluation = root / "evaluations" / run_id
    status_file, manifest_file = evaluation / "status.json", evaluation / "manifest.json"
    running = shape("status.running.json") | {"run_id": run_id}
    _write_atomically(status_file, running)
    _wait_for(control / "release-render")

    report = _json_if_present(control / "report.json", {})
    ending = report.get("ending")
    failure = report.get("failure", {"phase": "unreachable", "code": "comfy_unreachable"})
    if ending == "failed":
        failed = shape("status.failed-unreachable.json") | {"run_id": run_id}
        failed["failure"] = {**failed["failure"], **failure, "message": DIAGNOSTIC}
        _write_atomically(status_file, failed)
        _linger(control)
        return
    if ending == "crash":
        _wait_for(control / "release-exit")
        os._exit(1)

    defaults: dict[str, float] = _json_if_present(control / "default-scores.json", {})
    saves = [node_id for node_id, node in template.items() if node.get("class_type") == "SaveImage"]
    shaped = report.get("outputs", [])
    outputs: list[dict[str, Any]] = []
    for index, node_id in enumerate(saves):
        wanted = shaped[index] if index < len(shaped) else {}
        kind = wanted.get("status", "missing" if ending == "manifest_failed" else "scored")
        if kind == "absent":
            continue
        file = None
        if kind not in WITHOUT_IMAGE:
            file = f"outputs/replica-0/{node_id}-0/{IMAGE_NAME}"
            (evaluation / file).parent.mkdir(parents=True, exist_ok=True)
            image = metadata_png(seed, index) if wanted.get("png") == "metadata" else fake_png(seed, index)
            (evaluation / file).write_bytes(image)
        scores = None
        if kind == "scored":
            scores = wanted.get("scores", {axis: defaults.get(axis, 0.0) for axis in axes})
        output = _manifest_output(run_id, node_id, kind, scores, file)
        if file is not None:
            output["sha256"] = hashlib.sha256((evaluation / file).read_bytes()).hexdigest()  # the file's real digest
        if wanted.get("checks", {}) is None:
            output.pop("checks", None)  # the recorded shape carries an empty list; an unstated field has no key
        else:
            output["checks"] = [_recorded_check(name, claim) for name, claim in wanted.get("checks", {}).items()]
        for recorded in ("detections", "missing_evidence", "metrics"):
            if recorded in wanted:
                output[recorded] = wanted[recorded]
        outputs.append(output)

    failed_manifest = ending == "manifest_failed"
    manifest = shape(f"manifest.{'failed-submit-rejected' if failed_manifest else 'complete-scored-stub'}.json")
    manifest["run_id"] = run_id
    manifest["evaluator"]["kind"] = report.get("evaluator_kind", "stub")
    manifest["replicas"][0]["seeds"] = {f"{p['node_id']}.{p['key']}": p["value"] for p in pinned}
    manifest["replicas"][0]["outputs"] = outputs
    if any(wanted.get("checks") is not None for wanted in shaped):  # aggregates only for an explicit checks control
        manifest["checks"] = _aggregate_checks(outputs)
    if failed_manifest:
        manifest["failure"] = {"phase": failure.get("phase"), "code": failure.get("code")}
        manifest["aggregates"] = {}
    else:
        blend = {axis: defaults.get(axis, 0.0) for axis in axes} | {"weighted_blend": 0.0}
        manifest["aggregates"] = report.get("aggregates", blend)
    unscored = any(output["status"] != "scored" for output in outputs)
    manifest["prose"] = {"failure": DIAGNOSTIC} if failed_manifest or unscored else {}
    _write_atomically(manifest_file, manifest)
    if ending == "manifest_then_crash":
        _wait_for(control / "release-exit")
        os._exit(1)
    _write_atomically(status_file, shape("status.complete.json") | {"run_id": run_id})
    _linger(control)


def _linger(control: Path) -> None:
    if (control / "linger").exists():
        _wait_for(control / "release-exit")


def main() -> None:
    if sys.argv[1] == "import":
        run_import(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        run_evaluate(Path(sys.argv[3]))


if __name__ == "__main__":
    main()
