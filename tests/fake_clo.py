"""A stand-in for `clo` and `comfy-opt`, for routine tests. CI has neither.

The shims on the search path run `python fake_clo.py <program> <arguments>`. It does real Git work the way Optimus's
commits look (trailers, a `clo-metrics` block, `clo/output/<run>/<exp>/<attempt>/` outside Git, a flock on
`.clo-worktrees/run.lock`) and nothing else. It answers:

    clo start --platform comfy-opt --project NAME
    clo optimize --branch B [--experiment] [--instruction TEXT] [--file DEST=SOURCE]... -o json
    clo integrate --branch B --into main --message TEXT -o json
    clo history [BRANCH] [--limit N] [--before COMMIT] -o json
    clo show REF [--view record|diff|rubric] -o json
    clo history --project DIR --request FILE|- --output json     the contract's History (see "Documents")
    clo show --project DIR --request FILE|- --output json        the contract's Iteration or Exploration
    clo schema row-kinds|plugin -o json
    clo validate OPERATION --request FILE|- -o json
    clo change --request FILE|- -o json
    clo evidence --request FILE|- -o json
    comfy-opt import UI.json --output FILE

`history` and `show` replay `tests/fixtures/caller` and do no Git work; `script.json` can replace what they return.
Each commit `optimize` makes also leaves a change record in `$FAKE_CLO_DIR/made.json`, which `show` answers and
`evidence` resolves against the image `optimize` wrote, the way Optimus does with its own layout. `history` does not
list those commits. A refusal is the contract's error document, so a step's `fail` may name `category`, `stage`,
`guidance`, `details` and `last_durable` as well as `code` and `message`.

`change` logs its request, then follows the `change` script, a list of steps run in order: `{"do": "commit"}` (the
default) makes one change commit on the request's branch and prints the contract's `result-change.json` for it,
`{"do": "hold"}` waits for SIGINT (the contract's `INTERRUPTED` document, exit 130) or a `release` file, and
`{"do": "fail", "code": ..., "message": ...}` prints the error document with whatever else the step names (`category`,
`stage`, `guidance`, `lesson`, `details`, `last_durable`) and exits as its category says. `schema plugin` answers
`tests/fixtures/plugin/description.json`.

Documents. A call that names `--request` is the caller contract's transport. `history` takes `{"branch", "page"}` and
`show` takes `{"id"}`; the fake answers them from the `documents` script, which holds `branches` (a branch to its items,
newest first, each an Iteration or an Exploration as the contract spells them), an optional `page_size` (default 20) and
an optional `errors` (a branch name or an item id to the Error document that call prints on stderr, exit 1). `show`
finds an item by its id among the items, the tries of each exploration and the exploration's baseline owner. With no
`documents` script, or for a branch the script does not name, the items are the iterations `optimize` and `change`
made on it (see `iteration_document`), newest first; a branch Git does not know is refused with `NOT_FOUND`. The old
record views and `evidence` stay for the features that still read them.

Everything else exits 64. `$FAKE_CLO_DIR` holds `script.json`, which says what each command does, and receives
`calls.jsonl`, one line per call. The `optimize` script is a list of steps run in order:

    {"do": "commit", "hypothesis": ..., "scores": {...}, "outcome": "measured|unscored", "no_image": true}
    {"do": "abandon", "reason": ..., "stage": ...}
    {"do": "fail", "code": ..., "message": ...}     one CLIError line on stderr, exit 1
    {"do": "hold"}                                  write `holding`, wait for SIGINT (exit 130) or a `release` file

With no script, `optimize` makes one commit. Other keys: `stdout` (printed after the steps), `start`, `import` and
`integrate`, each `{"fail": {"code": ..., "message": ...}}` to refuse. `evidence` answers a record's outputs:
`{"fail": ...}` refuses the request, `{"results": [...]}` replaces the results, and
`{"<output_id>": {"outcome": ..., "path": ...}}` settles one output. With no script, a commit this fake made is
checked against its image on disk (`ok`, `missing` or `mismatched`) and any other commit reports `missing`, as a clone
with no local outputs does.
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
from datetime import UTC, datetime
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


EXIT_CODES = {"refusal": 1, "abandonment": 1, "halt": 2, "interruption": 130}


def refuse(code: str, message: str, status: int = 1, **document: Any) -> int:
    """One error document on stderr, spelled as the contract's, and the exit status."""
    fields = {"code": code, "category": "refusal", "stage": "input", "message": message, "guidance": ""}
    sys.stderr.write(json.dumps({**fields, **document}) + "\n")
    return status


def failure(step: Any) -> int | None:
    refusal = step.get("fail") if isinstance(step, dict) else None
    if not isinstance(refusal, dict):
        return None
    document = {k: v for k, v in refusal.items() if k not in ("code", "message")}
    status = EXIT_CODES.get(str(refusal.get("category", "refusal")), 1)
    return refuse(str(refusal["code"]), str(refusal["message"]), status, **document)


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


def log_call(program: str, arguments: list[str], files: dict[str, str], request: Any = None) -> None:
    contents = {destination: Path(source).read_text(errors="replace") for destination, source in files.items()}
    line = {"program": program, "argv": arguments, "cwd": os.getcwd(), "files": contents, "request": request}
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


def card_message(branch: str, step: dict[str, Any], instruction: str) -> tuple[str, str | None]:
    """Optimus's message for one try and the directory its image went to, or None. An instruction, present until a try
    holds, makes its subject a change."""
    count = int(git("rev-list", "--count", f"refs/heads/{branch}"))
    while Path(f"clo/output/run-1/exp-{count:03d}").exists():  # another branch may have used this number
        count += 1
    run, experiment, attempt = "run-1", f"exp-{count:03d}", "attempt-001"
    hypothesis = str(step.get("hypothesis") or instruction or "Render the workflow unchanged.")
    if step["do"] == "abandon":
        return (
            f"clo-abandoned: {experiment} ({step['reason']})\n\n"
            f"CLO-Run: {run}\nCLO-Experiment: {experiment}\nCLO-Outcome: abandoned\n"
            f"CLO-Abandoned: {step['reason']}\nCLO-Stage: {step.get('stage', 'render')}\n"
            "CLO-Attempts: 2\nCLO-Schema: 2",
            None,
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
    output_dir = None
    if not step.get("no_image"):
        output_dir = f"{run}/{experiment}/{attempt}"
        write_render(output_dir, run, scores)
        trailers.append(f"CLO-Output-Dir: {output_dir}")
    metrics = json.dumps({"metrics_before": {}, "metrics_after": scores}, indent=2)
    result = "\n".join(f"{name}: {value}" for name, value in scores.items())
    subject = f"clo-change: {instruction[:60]}" if instruction else f"clo-exp: {hypothesis.splitlines()[0][:60]}"
    request = f"Request:\n{instruction}\n\n" if instruction else ""
    message = (
        f"{subject}\n\n{request}Hypothesis:\n{hypothesis}\n\nResult:\n{result}\n\n"
        f"Lesson:\nfake lesson\n\n" + "\n".join(trailers) + f"\n\n```clo-metrics\n{metrics}\n```"
    )
    return message, output_dir


IMAGE = "outputs/replica-0/9-0/image.png"


def made_records() -> dict[str, Any]:
    file = control() / "made.json"
    return json.loads(file.read_text()) if file.is_file() else {"records": {}, "evidence": {}}


def register(sha: str, branch: str, instruction: str, step: dict[str, Any], output_dir: str | None) -> None:
    """The change record `show` returns for a commit this fake made, and where its image is, for `evidence`."""
    made = made_records()
    digest = "sha256:" + hashlib.sha256(PNG).hexdigest()
    outputs = [] if output_dir is None else [
        {
            "output_id": "output-1",
            "sample_id": "sample-1",
            "media_type": "image/png",
            "evidence": {"path": IMAGE, "media_type": "image/png", "digest": digest},
        }
    ]
    made["records"][sha] = {
        "kind": "change",
        "commit": sha,
        "parents": [git("rev-parse", f"{sha}^")],
        "time": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "branch": branch,
        "try_id": f"try-{len(made['records']) + 1}",
        "request": {"instruction": instruction},
        "execution_id": f"exec-{len(made['records']) + 1}",
        "outputs": outputs,
        "observations": [],
        "summaries": [],
        "measurement_status": "unscored" if step.get("outcome") == "unscored" else "measured",
        "lesson": "fake lesson",
    }
    if output_dir is not None:
        made["evidence"][sha] = f"clo/output/{output_dir}"
        document = iteration_document(sha, branch, instruction, output_dir)
        made.setdefault("iterations", {}).setdefault(branch, []).append(document)
    (control() / "made.json").write_text(json.dumps(made))



def iteration_document(sha: str, branch: str, instruction: str, output_dir: str) -> dict[str, Any]:
    """The caller contract's finished Iteration for one commit this fake made: one run, one sample, the one image
    `optimize` wrote under `clo/output/<output_dir>`."""
    directory = Path.cwd() / "clo/output" / output_dir
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    run = {
        "id": "r1",
        "state": "finished",
        "phase": "recording",
        "output_dir": str(directory),
        "requested": 1,
        "realized": 1,
        "file_count": 1,
        "samples": [{"number": 1, "files": [IMAGE], "settings": {}}],
        "answers": [],
        "summaries": [],
        "usage": [],
        "error": None,
    }
    return {
        "branch": branch,
        "context": "",
        "questions": [],
        "summaries": [],
        "sample_count": 1,
        "inputs": {},
        "controls": {},
        "id": f"made-{sha[:7]}",
        "kind": "iteration",
        "previous": None,
        "state": "finished",
        "started_at": now,
        "ended_at": now,
        "phase": "recording",
        "request": instruction or None,
        "change": None,
        "repairs": [],
        "artifact": None,
        "plugin": {"plugin": "fake", "revision": "0"},
        "runs": [run],
        "usage": [],
        "lesson": None,
        "error": None,
        "actions": ["branch", "integrate", "run"],
    }


def take_lock() -> int | None:
    lock = Path(".clo-worktrees/run.lock")
    lock.parent.mkdir(exist_ok=True)
    handle = os.open(lock, os.O_CREAT | os.O_RDWR)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return None
    return handle


def hold() -> bool:
    """Wait for a SIGINT (True) or a `release` file (False)."""
    interrupted: list[bool] = []
    signal.signal(signal.SIGINT, lambda *_: interrupted.append(True))
    (control() / "holding").write_text("")
    while not interrupted and not (control() / "release").exists():
        time.sleep(0.02)
    return bool(interrupted)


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
                if hold():
                    return refuse("interrupted", "Interrupted", 130)
            case _:
                message, output_dir = card_message(branch, step, instruction)
                sha = commit(branch, message, contents)
                if step["do"] != "abandon":
                    register(sha, branch, instruction, step, output_dir)
                contents = {}
                if step["do"] == "commit":
                    instruction = ""
    sys.stdout.write(json.dumps(script().get("stdout", {"stop_reason": "Reached the goal"}), indent=2) + "\n")
    return 0


def change(arguments: list[str]) -> int:
    """`clo change --request FILE|- -o json`: one change commit per `commit` step, then the contract's success document
    for the last one."""
    values, _, _ = options(arguments)
    source = values["request"]
    request = json.loads(sys.stdin.read() if source == "-" else Path(source).read_text())
    log_call("clo", arguments, {}, request)
    if take_lock() is None:
        return refuse("RUN_IN_PROGRESS", "Another run holds the project.", category="refusal", stage="project_state")
    branch, instruction = request["branch"], request["instruction"]
    pinned = git("rev-parse", f"refs/heads/{branch}")
    made = pinned
    for step in script().get("change", [{"do": "commit"}]):
        match step["do"]:
            case "fail":
                category = step.get("category", "refusal")
                document = {k: v for k, v in step.items() if k not in ("do", "code", "message")}
                return refuse(step["code"], step["message"], EXIT_CODES[category], **document)
            case "hold":
                if hold():
                    return refuse(
                        "INTERRUPTED",
                        "The change was interrupted.",
                        130,
                        category="interruption",
                        stage="execution",
                        guidance="Send the change again.",
                    )
            case _:
                message, output_dir = card_message(branch, step, instruction)
                made = commit(branch, message, {})
                register(made, branch, instruction, step, output_dir)
    document = {**fixture("result-change.json"), "branch": branch, "pinned_revision": pinned, "commit": made}
    sys.stdout.write(json.dumps(document, indent=2) + "\n")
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


FIXTURES = Path(__file__).parent / "fixtures" / "caller"
PLUGIN_FIXTURES = Path(__file__).parent / "fixtures" / "plugin"
SETUP_COMMIT = "0a1b2c3d4e5f60718293a4b5c6d7e8f901234567"
RECORDS = {
    SETUP_COMMIT: "record-project-setup.json",
    "5c7e9a1b3d5f70829a4c6e8f0b2d4f6a8c0e1b3d": "record-change.json",
    "d3f5a7c9e1b3455d7f9b1d3f5a7c9e1b3c4e6a8c": "record-optimization-try.json",
    "opt-4": "optimization-record.json",
    "optimize/opt-4": "optimization-record.json",
}


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text())


def positional(arguments: list[str]) -> str | None:
    """The first argument that is neither a flag nor a flag's value."""
    position = 0
    while position < len(arguments):
        if arguments[position].startswith("-"):
            position += 2
        else:
            return arguments[position]
    return None



def read_request(values: dict[str, str]) -> Any:
    source = values["request"]
    return json.loads(sys.stdin.read() if source == "-" else Path(source).read_text())


def documents() -> dict[str, Any]:
    found: dict[str, Any] = script().get("documents", {})
    return found


def contract_error(code: str, **document: Any) -> int:
    """The contract's Error document on stderr: `code`, `message` and the item it names, with exit 1."""
    sys.stderr.write(json.dumps({"fields": [], **{"code": code, **document}}) + "\n")
    return 1


def scripted_error(key: str) -> int | None:
    found = documents().get("errors", {}).get(key)
    return None if found is None else contract_error(**found)


def contract_history(arguments: list[str], values: dict[str, str]) -> int:
    request = read_request(values)
    log_call("clo", arguments, {}, request)
    if (refusal := scripted_error(request["branch"])) is not None:
        return refusal
    branches = documents().get("branches", {})
    if request["branch"] in branches:
        items = branches[request["branch"]]
    elif branch_exists(request["branch"]):
        items = list(reversed(made_records().get("iterations", {}).get(request["branch"], [])))
    else:
        return contract_error("NOT_FOUND", message=f"No branch {request['branch']}.")
    size = int(documents().get("page_size", 20))
    page = int(request.get("page", 1))
    shown = items[(page - 1) * size : page * size]
    more = len(items) > page * size
    result = {"branch": request["branch"], "page": page, "next_page": page + 1 if more else None, "items": shown}
    sys.stdout.write(json.dumps(result, indent=2) + "\n")
    return 0


def find_item(identifier: str) -> Any:
    made = list(made_records().get("iterations", {}).values())
    for items in [*documents().get("branches", {}).values(), *made]:
        for item in items:
            if item["id"] == identifier:
                return item
            for member in item.get("tries", []):
                if member["id"] == identifier:
                    return member
    return None


def contract_show(arguments: list[str], values: dict[str, str]) -> int:
    request = read_request(values)
    log_call("clo", arguments, {}, request)
    if (refusal := scripted_error(request["id"])) is not None:
        return refusal
    item = find_item(request["id"])
    if item is None:
        return contract_error("NOT_FOUND", message=f"No item {request['id']}.")
    sys.stdout.write(json.dumps(item, indent=2) + "\n")
    return 0


def history(arguments: list[str]) -> int:
    """`clo history [BRANCH] [--limit N] [--before COMMIT] -o json`, paged as the contract spells: a page is oldest
    first, `next_before` names its oldest card and is present only when older cards remain. `script.json` `history`
    replaces the list (a document, or `{"fail": ...}`)."""
    values, _, _ = options(arguments)
    if "request" in values:
        return contract_history(arguments, values)
    log_call("clo", arguments, {})
    scripted = script().get("history")
    if (refusal := failure(scripted)) is not None:
        return refusal
    result = dict(scripted) if scripted else fixture("history-cards.json")
    cards = list(result["cards"])
    if "before" in values:
        commits = [card.get("commit") for card in cards]
        if values["before"] not in commits:
            return refuse("REVISION_NOT_FOUND", f"No commit {values['before']} on the branch.")
        cards = cards[: commits.index(values["before"])]
    older = False
    if "limit" in values and len(cards) > int(values["limit"]):
        older = True
        cards = cards[len(cards) - int(values["limit"]) :]
    result = {key: value for key, value in result.items() if key != "next_before"}
    result["cards"] = cards
    if older:
        result["next_before"] = cards[0]["commit"]
    sys.stdout.write(json.dumps(result, indent=2) + "\n")
    return 0


def show(arguments: list[str]) -> int:
    """`clo show REF [--view record|diff|rubric] -o json`. `script.json` `show` maps a ref to a view to the view's
    value or `{"fail": ...}`; the fixtures answer the commits and optimization `opt-4` they hold and Optimus refuses any
    other. The `optimization-record.json` fixture is hand-assembled, as `tests/fixtures/caller/README.md` records."""
    values, _, _ = options(arguments)
    if "request" in values:
        return contract_show(arguments, values)
    ref, view = positional(arguments[1:]), values.get("view", "record")
    log_call("clo", arguments, {})
    scripted = script().get("show", {}).get(ref, {}).get(view)
    if (refusal := failure(scripted)) is not None:
        return refusal
    made = made_records()["records"].get(ref)
    if scripted is not None:
        body = scripted
    elif made is not None:
        diff = {"against": made["parents"][0], "paths": [], "patch": ""}
        body = {"record": made, "rubric": fixture("rubric.json"), "diff": diff}[view]
    elif view == "rubric" and branch_exists(ref):
        body = fixture("rubric.json")
    elif ref not in RECORDS:
        return refuse("NOT_A_RECORD", f"{ref} is not a commit Optimus wrote.")
    elif view == "record":
        body = fixture(RECORDS[ref])
    elif view == "rubric":
        body = fixture("rubric.json")
    elif view == "diff":
        body = {"against": SETUP_COMMIT, "paths": ["workflow.json"], "patch": "-seed 1\n+seed 2\n"}
    else:
        return refuse("FIELD_VALUE", f"Unsupported view {view}.")
    sys.stdout.write(json.dumps({"operation": "show", "disposition": "succeeded", view: body}, indent=2) + "\n")
    return 0


def branch_exists(ref: str | None) -> bool:
    """Whether `ref` names a branch of the project the call runs in, as `clo show <branch>` accepts."""
    if ref is None:
        return False
    found = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{ref}"], capture_output=True)
    return found.returncode == 0


def schema(arguments: list[str]) -> int:
    """`clo schema row-kinds|plugin -o json`: the plugin's row kinds and measurements, or its declared inputs, from
    `tests/fixtures/plugin`.
    `script.json` `schema` maps a selector to its document or `{"fail": ...}`. Other selectors are refused."""
    selector = positional(arguments[1:])
    log_call("clo", arguments, {})
    scripted = script().get("schema", {}).get(selector)
    if (refusal := failure(scripted)) is not None:
        return refusal
    if scripted is not None:
        body = scripted
    elif selector == "row-kinds":
        body = json.loads((PLUGIN_FIXTURES / "row-kinds.json").read_text())
    elif selector == "plugin":
        body = json.loads((PLUGIN_FIXTURES / "description.json").read_text())
    else:
        return refuse("FIELD_VALUE", f"Unsupported schema selector {selector}.")
    sys.stdout.write(
        json.dumps({"operation": "schema", "disposition": "succeeded", "selector": selector, "schema": body}, indent=2)
        + "\n"
    )
    return 0


def validate(arguments: list[str]) -> int:
    """`clo validate OPERATION --request FILE|- -o json`: the contract's validate result, replayed from
    `tests/fixtures/caller/validate-result.json` with the effective sample count the request overrides, as Optimus
    reports the controls it would apply to that request. `script.json` `validate` replaces the result (the keys `valid`,
    `errors` and `effective`) or is `{"fail": ...}`. The request is logged with the call."""
    values, _, _ = options(arguments)
    operation = positional(arguments[1:])
    source = values["request"]
    request = json.loads(sys.stdin.read() if source == "-" else Path(source).read_text())
    log_call("clo", arguments, {}, request)
    scripted = script().get("validate")
    if (refusal := failure(scripted)) is not None:
        return refusal
    result = dict(scripted) if scripted else fixture("validate-result.json")
    if not scripted and "sample_count" in request:
        result["effective"] = {**result["effective"], "sample_count": request["sample_count"]}
    sys.stdout.write(json.dumps({**result, "operation": operation, "disposition": "succeeded"}, indent=2) + "\n")
    return 0


def evidence_result(reference: dict[str, Any], root: str | None) -> dict[str, Any]:
    """What Optimus reports for one reference of a commit this fake made: its image is `ok` where it lies, `missing`
    when it is gone and `mismatched` when its bytes are no longer the recorded digest."""
    named = reference["evidence"]
    result: dict[str, Any] = {"media_type": named["media_type"], "digest": named["digest"]}
    path = None if root is None else Path(root) / named["path"]
    if path is None or not path.is_file():
        return {"outcome": "missing", **result}
    matches = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest() == named["digest"]
    return {"outcome": "ok" if matches else "mismatched", "path": str(path), **result}


def evidence(arguments: list[str]) -> int:
    """`clo evidence --request FILE|- -o json`: one result per reference, in request order."""
    values, _, _ = options(arguments)
    source = values["request"]
    request = json.loads(sys.stdin.read() if source == "-" else Path(source).read_text())
    log_call("clo", arguments, {}, request)
    scripted = script().get("evidence", {})
    if (refusal := failure(scripted)) is not None:
        return refusal
    references = request["references"]
    for index, reference in enumerate(references):
        named = reference["evidence"]["path"]
        if named.startswith("/") or ".." in Path(named).parts:
            return refuse("FIELD_VALUE", f"references[{index}].evidence.path leaves the evidence location.")
    if "results" in scripted:
        results = scripted["results"]
    else:
        made = made_records()["evidence"]
        results = []
        for reference in references:
            computed = evidence_result(reference, made.get(reference["identity"].get("commit")))
            results.append({**computed, **scripted.get(reference["identity"].get("output_id"), {})})
    document = {"operation": "evidence", "disposition": "succeeded", "results": results}
    sys.stdout.write(json.dumps(document, indent=2) + "\n")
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
    ("clo", "change"): change,
    ("clo", "integrate"): integrate,
    ("clo", "history"): history,
    ("clo", "show"): show,
    ("clo", "schema"): schema,
    ("clo", "validate"): validate,
    ("clo", "evidence"): evidence,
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
