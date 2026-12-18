"""Helpers for the idle fork tests (slice #170): attempts in each terminal state, the fork command, and byte-exact
snapshots of the project's durable state.

The fork wire contract the tests share is stated once here and is independent of the studio's own models.

- `POST /api/project/forks` takes `{"request_id": str, "attempt_id": str}` and answers 200 with a fork view, whether the
  request made the workspace or found it. `GET /api/project/forks/{fork_id}` answers the same view.
- A fork view holds `fork_id`, `title` (it names the origin: it contains the first eight characters of the origin
  attempt's id), `link` (`/forks/<fork_id>`), `status` (`"idle"`), `origin` (`attempt_id` and `link`
  `/results/<attempt_id>`), `proposal_version` (the commit the fork's line was created at), `outputs`, `references` and
  `prefix`. It has no approval or run field of any kind.
- `outputs` has one entry per slot of the source result, in slot order, and carries handles and never scores or bytes:
  `{"state": "available", attempt_id, slot_id, index, image_url}`,
  `{"state": "unavailable", attempt_id, slot_id, index}` for a slot whose retained image is gone, and
  `{"state": "missing", attempt_id, slot_id, index, status}` for a slot that never had
  an image (`status` is the slot's own closed vocabulary value).
- `references` has one entry per reference binding of the inherited run config: `{reference_id, slot, purpose, state}`
  with `state` `"available"` or `"unavailable"` (the media file is gone). Nothing is substituted.
- `prefix` says what the fork did with the recorded position, and every variant carries `words`, the sentence the
  operator reads: `{"kind": "copied", records: N}`, `{"kind": "empty"}`, `{"kind": "unknown_position"}` and
  `{"kind": "beyond_log", recorded: N, held: M}`.
- `GET /api/project/forks/{fork_id}/conversation` is a thread view whose `id` is the fork id and whose `revision`
  counts the fork's own turn log. After the copied entries comes one entry
  `{"kind": "fork_divider", origin: {attempt_id, link}, position, prefix}` where `position` is the position as the
  attempt recorded it. Copied operator and agent entries are exactly the source's.
- `GET /api/project/forks/{fork_id}/proposal/versions` and `.../versions/{version_id}` read the fork's own proposal line
  with the same shapes as the Integration routes.
- Failures use the studio's error body. Kinds and statuses: `attempt_not_found` 404 (not a recorded result),
  `fork_source_running` 409, `fork_run_config_unreadable` 422, `fork_source_log_unreadable` 500,
  `fork_write_failed` 500, `fork_request_conflict` 409, `fork_not_found` 404 and `fork_is_idle` 409.
- The workspace id derives from the request id as `fork_id_for` below. It is a persisted address, so the derivation is
  part of the contract. The fork's own paths are `.git/trellis-studio/threads/<fork_id>/` (holding `turns.jsonl` and,
  written last, `fork.json`) and the ref `refs/trellis/proposal/<fork_id>`.
- The divider's stored record is `{"kind": "fork_divider", "origin_attempt_id", "position", "prefix"}` where `prefix` is
  `{"kind": "copied", "records": N}`, `{"kind": "empty"}`, `{"kind": "unknown_position"}` or
  `{"kind": "beyond_log", "recorded": N, "held": M}`.

Slice #184 adds the fork's conversation to the contract.

- `POST /api/project/forks/{fork_id}/messages` takes `{"text": str}` and answers 202 `{"message_id", "reply_id"}`, and
  `POST /api/project/forks/{fork_id}/replies/{reply_id}/stop` answers 202 `{"reply_id", "state": "stopping"}`. Both
  behave as the Integration routes do, with the same error kinds: `reply_in_progress` 409, `reply_not_found` 404,
  `reply_not_active` 409, `thread_unreadable` 500, and `fork_not_found` 404 for an address naming no fork. A reply
  ends as Integration's does and is worded identically, and `thread` events name the fork: after each change of a fork's
  thread the project event stream sends `thread` with `{"thread": <fork_id>, "revision": <the fork's record count>}`.
- A fork's thread appends to its own log. The agent runtime receives a `ReplyRequest` for it whose `session_id` is the
  fork's own and whose `history` is empty when the fork's session is established or its thread holds nothing before the
  message, and otherwise holds the fork's earlier turns in order. `history_of` below reads a turn as it is stated here,
  so a test never imports the studio's own classes for it: an operator turn has `text`; an agent turn has `text`,
  `cut_off` (true for any reply that did not complete) and `saved_versions` (the ids of the versions its drafts
  created). A reply with no text and no saved version is not a turn. Divider records are never turns.
- The agent's operations in a fork address the fork's line: `read_proposal_version` with no id reads the fork's newest
  version and `draft_run_config` saves on the fork's ref with the same compare-and-swap as Integration.

Slice #198 adds the listing, the rename and the damaged record to the contract.

- `GET /api/project/forks` answers 200 `{"forks": [...]}`, read from the fork records on disk on every request. A
  readable fork is `{"state": "ready", fork_id, title, link, status, status_words, origin}` where `link` is
  `/forks/<fork_id>`, `status` is `"idle"`, `status_words` is the sentence the operator reads for it and `origin` is
  `{attempt_id, link}` as in the fork view. The fork view gains the same `status_words`. Ready forks come first, oldest
  `created_at` first with the fork id breaking a tie, so a new fork appends. A fork whose record is damaged follows,
  ordered by fork id, as `{"state": "damaged", fork_id, words}` where `words` names the fork id and says the record is
  damaged. A directory with no `fork.json` at all is not listed.
- `PUT /api/project/forks/{fork_id}/title` takes `{"title": str}` and answers 200 with the fork view carrying the new
  title. The title is trimmed and must then hold 1 to 80 characters (characters, not bytes) and no control character.
  Otherwise it answers 422 `fork_title_invalid` with words saying why and changes nothing. Only `title` in `fork.json`
  changes. A title equal to the one the fork shows (after trimming, so the default title counts) answers 200, changes
  and announces nothing, and leaves `fork.json` unwritten. Any other change announces `fork` with `{"fork_id": str}`,
  the event a new fork sends. An unknown fork is 404 `fork_not_found` and a write that cannot be made is 500
  `fork_write_failed`.
- A `fork.json` that exists but cannot be read or validated, or whose request id does not derive its directory's fork
  id, is damaged. Every route that addresses that fork, including the fork command with its request id and the
  location `forks/<fork_id>`, answers 500 `fork_damaged` with words naming the fork id. Nothing under a damaged fork's
  directory is written by any of them. The other forks and the project work as before.
"""

import hashlib
import json
import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response

from agent_support import draft_input
from attempt_support import approve, await_complete, await_state, fail_attempt, record_of
from baseline_support import (
    REFERENCE,
    SLOT,
    WORKFLOW_BYTES,
    BaselineProject,
    SubstituteEngine,
    complete_run_config,
    wait_until,
)
from fake_agent import FakeAgent
from position_support import converse
from proposal_support import FakeNodeTypes
from thread_support import THREAD
from trellis_studio.completeness import NodeTypeAvailability

FORKS = "/api/project/forks"
INTEGRATION_REF = "refs/trellis/proposal/integration"


def revision(based_on: str | None, label: str) -> dict[str, object]:
    """A draft of the committed run config with its one check relabelled."""
    checks = [{**check, "label": label} for check in complete_run_config()["evaluation"]["checks"]]  # type: ignore[index]
    return draft_input(
        based_on=based_on,
        workflow=json.loads(WORKFLOW_BYTES),
        bindings=[(REFERENCE, SLOT)],
        checks=checks,
        seeds=[1234],
        output_count=1,
    )


def fork_id_for(request_id: str) -> str:
    return "f" + hashlib.sha256(request_id.encode()).hexdigest()[:24]


def fork_ref(fork_id: str) -> str:
    return f"refs/trellis/proposal/{fork_id}"


def state_dir(project: Path) -> Path:
    return project / ".git" / "trellis-studio"


def fork_directory(project: Path, fork_id: str) -> Path:
    return state_dir(project) / "threads" / fork_id


def integration_log(project: Path) -> Path:
    return state_dir(project) / "threads" / "integration" / "turns.jsonl"


def stored_lines(path: Path) -> list[bytes]:
    return path.read_bytes().splitlines(keepends=True)


def post_fork(studio: TestClient, request_id: str, attempt_id: str) -> Response:
    return studio.post(FORKS, json={"request_id": request_id, "attempt_id": attempt_id})


def get_fork(studio: TestClient, fork_id: str) -> Response:
    return studio.get(f"{FORKS}/{fork_id}")


def fork_entries(studio: TestClient, fork_id: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = studio.get(f"{FORKS}/{fork_id}/conversation").json()["entries"]
    return found


def integration_entries(studio: TestClient) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = studio.get(THREAD).json()["entries"]
    return found


def error_of(response: Response) -> tuple[int, str, str]:
    body = response.json()["error"]
    return response.status_code, str(body["kind"]), str(body["message"])


def edit_record(baseline: BaselineProject, attempt_id: str, change: Callable[[dict[str, Any]], None]) -> None:
    """Rewrite an attempt record on disk, as a record written by an older studio or damaged by hand would read."""
    record = record_of(baseline, attempt_id)
    body = json.loads(record.read_text())
    change(body)
    record.write_text(json.dumps(body))


def finish_attempt(studio: TestClient, engine: SubstituteEngine, version: str) -> str:
    """Approve and let the substitute engine finish: a complete attempt with a scored result."""
    attempt_id = str(approve(studio, version).json()["attempt_id"])
    engine.await_launches(1)
    engine.release_render()
    await_complete(studio, attempt_id)
    return attempt_id


def interrupt_attempt(studio: TestClient, engine: SubstituteEngine, version: str) -> str:
    """Approve, then end the engine process with no terminal report: an interrupted attempt."""
    attempt_id = str(approve(studio, version).json()["attempt_id"])
    run_id = engine.await_launches(1)[0].run_id
    engine.kill(run_id)
    await_state(studio, attempt_id, "interrupted")
    return attempt_id


def failed_attempt(studio: TestClient, engine: SubstituteEngine, version: str) -> str:
    return fail_attempt(studio, engine, version)


def refs_of(project: Path) -> dict[str, str]:
    result = subprocess.run(
        ["git", "for-each-ref", "--format=%(refname) %(objectname)"],
        cwd=project,
        env=os.environ,
        capture_output=True,
        text=True,
        check=True,
    )
    return dict(line.split(" ") for line in result.stdout.splitlines())


def snapshot(root: Path) -> dict[str, tuple[bytes, int] | None]:
    """Every file under `root` as bytes and modification time, and every directory as None, so a read that repairs a
    file, touches it or adds a name shows as a difference."""
    found: dict[str, tuple[bytes, int] | None] = {}
    if not root.exists():
        return found
    for path in sorted(root.rglob("*")):
        relative = str(path.relative_to(root))
        found[relative] = None if path.is_dir() else (path.read_bytes(), path.stat().st_mtime_ns)
    return found


@dataclass
class CountingNodeTypes(FakeNodeTypes):
    """The node type source boundary, counting how often the studio asks ComfyUI which node types exist."""

    calls: int = field(default=0)

    async def installed_node_types(self) -> NodeTypeAvailability:
        self.calls += 1
        return await super().installed_node_types()


def parent_send(studio: TestClient, text: str) -> Response:
    return studio.post(f"{THREAD}/messages", json={"text": text})


def parent_stop(studio: TestClient, reply_id: object) -> Response:
    return studio.post(f"{THREAD}/replies/{reply_id}/stop")


def fork_send(studio: TestClient, fork_id: str, text: str) -> Response:
    return studio.post(f"{FORKS}/{fork_id}/messages", json={"text": text})


def fork_stop(studio: TestClient, fork_id: str, reply_id: object) -> Response:
    return studio.post(f"{FORKS}/{fork_id}/replies/{reply_id}/stop")


def fork_versions(studio: TestClient, fork_id: str) -> list[str]:
    """The ids of the fork line's versions, newest first."""
    return [version["id"] for version in studio.get(f"{FORKS}/{fork_id}/proposal/versions").json()["versions"]]


def integration_versions(studio: TestClient) -> list[str]:
    return [version["id"] for version in studio.get("/api/project/proposal/versions").json()["versions"]]


def last_reply(entries: list[dict[str, Any]]) -> dict[str, Any]:
    assert entries[-1]["kind"] == "agent", "the conversation does not end in a reply"
    return entries[-1]


def fork_converse(
    studio: TestClient, agent: FakeAgent, fork_id: str, number: int, text: str, answer: str = "Understood."
) -> None:
    """Send the `number`th agent request (counting every thread's) in the fork and let its reply stream one chunk and
    complete."""
    assert fork_send(studio, fork_id, text).status_code == 202
    reply = agent.reply(number)
    reply.emit(answer)
    reply.complete()
    wait_until(lambda: last_reply(fork_entries(studio, fork_id))["state"] == "completed", "the fork's reply")


def history_of(request: Any) -> list[tuple[Any, ...]]:
    """The turns a request carries as tuples: `("operator", text)` or `("agent", text, cut_off, saved_versions)`."""
    turns: list[tuple[Any, ...]] = []
    for turn in request.history:
        if hasattr(turn, "cut_off"):
            turns.append(("agent", turn.text, turn.cut_off, tuple(turn.saved_versions)))
        else:
            turns.append(("operator", turn.text))
    return turns


def session_of(project: Path, thread_id: str) -> dict[str, Any]:
    """The stored thread record of a thread, as plain JSON."""
    stored: dict[str, Any] = json.loads((state_dir(project) / "threads" / thread_id / "thread.json").read_text())
    return stored


def session_id_of(project: Path, thread_id: str) -> str | None:
    """The session id a thread stored, or None while it has stored no thread record."""
    path = state_dir(project) / "threads" / thread_id / "thread.json"
    return str(json.loads(path.read_text())["session_id"]) if path.exists() else None


def forked_after_one_exchange(
    baseline: BaselineProject, engine: SubstituteEngine, studio: TestClient, agent: FakeAgent
) -> tuple[str, str, str]:
    """A parent conversation of one exchange, a recorded result at record 4, a parent exchange after it, and a fork of
    that result. Returns the fork id, the attempt id and the version the attempt ran. Uses agent requests 1 and 2."""
    version = baseline.commit()
    converse(studio, agent, 1, "Make it brighter", "Brighter it is.")
    attempt_id = finish_attempt(studio, engine, version)
    converse(studio, agent, 2, "Later in the parent", "Noted.")
    fork_id = str(post_fork(studio, "request-0001", attempt_id).json()["fork_id"])
    return fork_id, attempt_id, version


def list_forks(studio: TestClient) -> Response:
    return studio.get(FORKS)


def listed(studio: TestClient) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = list_forks(studio).json()["forks"]
    return found


def put_title(studio: TestClient, fork_id: str, title: str) -> Response:
    return studio.put(f"{FORKS}/{fork_id}/title", json={"title": title})


def record_path(project: Path, fork_id: str) -> Path:
    return fork_directory(project, fork_id) / "fork.json"


def stored_record(project: Path, fork_id: str) -> dict[str, Any]:
    stored: dict[str, Any] = json.loads(record_path(project, fork_id).read_text())
    return stored


def make_fork(studio: TestClient, request_id: str, attempt_id: str) -> str:
    return str(post_fork(studio, request_id, attempt_id).json()["fork_id"])


def date_record(project: Path, fork_id: str, created_at: str) -> None:
    """Give a fork's record a creation instant, so a test fixes the listing order without waiting on the clock."""
    body = stored_record(project, fork_id)
    body["created_at"] = created_at
    record_path(project, fork_id).write_text(json.dumps(body))


def finish_another_attempt(baseline: BaselineProject, studio: TestClient, engine: SubstituteEngine) -> str:
    """A second complete attempt, from a newer version, after one finished already."""
    attempt_id = str(approve(studio, baseline.commit()).json()["attempt_id"])
    engine.await_launches(2)
    await_complete(studio, attempt_id)
    return attempt_id
