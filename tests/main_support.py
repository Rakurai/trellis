"""Helpers for the Main acceptance tests: producing a qualifying result, reading Main with real Git, and capturing the
repository so a refusal can be shown to have changed nothing.

Wire contract of Main acceptance (slice #169; Pydantic owns the exact shapes and the generated OpenAPI document and
TypeScript types are regenerated, never edited). The tests under `test_main_*.py` state the behavior; this is the
vocabulary they share.

- `GET /api/project/attempts/{attempt_id}/acceptance` answers the review of one result, which changes nothing:

      {attempt_id, source: {attempt_id, link: "/results/<id>", conversation_position},
       offer: {kind: "acceptable"} | {kind: "refused", refusals: [Refusal, ...]},
       evidence: null | {run_config_version, evaluation_version,
                         workflow: {nodes: [{id, type, title}], links: [...], image_slots: [...]},
                         verdicts: [{check_id, label, kind, scope, slot_id, verdict}],
                         slots: [<the result's slots>],
                         missed_optional_targets: [{check_id, label, slot_id, cause}],
                         review_token}}

  `evidence` is null while the attempt has no retained result (it is running). `Refusal` always carries `message`, a
  sentence in words, and one of these `kind`s, a closed vocabulary: `running`, `interrupted`, `not_qualified` (with
  `reasons: [{check_id, label, slot_id, cause}]`), `output_unavailable` (with `slot_id`: a present slot's retained image
  is gone) and `main_has_revision` (with `revision`: the number of the existing revision). A `not_qualified` message
  names each check by its label and each slot as `Output <n>` or `All outputs`. An attempt with no record is
  `attempt_not_found` (404). The review token is opaque to a client: it changes with the evidence snapshot and with
  Main's tip, and is the same for the same evidence and tip.
- `POST /api/project/attempts/{attempt_id}/acceptance` with `{review_token}` accepts the result and answers the
  revision view (200), or the revision the result already has. Refusals, each `{error: {kind, message}}` with a message
  in words and no Git or engine text: `acceptance_refused` (409: running, interrupted, not qualified, or Main already
  has a revision, naming it), `acceptance_source_changed` (409: the evidence differs from the reviewed one),
  `acceptance_output_unavailable` (409: a retained image is gone), `main_changed` (409: Main's tip is not the reviewed
  one), `working_tree_conflict` (409: the checked-out `main` has a working file the advance would overwrite),
  `main_write_failed` (500: Git could not write). Every refusal leaves Main, the index and the working tree unchanged.
- `GET /api/project/main/revisions/{number}` answers the revision view, or `revision_not_found` (404) for a number that
  names no revision and `main_unreadable` (500) when a revision record in Main cannot be read:

      {number, commit, run_config_version, evaluation_version, workflow, verdicts, missed_optional_targets,
       source: {attempt_id, link, conversation_position}, outputs: [<the result's slots>]}

  A slot's image is `{kind: "available", url}` or `{kind: "unavailable"}` from the attempt's retained images now.
- `GET /api/studio` carries `project.main`: `{kind: "empty", revision_count: 0}`, or
  `{kind: "revisions", revision_count, latest_revision}`, or `{kind: "unreadable", message}`.
- The event stream announces `main` with `{revision_count, latest_revision}` after Main advances.
- The location of a revision is `main/revisions/<n>` and exists only while that revision does.

Files committed to `main`, field names fixed here: `main-revision.json` is `{format: 1, number, run_config_version,
evaluation_version, source_attempt, conversation_position}` and `main-evidence.json` is `{format: 1,
evaluation_version, verdicts, outputs, aggregates}` where each output is `{slot_id, index, status, scores, detections,
image: {attempt_id, slot_id, sha256} | null}`, nulls written as null. The revision commit's message is
`Main revision <n>: result <attempt id>`.
"""

import hashlib
import json
import os
import subprocess
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response

from attempt_support import approve, await_complete
from baseline_support import (
    WORKFLOW_BYTES,
    BaselineProject,
    SubstituteEngine,
    as_retained_before_evaluator_kinds,
    plumb,
)
from conftest import git
from studio_server import EventStream
from substitute_engine import fake_png

MARKER_COMMIT_MESSAGE = "Create Trellis project"
REVISION_RECORD = "main-revision.json"
EVIDENCE_RECORD = "main-evidence.json"


def acceptance(attempt_id: str) -> str:
    return f"/api/project/attempts/{attempt_id}/acceptance"


def review_of(studio: TestClient, attempt_id: str) -> Response:
    return studio.get(acceptance(attempt_id))


def accept(studio: TestClient, attempt_id: str, token: str) -> Response:
    return studio.post(acceptance(attempt_id), json={"review_token": token})


def error_of(response: Response) -> tuple[str, str]:
    body = response.json()["error"]
    return str(body["kind"]), str(body["message"])


def finished_result(
    studio: TestClient,
    baseline: BaselineProject,
    engine: SubstituteEngine,
    config: dict[str, object] | None = None,
) -> tuple[str, str]:
    """Approve a new proposal version and let the substitute engine finish it. Returns the version and the attempt."""
    launched = engine.launch_count()
    version = baseline.commit(config)
    attempt_id = str(approve(studio, version).json()["attempt_id"])
    engine.await_launches(launched + 1)
    engine.release_render()
    await_complete(studio, attempt_id)
    # The substitute reports only the placeholder scorer, which is never judged; acceptance needs a judged result.
    as_retained_before_evaluator_kinds(baseline.path, attempt_id)
    return version, attempt_id


def reviewed_token(studio: TestClient, attempt_id: str) -> str:
    """The review token of a result that must be acceptable."""
    review = review_of(studio, attempt_id).json()
    assert review["offer"] == {"kind": "acceptable"}, review["offer"]
    return str(review["evidence"]["review_token"])


def blob(project: Path, ref: str, path: str) -> bytes:
    return subprocess.run(
        ["git", "show", f"{ref}:{path}"], cwd=project, env=os.environ, capture_output=True, check=True
    ).stdout


def tree_names(project: Path, ref: str) -> list[str]:
    return sorted(git(project, "ls-tree", "--name-only", ref).splitlines())


def revision_commits(project: Path) -> list[str]:
    """The commits on `main`'s first-parent history that add or change a revision record, newest first."""
    listed = git(project, "rev-list", "--first-parent", "refs/heads/main", "--", REVISION_RECORD)
    return listed.splitlines()


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def commit_on_main(project: Path, name: str = "operator.txt", content: str = "the operator's own work\n") -> str:
    """The operator commits a file to `main` themselves, as any person with the repository can. Returns the commit."""
    (project / name).write_text(content)
    git(project, "add", name)
    git(project, "-c", "user.name=Operator", "-c", "user.email=operator@example.com", "commit", "-m", f"Add {name}")
    return git(project, "rev-parse", "HEAD")


def leave_main(project: Path) -> None:
    """Check out another branch, so `main` is not the checked-out branch."""
    git(project, "checkout", "-b", "work")


@dataclass(frozen=True)
class Repository:
    """Everything an acceptance must leave alone when it is refused: Main's ref, HEAD, the index, the working files."""

    main: str
    head: str
    index: str
    status: str
    files: dict[str, bytes]


def capture(project: Path) -> Repository:
    files = {
        str(path.relative_to(project)): path.read_bytes()
        for path in sorted(project.rglob("*"))
        if path.is_file() and ".git" not in path.relative_to(project).parts
    }
    return Repository(
        main=git(project, "rev-parse", "refs/heads/main"),
        head=git(project, "symbolic-ref", "-q", "HEAD"),
        index=git(project, "ls-files", "--stage"),
        status=git(project, "status", "--porcelain", "--untracked-files=all"),
        files=files,
    )


def attempt_image(project: Path, attempt_id: str, slot_id: str = "output-1") -> Path:
    return project / ".git" / "trellis-studio" / "attempts" / attempt_id / "outputs" / f"{slot_id}.png"


def together(count: int, work: Any) -> list[Any]:
    """Run `work(i)` on `count` threads released by one barrier, and return what each returned, in order."""
    start = threading.Barrier(count)

    def run(index: int) -> Any:
        start.wait()
        return work(index)

    with ThreadPoolExecutor(count) as pool:
        futures = [pool.submit(run, index) for index in range(count)]
        return [future.result(30) for future in futures]


def next_named_event(stream: EventStream, name: str, timeout: float = 10) -> dict[str, object]:
    """The next event called `name`. Fails when none arrives, so a missing announcement never hangs the run."""

    def read() -> dict[str, object]:
        while True:
            found, data = stream.next_event()
            if found == name:
                return data

    pool = ThreadPoolExecutor(max_workers=1)
    try:
        return pool.submit(read).result(timeout)
    except TimeoutError:
        raise AssertionError(f"the studio announced no {name} event") from None
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def revision_files(project: Path, ref: str = "refs/heads/main") -> Iterator[tuple[str, bytes]]:
    for name in tree_names(project, ref):
        yield name, blob(project, ref, name)


def evidence_document(attempt_id: str, image: bytes | None = None) -> dict[str, object]:
    """The evidence a revision of the default qualifying result holds, written out here, not derived from the studio."""
    seed_one_image = fake_png(1234) if image is None else image
    return {
        "format": 1,
        "evaluation_version": "ev-1",
        "verdicts": [
            {
                "check_id": "aesthetic-floor",
                "label": "Aesthetic floor",
                "kind": "required",
                "scope": "per_output",
                "slot_id": "output-1",
                "verdict": "passed",
            }
        ],
        "outputs": [
            {
                "slot_id": "output-1",
                "index": 1,
                "status": "scored",
                "scores": {"aesthetic": 0.8125, "adherence": 0.5},
                "detections": None,
                "image": {"attempt_id": attempt_id, "slot_id": "output-1", "sha256": sha256(seed_one_image)},
            }
        ],
        "aggregates": None,
    }


def plumb_revision(
    project: Path,
    *,
    number: int,
    attempt_id: str,
    version: str,
    record: bytes | None = None,
    evidence: dict[str, object] | None = None,
) -> str:
    """Commit a Main revision with plain Git, as the documented layout says, and move `main` to it. This is the
    reader's fixture: it does not go through acceptance."""
    parent = git(project, "rev-parse", "refs/heads/main")
    run_config = blob(project, version, "run-config.json")
    if record is None:
        record = json.dumps(
            {
                "format": 1,
                "number": number,
                "run_config_version": version,
                "evaluation_version": "ev-1",
                "source_attempt": attempt_id,
                "conversation_position": {"kind": "empty"},
            }
        ).encode()
    stored_evidence = json.dumps(evidence if evidence is not None else evidence_document(attempt_id)).encode()
    kept = [
        line
        for line in git(project, "ls-tree", parent).splitlines()
        if line.split("\t")[1] not in {"workflow.json", "run-config.json", REVISION_RECORD, EVIDENCE_RECORD}
    ]
    for name, content in [
        ("workflow.json", WORKFLOW_BYTES),
        ("run-config.json", run_config),
        (REVISION_RECORD, record),
        (EVIDENCE_RECORD, stored_evidence),
    ]:
        stored = plumb(project, "hash-object", "-w", "--no-filters", "--stdin", stdin=content)
        kept.append(f"100644 blob {stored}\t{name}")
    tree = plumb(project, "mktree", stdin=("\n".join(kept) + "\n").encode())
    commit = plumb(project, "commit-tree", tree, "-p", parent, "-m", f"Main revision {number}: result {attempt_id}")
    plumb(project, "update-ref", "refs/heads/main", commit, parent)
    if git(project, "symbolic-ref", "-q", "HEAD") == "refs/heads/main":
        plumb(project, "read-tree", "-m", "-u", parent, commit)
    return commit


RAW_GIT = ("fatal", "error:", "refs/heads", ".lock", "update-ref", "read-tree", "hash-object", "Traceback")


def assert_in_words(message: str) -> None:
    assert message.endswith(".") and " " in message
    assert not any(raw in message for raw in RAW_GIT)
