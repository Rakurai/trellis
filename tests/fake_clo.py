"""A stand-in for the installed `clo` read commands, for routine tests. CI has no real `clo`.

It answers only the three commands Studio may use to read a project's recorded runs:

    clo runs -d PROJECT -o json
    clo history --run RUN -d PROJECT -o json
    clo show EXPERIMENT --run RUN -d PROJECT -o json

and refuses everything else (exit 64), so a reader that calls any other command fails a test. It serves the files of the
directory `<PROJECT>.clo-records` beside the project, never anything inside it:

- `runs.json`, `history/<run id>.json`, `show/<run id>/<experiment id>.json`: the stdout, byte for byte;
- `invocations.jsonl`: one line per call, appended, holding its argument list.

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


def main(arguments: list[str]) -> int:
    project = _option(arguments, "-d")
    if project is None or _option(arguments, "-o") != "json" or not arguments:
        sys.stderr.write("usage: clo runs|history|show ... -d PROJECT -o json\n")
        return USAGE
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
