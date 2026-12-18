"""A stand-in for the installed `clo` read commands, for routine tests. CI has no real `clo`.

It answers the three commands Studio may use to read a project's recorded runs:

    clo runs -d PROJECT -o json
    clo history --run RUN -d PROJECT -o json
    clo show EXPERIMENT --run RUN -d PROJECT -o json

and the one command an operator runs at a project root to check it is a runnable target, which Studio never runs:

    clo scaffold-check -d PROJECT -o json

and refuses everything else (exit 64), so a reader that calls any other command fails a test. It serves the files of the
directory `<PROJECT>.clo-records` beside the project, never anything inside it:

- `runs.json`, `history/<run id>.json`, `show/<run id>/<experiment id>.json`: the stdout, byte for byte;
- `invocations.jsonl`: one line per call, appended, holding its argument list.

`scaffold-check` reads only the project's files, as the installed command's file checks do (`comfy_opt.core.checks`; the
installed adapter also asks ComfyUI which models it holds, which routine tests do not model). It reports
`{"valid": true, "errors": []}` and exits 0 when the manifest is present, every declared surface exists, the template,
goal and policy files exist and parse, and every goal slot has a binding whose image exists; otherwise it reports
`{"valid": false, "errors": [...]}` and exits 1. Each call is appended to `<PROJECT>.clo-checks.jsonl`, so a test
can see whether anything but the test itself ran it.

No records directory means the repository records no runs: `runs` prints `[]` and exits 0, as the installed CLI does in
an empty Git repository, and a run or experiment is absent (exit 1, as for a missing record). The files are written by
`tests/recorded_support.py`, from the shapes of `tests/engine_shapes/clo.*.json`.
"""

import json
import sys
from pathlib import Path

USAGE = 64


def _option(arguments: list[str], name: str) -> str | None:
    position = arguments.index(name) + 1 if name in arguments else len(arguments)
    return arguments[position] if position < len(arguments) else None


def _problems(project: Path) -> list[str]:
    """What the installed file checks would name as wrong with this root, in words."""
    problems: list[str] = []
    try:
        manifest = json.loads((project / "clo" / "manifest.json").read_text())
    except (OSError, ValueError):
        return ["clo/manifest.json is missing or invalid"]
    for entry in manifest.get("surface", []):
        path = project / entry["path"]
        if not (path.is_dir() if entry.get("directory") else path.is_file()):
            problems.append(f"surface not found: {entry['path']}")
    documents: dict[str, object] = {}
    for name in ("template.json", "goal.yaml", "clo/policy.yaml", "bindings.yaml"):
        try:
            text = (project / name).read_text()
            documents[name] = json.loads(text) if name != "clo/policy.yaml" else text
        except (OSError, ValueError):
            problems.append(f"{name} is missing or invalid")
    goal, bindings = documents.get("goal.yaml"), documents.get("bindings.yaml")
    if isinstance(goal, dict) and isinstance(bindings, dict):
        bound = {entry["slot"]: entry["image"] for entry in bindings.get("bindings", [])}
        for slot in goal.get("input_slots", []):
            if slot["name"] not in bound:
                problems.append(f"slot {slot['name']} has no binding")
        problems.extend(f"binding image missing: {name}" for name in bound.values() if not (project / name).is_file())
    return problems


def _scaffold_check(project: str) -> int:
    with Path(project + ".clo-checks.jsonl").open("a") as log:
        log.write(json.dumps(["scaffold-check", "-d", project]) + "\n")
    problems = _problems(Path(project))
    sys.stdout.write(json.dumps({"valid": not problems, "errors": problems}))
    return 1 if problems else 0


def main(arguments: list[str]) -> int:
    project = _option(arguments, "-d")
    if project is None or _option(arguments, "-o") != "json" or not arguments:
        sys.stderr.write("usage: clo runs|history|show|scaffold-check ... -d PROJECT -o json\n")
        return USAGE
    if arguments[0] == "scaffold-check" and len(arguments) == 5:
        return _scaffold_check(project)
    records = Path(project + ".clo-records")
    command, run = arguments[0], _option(arguments, "--run")
    if not records.is_dir():
        if command == "runs" and len(arguments) == 5:
            sys.stdout.write("[]")
            return 0
        sys.stderr.write("no such record\n")
        return 1
    with (records / "invocations.jsonl").open("a") as log:
        log.write(json.dumps(arguments) + "\n")
    if command == "runs" and len(arguments) == 5:
        source = records / "runs.json"
    elif command == "history" and run is not None and len(arguments) == 7:
        source = records / "history" / f"{run}.json"
    elif command == "show" and run is not None and len(arguments) == 8 and not arguments[1].startswith("-"):
        source = records / "show" / run / f"{arguments[1]}.json"
    else:
        sys.stderr.write(f"unsupported command: {arguments}\n")
        return USAGE
    if not source.is_file():
        sys.stderr.write("no such record\n")
        return 1
    sys.stdout.write(source.read_text())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
