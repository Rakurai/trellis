"""A stand-in for `clo` and `comfy-opt`, for routine tests. CI has neither.

The shims on the search path run `python fake_clo.py <program> <arguments>`. It does real Git work the way Optimus's
commits look (trailers, a `clo-metrics` block, `clo/output/<run>/<exp>/<attempt>/` outside Git, a flock on
`.clo-worktrees/run.lock`) and nothing else. It answers:

    clo start --platform comfy-opt --project NAME
    clo optimize --branch B [--experiment] [--instruction TEXT] [--file DEST=SOURCE]... -o json
    clo integrate --branch B --into main --message TEXT -o json
    comfy-opt import UI.json --output FILE

Everything else exits 64. `$FAKE_CLO_DIR` holds `script.json`, which says what each command does, and receives
`calls.jsonl`, one line per call. The `optimize` script is a list of steps run in order:

    {"do": "commit", "hypothesis": ..., "scores": {...}, "outcome": "measured|unscored", "no_image": true}
    {"do": "abandon", "reason": ..., "stage": ...}
    {"do": "fail", "code": ..., "message": ...}     one CLIError line on stderr, exit 1
    {"do": "hold"}                                  write `holding`, wait for SIGINT (exit 130) or a `release` file

With no script, `optimize` makes one commit. Other keys: `stdout` (printed after the steps), `start`, `import` and
`integrate`, each `{"fail": {"code": ..., "message": ...}}` to refuse.
"""

import fcntl
import hashlib
import json
import os
import signal
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from pathlib import Path
from typing import Any

USAGE = 64


def _png(size: int = 192) -> bytes:
    """A small gradient a browser can decode, so a card's image shows in a browser test."""
    rows = b"".join(
        b"\x00" + b"".join(bytes((x * 255 // size, y * 255 // size, 160)) for x in range(size)) for y in range(size)
    )

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


PNG = _png()
CONVERTED = {"1": {"class_type": "ConvertedNode", "inputs": {}}}
IDENTITY = ("-c", "user.name=Optimus", "-c", "user.email=optimus@localhost")


def control() -> Path:
    return Path(os.environ["FAKE_CLO_DIR"])


def script() -> dict[str, Any]:
    file = control() / "script.json"
    return json.loads(file.read_text()) if file.is_file() else {}


def git(*args: str, input: bytes | None = None, env: dict[str, str] | None = None) -> str:  # noqa: A002
    result = subprocess.run(
        ["git", *IDENTITY, *args], input=input, capture_output=True, check=True, env={**os.environ, **(env or {})}
    )
    return result.stdout.decode().strip()


def refuse(code: str, message: str, status: int = 1) -> int:
    sys.stderr.write(json.dumps({"code": code, "message": message}) + "\n")
    return status


def failure(step: Any) -> int | None:
    refusal = step.get("fail") if isinstance(step, dict) else None
    return refuse(str(refusal["code"]), str(refusal["message"])) if isinstance(refusal, dict) else None


def options(arguments: list[str]) -> tuple[dict[str, str], dict[str, str], bool]:
    values: dict[str, str] = {}
    files: dict[str, str] = {}
    experiment = False
    position = 0
    while position < len(arguments):
        name = arguments[position]
        if name == "--experiment":
            experiment = True
        elif name == "-o":
            position += 1
        elif name == "--file":
            position += 1
            destination, _, source = arguments[position].partition("=")
            files[destination] = source
        elif name.startswith("--"):
            position += 1
            values[name[2:]] = arguments[position]
        position += 1
    return values, files, experiment


def log_call(program: str, arguments: list[str], files: dict[str, str]) -> None:
    contents = {destination: Path(source).read_text(errors="replace") for destination, source in files.items()}
    line = {"program": program, "argv": arguments, "cwd": os.getcwd(), "files": contents}
    with (control() / "calls.jsonl").open("a") as log:
        log.write(json.dumps(line) + "\n")


def commit(branch: str, message: str, files: dict[str, bytes]) -> str:
    """A commit on `branch` whose tree is its tip's tree with `files` laid over it, made without a checkout."""
    tip = git("rev-parse", f"refs/heads/{branch}")
    with tempfile.TemporaryDirectory() as scratch:
        env = {"GIT_INDEX_FILE": f"{scratch}/index"}
        git("read-tree", tip, env=env)
        for path, content in files.items():
            blob = git("hash-object", "-w", "--stdin", input=content)
            git("update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", env=env)
        tree = git("write-tree", env=env)
    sha = git("commit-tree", tree, "-p", tip, input=message.encode())
    git("update-ref", f"refs/heads/{branch}", sha, tip)
    if git("symbolic-ref", "--short", "HEAD") == branch:
        git("reset", "--hard", "-q")
    return sha


def write_render(output_dir: str, run: str, scores: dict[str, float]) -> None:
    directory = Path("clo/output") / output_dir
    image = directory / "outputs/replica-0/9-0/image.png"
    image.parent.mkdir(parents=True)
    image.write_bytes(PNG)
    manifest = {
        "layout_version": 1,
        "run_id": run,
        "state": "complete",
        "evaluator": {"kind": "fake"},
        "replicas": [
            {
                "replica_index": 0,
                "outputs": [
                    {
                        "identity": {"run_id": run, "replica_index": 0, "node_id": "9", "output_index": 0},
                        "status": "scored",
                        "file": "outputs/replica-0/9-0/image.png",
                        "sha256": hashlib.sha256(PNG).hexdigest(),
                        "scores": scores,
                        "checks": [{"name": "subject", "status": "passed"}],
                    }
                ],
            }
        ],
        "aggregates": scores,
    }
    (directory / "manifest.json").write_text(json.dumps(manifest))


def card_message(branch: str, step: dict[str, Any], instruction: str) -> str:
    """Optimus's message for one try; an instruction, present until a try holds, makes its subject a change."""
    count = int(git("rev-list", "--count", f"refs/heads/{branch}"))
    while Path(f"clo/output/run-1/exp-{count:03d}").exists():  # another branch may have used this number
        count += 1
    run, experiment, attempt = "run-1", f"exp-{count:03d}", "attempt-001"
    hypothesis = str(step.get("hypothesis") or instruction or "Render the workflow unchanged.")
    if step["do"] == "abandon":
        return (
            f"clo-abandoned: {experiment} ({step['reason']})\n\n"
            f"CLO-Run: {run}\nCLO-Experiment: {experiment}\nCLO-Outcome: abandoned\n"
            f"CLO-Abandoned: {step['reason']}\nCLO-Stage: {step.get('stage', 'render')}\nCLO-Attempts: 2\nCLO-Schema: 2"
        )
    outcome = str(step.get("outcome", "measured"))
    scores = {str(k): float(v) for k, v in step.get("scores", {"weighted_blend": 0.5}).items()}
    trailers = [
        f"CLO-Run: {run}",
        f"CLO-Experiment: {experiment}",
        f"CLO-Outcome: {outcome}",
        "CLO-Primary-Metric: weighted_blend",
        f"CLO-Primary-After: {scores.get('weighted_blend', 'N/A')}",
        *[f"CLO-Constraint: {name}={status}" for name, status in step.get("constraints", {}).items()],
        "CLO-Schema: 2",
    ]
    if not step.get("no_image"):
        output_dir = f"{run}/{experiment}/{attempt}"
        write_render(output_dir, run, scores)
        trailers.append(f"CLO-Output-Dir: {output_dir}")
    metrics = json.dumps({"metrics_before": {}, "metrics_after": scores}, indent=2)
    result = "\n".join(f"{name}: {value}" for name, value in scores.items())
    subject = f"clo-change: {instruction[:60]}" if instruction else f"clo-exp: {hypothesis.splitlines()[0][:60]}"
    request = f"Request:\n{instruction}\n\n" if instruction else ""
    return (
        f"{subject}\n\n{request}Hypothesis:\n{hypothesis}\n\nResult:\n{result}\n\n"
        f"Lesson:\nfake lesson\n\n" + "\n".join(trailers) + f"\n\n```clo-metrics\n{metrics}\n```"
    )


def take_lock() -> int | None:
    lock = Path(".clo-worktrees/run.lock")
    lock.parent.mkdir(exist_ok=True)
    handle = os.open(lock, os.O_CREAT | os.O_RDWR)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return None
    return handle


def hold() -> int:
    interrupted: list[bool] = []
    signal.signal(signal.SIGINT, lambda *_: interrupted.append(True))
    (control() / "holding").write_text("")
    while not interrupted and not (control() / "release").exists():
        time.sleep(0.02)
    return refuse("interrupted", "Interrupted", 130) if interrupted else 0


def optimize(arguments: list[str]) -> int:
    values, files, experiment = options(arguments)
    log_call("clo", arguments, files)
    if take_lock() is None:
        return refuse("RUN_IN_PROGRESS", "Another run holds the project.")
    if git("status", "--porcelain"):
        return refuse("DIRTY_CHECKOUT", "The checkout has uncommitted changes.")
    branch, instruction = values["branch"], values.get("instruction", "")
    contents = {destination: Path(source).read_bytes() for destination, source in files.items()}
    steps = script().get("optimize", [{"do": "commit"}])
    for step in steps:
        match step["do"]:
            case "fail":
                return refuse(step["code"], step["message"])
            case "hold":
                if status := hold():
                    return status
            case _:
                commit(branch, card_message(branch, step, instruction), contents)
                contents = {}
                if step["do"] == "commit":
                    instruction = ""
    sys.stdout.write(json.dumps(script().get("stdout", {"stop_reason": "Reached the goal"}), indent=2) + "\n")
    return 0


def integrate(arguments: list[str]) -> int:
    values, _, _ = options(arguments)
    log_call("clo", arguments, {})
    if take_lock() is None:
        return refuse("RUN_IN_PROGRESS", "Another run holds the project.")
    if (refusal := failure(script().get("integrate"))) is not None:
        return refusal
    branch, target = values["branch"], values["into"]
    base = git("merge-base", f"refs/heads/{branch}", f"refs/heads/{target}")
    if base != git("rev-parse", f"refs/heads/{target}"):
        return refuse("TARGET_MOVED", f"{target} moved since {branch} was made.")
    tree = git("rev-parse", f"refs/heads/{branch}^{{tree}}")
    recorded = git("log", "-1", "--format=%B", f"refs/heads/{branch}").partition("\n\nResult:\n")[2]
    result, _, rest = recorded.partition("\n\nLesson:\n")
    title = values["message"]
    trailers = rest[rest.index("CLO-") :] if rest else ""
    message = f"clo-integrate: {title}\n\nHypothesis:\n{title}\n\nResult:\n{result}\n\n{trailers}"
    squashed = git("commit-tree", tree, "-p", base, input=message.encode())
    git("update-ref", f"refs/heads/{target}", squashed, base)
    git("update-ref", "-d", f"refs/heads/{branch}")
    if git("symbolic-ref", "--short", "HEAD") == target:
        git("reset", "--hard", "-q")
    sys.stdout.write(json.dumps({"commit_sha": squashed, "into": target, "deleted_branch": branch}, indent=2) + "\n")
    return 0


def start(arguments: list[str]) -> int:
    values, _, _ = options(arguments)
    log_call("clo", arguments, {})
    if (refusal := failure(script().get("start"))) is not None:
        return refusal
    git("init", "-b", "main")
    Path("clo").mkdir()
    Path("clo/manifest.json").write_text(json.dumps({"project": values["project"], "platform": values["platform"]}))
    Path(".gitignore").write_text("clo/output/\n.clo-worktrees/\n")
    git("add", "-A")
    git("commit", "-m", "clo: start")
    return 0


def import_workflow(arguments: list[str]) -> int:
    values, _, _ = options(arguments)
    log_call("comfy-opt", arguments, {})
    if (refusal := failure(script().get("import"))) is not None:
        return refusal
    Path(values["output"]).write_text(json.dumps(CONVERTED))
    return 0


COMMANDS = {
    ("clo", "start"): start,
    ("clo", "optimize"): optimize,
    ("clo", "integrate"): integrate,
    ("comfy-opt", "import"): import_workflow,
}


def main(arguments: list[str]) -> int:
    handler = COMMANDS.get((arguments[0], arguments[1])) if len(arguments) > 1 else None
    if handler is None:
        sys.stderr.write(f"unsupported command: {arguments}\n")
        return USAGE
    rest = arguments[1:]
    if arguments[1] == "import":  # `comfy-opt import UI.json --output FILE`: the source is positional
        rest = [rest[0], "--source", rest[1], *rest[2:]]
    return handler(rest)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
