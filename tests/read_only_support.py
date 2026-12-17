"""Shared helpers for the read-only external target tests (slice #260, S7.1 to S7.3).

The wire contract these tests state, independent of the studio's own models:

- `ProjectView` (the body of `POST /api/projects/open` and `GET /api/studio`'s `project`) gains `read_only: bool`.
  It is `true` for an external Optimus target (a repository with recorded runs and no committed Trellis marker) and
  `false` for a Trellis project, whatever else the project holds.
- Every route that changes or could change a project, its state under `.git`, a trusted value or an agent
  conversation answers a read-only project with 409 and the error kind `project_read_only`, before it looks at the
  request's identifiers, and with a message that says the project is read-only. Reads and
  `PUT /api/project/location` (session-only for such a project) keep working.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from conftest import MARKER_FILE, git
from optimus_target_support import COMMIT_IDENTITY, OptimusTarget, two_runs

READ_ONLY_KIND = "project_read_only"
UNKNOWN = "0" * 40
REQUEST_ID = "request-260"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"not-a-real-image-but-a-png-signature"


@dataclass(frozen=True)
class Write:
    """One request that must change nothing on a read-only project."""

    label: str
    method: str
    path: str
    body: dict[str, object] | None = None
    multipart: bool = False


def marked_with_runs(path: Path) -> OptimusTarget:
    """The same recorded runs as an external target, plus a committed Trellis marker on `main`: a Studio project."""
    target = two_runs(path)
    (path / MARKER_FILE).write_text(json.dumps({"format": 1}) + "\n")
    git(path, "add", MARKER_FILE)
    git(path, *COMMIT_IDENTITY, "commit", "-m", "Create Trellis project")
    return target


WRITES: tuple[Write, ...] = (
    Write("attach a reference", "POST", "/api/project/references", {"purpose": "pose", "role": "pose"}, multipart=True),
    Write("change a reference role", "PUT", "/api/project/references/ref-1/role", {"role": "subject"}),
    Write("register a trusted value", "PUT", "/api/project/trusted/codename", {"value": "TRELLIS-CANARY-260"}),
    Write("delete a trusted value", "DELETE", "/api/project/trusted/codename"),
    Write("message Integration", "POST", "/api/project/conversations/integration/messages", {"text": "Hello"}),
    Write("stop an Integration reply", "POST", "/api/project/conversations/integration/replies/reply-1/stop"),
    Write(
        "save a draft",
        "POST",
        "/api/project/proposal/versions",
        {"workflow": None, "bindings": [], "checks": [], "seeds": [], "output_count": None, "constraints": []},
    ),
    Write("create a fork", "POST", "/api/project/forks", {"request_id": REQUEST_ID, "attempt_id": UNKNOWN}),
    Write("rename a fork", "PUT", "/api/project/forks/fork-1/title", {"title": "Renamed"}),
    Write("message a fork", "POST", "/api/project/forks/fork-1/messages", {"text": "Hello"}),
    Write("stop a fork reply", "POST", "/api/project/forks/fork-1/replies/reply-1/stop"),
    Write("accept a result", "POST", f"/api/project/attempts/{UNKNOWN}/acceptance", {"review_token": "token"}),
    Write("approve a run", "POST", "/api/project/approvals", {"version": UNKNOWN, "confirmed_real_render": True}),
    Write("run again", "POST", f"/api/project/attempts/{UNKNOWN}/run-again", {"confirmed_real_render": True}),
)

LOCATION_WRITE = ("PUT", "/api/project/location")
"""The one non-GET project route a read-only project still answers: its location is held for the session only."""
