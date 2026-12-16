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

from baseline_support import BaselineProject, SubstituteEngine
from position_support import THREAD
from proposal_support import FakeNodeTypes
from test_baseline_approval import approve, await_complete
from test_baseline_restart import await_state, record_of
from test_baseline_run_again import fail_attempt
from trellis_studio.completeness import NodeTypeAvailability

FORKS = "/api/project/forks"
INTEGRATION_REF = "refs/trellis/proposal/integration"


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
